# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Innen hohl (seit 0.190.0): Ein Teil, aus dem Fenster herausgeloest sind, wird innen ausgehoehlt, zum Beispiel fuer ein Licht. Die Wand bleibt ueberall
mindestens so dick wie gewuenscht. Hinter jedem Fenster geht ein Durchbruch in den Hohlraum; er ist rundum etwas kleiner als die Scheibe, damit sie auf
einer schmalen Leiste aufliegt. Die Decke laeuft schraeg zu (45 Grad) und braucht beim Druck keine Stuetzen.

Gerechnet wird auf dem Wuerfelgitter der Figur als Abstandsfeld (> 0 hohl), die Flaeche kommt aus Marching Cubes und wird mit den Taschen der Fenster
vereinigt (manifold3d). Die Aussenhaut (oft Millionen Dreiecke) bleibt unberuehrt, deshalb geht es schnell."""
import numpy as np
import scipy.sparse as sp
from scipy import ndimage as ndi
from scipy.sparse import csgraph
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree

from hc import bigmesh

from . import cut, inlay

LEDGE = 1.2                   # mm: so breit ist die Leiste, auf der eine Scheibe aufliegt (kleine Fenster: schmaler), und so dick
SIDE = 1.0                    # mm: so viel bleibt neben einem Durchbruch mindestens stehen
FAR = 16.0                    # mm: so weit hinter der Scheibe darf der Hohlraum beginnen
WALL = 0.8, 10.0              # mm: kleinste und groesste Wand


class CavityError(ValueError):
    pass


class _Stuck(CavityError):
    """An diesem Fenster (pane) laesst sich der Hohlraum nicht anschliessen"""
    def __init__(self, pane):
        super().__init__(ROUGH)
        self.pane = pane


ROUGH = 'Der Hohlraum ließ sich hier nicht sauber anschließen. Eine etwas andere Wandstärke hilft.'


class _Pane:
    """Tasche eines Fensters: Umriss und Boden in Steckrichtung (alles in mm)"""
    def __init__(self, j, z):
        P, T = j.caps['body']
        n = len(j.loop)
        self.j, self.n = j, n
        self.d = np.asarray(j.plug.d, float)
        self.u, self.v = cut.frame(self.d)[:2]
        P = np.asarray(P, float) * z
        self.P, self.wall, self.floor = P, T[:2 * n], T[2 * n:]
        self.uv, h = np.stack([P @ self.u, P @ self.v], 1), P @ self.d
        self.cuts = np.r_[0, np.cumsum(j.rings if j.rings is not None else [n])]
        self.rings = [self.uv[a:b] for a, b in zip(self.cuts, self.cuts[1:])]
        self.flat = float(np.ptp(h)) < 1e-6
        self.h = h
        self._bed = None if self.flat else (LinearNDInterpolator(self.uv, h), cKDTree(self.uv))
        E = np.concatenate([np.stack([q, np.roll(q, -1, 0)], 1) for q in self.rings])
        k = np.maximum(1, np.ceil(np.linalg.norm(E[:, 1] - E[:, 0], axis=1) / 0.08).astype(int))
        i = np.repeat(np.arange(len(E)), k)
        t = (np.arange(len(i)) - np.repeat(np.r_[0, np.cumsum(k)[:-1]], k)) / k[i]
        self.rim = cKDTree(E[i, 0] + (E[i, 1] - E[i, 0]) * t[:, None])
        a, b = self.uv.min(0), self.uv.max(0)
        g = max(0.1, float((b - a).max()) / 80)
        G = np.stack(np.meshgrid(np.arange(a[0], b[0] + g, g), np.arange(a[1], b[1] + g, g), indexing='ij'), 2).reshape(-1, 2)
        s = self.side(G)
        self.inner = float(s.max())                               # Halbmesser des groessten Kreises im Fenster
        self.ledge = min(LEDGE, 0.35 * self.inner)
        self.area = float((s > 0).sum()) * g * g

    def solid(self, L, up=0.05):
        """Tasche als Koerper: Ihr Rand L wird um up mm verlaengert und dort zugemacht -> (Manifold oder None, Nummer, so viele Dreiecke gehoeren zur
        Tasche, davon zur Wand)"""
        n, t = self.n, self.n + len(self.P)
        k0, k1 = np.arange(n), np.concatenate([np.r_[np.arange(a + 1, b), a] for a, b in zip(self.cuts, self.cuts[1:])])
        T = np.concatenate([self.wall, self.floor, np.stack([t + k0, t + k1, k1], 1), np.stack([t + k0, k1, k0], 1), t + inlay._tri(self.rings)[:, ::-1]])
        return _solid(np.concatenate([L, self.P, L + up * self.d]), T[:, ::-1]) + (len(self.wall) + len(self.floor), len(self.wall))

    def bed(self, uv):
        """Hoehe des Taschenbodens"""
        if self.flat:
            return np.full(len(uv), self.h[0])
        x = self._bed[0](uv)
        k = np.isnan(x)
        if k.any():
            x[k] = self.h[self._bed[1].query(uv[k])[1]]
        return x

    def side(self, uv):
        """Abstand zum Umriss, innen positiv"""
        return np.where(inlay._inside(self.rings, uv), 1.0, -1.0) * self.rim.query(uv, workers=-1)[0]

    def look(self, X):
        """Punkte X -> (Tiefe unter dem Boden, Ort in der Fensterebene)"""
        uv = np.stack([X @ self.u, X @ self.v], 1)
        return self.bed(uv) - X @ self.d, uv


def _skin(body, on, step):
    """Punkte der Aussenhaut (Dreiecke on), auf grossen Dreiecken dicht genug, in mm"""
    k, F = bigmesh.compact(body.F[on], len(body.V))
    return dense(body.V[k] * body.scale, F, step)


def dense(V, F, step):
    """Punkte V und dazu so viele auf den Dreiecken F, dass sie hoechstens etwa step auseinanderliegen"""
    P = [V]
    A = P[0].astype(np.float32)[F]
    e = [((A[:, i] - A[:, i - 1]) ** 2).sum(1) for i in range(3)]
    n = np.ceil(np.sqrt(np.maximum(np.maximum(e[0], e[1]), e[2])) / step).astype(int)
    for k in np.unique(np.minimum(n[n > 1], 200)):
        T = A[np.minimum(n, 200) == k]
        i, j = np.array([(i, j) for i in range(k + 1) for j in range(k + 1 - i)], float).T / k
        P.append((T[:, None, 0] + (T[:, 1] - T[:, 0])[:, None] * i[None, :, None] + (T[:, 2] - T[:, 0])[:, None] * j[None, :, None]).reshape(-1, 3))
    return np.concatenate(P)


def _vault(M):
    """Decke wie ein Dach: von oben nach unten darf der Hohlraum je Lage nur um eine Wuerfelbreite wachsen (45 Grad, druckt sich ohne Stuetzen). Wo eine
    neue Kammer beginnt, liegt der First auf ihrer Mittellinie."""
    from skimage.morphology import skeletonize
    cross, box = ndi.generate_binary_structure(2, 1), np.ones((3, 3), bool)
    R, up = np.zeros_like(M), np.zeros(M.shape[:2], bool)
    for k in range(M.shape[2] - 1, -1, -1):
        m = M[:, :, k]
        if not m.any():
            up = np.zeros_like(up)
            continue
        up = ndi.binary_dilation(up, cross if k % 2 else box) & m
        if (m & ~up).any():
            ridge = skeletonize(m) & ~up
            if ridge.any() and up.any():                          # der groesste Kreis um diese Stelle beruehrt nichts Hohles: eigener First
                ridge &= ndi.distance_transform_edt(~up) > ndi.distance_transform_edt(m)
            up = up | ridge
        R[:, :, k] = up
    return R


def make(body, pid, wall):
    """Hohlraum in Teil pid -> (Verbindungen, deren Tasche ersetzt wird, ihre Schnittlinien hintereinander, Punkte, Dreiecke, Angaben)"""
    z, g = body.scale, body.grid.scaled(body.scale)
    wall = float(np.clip(wall, *WALL))
    D = [j for j in body.joints if j.detail and j.b == pid]
    J = [j for j in D if not j.flat and j.caps is not None and j.caps['body'] is not None]
    if not J:
        raise CavityError('Bitte zuerst ein Fenster heraustrennen: Durch seine Öffnung kommt man innen heran.')
    A = body.pieces[pid].cells.copy()
    for j in D:
        A |= body.pieces[j.a].cells
    q = np.argwhere(A)
    lo, hi = np.maximum(q.min(0) - 3, 0), np.minimum(q.max(0) + 4, A.shape)
    A = np.pad(A[tuple(slice(a, b) for a, b in zip(lo, hi))], 1)
    h, o = g.h, g.o + (lo - 1) * g.h
    E = ndi.distance_transform_edt(A).astype(np.float32) * h

    def pos(i):
        return np.stack(np.unravel_index(i, A.shape), 1) * h + o

    # Abstand zur Aussenhaut: nahe der Wand genau, tief innen reicht das Gitter
    B = _skin(body, body.lab == pid, 0.7 * h)
    S = np.concatenate([B] + [_skin(body, body.lab == j.a, 0.7 * h) for j in D])
    f = E - wall
    near = np.flatnonzero(((np.abs(f) < 2.0 * h) & (E > 0)).ravel())      # nicht die Luft rundum
    X = pos(near)
    if not len(X) or not (f > 0).any():
        raise CavityError('Für einen Hohlraum ist die Figur hier zu dünn. Eine dünnere Wand oder eine größere Figur hilft.')
    box = ((S > X.min(0) - wall - 3 * h) & (S < X.max(0) + wall + 3 * h)).all(1)
    f.ravel()[near] = np.minimum(cKDTree(S[box]).query(X, workers=-1)[0], E.ravel()[near]) - wall

    # Taschen der Fenster und Loecher der Verbinder bleiben umwandet
    solid = np.flatnonzero(E.ravel() > 0.5 * h)
    X = pos(solid)
    panes, look = [], {}
    for j in D:
        if j not in J:
            c = np.pad(body.pieces[j.a].cells[tuple(slice(a, b) for a, b in zip(lo, hi))], 1)
            f = np.minimum(f, ndi.distance_transform_edt(~c).astype(np.float32) * h - LEDGE - 0.5 * h)
            continue
        p = _Pane(j, z)
        L_ = body.V[j.loop] * z
        p.room = min(1.6 * h, 0.5 * max(0.1, float((L_ @ p.d - p.bed(p.uv[:p.n])).min())))      # so weit ragt der Durchbruch in die Tasche
        panes.append(p)
        s, uv = p.look(X)
        a, b = p.uv.min(0) - LEDGE - 3 * h, p.uv.max(0) + LEDGE + 3 * h
        k = np.flatnonzero((s > -j.plug.depth - 3 * h - LEDGE) & (s < FAR) & ((uv > a) & (uv < b)).all(1))
        s, r = s[k], p.side(uv[k])
        away = np.where(r > 0, s, np.where(s > 0, np.hypot(r, s), -r))      # Abstand zur Tasche
        k = solid[k]
        f.ravel()[k] = np.minimum(f.ravel()[k], away - LEDGE)
        look[p] = k, s, r
    for t in body._taken(pid):
        v = X - t.c
        away = np.linalg.norm(v - np.clip(v @ t.d, -t.depth - cut.END if t.kind != 'body' else 0.0, t.depth + cut.END if t.kind != 'part' else 0.0)[:, None] * t.d, axis=1)
        f.ravel()[solid] = np.minimum(f.ravel()[solid], away - t.a * cut.reach(t.shape) - t.tol - min(wall, 2.0))

    # Kammern: nichts Enges, Decke schraeg
    r = max(1.0, 1.5 * h)
    M = f > 0
    M &= ndi.distance_transform_edt(~(ndi.distance_transform_edt(M) * h > r)) * h <= r
    M = _vault(M)
    L, n = ndi.label(M)
    if not n:
        raise CavityError('Für einen Hohlraum ist die Figur hier zu dünn. Eine dünnere Wand oder eine größere Figur hilft.')
    keep, ways = set(), []
    for p in panes:
        k, s, r = look[p]
        on = (r > p.ledge) & (s > 0)
        if not on.any():
            continue
        w = (s[on] / h).astype(int)
        hit = np.bincount(w, weights=L.ravel()[k[on]] > 0) / np.maximum(np.bincount(w), 1)      # Anteil des Fensters, hinter dem es dort hohl ist
        if hit.max() < 0.05:
            continue
        depth = (int(np.argmax(hit >= 0.6 * hit.max())) + 1.5) * h
        i = np.flatnonzero((r > p.ledge - 2 * h) & (s < depth + 2 * h) & (s > -4 * h))
        Y = pos(k[i])
        c = ((B > Y.min(0) - SIDE - 3 * h) & (B < Y.max(0) + SIDE + 3 * h)).all(1)
        out = cKDTree(B[c]).query(Y, workers=-1)[0] - SIDE if c.any() else np.full(len(Y), 9.0)
        v = np.minimum(np.minimum(r[i] - p.ledge, out), np.minimum(s[i] + p.room, depth - s[i]))
        for q in panes:                                           # nicht durch die Tasche nebenan
            if q is not p:
                a, e, m = look[q]
                x = np.full(A.size, 9.0, np.float32)
                x[a] = np.where(m > 0, e, np.where(e > 0, np.hypot(m, e), -m)) - SIDE
                v = np.minimum(v, x[k[i]])
        t = np.unique(L.ravel()[k[i][v > 0]])
        if (t > 0).any():
            keep |= set(t[t > 0].tolist())
            ways.append((p, k[i], v))
    if not ways:
        raise CavityError('Hinter den Fenstern ist kein Platz für einen Hohlraum. Eine dünnere Wand, flachere Fenster oder eine größere Figur helfen.')
    M = np.isin(L, sorted(keep))
    while True:
        try:
            return _join(body, [p for p, _k, _v in ways], len(panes), *_surface(f, M, ways, o, h), wall)
        except _Stuck as ex:                                      # dieses Fenster bleibt innen zu, die anderen gehen
            ways = [w for w in ways if w[0] is not ex.pane]
            if not ways:
                raise CavityError(ROUGH)


def _surface(f, M, ways, o, h):
    """Kammern M (im Feld f) und Durchbrueche ways -> geschlossene Flaeche des Hohlraums (Punkte in mm, Dreiecke)"""
    from skimage.measure import marching_cubes
    # Feld: Kammern (Stufen des Gitters geglaettet), dazu die Durchbrueche
    m = ndi.gaussian_filter((ndi.distance_transform_edt(M) - ndi.distance_transform_edt(~M)).astype(np.float32) * h, 1.0)
    f = np.clip(np.minimum(f, m), -3 * h, 3 * h)
    f[(m < -1.5 * h)] = -3 * h
    for _p, k, v in ways:
        f.ravel()[k] = np.maximum(f.ravel()[k], np.clip(v, -3 * h, 3 * h))
    f[(np.abs(f) < 0.05 * h)] = -0.05 * h
    f = np.pad(f, 1, constant_values=-3 * h)
    U, C, _n, _v = marching_cubes(f, 0.0, spacing=(h, h, h))
    U, C = U.astype(float) + o - h, C.astype(np.int64)
    if np.einsum('ij,ij->', U[C[:, 0]], np.cross(U[C[:, 1]], U[C[:, 2]])) < 0:
        C = C[:, ::-1]
    return U, C


def _solid(V, F):
    """Geschlossenes Netz -> (Manifold oder None, seine Nummer); im Ergebnis bleibt jedes Dreieck erkennbar, Punkte abseits der Schnitte bleiben genau"""
    import manifold3d as mf
    k = mf.Manifold.reserve_ids(1)
    m = mf.Manifold(mf.Mesh64(np.array(V, float, order='C'), np.array(F, np.uint64, order='C'), run_original_id=np.array([k], np.uint32),
                              run_index=np.array([0, 3 * len(F)], np.uint64), face_id=np.arange(len(F), dtype=np.uint64)))
    return (m if m.status() == mf.Error.NoError else None), k


def _join(body, panes, total, U, C, wall):
    """Hohlraum U, C (geschlossen, mm) und die Taschen der Fenster panes zu einer Flaeche vereinigen -> Ergebnis von make. Gerechnet wird mit Koerpern: Jede
    Tasche bekommt dafuer oben einen Kragen mit Deckel, der danach wieder entfaellt. Was hinter einem Fenster stehen bleibt, darf jede Form haben."""
    import manifold3d as mf
    cave, kc = _solid(U, C)
    if cave is None:
        raise CavityError(ROUGH)
    L = [body.V[p.j.loop] * body.scale for p in panes]
    Q = []
    for p, q in zip(panes, L):
        Q.append(p.solid(q))
        if Q[-1][0] is None:
            raise _Stuck(p)
    M = mf.Manifold.batch_boolean([cave] + [q[0] for q in Q], mf.OpType.Add)
    R = M.to_mesh64()
    X, T = np.array(R.vert_properties, float)[:, :3], np.array(R.tri_verts).astype(np.int64)
    run = np.repeat(np.array(R.run_original_id), np.diff(np.array(R.run_index).astype(np.int64)) // 3)
    face = np.array(R.face_id).astype(np.int64)
    k = np.ones(len(T), bool)
    for _m, i, n, _w in Q:                                        # Kragen und Deckel weg
        k &= (run != i) | (face < n)
    T, run, face = T[k], run[k], face[k]
    c = bigmesh.tri_comps(T, len(X), np.ones(len(X), bool))[1]
    dug = np.unique(c[T[run == kc][:, 0]])
    tree, used, at, size = cKDTree(X), [], [], []
    for p, q, (_m, i, _n, w) in zip(panes, L, Q):
        t = run == i
        if not t.any() or not np.isin(c[T[t][0, 0]], dug):        # dieses Fenster fuehrt in keine Kammer
            continue
        d, v = tree.query(q)
        if d.max() > 1e-9:
            raise _Stuck(p)
        o = _openings(T[t & (face >= w)], T[run == kc], X, p)
        if o is None:
            continue
        used.append(p)
        at.append(v)
        size.append(o)
    if not used:
        raise CavityError('Hinter den Fenstern ist kein Platz für einen Hohlraum. Eine dünnere Wand, flachere Fenster oder eine größere Figur helfen.')
    v = np.concatenate(at)
    if len(np.unique(v)) < len(v):
        raise CavityError(ROUGH)
    T = T[np.isin(c[T[:, 0]], np.unique(c[v]))]                   # was an keinem Fenster haengt, faellt weg: Blasen und lose Brocken
    new = np.full(len(X), -1, np.int64)
    new[v] = np.arange(len(v))
    r = np.unique(T)
    r = r[new[r] < 0]
    new[r] = len(v) + np.arange(len(r))
    vol = max(0.0, M.volume() - sum(q[0].volume() for q in Q)) / 1000.0
    info = dict(wall=wall, volume=vol, size=tuple(np.ptp(U, axis=0).round(1).tolist()), openings=len(used), opening=max(size, key=lambda b: b[0] * b[1]), closed=total - len(used))
    return [p.j for p in used], np.concatenate([p.j.loop for p in used]), X[r] / body.scale, new[T][:, ::-1], info


def _openings(A, B, X, p):
    """Groesste Oeffnung im Taschenboden: Umrisse, an denen seine Dreiecke A an den Hohlraum B grenzen -> (schmale, lange Seite) in mm oder None"""
    def keys(T):
        e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
        return e[:, 0] * len(X) + e[:, 1]
    k = np.intersect1d(keys(A), keys(B))
    if not len(k):
        return None
    e = np.stack([k // len(X), k % len(X)], 1)
    v, i = np.unique(e, return_inverse=True)
    i = i.reshape(-1, 2)
    c = csgraph.connected_components(sp.coo_matrix((np.ones(len(i)), (i[:, 0], i[:, 1])), shape=(len(v),) * 2), False)[1]
    uv = np.stack([X[v] @ p.u, X[v] @ p.v], 1)
    return max((_box(uv[c == n]) for n in range(c.max() + 1)), key=lambda b: b[0] * b[1])


def _box(q):
    """Kleinstes Rechteck um einen Umriss -> (schmale, lange Seite) in mm"""
    best = None
    for a in np.radians(np.arange(0, 90, 3)):
        c, s = np.cos(a), np.sin(a)
        w = np.ptp(q @ np.array([[c, -s], [s, c]]), axis=0)
        if best is None or w[0] * w[1] < best[0] * best[1]:
            best = w
    return round(float(best.min()), 1), round(float(best.max()), 1)
