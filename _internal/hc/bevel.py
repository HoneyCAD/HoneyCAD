# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Topologisches Bevel (Kantenabrundung) nach dem Prinzip von Blenders Bevel (bmesh_bevel.cc).

Statt Booleans wird das indizierte Dreiecksnetz direkt umgebaut:
  * Dreiecke werden ueber gemeinsame Kanten zu ebenen Flaechen zusammengefasst (Flaechen-IDs).
  * An jedem Knoten einer gerundeten Kante teilen die gerundeten Kanten den Dreiecksfaecher in "Keile".
    Jeder Keil bekommt einen eigenen Randpunkt: in einer ebenen Flaeche der Offset-Schnitt (Gehrung, wie
    offset_meet), bei mehreren Flaechen im Keil der Punkt auf der dazwischenliegenden ungerundeten Kante.
    Die alten Dreiecke werden nur "beschnitten" (Knoten durch Randpunkt ersetzt), nicht neu aufgebaut.
  * Zwischen den Randpunkten zweier Keile liegt das Profil: ein Kreisbogen der Rollkugel (Radius r) mit
    N Segmenten (N = Schritte * Winkel / 90 Grad).  Je Kante entsteht ein Streifen aus Vierecken.
  * Knoten mit 3 gerundeten Kanten: Dreiecksgitter auf der Kugel, am Rand exakt auf den Profilbogen.
  * Kettenenden (1 gerundete Kante): die Randpunkte liegen auf den Nachbarkanten, das Profil wird in die
    Endflaeche projiziert.
