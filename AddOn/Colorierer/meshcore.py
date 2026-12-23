# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Netz zum Bemalen (ohne Tk, ohne Grafikkarte).

Ein Dreieck = eine Farbe (so zeichnet, speichert und exportiert HoneyCAD mehrfarbige Netze, und so bemalt auch Bambu Studio). Damit ein
Pinselstrich auf grossen Dreiecken (Wuerfel, Platte) einen glatten Rand bekommt, werden nur die Dreiecke am Rand des Pinsels geteilt -
Bambu Studio macht es genauso (Verhalten nachgelesen: Kantenlaenge hoechstens Radius/5 bzw. 0,2 mm). Anders als dort bleibt das Netz
dabei dicht: Geteilt wird immer ueber die laengste Kante, und das Nachbardreieck wird mitgeteilt (Verfahren von Rivara, 1984).
Die Form aendert sich dadurch nie - neue Ecken liegen auf vorhandenen Kanten.

Reihenfolge der Dreiecke: ein geteiltes Dreieck behaelt seine Nummer fuer das erste Teilstueck, die anderen kommen hinten dazu (par = Nummer
des Dreiecks, aus dem es entstand; immer kleiner als die eigene). So passen alte Farbstaende (Rueckgaengig) auch nach dem Teilen."""
import numpy as np

BLOCK = 256                  # Dreiecke je Block des Suchgitters
KEY = np.int64(1) << 31


def _grow(a, n):
    """Feld mit Platz fuer n Zeilen (Inhalt bleibt)"""
    if len(a) >= n:
        return a
    b = np.empty((max(n, int(len(a) * 1.5) + 1024),) + a.shape[1:], dtype=a.dtype)
    b[:len(a)] = a
    return b


def unit_tris(o):
    """Dreiecke eines Objekts in seinen Einheitskoordinaten (n, 3, 3) und Farbe je Dreieck (Liste mit hex/None) oder None"""
    from hc import npmesh
    base = o.base_polys()
    if len(base) > npmesh.NP_LIMIT:
        U = np.asarray(npmesh.tri_array(base), dtype=np.float64).reshape(-1, 3, 3)
        cols = npmesh.tri_colors(base)
        if cols is not None and len(cols) != len(U):              # Vielecke: Farbe je Flaeche -> je Dreieck
            cnt = np.fromiter((len(v) - 2 for v, _c in base), dtype=np.int64, count=len(base))
            cols = np.repeat(np.array(list(cols), dtype=object), cnt).tolist() if int(cnt.sum()) == len(U) else None
        return U, cols
    T, C = [], []
    for verts, col in base:
        a = verts[0]
        for i in range(1, len(verts) - 1):
            T.append((a, verts[i], verts[i + 1]))
            C.append(col)
    return np.asarray(T, dtype=np.float64).reshape(-1, 3, 3), (C if any(c for c in C) else None)


class PaintMesh:
    """U = Dreiecke in Einheitskoordinaten, M (3, 3) und t = Abbildung nach Welt-mm: W = U @ M.T + t"""

    def __init__(self, U, M=None, t=None):
        from hc.texcolor import weld_ids
        U = np.asarray(U, dtype=np.float64).reshape(-1, 3, 3)
        M = np.eye(3) if M is None else np.asarray(M, dtype=np.float64)
        t = np.zeros(3) if t is None else np.asarray(t, dtype=np.float64)
        self.M, self.t = M, t
        self.mirror = bool(np.linalg.det(M) < 0)                  # gespiegeltes Objekt: Umlaufsinn in der Welt umkehren
        ids, nv = weld_ids(U @ M.T + t)
        self.n, self.nv = len(U), nv
        self.n0 = self.n
        self.F = ids.astype(np.int64)
        V = np.empty((nv, 3))
        V[ids.ravel()[::-1]] = U.reshape(-1, 3)[::-1]             # erste Ecke je Nummer gilt
        self.V = V
        self.P = V @ M.T + t
        if self.mirror:
            self.F = self.F[:, ::-1].copy()
        self.par = np.full(self.n, -1, np.int64)
        self._mark = None
        self._neighbours()
        self.N = self._normals(np.arange(self.n))
        self.C, self.R = self._ball(np.arange(self.n))            # Mitte und Umkreis je Dreieck
        self.index()
        self.changed = None                                       # Nummern geaenderter/neuer Dreiecke seit dem letzten Abholen (Anzeige)

    # ------------------------------------------------------------------ Grunddaten
    def tris(self, idx=None):
        """Ecken in Welt-mm (m, 3, 3)"""
        return self.P[self.F[:self.n] if idx is None else self.F[idx]]

    def _normals(self, idx):
        A = self.tris(idx)
        c = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        ln = np.linalg.norm(c, axis=1)
        out = np.empty((len(A), 4))
        out[:, :3] = c / np.maximum(ln, 1e-300)[:, None]
        out[:, 3] = ln * 0.5                                      # vierte Spalte: Flaeche in mm2
        return out

    def _ball(self, idx):
        A = self.tris(idx)
        c = A.mean(1)
        return c, np.sqrt(((A - c[:, None]) ** 2).sum(2).max(1))

    def areas(self):
        return self.N[:self.n, 3]

    def centers(self, idx=None):
        return self.C[:self.n] if idx is None else self.C[idx]

    def box(self):
        P = self.P[:self.nv]
        return P.min(0), P.max(0)

    def _neighbours(self):
        F, n = self.F[:self.n], self.n
        a, b = F.ravel(), F[:, [1, 2, 0]].ravel()
        key = np.minimum(a, b) * KEY + np.maximum(a, b)
        o = np.argsort(key, kind='stable')
        ks = key[o]
        st = np.r_[True, ks[1:] != ks[:-1]]
        s = np.nonzero(st)[0]
        cnt = np.diff(np.r_[s, len(ks)])
        nb = np.full(3 * n, -1, np.int64)
        two = s[cnt == 2]
        e1, e2 = o[two], o[two + 1]
        ok = (a[e1] != b[e1])
        e1, e2 = e1[ok], e2[ok]
        nb[e1], nb[e2] = e2 // 3, e1 // 3
        many = np.repeat(cnt > 2, cnt)
        nb[o[many]] = -2                                          # mehr als zwei Dreiecke an einer Kante: nie teilen, Grenze
        nb[a == b] = -2
        self.bad_keys = np.unique(ks[many])
        self.nb = nb.reshape(n, 3)

    def pairs(self):
        """Nachbarpaare (t1 < t2) und Kante in t1"""
        nb = self.nb[:self.n]
        t, e = np.nonzero(nb > np.arange(self.n)[:, None])
        return t, nb[t, e], e

    # ------------------------------------------------------------------ Suchgitter
    def index(self):
        """Dreiecke raeumlich in Bloecke sortieren (Morton-Kurve); Bloecke mit Huelle"""
        c = self.centers()
        mn, mx = c.min(0), c.max(0)
        q = ((c - mn) / max(float((mx - mn).max()), 1e-9) * 1023.0).astype(np.int64)
        code = np.zeros(self.n, np.int64)
        for b in range(10):
            for k in range(3):
                code |= ((q[:, k] >> b) & 1) << (3 * b + k)
        self.perm = np.argsort(code, kind='stable')
        self.bs = np.arange(0, self.n, BLOCK)
        A = self.tris(self.perm)
        self.bmin = np.minimum.reduceat(A.min(1), self.bs, axis=0)
        self.bmax = np.maximum.reduceat(A.max(1), self.bs, axis=0)
        self.blk = np.empty(self.n, np.int32)
        self.blk[self.perm] = np.arange(self.n) // BLOCK
        self.nix = self.n
        self.extra = {}

    def _in_blocks(self, b):
        """Alle Dreiecke der Bloecke b"""
        if not len(b):
            return np.zeros(0, np.int64)
        out = [self.perm[self.bs[k]:self.bs[k] + BLOCK] for k in b.tolist()]
        for k in b.tolist():
            e = self.extra.get(k)
            if e:
                out.extend(e)
        return np.concatenate(out)

    def near(self, lo, hi):
        """Dreiecke, deren Block den Kasten lo..hi beruehrt"""
        b = np.nonzero(((self.bmin <= hi) & (self.bmax >= lo)).all(1))[0]
        return self._in_blocks(b)

    def ray(self, o, d, front=True, skip=None):
        """Erstes Dreieck auf dem Strahl -> (Dreieck, Punkt, Abstand) oder None. front: nur Vorderseiten (wie gezeichnet)"""
        o, d = np.asarray(o, dtype=np.float64), np.asarray(d, dtype=np.float64)
        inv = 1.0 / np.where(np.abs(d) < 1e-12, 1e-12, d)
        a, b = (self.bmin - o) * inv, (self.bmax - o) * inv
        t0, t1 = np.minimum(a, b).max(1), np.maximum(a, b).min(1)
        idx = self._in_blocks(np.nonzero((t1 >= np.maximum(t0, 0.0)))[0])
        if not len(idx):
            return None
        A = self.tris(idx)
        e1, e2 = A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]
        p = np.cross(d, e2)
        det = (e1 * p).sum(1)
        ok = det > 1e-14 if front else np.abs(det) > 1e-14
        with np.errstate(divide='ignore', invalid='ignore'):
            s = o - A[:, 0]
            u = (s * p).sum(1) / det
            q = np.cross(s, e1)
            v = (q @ d) / det
            t = (e2 * q).sum(1) / det
            ok &= (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9)
        if skip is not None:
            ok &= ~skip[idx]
        k = np.nonzero(ok)[0]
        if not len(k):
            return None
        j = k[np.argmin(t[k])]
        return int(idx[j]), o + d * t[j], float(t[j])

    def closest(self, p, rmax=None):
        """Dreieck, das dem Punkt am naechsten liegt -> (Dreieck, Punkt auf ihm, Abstand)"""
        p = np.asarray(p, dtype=np.float64)
        d = np.maximum(np.maximum(self.bmin - p, p - self.bmax), 0.0)
        d = np.sqrt((d * d).sum(1))
        o = np.argsort(d)
        best = (None, None, np.inf if rmax is None else float(rmax))
        for k in range(0, len(o), 8):
            b = o[k:k + 8]
            b = b[d[b] <= best[2]]
            if not len(b):
                break
            idx = self._in_blocks(b)
            q = closest_on_tris(p, self.tris(idx))
            e = np.linalg.norm(q - p, axis=1)
            j = int(np.argmin(e))
            if e[j] < best[2]:
                best = (int(idx[j]), q[j], float(e[j]))
        return best if best[0] is not None else None

    # ------------------------------------------------------------------ Teilen
    def _lengths(self, idx):
        A = self.tris(idx)
        L = np.linalg.norm(A[:, [1, 2, 0]] - A, axis=2)
        L[self.nb[idx] == -2] = -1.0                              # gesperrte Kante
        return L

    def split(self, idx, lmin):
        """Kanten der Dreiecke idx, die laenger als lmin sind, halbieren (dicht, mit Nachbarn). -> Nummern aller geaenderten und neuen
        Dreiecke (leer = nichts zu teilen)"""
        idx = np.unique(np.asarray(idx, dtype=np.int64))
        if self._mark is None or len(self._mark) < self.n:
            self._mark = np.zeros((len(self.F), 3), bool)
        mk = self._mark
        L = self._lengths(idx)
        t, e = np.nonzero(L > lmin)
        if not len(t):
            return np.zeros(0, np.int64)
        touched = []
        T, E = idx[t], e
        while len(T):                                             # markieren und zum Nachbarn tragen, bis jedes Dreieck seine laengste Kante teilt
            mk[T, E] = True
            touched.append(T)
            o = self.nb[T, E]
            has = o >= 0
            o, tt = o[has], T[has]
            k = np.argmax(self.nb[o] == tt[:, None], axis=1)
            # zwei gemeinsame Kanten (Faltungen): die richtige ueber die Eckpunkte
            va, vb = self.F[tt, E[has]], self.F[tt, (E[has] + 1) % 3]
            for c in range(3):
                m = (self.F[o, c] == vb) & (self.F[o, (c + 1) % 3] == va)
                k[m] = c
            mk[o, k] = True
            touched.append(o)
            S = np.unique(np.concatenate([T, o]))
            lg = np.argmax(self._lengths(S), axis=1)
            need = ~mk[S, lg] & (self.nb[S, lg] != -2)
            T, E = S[need], lg[need]
        S = np.unique(np.concatenate(touched))
        m = mk[S].copy()
        mk[S] = False
        out = self._apply(S, m)
        return out

    def cut(self, val, ok=None, snap=0.1):
        """Entlang der Nulllinie von val (Zahl je Ecke, dazwischen geradlinig) schneiden: Jede Kante mit Vorzeichenwechsel bekommt genau dort
        eine Ecke (ok = Ecken, zwischen denen geschnitten werden darf). Ecken, an denen die Linie fast vorbeilaeuft, gelten als Null - so
        entstehen keine Splitter. -> (Nummern der geaenderten und neuen Dreiecke, Enden lo, hi und Anteil je neue Ecke)"""
        v = np.array(val[:self.nv], dtype=np.float64)
        ok = np.ones(self.nv, bool) if ok is None else ok[:self.nv]
        F = self.F[:self.n]
        T = np.nonzero(((v[F].min(1) < 0) & (v[F].max(1) > 0)) & ok[F].any(1))[0]
        a, b = F[T], F[T][:, [1, 2, 0]]
        x = (v[a] * v[b] < 0) & ok[a] & ok[b] & (self.nb[T] != -2)
        f = np.abs(v[a]) / np.maximum(np.abs(v[a]) + np.abs(v[b]), 1e-300)
        v[a[x & (f < snap)]] = 0.0
        v[b[x & (f > 1.0 - snap)]] = 0.0
        x &= v[a] * v[b] < 0
        k = x.any(1)
        none = np.zeros(0, np.int64)
        if not k.any():
            return none, none, none, np.zeros(0)
        n0 = self.nv
        ch, lo, hi, t = self._apply(T[k], x[k], v)
        assert self.nv == n0 + len(lo)
        return ch, lo, hi, t

    def _apply(self, S, m, val=None):
        F = self.F[S]
        L = self._lengths(S)
        L[~m] = -2.0
        r = np.argmax(L, axis=1)                                  # laengste markierte Kante wird Kante 0
        R = (r[:, None] + np.arange(3)) % 3
        row = np.arange(len(S))[:, None]
        F, m = F[row, R], m[row, R]
        # Mittelpunkte: je Kante genau einer
        t, e = np.nonzero(m)
        a, b = F[t, e], F[t, (e + 1) % 3]
        key = np.minimum(a, b) * KEY + np.maximum(a, b)
        uk, ui = np.unique(key, return_inverse=True)
        lo, hi = uk // KEY, uk % KEY
        nn = self.nv + len(uk)
        self.V, self.P = _grow(self.V, nn), _grow(self.P, nn)
        w = 0.5 if val is None else (val[lo] / (val[lo] - val[hi]))[:, None]
        self.V[self.nv:nn] = self.V[lo] * (1.0 - w) + self.V[hi] * w
        self.P[self.nv:nn] = self.P[lo] * (1.0 - w) + self.P[hi] * w
        mid = np.full((len(S), 3), -1, np.int64)
        mid[t, e] = self.nv + ui.ravel()
        self.nv = nn
        A, B, C = F[:, 0], F[:, 1], F[:, 2]
        m0, m1, m2 = mid[:, 0], mid[:, 1], mid[:, 2]
        f1, f2 = m[:, 1], m[:, 2]
        first = np.stack([A, m0, np.where(f2, m2, C)], 1)         # erstes Teilstueck: behaelt die Nummer
        add, src = [np.stack([m0, B, np.where(f1, m1, C)], 1)], [S]
        if f1.any():
            add.append(np.stack([m0, m1, C], 1)[f1])
            src.append(S[f1])
        if f2.any():
            add.append(np.stack([m2, m0, C], 1)[f2])
            src.append(S[f2])
        add, src = np.concatenate(add), np.concatenate(src)
        n2 = self.n + len(add)
        ring = self.nb[S].ravel()
        ring = np.setdiff1d(ring[ring >= 0], S)
        for k in ('F', 'nb', 'par', 'N', 'blk', 'C', 'R'):
            setattr(self, k, _grow(getattr(self, k), n2))
        new = np.arange(self.n, n2)
        self.F[S] = first
        self.F[new] = add
        self.par[new] = src
        self.blk[new] = self.blk[src]
        self.n = n2
        ch = np.concatenate([S, new])
        self.N[ch] = self._normals(ch)
        self.C[ch], self.R[ch] = self._ball(ch)
        self._relink(ch, ring)
        o = np.argsort(self.blk[new], kind='stable')
        bb = self.blk[new][o]
        cut = np.nonzero(np.r_[True, bb[1:] != bb[:-1]])[0]
        for i, c in enumerate(cut):
            q = new[o[c:(cut[i + 1] if i + 1 < len(cut) else len(o))]]
            self.extra.setdefault(int(bb[c]), []).append(q)
        if self.n - self.nix > max(20000, self.nix // 3):
            self.index()
        self.changed = ch if self.changed is None else np.concatenate([self.changed, ch])
        return ch if val is None else (ch, lo, hi, w[:, 0])

    def _relink(self, ch, ring):
        """Nachbarn der geaenderten Dreiecke (und ihres Rings) neu bestimmen"""
        al = np.concatenate([ch, ring])
        F = self.F[al]
        a, b = F.ravel(), F[:, [1, 2, 0]].ravel()
        key = np.minimum(a, b) * KEY + np.maximum(a, b)
        o = np.argsort(key, kind='stable')
        ks = key[o]
        same = np.nonzero(ks[1:] == ks[:-1])[0]
        e1, e2 = o[same], o[same + 1]
        nb = self.nb
        nc = 3 * len(ch)
        sub = np.full(nc, -1, np.int64)                           # Kanten ohne Partner: Rand ...
        if len(self.bad_keys):
            bad = np.isin(key[:nc], self.bad_keys)
            sub[bad | (a[:nc] == b[:nc])] = -2                    # ... oder gesperrt
        nb[ch] = sub.reshape(-1, 3)
        if len(self.bad_keys):
            ok = ~np.isin(ks[same], self.bad_keys)
            e1, e2 = e1[ok], e2[ok]
        nb[al[e1 // 3], e1 % 3] = al[e2 // 3]
        nb[al[e2 // 3], e2 % 3] = al[e1 // 3]

    def take_changed(self):
        c, self.changed = self.changed, None
        return None if c is None else np.unique(c)

    def carry(self, a, n_old):
        """Feld a (Werte je Dreieck beim Stand n_old) auf alle heutigen Dreiecke uebertragen (Teilstuecke erben vom Ursprung)"""
        out = np.empty((self.n,) + a.shape[1:], dtype=a.dtype)
        out[:n_old] = a[:n_old]
        if self.n > n_old:
            p = self.par[n_old:self.n].copy()
            while True:
                m = p >= n_old
                if not m.any():
                    break
                p[m] = self.par[p[m]]
            out[n_old:] = a[p]
        return out

    # ------------------------------------------------------------------ zusammenhaengend
    def connected(self, idx, seeds):
        """Teilmenge von idx, die ueber Nachbarn innerhalb idx mit einem der Dreiecke seeds zusammenhaengt"""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        idx = np.unique(idx)
        s = idx[np.isin(idx, seeds)]
        if not len(s) or len(idx) == 1:
            return s
        nb = self.nb[idx]
        pos = np.searchsorted(idx, nb)
        pos[pos == len(idx)] = 0
        ok = (nb >= 0) & (idx[pos] == nb)
        r, c = np.nonzero(ok)
        g = coo_matrix((np.ones(len(r), np.int8), (r, pos[r, c])), shape=(len(idx),) * 2)
        _k, lb = connected_components(g, directed=False)
        return idx[np.isin(lb, lb[np.searchsorted(idx, s)])]


class Frozen:
    """Kopie eines PaintMesh zum Rechnen im Hintergrund, waehrend weiter gemalt (und geteilt) wird"""

    def __init__(self, m):
        self.n, self.nv = m.n, m.nv
        for k in ('F', 'nb', 'N', 'C'):
            setattr(self, k, getattr(m, k)[:m.n].copy())
        self.P = m.P[:m.nv].copy()

    centers, pairs = PaintMesh.centers, PaintMesh.pairs


def closest_on_tris(p, A):
    """Naechster Punkt auf jedem Dreieck A (m, 3, 3) zum Punkt p bzw. zu je einem Punkt (m, 3) (Ericson, Real-Time Collision Detection)"""
    a, b, c = A[:, 0], A[:, 1], A[:, 2]
    ab, ac = b - a, c - a
    ap = p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = p - c
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    vc, vb, va = d1 * d4 - d3 * d2, d5 * d2 - d1 * d6, d3 * d6 - d5 * d4
    with np.errstate(divide='ignore', invalid='ignore'):
        den = va + vb + vc
        v, w = vb / den, vc / den
        q = a + ab * v[:, None] + ac * w[:, None]
        flat = ~np.isfinite(q).all(1)
        m = (va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0)
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        q = np.where(m[:, None], b + (c - b) * np.nan_to_num(t)[:, None], q)
        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
        q = np.where(m[:, None], a + ac * np.nan_to_num(d2 / (d2 - d6))[:, None], q)
        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
        q = np.where(m[:, None], a + ab * np.nan_to_num(d1 / (d1 - d3))[:, None], q)
    q = np.where(((d6 >= 0) & (d5 <= d6))[:, None], c, q)
    q = np.where(((d3 >= 0) & (d4 <= d3))[:, None], b, q)
    q = np.where(((d1 <= 0) & (d2 <= 0))[:, None], a, q)
    if flat.any():                                                # entartetes Dreieck: naechste Ecke
        bad = flat & ~np.isfinite(q).all(1)
        q[bad] = a[bad]
    return q
