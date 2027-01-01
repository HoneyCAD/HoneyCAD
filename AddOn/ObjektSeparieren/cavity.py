# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Innen hohl (seit 0.190.0): Ein Teil, aus dem Fenster herausgeloest sind, wird innen ausgehoehlt, zum Beispiel fuer ein Licht. Die Wand bleibt ueberall
mindestens so dick wie gewuenscht. Hinter jedem Fenster geht ein Durchbruch in den Hohlraum; er ist rundum etwas kleiner als die Scheibe, damit sie auf
einer schmalen Leiste aufliegt. Die Decke laeuft schraeg zu (45 Grad) und braucht beim Druck keine Stuetzen.

Die Kammer wird auf dem Wuerfelgitter der Figur als Abstandsfeld gerechnet (> 0 hohl), ihre Flaeche kommt aus Marching Cubes. Die Durchbrueche folgen dem
Umriss der Scheibe genau (unabhaengig vom Gitter). Beides wird mit den Taschen der Fenster vereinigt (manifold3d). Die Aussenhaut (oft Millionen Dreiecke)
bleibt unberuehrt, deshalb geht es schnell."""
import numpy as np
import scipy.sparse as sp
from scipy import ndimage as ndi
from scipy.sparse import csgraph
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree

from hc import bigmesh

from . import cut, inlay

LEDGE = 1.2                   # mm: so dick bleibt die Wand rund um die Tasche einer Scheibe mindestens
REST = 0.8, 0.3               # mm: so breit ist die Leiste, auf der eine Scheibe aufliegt; hoechstens dieser Teil vom Halbmesser des Fensters
FINE = 0.12                   # mm: so fein wird der Umriss eines Durchbruchs gerechnet
NECK = 0.5                    # mm: schmaler als das bleibt an einem Durchbruch nichts stehen, das wuerde beim Drucken ohnehin zu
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


NARROW = 'Hinter den Fenstern ist kein Platz für einen Hohlraum. Eine dünnere Wand, flachere Fenster oder eine größere Figur helfen.'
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
        self.ledge = min(REST[0], REST[1] * self.inner)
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
    A, parts = body.pieces[pid].cells.copy(), sorted({j.a for j in D})      # alle Fenster koennen ein einziges Teil sein
    for a in parts:
        A |= body.pieces[a].cells
    q = np.argwhere(A)
    lo, hi = np.maximum(q.min(0) - 3, 0), np.minimum(q.max(0) + 4, A.shape)
    A = np.pad(A[tuple(slice(a, b) for a, b in zip(lo, hi))], 1)
    h, o = g.h, g.o + (lo - 1) * g.h
    E = ndi.distance_transform_edt(A).astype(np.float32) * h

    def pos(i):
        return np.stack(np.unravel_index(i, A.shape), 1) * h + o

    # Abstand zur Aussenhaut: nahe der Wand genau, tief innen reicht das Gitter
    B = _skin(body, body.lab == pid, 0.7 * h)
    S = np.concatenate([B] + [_skin(body, body.lab == a, 0.7 * h) for a in parts])
    f = E - wall
    near = np.flatnonzero(((np.abs(f) < 2.0 * h) & (E > 0)).ravel())      # nicht die Luft rundum
    X = pos(near)
    if not len(X) or not (f > 0).any():
        raise CavityError('Für einen Hohlraum ist die Figur hier zu dünn. Eine dünnere Wand oder eine größere Figur hilft.')
    box = ((S > X.min(0) - wall - 3 * h) & (S < X.max(0) + wall + 3 * h)).all(1)
    f.ravel()[near] = np.minimum(cKDTree(S[box]).query(X, workers=-1)[0], E.ravel()[near]) - wall

    # Taschen der Fenster und Loecher der Verbinder bleiben umwandet
    solid = E > 0.5 * h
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
        a, b = p.uv.min(0) - LEDGE - 3 * h, p.uv.max(0) + LEDGE + 3 * h
        front = j.plug.depth + 3 * h + LEDGE
        k = _around(solid, p, a, b, float(p.h.min()) - FAR, float(p.h.max()) + front, o, h)
        s, uv = p.look(pos(k))
        c = (s > -front) & (s < FAR) & ((uv > a) & (uv < b)).all(1)
        k, s, r = k[c], s[c], p.side(uv[c])
        away = np.where(r > 0, s, np.where(s > 0, np.hypot(r, s), -r))      # Abstand zur Tasche
        f.ravel()[k] = np.minimum(f.ravel()[k], away - LEDGE)
        look[p] = k, s, r
    pins = body._taken(pid)
    k = np.flatnonzero(solid.ravel()) if pins else None
    X = pos(k) if pins else None
    for t in pins:
        v = X - t.c
        away = np.linalg.norm(v - np.clip(v @ t.d, -t.depth - cut.END if t.kind != 'body' else 0.0, t.depth + cut.END if t.kind != 'part' else 0.0)[:, None] * t.d, axis=1)
        f.ravel()[k] = np.minimum(f.ravel()[k], away - t.a * cut.reach(t.shape) - t.tol - min(wall, 2.0))

    # Kammern: nichts Enges, Decke schraeg
    r = max(1.0, 1.5 * h)
    M = f > 0
    M &= ndi.distance_transform_edt(~(ndi.distance_transform_edt(M) * h > r)) * h <= r
    M = _vault(M)
    L, n = ndi.label(M)
    if not n:
        raise CavityError('Für einen Hohlraum ist die Figur hier zu dünn. Eine dünnere Wand oder eine größere Figur hilft.')
    keep, ways, close = set(), [], _next_door(panes, look, A.size)
    B = B[np.argsort(B[:, 2], kind='stable')]                     # nach Hoehe sortiert: je Fenster nur der passende Streifen
    for i_, p in enumerate(panes):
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
        a, b = Y.min(0) - SIDE - 3 * h, Y.max(0) + SIDE + 3 * h
        c = B[np.searchsorted(B[:, 2], a[2], 'right'):np.searchsorted(B[:, 2], b[2])]
        c = c[((c[:, :2] > a[:2]) & (c[:, :2] < b[:2])).all(1)]
        out = cKDTree(c).query(Y, workers=-1)[0] - SIDE if len(c) else np.full(len(Y), 9.0)
        out = np.minimum(out, close(i_, k[i]))                    # nicht durch die Tasche nebenan
        v = np.minimum(np.minimum(r[i] - p.ledge, out), np.minimum(s[i] + p.room, depth - s[i]))
        t = np.unique(L.ravel()[k[i][v > 0]])
        if (t > 0).any():
            way = _way(p, depth, k[i], out, A.shape, o, h)
            if way is not None:
                keep |= set(t[t > 0].tolist())
                ways.append((p, way))
    if not ways:
        raise CavityError(NARROW)
    U, C = _surface(f, np.isin(L, sorted(keep)), o, h)
    while True:
        try:
            return _join(body, ways, len(panes), U, C, wall)
        except _Stuck as ex:                                      # dieses Fenster bleibt innen zu, die anderen gehen
            ways = [w for w in ways if w[0] is not ex.pane]
            if not ways:
                raise CavityError(ROUGH)


def _around(solid, p, a, b, z0, z1, o, h):
    """Wuerfel der Figur rund um das Fenster p: flache Nummern, aufsteigend (und ein paar mehr). a, b = Feld in der Fensterebene, z0..z1 = Strecke in
    Steckrichtung (mm)"""
    C = np.array([u * p.u + v * p.v + w * p.d for u in (a[0], b[0]) for v in (a[1], b[1]) for w in (z0, z1)])
    lo = np.clip(np.floor((C.min(0) - o) / h).astype(int), 0, solid.shape)
    hi = np.clip(np.ceil((C.max(0) - o) / h).astype(int) + 1, 0, solid.shape)
    i = np.nonzero(solid[tuple(slice(x, y) for x, y in zip(lo, hi))])
    return np.ravel_multi_index(tuple(q + x for q, x in zip(i, lo)), solid.shape)


def _next_door(panes, look, size):
    """Abstand zu den Taschen der anderen Fenster -> Funktion (Nummer des Fensters, Wuerfel) -> mm, hoechstens 9. Je Wuerfel werden die zwei naechsten
    Taschen gemerkt: So ist es auch bei hundert Fenstern eine einzige Runde"""
    one, two, who = np.full(size, 9.0, np.float32), np.full(size, 9.0, np.float32), np.full(size, -1, np.int32)
    for i, q in enumerate(panes):
        a, e, m = look[q]
        x = np.minimum(np.where(m > 0, e, np.where(e > 0, np.hypot(m, e), -m)) - SIDE, 9.0).astype(np.float32)
        y = one[a]
        c = x < y
        two[a] = np.where(c, y, np.minimum(two[a], x))
        one[a], who[a] = np.where(c, x, y), np.where(c, i, who[a])
    return lambda i, k: np.where(who[k] == i, two[k], one[k])


def _way(p, depth, k, out, shape, o, h):
    """Durchbruch hinter dem Fenster p: gerade nach innen bis depth unter den Taschenboden, rundum um die Leiste kleiner als die Scheibe; glatt, denn der
    Umriss kommt von der Scheibe selbst. out = Platz bis zur Aussenhaut und zu den Taschen nebenan an den Wuerfeln k (mm) -> (Punkte, Dreiecke) oder None"""
    import manifold3d as mf
    from skimage.measure import find_contours
    lo, hi = p.uv.min(0) - 3 * FINE, p.uv.max(0) + 3 * FINE
    n = np.ceil((hi - lo) / FINE).astype(int) + 1
    uv = np.stack(np.meshgrid(*(a + FINE * np.arange(m) for a, m in zip(lo, n)), indexing='ij'), 2)
    f = p.side(uv.reshape(-1, 2)).reshape(n) - p.ledge
    if out.min() < 0:                                             # irgendwo ist es eng: dort wird der Umriss kleiner, ueber die ganze Tiefe gleich
        q = np.stack(np.unravel_index(k, shape), 1)
        a = q.min(0)
        B = np.full(q.max(0) - a + 1, 9.0, np.float32)
        B[tuple((q - a).T)] = out
        g = max(2, int(0.5 * h / FINE))
        c = uv[::g, ::g].reshape(-1, 2)
        X = c[:, :1] * p.u + c[:, 1:] * p.v
        low = np.full(len(c), 9.0)
        for s in np.arange(-p.room, depth + 0.25 * h, 0.5 * h):
            Y = ((X + (p.bed(c) - s)[:, None] * p.d) - o) / h - a
            low = np.minimum(low, ndi.map_coordinates(B, Y.T, order=1, mode='constant', cval=9.0))
        low = low.reshape(uv[::g, ::g].shape[:2])
        i, j = np.indices(n) / g
        f = np.minimum(f, ndi.map_coordinates(low, [i, j], order=1, mode='nearest'))
    L = [lo + FINE * (q[:-1] - 1) for q in find_contours(np.pad(f, 1, constant_values=-1.0), 0.0) if len(q) > 3]
    if not L:
        return None
    c = mf.CrossSection(L, mf.FillRule.EvenOdd)
    c = c.offset(-0.5 * NECK, mf.JoinType.Round).offset(0.5 * NECK, mf.JoinType.Round) ^ c
    c = mf.CrossSection.batch_boolean([q for q in c.decompose() if q.area() > 1.0] or [mf.CrossSection()], mf.OpType.Add).simplify(0.01)
    if c.is_empty():
        return None
    m = c.extrude(depth + p.room)
    if not p.flat:
        m = m.refine_to_length(max(0.5, 0.05 * float((hi - lo).max())))
    m = m.to_mesh64()
    V, F = np.array(m.vert_properties, float)[:, :3], np.array(m.tri_verts).astype(np.int64)
    V[:, 2] += p.bed(V[:, :2]) - depth
    return V @ np.stack([p.u, p.v, p.d]), F


def _surface(f, M, o, h):
    """Kammern M (im Feld f) -> geschlossene Flaeche des Hohlraums (Punkte in mm, Dreiecke)"""
    from skimage.measure import marching_cubes
    # wo nur die Wand begrenzt, gilt das Feld genau; was die Decke oder enge Stellen wegnehmen, steht in M: Stufen des Gitters glaetten
    m = (ndi.distance_transform_edt(M) - ndi.distance_transform_edt(~M)).astype(np.float32) * h
    least = np.minimum(f - 0.6 * h, m - 1.05 * h)                 # so viel bleibt auf jeden Fall hohl: Glaetten darf enge Durchgaenge nicht schliessen
    m = ndi.gaussian_filter(m, 1.4) + 0.6 * h
    f = np.clip(np.minimum(f, m), -3 * h, 3 * h)
    f[(m < -1.5 * h)] = -3 * h
    f = ndi.gaussian_filter(f, 1.0) - 0.05 * h                    # glatte Waende: kleine Beulen vom Zierrat aussen verschwinden
    f = np.clip(np.maximum(f, least), -3 * h, 3 * h)
    f[(np.abs(f) < 0.02 * h)] = -0.02 * h
    if not (f > 0).any():
        raise CavityError(NARROW)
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


def _join(body, ways, total, U, C, wall):
    """Kammern U, C (geschlossen, mm), Durchbrueche und Taschen der Fenster (ways) zu einer Flaeche vereinigen -> Ergebnis von make. Gerechnet wird mit
    Koerpern: Jede Tasche bekommt dafuer oben einen Kragen mit Deckel, der danach wieder entfaellt. Was hinter einem Fenster stehen bleibt, darf jede Form haben."""
    import manifold3d as mf
    panes, W = [p for p, _w in ways], [_solid(U, C)[0]]
    if W[0] is None:
        raise CavityError(ROUGH)
    for p, w in ways:
        W.append(_solid(*w)[0])
        if W[-1] is None:
            raise _Stuck(p)
    R = mf.Manifold.batch_boolean(W, mf.OpType.Add).to_mesh64()
    cave, kc = _solid(np.array(R.vert_properties, float)[:, :3], np.array(R.tri_verts).astype(np.int64))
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
    whole, part = T, bigmesh.tri_comps(T, len(X), np.ones(len(X), bool))[1]
    k = np.ones(len(T), bool)
    for _m, i, n, _w in Q:                                        # Kragen und Deckel weg
        k &= (run != i) | (face < n)
    T, run, face = T[k], run[k], face[k]
    c = bigmesh.tri_comps(T, len(X), np.ones(len(X), bool))[1]
    dug = np.unique(c[T[run == kc][:, 0]])
    tree, used, at, size, edge = cKDTree(X), [], [], [], np.unique(_keys(T[run == kc], len(X)))
    for p, q, (_m, i, _n, w) in zip(panes, L, Q):
        t = run == i
        if not t.any() or not np.isin(c[T[t][0, 0]], dug):        # dieses Fenster fuehrt in keine Kammer
            continue
        d, v = tree.query(q)
        if d.max() > 1e-9:
            raise _Stuck(p)
        o = _openings(T[t & (face >= w)], edge, X, p)
        if o is None:
            continue
        used.append(p)
        at.append(v)
        size.append(o)
    if not used:
        raise CavityError(NARROW)
    v = np.concatenate(at)
    if len(np.unique(v)) < len(v):
        raise CavityError(ROUGH)
    T = T[np.isin(c[T[:, 0]], np.unique(c[v]))]                   # was an keinem Fenster haengt, faellt weg: Blasen und lose Brocken
    new = np.full(len(X), -1, np.int64)
    new[v] = np.arange(len(v))
    r = np.unique(T)
    r = r[new[r] < 0]
    new[r] = len(v) + np.arange(len(r))
    whole = X[whole[np.isin(part[whole[:, 0]], np.unique(part[v]))]] - X[v[0]]      # nur, was wirklich hohl bleibt
    vol = float(np.einsum('ij,ij->', whole[:, 0], np.cross(whole[:, 1], whole[:, 2]))) / 6.0
    vol = max(0.0, vol - sum(q[0].volume() for p, q in zip(panes, Q) if p in used)) / 1000.0
    info = dict(wall=wall, volume=vol, size=tuple(np.ptp(U, axis=0).round(1).tolist()), openings=len(used), opening=max(size, key=lambda b: b[0] * b[1]), closed=total - len(used))
    return [p.j for p in used], np.concatenate([p.j.loop for p in used]), X[r] / body.scale, new[T][:, ::-1], info


def _keys(T, n):
    """Kanten der Dreiecke T als Zahlen (Richtung egal); n = Zahl der Punkte"""
    a, b = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]).T
    return np.minimum(a, b) * n + np.maximum(a, b)


def _openings(A, edge, X, p):
    """Groesste Oeffnung im Taschenboden: Umrisse, an denen seine Dreiecke A an den Hohlraum grenzen (edge = dessen Kanten, aufsteigend) -> (schmale, lange
    Seite) in mm oder None"""
    k = np.unique(_keys(A, len(X)))
    k = k[edge[np.minimum(np.searchsorted(edge, k), len(edge) - 1)] == k]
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