Nur einfache Faelle (konvex, Knoten mit hoechstens 3 Kanten); alles wird per Manifold validiert,
sonst liefert round_edges_bevel() None und der Aufrufer nimmt die Booleans-Verfahren.
"""
import math
import time

import numpy as np

from . import csg

if csg.HAVE_MANIFOLD:
    mf = csg._mf

MAX_PHI = math.radians(138.0)
MAX_EDGES = 4000
MAX_TRIS = 400000
COPLANAR_COS = 1.0 - 4e-7          # ~ 0.05 Grad
FIT_REL = 0.08
FIT_ABS = 0.02
LAST = {'r': 0.0, 'info': ''}
SM_ITERS = 6
TIME_BUDGET = 60.0          # Sekunden; danach faellt round_edges_bevel auf die anderen Verfahren zurueck
_DEADLINE = [0.0]
SM_LIM = 1e9


def _unit(v):
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        return None
    return v / n


def _miter(ps, pe, n, ds, de):
    """x mit x.ps = ds, x.pe = de, x.n = 0; bei fast gerade durchlaufender Kante (ps ~ pe) gedaempft, damit kein
    Anteil laengs der Kante entsteht."""
    A = np.array([ps, pe, n])
    rhs = np.array([ds, de, 0.0])
    x = np.linalg.solve(A.T @ A + 0.04 * np.eye(3), A.T @ rhs)
    # eine Verfeinerungsrunde (Daempfung abbauen)
    x = x + np.linalg.solve(A.T @ A + 0.04 * np.eye(3), A.T @ (rhs - A @ x))
    nx = float(np.linalg.norm(x))
    lim = 3.0 * max(ds, de)
    return x * (lim / nx) if nx > lim else x


class _Fail(Exception):
    pass


class _FailAt(_Fail):
    """Fehler mit Ortsangabe: dort wird die Rundung lokal verkleinert."""

    def __init__(self, msg, pts):
        _Fail.__init__(self, msg)
        self.pts = pts


# ---------------------------------------------------------------------------------------------------
# Netz
# ---------------------------------------------------------------------------------------------------
class _Mesh:
    def __init__(self, manifold):
        m = manifold.to_mesh()
        vp = np.asarray(m.vert_properties, dtype=np.float64)
        tv = np.asarray(m.tri_verts, dtype=np.int64)
        pos = vp[:, :3]
        key = np.round(pos / 1e-5).astype(np.int64)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = np.asarray(inv).reshape(-1)
        self.V = pos[first].copy()
        T = inv[tv]
        col = vp[tv[:, 0], 3]
        ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
        self.T = T[ok]
        self.col = col[ok]
        P = self.V[self.T]
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        ln = np.linalg.norm(n, axis=1)
        good = ln > 1e-14
        if not np.all(good):
            self.T, self.col, n, ln = self.T[good], self.col[good], n[good], ln[good]
        self.area2 = ln
        self.N = n / ln[:, None]
        self.dmap = {}
        for t, (a, b, c) in enumerate(self.T.tolist()):
            for e in ((a, b), (b, c), (c, a)):
                if e in self.dmap:
                    raise _Fail('nicht-mannigfaltig')
                self.dmap[e] = t
        for (a, b) in self.dmap:
            if (b, a) not in self.dmap:
                raise _Fail('offenes Netz')
        self._faces()

    def _faces(self):
        m = len(self.T)
        par = list(range(m))

        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        for (a, b), t in self.dmap.items():
            if a < b:
                u = self.dmap[(b, a)]
                if float(np.dot(self.N[t], self.N[u])) > COPLANAR_COS:
                    ra, rb = find(t), find(u)
                    if ra != rb:
                        par[ra] = rb
        roots = {}
        fid = np.empty(m, dtype=np.int64)
        for t in range(m):
            fid[t] = roots.setdefault(find(t), len(roots))
        self.fid = fid
        nf = len(roots)
        S = np.zeros((nf, 3))
        np.add.at(S, fid, self.N * self.area2[:, None])
        ln = np.linalg.norm(S, axis=1)
        ln[ln < 1e-14] = 1.0
        self.FN = S / ln[:, None]


# ---------------------------------------------------------------------------------------------------
# Profil (Kreisbogen der Rollkugel zwischen zwei Randpunkten)
# ---------------------------------------------------------------------------------------------------
class _Ring:
    """Profil zwischen den Randpunkten P0, P1: rationale quadratische Bezier-Kurve mit Kontrollpunkt am Randknoten V
    (exakter Kreisbogen bei symmetrischen Abstaenden, sonst tangentenstetiger Kegelschnitt wie bei Blender)."""

    def __init__(self, P0, P1, Vp, C=None):
        self.P0, self.P1, self.V = P0, P1, Vp
        a, b = P0 - Vp, P1 - Vp
        la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        c = float(np.clip(np.dot(a, b) / max(la * lb, 1e-18), -1.0, 1.0))
        self.ang = math.acos(c)                       # Winkel am Randknoten (Innenwinkel des Profildreiecks)
        self.lin = self.ang < 0.05 or la < 1e-9 or lb < 1e-9
        self.w = math.sin(self.ang / 2.0)             # cos(halber Bogenwinkel)
        self.r0, self.r1 = la, lb
        self.project = None
        self.C = C if C is not None else 0.5 * (P0 + P1)

    def pt(self, t):
        if t <= 0.0:
            p = self.P0
        elif t >= 1.0:
            p = self.P1
        elif self.lin:
            p = self.P0 + (self.P1 - self.P0) * t
        else:
            u = 1.0 - t
            w = self.w
            den = u * u + 2.0 * w * t * u + t * t
            p = (u * u * self.P0 + 2.0 * w * t * u * self.V + t * t * self.P1) / den
        if self.project is not None and 0.0 < t < 1.0:
            nC, V, tdir = self.project
            dn = float(np.dot(nC, tdir))
            if abs(dn) > 1e-6:
                p = p - tdir * (float(np.dot(nC, p - V)) / dn)
        return p


# ---------------------------------------------------------------------------------------------------
# Bevel
# ---------------------------------------------------------------------------------------------------
class _Bevel:
    def __init__(self, mesh, bev, r, steps):
        self.M = mesh
        self.kscale = {}
        self.approx = []
        self._fb = None
        self._fb_arr = {}
        self.approx_ids = set()
        self.bev = bev                      # Menge (a, b) mit a < b
        self.r = r
        self.steps = steps
        M = mesh
        # Kantenwinkel
        self.theta = {}
        self.d = {}
        for (a, b) in bev:
            t1, t2 = M.dmap[(a, b)], M.dmap[(b, a)]
            n1, n2 = M.FN[M.fid[t1]], M.FN[M.fid[t2]]
            th = math.acos(float(np.clip(np.dot(n1, n2), -1.0, 1.0)))
            if th > MAX_PHI or th < math.radians(2.0):
                raise _Fail('Kantenwinkel')
            self.theta[(a, b)] = th
            self.d[(a, b)] = r * math.tan(th / 2.0)
        self._nverts()

    def _nverts(self):
        M = self.M
        vt = {}
        for t, tri in enumerate(M.T.tolist()):
            for v in tri:
                vt.setdefault(v, []).append(t)
        self.vt = vt
        self.bv = {}                        # beveled vertex -> list of beveled spoke endpoints
        for (a, b) in self.bev:
            self.bv.setdefault(a, []).append(b)
            self.bv.setdefault(b, []).append(a)
        for v, sp in self.bv.items():
            if len(sp) > 3:
                raise _Fail('Knoten mit mehr als 3 Kanten')

    def isbev(self, a, b):
        return (a, b) in self.bev if a < b else (b, a) in self.bev

    def dist(self, a, b):
        return self.d[(a, b) if a < b else (b, a)]

    # -- Faecher um einen Knoten -------------------------------------------------------------------
    def fan(self, V):
        M = self.M
        tris = self.vt[V]
        first = None
        info = {}
        for t in tris:
            a, b, c = M.T[t].tolist()
            if a == V:
                x, y = b, c
            elif b == V:
                x, y = c, a
            else:
                x, y = a, b
            info[t] = (x, y)
        t0 = tris[0]
        order = [t0]
        t = M.dmap[(V, info[t0][1])]
        while t != t0:
            order.append(t)
            if len(order) > len(tris):
                raise _Fail('Faecher')
            t = M.dmap[(V, info[t][1])]
        if len(order) != len(tris):
            raise _Fail('Knoten nicht mannigfaltig')
        return order, info                  # Dreieck i spannt Speiche x_i -> y_i = x_(i+1)

    # -- Wedge-Punkt -------------------------------------------------------------------------------
    def _face_h(self, f, V, dd):
        """Abstand von V zur naechsten fremden Randkante der Flaeche f (ohne Randstuecke in der naechsten Umgebung)."""
        M = self.M
        if self._fb is None:
            self._fb = {}
            for (a, b), t in M.dmap.items():
                if M.fid[t] != M.fid[M.dmap[(b, a)]]:
                    self._fb.setdefault(int(M.fid[t]), []).append((a, b))
        if f not in self._fb_arr:
            seg = self._fb.get(f, [])
            self._fb_arr[f] = (np.asarray([e[0] for e in seg], dtype=np.int64), np.asarray([e[1] for e in seg], dtype=np.int64))
        ia, ib = self._fb_arr[f]
        if len(ia) == 0:
            return 1e9
        Vp = M.V[V]
        A, B = M.V[ia], M.V[ib]
        near = (np.linalg.norm(A - Vp, axis=1) < 3.0 * dd) & (np.linalg.norm(B - Vp, axis=1) < 3.0 * dd)
        ok = ~near & (ia != V) & (ib != V)
        if not ok.any():
            return 1e9
        A, B = A[ok], B[ok]
        e = B - A
        t = np.clip(((Vp - A) * e).sum(1) / np.maximum((e * e).sum(1), 1e-30), 0.0, 1.0)
        return float(np.min(np.linalg.norm(A + e * t[:, None] - Vp, axis=1)))

    def _clampx(self, Vp, x, a_s, a_e, xs, ye, face=None, V=None):
        """Gehrung am spitzen Eck mit kurzer Nachbarkante: Verschiebung laengs der Nachbarkanten auf 45 % ihrer Laenge
        begrenzen (Rundung wird dort etwas schmaler, die Randlinie ueberschlaegt sich nicht)."""
        M = self.M
        k = 1.0
        if face is not None:
            nx = float(np.linalg.norm(x))
            h = self._face_h(face, V, max(self.d.get((V, xs) if V < xs else (xs, V), 0.0), self.d.get((V, ye) if V < ye else (ye, V), 0.0)))
            if nx > 1e-12 and nx > 0.4 * h:
                k = 0.4 * h / nx
        for a, xe in ((a_s, xs), (a_e, ye)):
            L = float(np.linalg.norm(M.V[xe] - Vp))
            pr = float(np.dot(x, a))
            if pr > 0.45 * L:
                k = min(k, 0.45 * L / pr)
        return x * k

    def wedge_point(self, V, tris, info):
        p = self._wedge_point0(V, tris, info)
        k = self.kscale.get(V, 1.0)
        if k < 1.0:
            Vp = self.M.V[V]
            p = Vp + (p - Vp) * k
        return p

    def _wedge_point0(self, V, tris, info):
        """Randpunkt eines Keils (zusammenhaengende Dreiecke zwischen zwei gerundeten Speichen)."""
        M = self.M
        Vp = M.V[V]
        xs, ye = info[tris[0]][0], info[tris[-1]][1]
        ds, de = self.dist(V, xs), self.dist(V, ye)
        a_s = _unit(M.V[xs] - Vp)
        a_e = _unit(M.V[ye] - Vp)
        faces = [int(M.fid[t]) for t in tris]
        cuts = [i for i in range(1, len(tris)) if faces[i] != faces[i - 1]]
        if not cuts:
            n = M.FN[faces[0]]
            ps = _unit(np.cross(n, a_s))
            pe = _unit(np.cross(a_e, n))
            A = np.array([ps, pe, n])
            return Vp + self._clampx(Vp, _miter(ps, pe, n, ds, de), a_s, a_e, xs, ye, faces[0], V)
        best = None
        for i in cuts:
            xc = info[tris[i]][0]
            u = _unit(M.V[xc] - Vp)
            ss, se = np.linalg.norm(np.cross(a_s, u)), np.linalg.norm(np.cross(a_e, u))
            if ss < 0.05 or se < 0.05:
                continue
            s1, s2 = ds / ss, de / se
            sm = 0.5 * (s1 + s2)
            ln = float(np.linalg.norm(M.V[xc] - Vp))
            sc = abs(s1 - s2) / (s1 + s2)
            if sm > 0.9 * ln:
                continue            # Facette kuerzer als der Randabstand
            if best is None or sc < best[0]:
                best = (sc, sm, u, xc)
        if best is None:
            # Facetten kleiner als der Randabstand: Gehrung in der mittleren Ebene des Keils (Punkt weicht um die
            # Kruemmung der Facetten von der Oberflaeche ab, wenige hundertstel mm)
            n = np.zeros(3)
            for t in tris:
                n += M.N[t] * M.area2[t]
            n = _unit(n)
            if n is None:
                raise _Fail('Keilnormale')
            self.approx.append(True)
            ps = _unit(np.cross(n, a_s))
            pe = _unit(np.cross(a_e, n))
            return Vp + self._clampx(Vp, _miter(ps, pe, n, ds, de), a_s, a_e, xs, ye)
        return Vp + self._clampx(Vp, best[2] * best[1], a_s, a_e, xs, ye)

    def wnormal(self, tris):
        M = self.M
        n = M.FN[M.fid[tris[0]]] + M.FN[M.fid[tris[-1]]]
        u = _unit(n)
        if u is None:
            raise _Fail('Keilnormale')
        return u

    # -- Hauptablauf ---------------------------------------------------------------------------------
    def run(self):
        M = self.M
        r = self.r
        verts = [p for p in M.V]            # Liste von np-Arrays, wird erweitert
        wn = {}                             # neuer Knoten -> Normale (fuer Kugelmittelpunkt)
        remap = {}                          # (Dreieck, alter Knoten) -> neuer Knoten
        skip = set()                        # Dreiecke, die ersetzt werden (Deckel bei Kettenenden)
        extra_tris = []                     # (a, b, c, farbe)
        wedge_of = {}                       # (V, Dreieck) -> neuer Knoten (nur zum Nachschlagen)
        caps = []                           # (V, ring-ids, C-Dreiecke, info)

        def newv(p):
            verts.append(p)
            return len(verts) - 1

        curv = []                           # Keile auf der gekruemmten Seite (Randpunkte werden geglaettet)
        wedges = {}                         # V -> Liste (neuer Knoten, tris)
        deg1 = {}
        for V, sp in self.bv.items():
            order, info = self.fan(V)
            m = len(order)
            bidx = [i for i in range(m) if self.isbev(V, info[order[i]][0])]
            if len(bidx) != len(sp) or len(bidx) == 0:
                raise _Fail('Speichen')
            if len(bidx) >= 2:
                wl = []
                for j, i0 in enumerate(bidx):
                    i1 = bidx[(j + 1) % len(bidx)]
                    tl = [order[k % m] for k in range(i0, i1 if i1 > i0 else i1 + m)]
                    k0 = len(self.approx)
                    p = self.wedge_point(V, tl, info)
                    nid = newv(p)
                    if len(self.approx) > k0:
                        self.approx_ids.add(nid)
                    wn[nid] = self.wnormal(tl)
                    wl.append((nid, tl, info[tl[-1]][1]))
                    if len(set(int(M.fid[t]) for t in tl)) > 1:
                        curv.append((nid, V, tl, info[tl[0]][0], info[tl[-1]][1]))
                    for t in tl:
                        remap[(t, V)] = nid
                wedges[V] = wl
            else:
                i0 = bidx[0]
                ordr = [order[(i0 + k) % m] for k in range(m)]      # CCW ab der gerundeten Speiche
                # A-Teil: bis zur ersten Flaechengrenze
                fa = int(M.fid[ordr[0]])
                ka = 0
                while ka < m and int(M.fid[ordr[ka]]) == fa:
                    ka += 1
                fb = int(M.fid[ordr[-1]])
                kb = m
                while kb > 0 and int(M.fid[ordr[kb - 1]]) == fb:
                    kb -= 1
                if ka >= kb or fa == fb:
                    raise _Fail('Kettenende')
                Ct = ordr[ka:kb]
                if len(set(int(M.fid[t]) for t in Ct)) != 1:
                    raise _Fail('Kettenende: Endflaeche nicht eben')
                Vp = M.V[V]
                ds = self.dist(V, info[ordr[0]][0])
                ea = info[ordr[ka]][0]              # Speiche e_a (Anfang des C-Teils)
                eb = info[ordr[kb - 1]][1]          # Speiche e_b (Ende des C-Teils)
                xe = info[ordr[0]][0]
                te = _unit(M.V[xe] - Vp)
                pts = []
                for xs_, fn in ((ea, M.FN[fa]), (eb, M.FN[fb])):
                    u = _unit(M.V[xs_] - Vp)
                    sn = np.linalg.norm(np.cross(te, u))
                    if sn < 0.05:
                        raise _Fail('Kettenende: flacher Winkel')
                    s = ds / sn
                    if s > 0.9 * np.linalg.norm(M.V[xs_] - Vp):
                        raise _Fail('Kettenende: Nachbarkante zu kurz')
                    pts.append(Vp + u * s)
                ia, ib = newv(pts[0]), newv(pts[1])
                wn[ia], wn[ib] = M.FN[fa], M.FN[fb]
                for t in ordr[:ka]:
                    remap[(t, V)] = ia
                for t in ordr[kb:]:
                    remap[(t, V)] = ib
                for t in Ct:
                    skip.add(t)
                deg1[V] = (ia, ib, Ct, info, te, M.FN[int(M.fid[Ct[0]])])
                wedges[V] = [(ia, ordr[:ka], None), (ib, ordr[kb:], None)]
        # --- Randpunkte der gekruemmten Seite entlang der Kette glaetten (Offsetvektoren mitteln, auf die Keilflaeche
        #     zurueckprojizieren): sonst entstehen Wellen, je nachdem welche Speiche gerade am besten passt
        if curv:
            idx = {c[0]: k for k, c in enumerate(curv)}
            src = [M.V[M.T[c[2]]] for c in curv]
            for _it in range(4):
                X = {c[0]: verts[c[0]] - M.V[c[1]] for c in curv}
                newp = {}
                for c in curv:
                    nid, V, tl, xs, ye = c
                    a = remap.get((tl[0], xs))
                    b = remap.get((tl[-1], ye))
                    xa = X[a] if a in X else X[nid]
                    xb = X[b] if b in X else X[nid]
                    xn = 0.5 * X[nid] + 0.25 * (xa + xb)
                    newp[nid] = M.V[V] + xn
                ids = list(newp)
                for nid in ids:
                    k = idx[nid]
                    verts[nid] = _closest_on_tris(newp[nid][None, :], src[k])[0]

        par = {e: e for e in self.bev}

        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        for V, sp in self.bv.items():
            es = [(V, x) if V < x else (x, V) for x in sp]
            for e in es[1:]:
                par[find(e)] = find(es[0])
        grpN = {}
        for e, th in self.theta.items():
            g = find(e)
            grpN[g] = max(grpN.get(g, 1), max(1, int(round(self.steps * th / (math.pi / 2)))))
        Nof = {e: grpN[find(e)] for e in self.bev}
        # --- Ringe
        rings = {}                          # (V, id0, id1) mit id0 < id1 -> (ring, [ids von id0 nach id1])

        def get_ring(V, i0, i1, N, proj=None, W=None):
            flip = i0 > i1
            if flip:
                i0, i1 = i1, i0
            k = (V, i0, i1)
            if k not in rings:
                P0, P1 = verts[i0], verts[i1]
                C = 0.5 * ((P0 - r * wn[i0]) + (P1 - r * wn[i1]))
                Mp = M.V[V]
                if W is not None:
                    # Knoten mit 3 Kanten / Kettenende: Tangentenschnitt liegt auf der Kantengeraden
                    td = _unit(M.V[W] - M.V[V])
                    lam = 0.5 * (float(np.dot(P0 - Mp, td)) + float(np.dot(P1 - Mp, td)))
                    Mp = Mp + td * lam
                ring = _Ring(P0, P1, Mp, C)
                ring.project = proj
                ids = [i0]
                for kk in range(1, N):
                    ids.append(newv(ring.pt(kk / N)))
                ids.append(i1)
                rings[k] = (ring, ids, N)
            ring, ids, N0 = rings[k]
            if N0 != N:
                raise _Fail('Segmentzahl uneinheitlich')
            return (ring, ids[::-1]) if flip else (ring, ids)

        tris_out = []
        # --- Streifen je gerundeter Kante
        for (a, b) in sorted(self.bev):
            t1, t2 = M.dmap[(a, b)], M.dmap[(b, a)]
            N = Nof[(a, b)]
            rr = []
            for V in (a, b):
                i1_ = remap[(t1, V)]
                i2_ = remap[(t2, V)]
                proj = None
                if V in deg1:
                    ia, ib, Ct, info, te, nC = deg1[V]
                    W = b if V == a else a
                    tdir = _unit(M.V[W] - M.V[V])
                    proj = (nC, M.V[V], tdir)
                Wv = b if V == a else a
                rr.append(get_ring(V, i1_, i2_, N, proj, Wv if (V in deg1 or len(self.bv[V]) == 3) else None)[1])
            RA, RB = rr
            tab = M.V[b] - M.V[a]
            L = float(np.linalg.norm(tab))
            tab = tab / L
            sa = max(float(np.dot(verts[RA[0]] - M.V[a], tab)), float(np.dot(verts[RA[-1]] - M.V[a], tab)))
            sb = max(float(np.dot(verts[RB[0]] - M.V[b], -tab)), float(np.dot(verts[RB[-1]] - M.V[b], -tab)))
            if sa + sb > 3.0 * L and L > 1.0 * self.d[(a, b)] and len(self.bv[a]) < 3 and len(self.bv[b]) < 3:
                raise _Fail('Kante zu kurz')
            cl1, cl2 = float(M.col[t1]), float(M.col[t2])
            for k in range(N):
                cl = cl1 if k < N / 2.0 else cl2
                tris_out.append((RB[k], RA[k], RA[k + 1], cl))
                tris_out.append((RB[k], RA[k + 1], RB[k + 1], cl))
        strip_edges = set()
        for (x, y, z, _c) in tris_out:
            strip_edges.update(((x, y), (y, z), (z, x)))
        # --- Ecken mit 3 Kanten: Kugelflaeche
        for V, wl in wedges.items():
            if len(wl) != 3:
                continue
            N = Nof[(V, self.bv[V][0]) if V < self.bv[V][0] else (self.bv[V][0], V)]
            ids = [w[0] for w in wl]
            # Ringe zwischen aufeinanderfolgenden Keilen (Speiche j liegt zwischen Keil j-1 und j)
            rg = []
            for j in range(3):
                i0, i1 = ids[j], ids[(j + 1) % 3]
                rg.append(get_ring(V, i0, i1, N, None, wl[j][2]))
            Cv = sum(x[0].C for x in rg) / 3.0
            dists = [float(np.linalg.norm(x[0].P0 - Cv)) for x in rg] + [float(np.linalg.norm(x[0].P1 - Cv)) for x in rg]
            rad = sum(dists) / len(dists)
            cl = float(M.col[wl[0][1][0]])
            sym = rad > 1e-9 and (max(dists) - min(dists)) < 1.2 * rad

            def Q(j, s):
                ring = rg[j][0]
                pa = ring.P0 if (ids[j] < ids[(j + 1) % 3]) else ring.P1
                # Bogen von ids[j] nach ids[j+1]
                if ids[j] < ids[(j + 1) % 3]:
                    return ring.pt(s)
                return ring.pt(1.0 - s)
            lat = {}
            for i in range(N + 1):
                for j in range(N + 1 - i):
                    k = N - i - j
                    # Keil 0 = Ecke i, Keil 1 = Ecke j, Keil 2 = Ecke k ; Rand 0->1 : k = 0 usw.
                    if i == N:
                        lat[(i, j)] = ids[0]
                    elif j == N:
                        lat[(i, j)] = ids[1]
                    elif k == N:
                        lat[(i, j)] = ids[2]
                    elif k == 0:
                        lat[(i, j)] = rg[0][1][j]
                    elif i == 0:
                        lat[(i, j)] = rg[1][1][k]
                    elif j == 0:
                        lat[(i, j)] = rg[2][1][i]
                    else:
                        a_, b_, c_ = i / N, j / N, k / N
                        q01, q12, q20 = Q(0, b_ / (a_ + b_)), Q(1, c_ / (b_ + c_)), Q(2, a_ / (c_ + a_))
                        w01, w12, w20 = a_ * b_, b_ * c_, c_ * a_
                        p = (w01 * q01 + w12 * q12 + w20 * q20) / (w01 + w12 + w20)
                        if sym:
                            dvec = _unit(p - Cv)
                            p = Cv + dvec * rad
                        lat[(i, j)] = newv(p)

            patch = []
            for i in range(N):
                for j in range(N - i):
                    patch.append((lat[(i, j)], lat[(i + 1, j)], lat[(i, j + 1)]))
                    if i + j < N - 1:
                        patch.append((lat[(i + 1, j)], lat[(i + 1, j + 1)], lat[(i, j + 1)]))
            # Umlaufsinn so waehlen, dass die Randkanten zu den Streifen passen (Gegenrichtung der Streifenkanten)
            pe = set()
            for (x, y, z) in patch:
                pe.update(((x, y), (y, z), (z, x)))
            ok = bad = 0
            for (x, y) in pe:
                if (y, x) in pe:
                    continue
                if (y, x) in strip_edges:
                    ok += 1
                elif (x, y) in strip_edges:
                    bad += 1
            for (x, y, z) in patch:
                if bad > ok:
                    y, z = z, y
                tris_out.append((x, y, z, cl))
        # --- Deckel an Kettenenden
        for V, (ia, ib, Ct, info, te, nC) in deg1.items():
            e = self.bv[V][0]
            N = Nof[(V, e) if V < e else (e, V)]
            R = get_ring(V, ia, ib, N, None, e)[1]
            if ia > ib:
                pass
            m = len(Ct)
            idx = [int(round(i * N / m)) for i in range(m + 1)]
            for i in range(1, m + 1):
                t = Ct[i - 1]
                cl = float(M.col[t])
                x0, x1 = info[t]
                a_, b_ = idx[i - 1], idx[i]
                if b_ == a_:
                    tris_out.append((R[a_], x0, x1, cl))
                else:
                    tris_out.append((x0, x1, R[b_], cl))
                    for k in range(b_, a_, -1):
                        tris_out.append((x0, R[k], R[k - 1], cl))
        # --- alte Dreiecke
        self.old_pos = []
        for t, (a, b, c) in enumerate(M.T.tolist()):
            if t in skip:
                continue
            self.old_pos.append((len(tris_out), t))
            tris_out.append((remap.get((t, a), a), remap.get((t, b), b), remap.get((t, c), c), float(M.col[t])))
        self.verts = np.asarray(verts)
        self.tris = tris_out
        self.n_before = len(tris_out)
        self._fix_flips(skip)
        self.wedge_ids = list(wn.keys())
        self.wedge_set = set(self.wedge_ids)


def _retriangulate(self, skip):
    """Ebene Flaechen, in denen beschnittene Dreiecke umgeklappt sind (duenne Splitter zwischen Rand und Ecke),
    werden aus ihrem neuen Rand (Aussenkontur + Loecher) per Ear-Clipping neu vermascht."""
    from .gen import triangulate
    M = self.M
    Vn = self.verts
    bad = set()
    for p, t in self.old_pos:
        a, b, c, _ = self.tris[p]
        n = np.cross(Vn[b] - Vn[a], Vn[c] - Vn[a])
        ln = float(np.linalg.norm(n))
        if ln < 1e-13 or float(np.dot(n / ln, M.N[t])) < 0.3:
            bad.add(int(M.fid[t]))
    if not bad:
        return
    if any(int(M.fid[t]) in bad for t in skip):
        raise _Fail('Endflaeche mit Umklappern')
    drop = set()
    new = []
    for f in bad:
        pos = [(p, t) for p, t in self.old_pos if int(M.fid[t]) == f]
        if len(pos) < 2:
            raise _FailAt('Umklapper in Einzeldreieck', [Vn[self.tris[pos[0][0]][0]]])
        ed = set()
        for p, _ in pos:
            a, b, c, _c = self.tris[p]
            ed.update(((a, b), (b, c), (c, a)))
        out = {}
        for (a, b) in ed:
            if (b, a) not in ed:
                if a in out:
                    raise _Fail('Flaechenrand nicht einfach')
                out[a] = b
        n = M.FN[f]
        u = _unit(np.cross(n, np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])))
        v = np.cross(n, u)
        loops = []
        seen = set()
        for s0 in out:
            if s0 in seen:
                continue
            lp = [s0]
            seen.add(s0)
            x = out[s0]
            while x != s0:
                if x in seen or x not in out:
                    raise _Fail('Flaechenrand offen')
                lp.append(x)
                seen.add(x)
                x = out[x]
            loops.append(lp)
        p2 = {}
        key2 = {}

        def pt2(i):
            if i not in p2:
                q = (float(np.dot(Vn[i], u)), float(np.dot(Vn[i], v)))
                k = (round(q[0], 7), round(q[1], 7))
                if k in key2 and key2[k] != i:
                    raise _Fail('doppelte Punkte')
                key2[k] = i
                p2[i] = q
            return p2[i]
        areas = []
        for lp in loops:
            q = [pt2(i) for i in lp]
            areas.append(sum(q[i][0] * q[(i + 1) % len(q)][1] - q[(i + 1) % len(q)][0] * q[i][1] for i in range(len(q))) / 2.0)
        io = max(range(len(loops)), key=lambda i: areas[i])
        if areas[io] <= 0:
            raise _FailAt('Flaechenumlauf', [Vn[i_] for i_ in loops[io]][:400])
        order_l = [io] + [k for k in range(len(loops)) if k != io]
        flat_ids, arrs = [], []
        for k in order_l:
            lp = list(loops[k])
            if k != io and areas[k] > 0:
                lp.reverse()
            flat_ids.extend(lp)
            arrs.append(np.asarray([pt2(x) for x in lp], dtype=np.float64))
        tr_idx = mf.triangulate(arrs)
        tr = [(flat_ids[int(x)], flat_ids[int(y)], flat_ids[int(z)]) for x, y, z in np.asarray(tr_idx)]
        tot = 0.0
        cen = np.asarray([(Vn[self.tris[p][0]] + Vn[self.tris[p][1]] + Vn[self.tris[p][2]]) / 3.0 for p, _ in pos])
        cols = [self.tris[p][3] for p, _ in pos]
        for (ia, ib, ic) in tr:
            if len({ia, ib, ic}) < 3:
                continue
            ar = float(np.dot(np.cross(Vn[ib] - Vn[ia], Vn[ic] - Vn[ia]), n))
            if ar < -0.02:
                raise _FailAt('Neuvermaschung verdreht', [(Vn[ia] + Vn[ib] + Vn[ic]) / 3.0])
            tot += ar / 2.0
            cc = (Vn[ia] + Vn[ib] + Vn[ic]) / 3.0
            col = cols[int(np.argmin(np.linalg.norm(cen - cc, axis=1)))]
            new.append((ia, ib, ic, col))
        if abs(tot - (areas[io] + sum(areas[k] for k in range(len(loops)) if k != io))) > 2e-4 * max(1.0, abs(tot)):
            raise _FailAt('Flaeche stimmt nicht', [Vn[i_] for i_ in flat_ids if i_ >= len(M.V)][:400] or [Vn[flat_ids[0]]])
        drop.update(p for p, _ in pos)
    self.tris = [x for i, x in enumerate(self.tris) if i not in drop] + new
    # old_pos neu: die neu vermaschten Flaechen entfallen aus der Umklapp-Pruefung
    keep = [(p, t) for p, t in self.old_pos if p not in drop]
    # Indizes verschieben sich: aus den behaltenen Dreiecken neu aufbauen
    shift = np.cumsum([1 if i in drop else 0 for i in range(self.n_before)])
    self.old_pos = [(p - int(shift[p]), t) for p, t in keep]


_Bevel._fix_flips = _retriangulate


def _closest_on_tris(P, T):
    """Naechster Punkt je Punkt auf einer Dreiecksmenge T (n,3,3)."""
    A, B, C = T[:, 0], T[:, 1], T[:, 2]
    out = np.empty_like(P)
    ab, ac = B - A, C - A
    n = np.cross(ab, ac)
    nn = np.maximum((n * n).sum(1), 1e-30)
    for lo in range(0, len(P), 64):
        p = P[lo:lo + 64][:, None, :]
        ap = p - A
        h = (ap * n).sum(-1) / nn
        q = p - h[..., None] * n
        v2 = q - A
        d00, d01, d11 = (ab * ab).sum(-1), (ab * ac).sum(-1), (ac * ac).sum(-1)
        d20, d21 = (v2 * ab).sum(-1), (v2 * ac).sum(-1)
        den = np.maximum(d00 * d11 - d01 * d01, 1e-30)
        bv = (d11 * d20 - d01 * d21) / den
        bw = (d00 * d21 - d01 * d20) / den
        inside = (bv >= 0) & (bw >= 0) & (bv + bw <= 1)
        best = np.where(inside[..., None], q, 0.0)
        bd = np.where(inside, np.abs(h) ** 2 * nn, np.inf)
        for a_, b_ in ((A, B), (B, C), (C, A)):
            e = b_ - a_
            t_ = np.clip(((p - a_) * e).sum(-1) / np.maximum((e * e).sum(-1), 1e-30), 0.0, 1.0)
            c_ = a_ + e * t_[..., None]
            d_ = ((p - c_) ** 2).sum(-1)
            better = d_ < bd
            best = np.where(better[..., None], c_, best)
            bd = np.where(better, d_, bd)
        k = np.argmin(bd, axis=1)
        out[lo:lo + 64] = best[np.arange(len(k)), k]
    return out


def _loops(edges):
    """Gerichtete Kanten -> geschlossene Schleifen (Knotenlisten) oder None."""
    nxt = {}
    for a, b in edges:
        if a in nxt:
            return None
        nxt[a] = b
    seen, out = set(), []
    for s0 in nxt:
        if s0 in seen:
            continue
        lp = [s0]
        seen.add(s0)
        x = nxt[s0]
        while x != s0:
            if x in seen or x not in nxt:
                return None
            lp.append(x)
            seen.add(x)
            x = nxt[x]
        out.append(lp)
    return out


def _cumfrac(P):
    """Normierte Bogenlaenge entlang der geschlossenen Schleife P (n+1 Werte, 0..1)."""
    d = np.linalg.norm(np.roll(P, -1, axis=0) - P, axis=1)
    c = np.concatenate([[0.0], np.cumsum(d)])
    return c / max(c[-1], 1e-12)


def _at_frac(P, w, f):
    """Punkt der geschlossenen Schleife P (Bogenlaengenanteile w) beim Anteil f."""
    k = int(np.clip(np.searchsorted(w, f, side='right') - 1, 0, len(P) - 1))
    w1 = w[k + 1] if k + 1 < len(w) else 1.0
    t = 0.0 if w1 <= w[k] else (f - w[k]) / (w1 - w[k])
    return P[k] + (P[(k + 1) % len(P)] - P[k]) * min(max(t, 0.0), 1.0)


def _zipper(V, inner, outer, u=None, w=None):
    """Dreiecke zwischen zwei Schleifen, beide gegen den Uhrzeigersinn geordnet: optimaler Weg (Programmierung ueber
    das Gitter aller Zuordnungen) mit minimaler Summe der Speichenlaengen - keine Ueberschlaege."""
    na, nb = len(inner), len(outer)
    P, Q = np.asarray([V[i] for i in inner]), np.asarray([V[o] for o in outer])
    # D[a, b] = Abstand inner[a % na] - outer[b % nb]
    D = np.linalg.norm(P[:, None, :] - Q[None, :, :], axis=2)
    ia = np.arange(na + 1) % na
    ib = np.arange(nb + 1) % nb
    D = D[np.ix_(ia, ib)]                       # (na+1, nb+1)
    INF = 1e30
    C = np.full((na + 1, nb + 1), INF)
    mv = np.zeros((na + 1, nb + 1), dtype=np.int8)
    C[0, 0] = D[0, 0]
    for a in range(na + 1):
        for b in range(nb + 1):
            if a == 0 and b == 0:
                continue
            best, m = INF, 0
            if a > 0 and C[a - 1, b] < INF:
                best, m = C[a - 1, b] + D[a, b], 1       # innen weiter
            if b > 0 and C[a, b - 1] < INF and C[a, b - 1] + D[a, b] < best:
                best, m = C[a, b - 1] + D[a, b], 2       # aussen weiter
            C[a, b], mv[a, b] = best, m
    path = []
    a, b = na, nb
    while a > 0 or b > 0:
        m = mv[a, b]
        path.append(m)
        if m == 1:
            a -= 1
        else:
            b -= 1
    path.reverse()
    tris = []
    a = b = 0
    for m in path:
        if m == 1:
            tris.append((inner[(a + 1) % na], inner[a % na], outer[b % nb]))
            a += 1
        else:
            tris.append((outer[b % nb], outer[(b + 1) % nb], inner[a % na]))
            b += 1
    return tris


def _remesh_curved(A, r, steps, min_deg, select_pts=None, rows=2):
    """Gekruemmte Seite (Facetten kleiner als der Randabstand) neu vernetzen: das Band am Rand wird durch ein
    gleichmaessiges Gitter aus Zeilen parallel zur Kante ersetzt (Zeilenpunkte auf die alte Oberflaeche projiziert,
    letzter Ring per Zipper an die alten Dreiecke angeschlossen). -> Manifold oder None."""
    import heapq
    M = _Mesh(A)
    bev = _select_bev(M, min_deg, select_pts)
    bo = _Bevel(M, bev, r, steps)
    chain = set(bo.bv)
    cosp = math.cos(math.radians(15.0))
    nfT = np.bincount(M.fid)

    def sharp(a, b):
        t, u = M.dmap[(a, b)], M.dmap[(b, a)]
        return M.fid[t] != M.fid[u] and float(np.dot(M.FN[M.fid[t]], M.FN[M.fid[u]])) <= cosp
    inR = set()
    for V in chain:
        order, info = bo.fan(V)
        m = len(order)
        bidx = [i for i in range(m) if bo.isbev(V, info[order[i]][0])]
        if len(bidx) < 2:
            raise _Fail('Kettenende')
        for j, i0 in enumerate(bidx):
            i1 = bidx[(j + 1) % len(bidx)]
            tl = [order[k % m] for k in range(i0, i1 if i1 > i0 else i1 + m)]
            faces = set(int(M.fid[t]) for t in tl)
            if len(faces) > 1:
                inR.update(tl)
    if not inR:
        return None
    dmax = max(bo.d.values())
    h = 1.45 * dmax
    D = rows * h
    dist = {}
    heap = []
    vt = bo.vt

    def push(v, d):
        if d < dist.get(v, 1e30):
            dist[v] = d
            heapq.heappush(heap, (d, v))
    for t in list(inR):
        for v in M.T[t].tolist():
            if v in chain:
                push(v, 0.0)
    while heap:
        du, u = heapq.heappop(heap)
        if du > dist.get(u, 1e30) or du >= D:
            continue
        for t in vt[u]:
            tri = M.T[t].tolist()
            if t not in inR:
                ok = False
                for i in range(3):
                    a, b = tri[i], tri[(i + 1) % 3]
                    nb_ = M.dmap[(b, a)]
                    if nb_ in inR and not sharp(a, b):
                        ok = True
                        break
                if not ok:
                    continue
                inR.add(t)
            for w in tri:
                if w == u:
                    continue
                push(w, 0.0 if w in chain else du + float(np.linalg.norm(M.V[w] - M.V[u])))
    Rm = [t for t in inR if min(dist.get(v, 1e30) for v in M.T[t].tolist()) < D]
    Rs = set(Rm)
    if len(Rs) > 20000:
        raise _Fail('Band zu gross')
    bedges = []
    for t in Rm:
        a, b, c = M.T[t].tolist()
        for e in ((a, b), (b, c), (c, a)):
            if M.dmap[(e[1], e[0])] not in Rs:
                bedges.append(e)
    loops = _loops(bedges)
    if not loops:
        raise _Fail('Bandrand nicht einfach')

    def is_chain_loop(lp):
        for i in range(len(lp)):
            a, b = lp[i], lp[(i + 1) % len(lp)]
            if ((a, b) if a < b else (b, a)) not in bev:
                return False
        return True
    inner = [lp for lp in loops if is_chain_loop(lp)]
    outer = [lp for lp in loops if not is_chain_loop(lp)]
    if len(inner) != 1 or len(outer) != 1:
        raise _Fail('Band: %d innere / %d aeussere Schleifen' % (len(inner), len(outer)))
    ci, co = inner[0][::-1], outer[0]            # beide gegen den Uhrzeigersinn
    V = [p for p in M.V]
    Varr = np.asarray(V)
    b0 = int(np.argmin(np.linalg.norm(Varr[co] - Varr[ci[0]], axis=1)))
    co = co[b0:] + co[:b0]
    # Zickzack des Aussenrands glaetten (Punkte bleiben auf der Flaeche): sonst entstehen entartete Splitter
    Tsm = M.V[M.T[Rm]]
    for _it in range(SM_ITERS):
        Pp = Varr[co]
        avg = 0.5 * (np.roll(Pp, 1, axis=0) + np.roll(Pp, -1, axis=0))
        newp = _closest_on_tris(Pp + 0.6 * (avg - Pp), Tsm)
        for k, vid in enumerate(co):
            Varr[vid] = newp[k]
    for vid in co:
        V[vid] = Varr[vid]
    Cp, Op = Varr[ci], Varr[co]
    uc = _cumfrac(Cp)
    # Zuordnung Aussenrand-Punkt -> Anteil auf der Kette: naechster Punkt, monoton ueber den Umlauf
    seg0, seg1 = Cp, np.roll(Cp, -1, axis=0)
    ed = seg1 - seg0
    g = np.empty(len(Op))
    for k, p in enumerate(Op):
        t_ = np.clip(((p - seg0) * ed).sum(1) / np.maximum((ed * ed).sum(1), 1e-30), 0.0, 1.0)
        c_ = seg0 + ed * t_[:, None]
        kk = int(np.argmin(((c_ - p) ** 2).sum(1)))
        g[k] = uc[kk] + t_[kk] * (uc[kk + 1] - uc[kk])
    g[0] = 0.0
    g = np.minimum(np.maximum.accumulate(g), 1.0)
    gw = np.concatenate([g, [1.0]])
    Cm = np.asarray([_at_frac(Cp, uc, x) for x in g])
    Tsrc = M.V[M.T[Rm]]
    nb = len(co)
    rowsid = [list(co)]
    # erste Zeile bei der halben Bandbreite (lange Speichen fuer die Randpunkte), danach feine Zeilen bis zum Aussenrand
    nsub = max(1, int(math.ceil(0.5 * D / 0.5)))
    fr_rows = [0.5 + 0.5 * k / nsub for k in range(nsub)]
    for fj in reversed(fr_rows):
        pts = _closest_on_tris(Cm + (Op - Cm) * fj, Tsrc)
        ids = []
        for p in pts:
            V.append(p)
            ids.append(len(V) - 1)
        rowsid.insert(0, ids)
    Varr = np.asarray(V)
    new = []
    for j in range(len(rowsid) - 1):
        r0, r1 = rowsid[j], rowsid[j + 1]
        for i in range(nb):
            i2 = (i + 1) % nb
            new.append((r0[i2], r0[i], r1[i]))
            new.append((r0[i2], r1[i], r1[i2]))
    new += _zipper(Varr, list(ci), rowsid[0], uc, gw)
    cen = M.V[M.T[Rm]].mean(axis=1)
    cols = M.col[Rm]
    keep = [t for t in range(len(M.T)) if t not in Rs]
    Tall = [M.T[t].tolist() for t in keep]
    call = [float(M.col[t]) for t in keep]
    for (a, b, c) in new:
        P0, P1, P2 = Varr[a], Varr[b], Varr[c]
        if float(np.linalg.norm(np.cross(P1 - P0, P2 - P0))) < 1e-14:
            continue
        g = (P0 + P1 + P2) / 3.0
        Tall.append([a, b, c])
        call.append(float(cols[int(np.argmin(((cen - g) ** 2).sum(1)))]))
    Ta = np.asarray(Tall, dtype=np.int64)
    pos = Varr[Ta].reshape(-1, 3)
    vp = np.empty((len(pos), 4), dtype=np.float32)
    vp[:, :3] = pos
    vp[:, 3] = np.repeat(np.asarray(call, dtype=np.float32), 3)
    mesh = mf.Mesh(vert_properties=vp, tri_verts=np.arange(len(pos), dtype=np.uint32).reshape(-1, 3))
    mesh.merge()
    B = mf.Manifold(mesh)
    if B.status() != mf.Error.NoError or B.is_empty():
        raise _Fail('Neuvermaschung: Manifold-Status %s' % (B.status(),))
    if abs(B.volume() - A.volume()) > 0.02 * A.volume():
        raise _Fail('Neuvermaschung: Volumen')
    LAST['remesh'] = (len(Rm), len(new))
    LAST['keys'] = set(_ekey(M, a, b) for (a, b) in bev)
    return B


def _expected_loss(mesh, bev, r):
    tot = 0.0
    for (a, b) in bev:
        t1, t2 = mesh.dmap[(a, b)], mesh.dmap[(b, a)]
        th = math.acos(float(np.clip(np.dot(mesh.FN[mesh.fid[t1]], mesh.FN[mesh.fid[t2]]), -1, 1)))
        tot += float(np.linalg.norm(mesh.V[a] - mesh.V[b])) * r * r * (math.tan(th / 2) - th / 2)
    return tot


def _build_manifold(bv):
    tris = bv.tris
    T = np.asarray([(a, b, c) for (a, b, c, _) in tris], dtype=np.int64)
    cols = np.asarray([c for (_, _, _, c) in tris], dtype=np.float32)
    pos = bv.verts[T].reshape(-1, 3)
    vp = np.empty((len(pos), 4), dtype=np.float32)
    vp[:, :3] = pos
    vp[:, 3] = np.repeat(cols, 3)
    tv = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
    mesh = mf.Mesh(vert_properties=vp, tri_verts=tv)
    mesh.merge()
    return mf.Manifold(mesh)


def _tri_quality(mesh, t):
    P = mesh.V[mesh.T[t]]
    e2 = sum(float(np.dot(P[i] - P[(i + 1) % 3], P[i] - P[(i + 1) % 3])) for i in range(3))
    return 4.0 * math.sqrt(3.0) * (float(mesh.area2[t]) / 2.0) / max(e2, 1e-30)


def _ekey(mesh, a, b):
    pa, pb = tuple(np.round(mesh.V[a], 4)), tuple(np.round(mesh.V[b], 4))
    return (pa, pb) if pa <= pb else (pb, pa)


def _select_bev(mesh, min_deg, select_pts, keys=None):
    """Menge der zu rundenden Kanten (a, b), a < b. Mit keys: genau die Kanten mit diesen Endpunkt-Koordinaten."""
    if keys is not None:
        out = set()
        for (a, b) in mesh.dmap:
            if a < b and _ekey(mesh, a, b) in keys:
                out.add((a, b))
        if len(out) != len(keys):
            raise _Fail('Kanten nach Neuvermaschung nicht vollstaendig')
        return out
    cos_min = math.cos(math.radians(min_deg))
    cos50 = math.cos(math.radians(50.0))
    nfaceT = np.bincount(mesh.fid)
    bev = set()
    for (a, b), t in mesh.dmap.items():
        if a > b:
            continue
        u = mesh.dmap[(b, a)]
        if mesh.fid[t] == mesh.fid[u]:
            continue
        if select_pts is not None:
            if not _on_selection(mesh, a, b, select_pts):
                continue
        else:
            dd = float(np.dot(mesh.FN[mesh.fid[t]], mesh.FN[mesh.fid[u]]))
            if dd > cos_min:
                continue
            if dd > cos50 and nfaceT[mesh.fid[t]] == 1 and nfaceT[mesh.fid[u]] == 1:
                continue        # Knick zwischen zwei Einzeldreiecken (Kugelfacetten, Splitter): glatt
        c = [x for x in mesh.T[u].tolist() if x != a and x != b][0]
        if float(np.dot(mesh.N[t], mesh.V[c] - mesh.V[a])) > -1e-9:
            if select_pts is not None:
                raise _Fail('konkave Kante')
            if float(np.dot(mesh.FN[mesh.fid[t]], mesh.FN[mesh.fid[u]])) <= math.cos(math.radians(50.0)):
                if min(_tri_quality(mesh, t), _tri_quality(mesh, u)) > 0.12:
                    raise _Fail('konkave Kante')
            continue            # leichter Knick (z.B. Splitter nach Vereinfachung): wie glatt behandeln
        bev.add((a, b))
    if not bev:
        raise _Fail('keine Kanten')
    if len(bev) > MAX_EDGES:
        raise _Fail('zu viele Kanten')
    return bev


def _find_folds(mesh, bv, r=1.0):
    """Ort der Falten/Spitzen im Ergebnis (neue Kanten mit Knick > 107 Grad) -> Liste von Punkten."""
    T = np.asarray([(a, b, c) for (a, b, c, _) in bv.tris], dtype=np.int64)
    P = bv.verts[T]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    n = n / np.where(ok, ln, 1.0)[:, None]
    nv0 = len(mesh.V)
    em = {}
    for t, (a, b, c) in enumerate(T.tolist()):
        for e in ((a, b), (b, c), (c, a)):
            k = (e[0], e[1]) if e[0] < e[1] else (e[1], e[0])
            em.setdefault(k, []).append(t)
    pts = []
    for (a, b), ts in em.items():
        if len(ts) != 2:
            continue
        if a < nv0 and b < nv0 and ((a, b) in mesh.dmap):
            continue
        t1, t2 = ts
        if not (ok[t1] and ok[t2]):
            continue
        if max(ln[t1], ln[t2]) / 2.0 < 0.02 * r * r:
            continue            # Mikrodreiecke (Flaeche < 0.02 r^2) sind unsichtbar
        if float(np.dot(n[t1], n[t2])) < -0.3:
            pts.append(0.5 * (bv.verts[a] + bv.verts[b]))
    return pts


def _fold_vertices(mesh, bv, r, thr=0.01):
    """Knoten an Dornen/Falten: Kanten, deren Knick gegenueber dem Eingabenetz um mehr als ~70 Grad zugenommen hat."""
    T = np.asarray([(a, b, c) for (a, b, c, _) in bv.tris], dtype=np.int64)
    P = bv.verts[T]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    n = n / np.where(ok, ln, 1.0)[:, None]
    nv0 = len(mesh.V)
    em = {}
    for t, (a, b, c) in enumerate(T.tolist()):
        for e in ((a, b), (b, c), (c, a)):
            k = (e[0], e[1]) if e[0] < e[1] else (e[1], e[0])
            em.setdefault(k, []).append(t)
    bad = set()
    for (a, b), ts in em.items():
        if len(ts) != 2:
            continue
        t1, t2 = ts
        if not (ok[t1] and ok[t2]) or max(ln[t1], ln[t2]) / 2.0 < thr * r * r:
            continue
        d_out = float(np.dot(n[t1], n[t2]))
        d_in = 1.0
        if a < nv0 and b < nv0 and (a, b) in mesh.dmap:
            d_in = float(np.dot(mesh.N[mesh.dmap[(a, b)]], mesh.N[mesh.dmap[(b, a)]]))
        if d_out < d_in - 1.35 and d_out < 0.3:
            bad.add(a)
            bad.add(b)
    return bad, em


def _unthorn(mesh, bv, r):
    """Dornen glaetten: betroffene Knoten zum Mittel ihrer Nachbarn ziehen (Topologie bleibt, nur Positionen)."""
    for _it in range(8):
        bad, em = _fold_vertices(mesh, bv, r)
        if not bad:
            return
        nb = {}
        for (a, b) in em:
            nb.setdefault(a, []).append(b)
            nb.setdefault(b, []).append(a)
        newp = {}
        for v in bad:
            if v in bv.wedge_set:
                continue
            ns = nb.get(v)
            if ns:
                newp[v] = 0.4 * bv.verts[v] + 0.6 * np.mean(bv.verts[ns], axis=0)
        if not newp:
            return
        for v, p in newp.items():
            bv.verts[v] = p


def _core(A, r, steps, min_deg, select_pts=None, progress=None, tries=40, keys=None):
    """-> (Manifold, genutzter Radius, Anzahl Kanten) oder wirft _Fail."""
    mesh = _Mesh(A)
    bev = _select_bev(mesh, min_deg, select_pts, keys)
    v0 = A.volume()
    r_use = r
    last = None
    for _try in range(tries):
        if time.time() > _DEADLINE[0]:
            raise _Fail('Zeitbudget')
        try:
            kscale = {}
            for _fit in range(12):
                if time.time() > _DEADLINE[0]:
                    raise _Fail('Zeitbudget')
                bv = _Bevel(mesh, bev, r_use, steps)
                bv.kscale = kscale
                folds = None
                try:
                    bv.run()
                    folds = _find_folds(mesh, bv, r_use)
                    if not folds:
                        _geometry_ok(mesh, bv, bev, r_use)
                except _FailAt as ex:
                    folds = ex.pts
                if not folds:
                    break
                # Falten/Ueberlappungen: Rundung an den beteiligten Knoten lokal verkleinern (statt den ganzen Radius)
                cv = np.asarray([mesh.V[v] for v in bv.bv])
                cids = list(bv.bv)
                rho = 1.6 * max(bv.d.values())
                hit = set()
                for q in folds:
                    for j in np.nonzero(np.linalg.norm(cv - q, axis=1) < rho)[0]:
                        hit.add(int(j))
                if not hit:
                    raise _Fail('Falten ohne Kettenknoten')
                for j in hit:
                    kscale[cids[j]] = kscale.get(cids[j], 1.0) * 0.75
            else:
                raise _Fail('Falten bleiben (%d)' % len(folds))
            _unthorn(mesh, bv, r_use)
            if len(bv.tris) > MAX_TRIS:
                raise _Fail('zu gross')
            if not _geometry_ok(mesh, bv, bev, r_use):
                raise _Fail('Passpruefung')
            B = _build_manifold(bv)
            if B.status() != mf.Error.NoError or B.is_empty():
                raise _Fail('Manifold-Status')
            v1 = B.volume()
            loss = v0 - v1
            exp = _expected_loss(mesh, bev, r_use)
            if not (0.5 * exp < loss < 1.6 * exp + 1e-3) or v1 <= 0:
                raise _Fail('Volumen %.3f erwartet %.3f' % (loss, exp))
            LAST['r'] = r_use
            return B, r_use, len(bev)
        except _Fail as ex:
            last = ex
        except np.linalg.LinAlgError as ex:
            last = _Fail(str(ex))
        r_use *= 0.92
        if r_use < 0.05:
            break
    raise last or _Fail('Radius')


def _on_selection(mesh, a, b, segs):
    pa, pb = mesh.V[a], mesh.V[b]
    for (c0, c1) in segs:
        c0, c1 = np.asarray(c0, float), np.asarray(c1, float)
        d = c1 - c0
        L2 = float(np.dot(d, d))
        if L2 < 1e-12:
            continue
        ok = True
        for p in (pa, pb):
            t = float(np.dot(p - c0, d)) / L2
            if t < -1e-4 or t > 1 + 1e-4 or np.linalg.norm(c0 + d * t - p) > 2e-3:
                ok = False
                break
        if ok:
            return True
    return False


def _geometry_ok(mesh, bv, bev, r):
    """Passpruefung: Randpunkte auf der Oberflaeche, keine umgeklappten/entarteten Dreiecke,
    Streifen passt in die Kantenlaenge."""
    from . import fillet2
    nv0 = len(mesh.V)
    # 2) Randpunkte der Keile liegen auf der Oberflaeche (Flaeche gross genug)
    P = bv.verts[nv0:]
    if len(P):
        Tt = mesh.V[mesh.T]
        D = fillet2._points_to_tris(P, Tt, tol=2.0 * r + 0.5)
        # Ringpunkte liegen nicht auf der Oberflaeche -> nur Keil-Randpunkte pruefen
        wedge_ids = bv.wedge_ids
        for i in wedge_ids:
            lim = FIT_REL * r + FIT_ABS
            if i in bv.approx_ids:
                lim = max(lim, 0.1)
            if D[i - nv0] > lim:
                raise _FailAt('Randpunkt neben der Flaeche', [bv.verts[i]])
    # 3) beschnittene Dreiecke duerfen nicht umklappen oder fast verschwinden (Flaeche zu schmal fuer den Radius)
    ix = np.asarray([p for p, _ in bv.old_pos], dtype=np.int64)
    ot = np.asarray([t for _, t in bv.old_pos], dtype=np.int64)
    To = np.asarray([bv.tris[i][:3] for i in ix], dtype=np.int64)
    Qo = bv.verts[To]
    no = np.cross(Qo[:, 1] - Qo[:, 0], Qo[:, 2] - Qo[:, 0])
    lo = np.linalg.norm(no, axis=1)
    if np.any(lo < 1e-13):
        raise _FailAt('entartetes Dreieck', [Qo[i].mean(axis=0) for i in np.nonzero(lo < 1e-13)[0][:50]])
    badf = np.nonzero(np.einsum('ij,ij->i', no / lo[:, None], mesh.N[ot]) < 0.3)[0]
    if len(badf):
        raise _FailAt('umgeklapptes Dreieck', [Qo[i].mean(axis=0) for i in badf[:80]])
    T = np.asarray([(a, b, c) for (a, b, c, _) in bv.tris], dtype=np.int64)
    Q = bv.verts[T]
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    ln = np.linalg.norm(n, axis=1)
    if np.any(ln < 1e-13):
        return False
    return True


def _finish(B, colidx):
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    return csg._from_manifold(B, colors)


def round_edges_bevel(polys, r, min_deg=22.0, progress=None, steps=8, select=None):
    """-> (CPoly-Liste, Anzahl Kanten) oder None (dann Booleans-Verfahren)."""
    if not csg.HAVE_MANIFOLD or not polys:
        return None
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    _DEADLINE[0] = time.time() + TIME_BUDGET
    steps = max(1, min(32, int(steps)))
    B = None
    # 1) direkt, 2) mit vergroeberten Facetten am Rand (feine Kugeln/Kurven)
    for mode in ('plain', 'remesh'):
        try:
            Ac = A
            if mode == 'remesh':
                Ac = _remesh_curved(A, r, steps, min_deg, select)
                if Ac is None:
                    continue
            B, r_use, ne = _core(Ac, r, steps, min_deg, select, progress, tries=1 if mode == 'plain' else 40,
                                 keys=LAST.get('keys') if mode == 'remesh' else None)
            break
        except _Fail as ex:
            LAST['info'] = mode + ': ' + str(ex)
        except Exception as ex:     # noqa
            LAST['info'] = mode + ' Fehler: %r' % (ex,)
    if B is None:
        for mode in ('plain',):
            try:
                B, r_use, ne = _core(A, r, steps, min_deg, select, progress, tries=40)
            except Exception as ex:     # noqa
                LAST['info'] += ' / ' + str(ex)
    if B is None:
        return None
    from . import fillet as F
    F.LAST['r'] = r_use
    F.LAST['clamped'] = r_use < 0.99 * r
    F.LAST['min_deg'] = min_deg
    if progress:
        progress(1, 1)
    return _finish(B, colidx), ne
