# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Teile fuer den Druck drehen: Verbindungsstelle zur Platte, moeglichst wenig Stuetzen, NIE eine im Gesicht, und wo Stuetzen
noetig sind, dort, wo man sie nach dem Zusammenstecken nicht mehr sieht. Gerechnet wird mit Stichproben der Oberflaeche: viele Richtungen grob (Flaeche mal
Hoehe), die besten genau (in senkrechten Saeulen bis zur naechsten Flaeche darunter - Platte oder Teil selbst)."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

STEEP, FLAT = np.cos(np.radians(52)), np.cos(np.radians(38))      # Unterseiten: ab 38 Grad zur Platte volle Stuetze, ab 52 Grad keine (um 45 Grad)
TOUCH = 0.35                                                      # so nah an der Platte liegt es auf (mm)
SEEN, HIDDEN = 25.0, 1.0                                          # 1 mm² Stuetze an sichtbarer / verdeckter Flaeche zaehlt wie so viele mm³ Stuetze
TILT = 45.0                                                       # so weit darf die Verbindungsstelle hoechstens von der Platte weg geneigt sein (Grad): sie zeigt immer zur Platte, dort sieht man die Stuetzen spaeter nicht
LEAN = 90.0, 8.0, 0.35                                            # nur fuers Gesicht darf sie weiter geneigt sein: bis hierhin, wenn sonst mehr als so viele mm² Gesicht gestuetzt werden und hoechstens dieser Anteil davon bleibt
TREE = 15.0, 0.25                                                 # Baumstuetzen: ueber dieser Hoehe (mm) kostet jeder weitere mm nur noch diesen Anteil

FACE = 4000.0                                                     # dasselbe im Gesicht: praktisch verboten (goldene Regel: nie eine Stuetze ins Gesicht)
GROUND = 120.0                                                    # 1 mm² sichtbare runde Flaeche direkt auf der Platte: sie wird platt und sieht anders aus als der Rest
OWN = 0.15                                                        # eigene ebene Standflaeche (Grundplatte): mindestens dieser Anteil des Grundrisses
PLATE = 0.04, 0.55                                                # Sockel: ebene eigene Flaeche ab diesem Anteil der ganzen Oberflaeche, und so dicht gefuellt (vier Pfoten sind kein Sockel)
MUG = 0.38                                                        # Schnauze: hoechstens dieser Anteil des Kopfteils ist Gesicht
NAPE = 3.5                                                        # so stark muss sich ein Kopf am Oberkoerper absetzen (Oberflaeche zur Naht), sonst ist es ein Haarbueschel
SLIM = 4.0                                                        # hoechstens so viel Mal hoeher als unten breit: sonst wackelt das Teil beim Drucken und bricht (Dino auf der Schwanzspitze)
SLANT = 0.7                                                       # ganz schraeg zaehlt um so viel schlechter als gerade auf der Verbindungsstelle


def sphere(n):
    """n gleichmaessig verteilte Richtungen"""
    i = np.arange(n) + 0.5
    z, a = 1 - 2 * i / n, np.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


def turn(d):
    """Kleinste Drehung, nach der die Richtung d zur Platte (nach unten) zeigt -> 3x3"""
    d = np.asarray(d, float) / np.linalg.norm(d)
    if d[2] > 1 - 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(d, [0.0, 0.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 - d[2])


class Cloud:
    """Stichprobe der Oberflaeche eines Teils in echter Groesse. hid: Dreieck liegt nach dem Zusammenstecken innen"""
    def __init__(self, T, hid, faces=(), n=60000):
        T = np.asarray(T, float)
        c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        a = np.linalg.norm(c, axis=1)
        s = np.cumsum(a)
        rng = np.random.default_rng(7)
        k = np.minimum(np.searchsorted(s, (np.arange(n) + rng.random(n)) / n * s[-1]), len(T) - 1)
        u, v = np.sqrt(rng.random(n)), rng.random(n)
        Q = T[k]
        self.P = Q[:, 0] * (1 - u)[:, None] + Q[:, 1] * (u * (1 - v))[:, None] + Q[:, 2] * (u * v)[:, None]
        self.N = c[k] / np.maximum(a[k], 1e-30)[:, None]
        self.hid = np.asarray(hid, bool)[k]
        self.a = 0.5 * s[-1] / n                                  # Flaeche je Stichprobe
        self.X, self.faces = hull(T.reshape(-1, 3))
        self.face = in_face(self.P, self.N, faces) & ~self.hid
        self.pay = np.where(self.hid, HIDDEN, np.where(self.face, FACE, SEEN * self._detail()))      # so viel zaehlt 1 mm² Stuetze an dieser Stelle
        n = self.N[self.hid]                                      # so viel Verbindungsflaeche zeigt hoechstens in eine Richtung
        self.open = max(1e-9, float(max((np.maximum(n @ d, 0).sum() for d in sphere(200)), default=0))) if len(n) else 1.0
        self.cell = max(0.25, float(np.sqrt(6.0 * self.a)))       # Saeulen: etwa sechs Stichproben je Flaeche

    def _detail(self, n=12000, k=14):
        """Feine Formen (Gesicht, Finger, Schuppen) sind schwer zu saeubern, glatte Flaechen leicht: 0,7 (glatt) bis 2,2"""
        i = np.arange(0, len(self.P), max(1, len(self.P) // n))
        t = cKDTree(self.P[i])
        _d, q = t.query(self.P[i], k=k)
        v = 1 - np.linalg.norm(self.N[i][q].mean(1), axis=1)      # 0: alle Nachbarn schauen gleich
        v = v[q].mean(1)
        return 0.7 + 1.5 * np.clip(v / 0.25, 0, 1)[t.query(self.P, k=1)[1]]

    def rough(self, D, n=9000):
        """Grobe Kosten je Richtung nach unten D (k, 3)"""
        out, i = np.empty(len(D)), np.arange(0, len(self.P), max(1, len(self.P) // n))
        face = self.face[i][:, None] if self.face.any() else None
        show = ~self.hid[i][:, None]
        P, N, pay, X, D = self.P[i].astype('f4'), self.N[i].astype('f4'), self.pay[i].astype('f4')[:, None], self.X.astype('f4'), D.astype('f4')
        for i in range(0, len(D), 100):
            d = D[i:i + 100].T
            down = N @ d
            z = (X @ d).max(0) - P @ d
            w = np.clip((down - STEEP) / (FLAT - STEEP), 0, 1) * down * (z > TOUCH)
            k = w * (0.7 * tree(z) + pay)
            k += show * (z <= TOUCH) * (down > 0.5) * GROUND
            if face is not None:                                  # auch nicht mit dem Gesicht auf der Platte liegen
                k += face * (z <= TOUCH) * np.maximum(down, 0) * FACE
            out[i:i + 100] = k.sum(0) * self.a * len(self.P) / len(P)
        return out

    def exact(self, d):
        """Stuetzen fuer eine Richtung nach unten d -> dict(volume mm³, seen mm², hidden mm², touch mm², height mm, cost)"""
        R = turn(d)
        P, N = self.P @ R.T, self.N @ R.T
        X = self.X @ R.T
        z = P[:, 2] - X[:, 2].min()
        g = np.floor((P[:, :2] - P[:, :2].min(0)) / self.cell).astype(np.int64)
        col = g[:, 0] * (g[:, 1].max() + 1) + g[:, 1]
        o = np.lexsort((z, col))
        z, nz, col, hid, pay, face = z[o], N[o, 2], col[o], self.hid[o], self.pay[o], self.face[o]
        n = np.arange(len(z))
        up = np.maximum.accumulate(np.where(nz > 0.05, n, -1))    # naechste Oberseite darunter in derselben Saeule
        on = (up >= 0) & (col[up] == col)
        base = np.where(on, z[up], 0.0)
        w = np.clip((-nz - STEEP) / (FLAT - STEEP), 0, 1) * -nz * (z > TOUCH) * self.a
        h = np.maximum(z - base, 0.0)
        w = np.where(h > 0.15, w, 0.0)
        r = dict(volume=float((w * h).sum()), seen=float(w[~hid].sum() + 0.5 * w[on & ~hid[up]].sum()), hidden=float(w[hid].sum()),
                 touch=float((-nz * self.a)[(z <= TOUCH) & (nz < -0.5)].sum()), height=float(np.ptp(X[:, 2])),
                 area=max(1.0, float(np.prod(np.ptp(X[:, :2], axis=0)))))
        con = (z <= TOUCH) & (nz < -0.5)
        flat = float((-nz * self.a)[con & ~hid & (nz < -0.998)].sum())      # schon am Modell eben: wird nicht erst durch die Platte platt
        r['own'] = flat / r['area']
        r['plate'] = self.plate(np.asarray(d, float) / np.linalg.norm(d))
        r['flat'] = float((-nz * self.a)[con & ~hid].sum()) - (flat if r['own'] >= OWN or r['plate'] else 0.0)
        rest = r['touch'] - r['flat']                             # liegt auf der Verbindungsstelle oder der eigenen Standflaeche auf
        r['face'] = float(w[face].sum() + w[on & face[up]].sum() + (-nz * self.a)[face & (z <= TOUCH) & (nz < -0.3)].sum())
        foot = np.concatenate([P[o][(z <= TOUCH), :2], P[o][(w > 0) & ~on, :2]])
        r['stand'] = stand(foot, P[:, :2].mean(0))
        r['cost'] = float((w * tree(h)).sum() + (w * pay).sum() + 0.5 * (w[on] * pay[up[on]]).sum() + 0.5 * FACE * r['face'])
        r['cost'] += GROUND * r['flat'] + 4.0 * r['height'] - 2.0 * min(rest, 400.0)     # sonst gleich gut: lieber flach und mit breitem Fuss
        r['cost'] *= 1.0 + np.clip(0.12 - r['stand'] / max(r['height'], 1e-6), 0, 0.12) / 0.12
        r['cost'] *= 1.25 - 0.25 * min(1.0, rest / (0.12 * r['area']))      # steht es selbst auf der Platte, haelt es besser
        return r

    def plate(self, d):
        """Eigene ebene Standflaeche (Sockel) in Richtung d, auf der das Teil von selbst steht -> mm², sonst 0"""
        from scipy.spatial import ConvexHull, QhullError
        m = ((self.X @ d).max() - self.P @ d < TOUCH) & (self.N @ d > 0.998) & ~self.hid
        A = self.a * float(m.sum())
        if m.sum() < 8 or A < PLATE[0] * self.a * len(self.P):
            return 0.0
        Q = (self.P @ turn(d).T)[:, :2]
        try:
            h = ConvexHull(Q[m])
        except QhullError:
            return 0.0
        return A if A > PLATE[1] * h.volume and (h.equations @ np.r_[Q.mean(0), 1.0]).max() < 0 else 0.0

    def slim(self, d, n=15000):
        """Wie schlank steht es? Hoehe darueber durch die Breite, an der duennsten Stelle der unteren Haelfte"""
        P, X = self.P[::max(1, len(self.P) // n)] @ turn(d).T, self.X @ turn(d).T
        z, H = P[:, 2] - X[:, 2].min(), float(np.ptp(X[:, 2]))
        out = 0.0
        for t in np.linspace(0.05, 0.5, 10) * H:
            q = P[np.abs(z - t) < 0.02 * H, :2]
            q = q - q.mean(0) if len(q) else q
            w = float(np.sqrt(np.prod(np.ptp(q @ np.linalg.svd(q, full_matrices=False)[2].T, axis=0)))) if len(q) > 5 else 0.02 * H
            out = max(out, (H - t) / max(w, 0.02 * H))
        return out


def shown(c, d):
    """Koerper: Aufschlag, wenn die Verbindungsstellen (Loecher) nicht zur Platte zeigen - dort duerfen die Stuetzen hin"""
    n = c.N[c.hid]
    return 1.0 + SLANT * (1.0 - float(np.maximum(n @ d, 0).sum()) / c.open) if len(n) else 1.0


def weak(s):
    """Aufschlag fuer eine zu schlanke Lage"""
    return 1.0 + 2.0 * min(max(s / SLIM - 1.0, 0.0), 6.0)


def tree(h):
    """So viel zaehlt eine Stuetze der Hoehe h"""
    return np.minimum(h, TREE[0]) + TREE[1] * np.maximum(h - TREE[0], 0)


def stand(Q, m):
    """Wie weit reicht die Standflaeche (samt Stuetzen) um die Mitte m? kleinster Abstand zum Rand in mm, negativ: kippt"""
    from scipy.spatial import ConvexHull, QhullError
    if len(Q) < 4:
        return -1.0
    try:
        return float(-(ConvexHull(Q).equations @ np.r_[m, 1.0]).max())
    except QhullError:
        return -1.0


def hull(X):
    """Konvexe Huelle -> (Ecken, Normalen der groessten ebenen Flaechen) - darauf kann das Teil liegen"""
    from scipy.spatial import ConvexHull, QhullError
    X = X.astype('f4')
    for n in (60, 400):                                           # erst grob: was tief im Inneren liegt, faellt weg
        if len(X) > 3000:
            D = sphere(n).astype('f4').T
            k = np.unique((X[::max(1, len(X) // 40000)] @ D).argmax(0)) * max(1, len(X) // 40000)
            try:
                e = ConvexHull(X[k]).equations.astype('f4')
            except QhullError:
                break
            m = np.zeros(len(X), bool)
            m[k] = True
            for i in range(0, len(X), 100000):
                m[i:i + 100000] |= (X[i:i + 100000] @ e[:, :3].T + e[:, 3]).max(1) > -1e-4 * float(np.ptp(X[k], axis=0).max())
            X = X[m]
    X = np.unique(X, axis=0).astype(float)
    try:
        h = ConvexHull(X)
    except QhullError:
        return X, np.zeros((0, 3))
    n, a = h.equations[:, :3], h.points[h.simplices]
    a = 0.5 * np.linalg.norm(np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]), axis=1)
    out, left = [], np.ones(len(n), bool)
    for i in np.argsort(-a)[:400]:
        if left[i]:
            m = left & (n @ n[i] > np.cos(np.radians(1.5)))
            left &= ~m
            v = (n[m] * a[m, None]).sum(0)
            out.append((float(a[m].sum()), v / np.linalg.norm(v)))
    out.sort(key=lambda t: -t[0])
    return h.points[h.vertices], np.array([v for _a, v in out[:60]]).reshape(-1, 3)


def around(d, deg):
    """Acht Richtungen, um deg Grad gegen d geneigt"""
    u = np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.8 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    w = np.arange(8) * np.pi / 4
    return np.cos(np.radians(deg)) * d + np.sin(np.radians(deg)) * (np.cos(w)[:, None] * u + np.sin(w)[:, None] * v)


def angle(a, b):
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b), -1, 1))))


def best(T, hid, axis=None, faces=(), most=5, stop=None, keep=False):
    """Gute Lagen eines Teils -> ([dict(down, tilt, volume, seen, hidden, touch, height, stand, cost)], dasselbe fuer die Lage an der Figur).
    dazu die Ecken der konvexen Huelle. axis: Richtung, in die die Verbindungsstelle zeigt (aus dem Teil heraus) - sie kommt zur Platte, hoechstens um TILT geneigt.
    keep: ganze Figur, der hoechstens Details fehlen - sie bleibt auf ihren Fuessen, wenn sie so steht"""
    c = Cloud(T, hid, faces)
    ax = None if axis is None or not np.any(axis) else np.asarray(axis, float) / np.linalg.norm(axis)
    D = np.concatenate([sphere(1000), c.faces, [[0.0, 0.0, -1.0]]] + ([] if ax is None else [[ax]]))
    if ax is not None:
        D = D[D @ ax >= np.cos(np.radians(TILT)) - 1e-9]
    memo = {}

    def look(d):
        k = tuple(np.round(d, 5))
        if k not in memo:
            r = memo[k] = c.exact(d)
            r['down'], r['tilt'] = np.asarray(d, float), 0.0 if ax is None else angle(d, ax)
            if ax is None:                                        # Koerper: frei waehlbar, also standfest (abgetrennte Teile muessen auf ihre Verbindung)
                r['slim'] = c.slim(d)
                r['cost'] *= weak(r['slim']) * shown(c, d)
            r['score'] = r['cost'] * (1.0 + SLANT * (r['tilt'] / TILT) ** 2)      # gerade auf der Verbindungsstelle ist besser als schraeg
        return memo[k]

    def fine(r, most=TILT):
        for deg in (3.0, 1.5):
            for d in around(r['down'], deg):
                if ax is None or angle(d, ax) <= most:
                    q = look(d)
                    if q['score'] < 0.985 * r['score']:
                        r = q
        return r
    g = c.rough(D)
    if ax is not None:
        g = g * (1.0 + SLANT * (np.degrees(np.arccos(np.clip(D @ ax, -1, 1))) / TILT) ** 2)
    else:
        k = np.argsort(g)[:250]                                   # was wackelt, faellt schon hier zurueck
        g[k] *= [weak(c.slim(D[i], 4000)) * shown(c, D[i]) for i in k]
    first = [look(D[i]) for i in np.argsort(g)[:26]]
    if ax is not None:
        first.append(look(ax))
    out = []
    for r in sorted(first, key=lambda r: r['score']):
        if stop is not None and stop():
            break
        if len(out) < most and all(angle(r['down'], q['down']) > 25 for q in out):
            r = fine(r)
            if all(angle(r['down'], q['down']) > 20 for q in out):
                out.append(r)
    out.sort(key=lambda r: r['score'])
    if ax is not None and out and out[0]['face'] > LEAN[1]:       # goldene Regel: lieber weiter geneigt als eine Stuetze im Gesicht
        E = sphere(1000)
        E = E[(E @ ax < np.cos(np.radians(TILT))) & (E @ ax >= np.cos(np.radians(LEAN[0])))]
        r = fine(min((look(E[i]) for i in np.argsort(c.rough(E))[:140]), key=lambda r: r['cost']), LEAN[0])      # die grobe Schaetzung sieht feine Rillen (Mund) nicht genau
        if r['face'] < LEAN[2] * out[0]['face']:
            out = [r] + out[:most - 1]
    down = np.array([0.0, 0.0, -1.0])                             # Teil mit eigener Grundplatte: es bleibt darauf stehen
    A = np.array([c.plate(d) for d in c.faces])
    k = np.array([angle(d, down) < 4.0 for d in c.faces], bool)   # der Boden ist selten ganz eben: so liegt er wirklich auf
    if ax is None and not (A * k).any():             # Figur liegend gespeichert: der Sockel zeigt woandershin
        k[:] = True
    if (A * k).any() and not c.plate(down) >= (A * k).max():
        down = np.asarray(c.faces[int(np.argmax(A * k))], float)
    r = look(down)
    if keep and r['stand'] > 0 or (r['plate'] or r['own'] >= OWN and r['stand'] > 0.12 * r['height']) and r['face'] < max(1.0, 0.15 * c.a * c.face.sum()):
        out = [r] + [q for q in out if angle(q['down'], r['down']) > 20][:most - 1]
    if ax is not None and all(r['tilt'] > 12 for r in out):       # ganz gerade auf die Verbindungsstelle: immer zur Wahl
        out = out[:most - 1] + [look(ax)]
    return out, c.exact(np.array([0.0, 0.0, -1.0])), c.X


def spin(X):
    """Drehung um die Hochachse, mit der das Teil am wenigsten Platz auf der Platte braucht -> 3x3 (bleibt stehen, wenn es kaum etwas bringt)"""
    w = np.radians(np.arange(0, 90, 5))
    a = [np.ptp(X[:, 0] * np.cos(q) - X[:, 1] * np.sin(q)) * np.ptp(X[:, 0] * np.sin(q) + X[:, 1] * np.cos(q)) for q in w]
    q = w[int(np.argmin(a))] if min(a) < 0.88 * a[0] else 0.0
    q = q if q <= np.pi / 4 else q - np.pi / 2
    return np.array([[np.cos(q), -np.sin(q), 0], [np.sin(q), np.cos(q), 0], [0, 0, 1.0]])


# ---------------------------------------------------------------------------- Gesicht: dort nie eine Stuetze
def in_face(P, N, faces):
    """Welche Punkte P (mit Normalen N) liegen in einem Gesicht? faces: [(Mitte, Blickrichtung, Radius, Grenze)] - Grenze: so weit duerfen
    die Flaechen von der Blickrichtung weg zeigen (Kosinus; bei einer Schnauze gehoeren auch die Seiten dazu)"""
    m = np.zeros(len(P), bool)
    for c, f, r, lim in faces:
        m |= (((P - c) ** 2).sum(1) < r * r) & (N @ f > lim)
    return m


def toes(P, A):
    """Wohin zeigen die Zehen? Zwei gleich grosse Fuesse: von den Knoecheln zur Sohle -> Richtung (waagerecht), sonst nach -y (vorn im Raum)"""
    front = np.array([0.0, -1.0, 0.0])
    z, H, size = P[:, 2] - P[:, 2].min(), float(np.ptp(P[:, 2])), float(np.ptp(P, axis=0).max())
    i = np.flatnonzero(z < 0.13 * H)
    if len(i) < 40:
        return front
    i = i[::len(i) // 3000 + 1]
    t = cKDTree(P[i, :2])
    r = 3.0 * float(np.median(t.query(P[i, :2], k=2)[0][:, 1])) + 0.008 * size
    e = t.query_pairs(r, output_type='ndarray')
    n, c = connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(len(i), len(i))), directed=False)
    W = np.bincount(c, weights=A[i], minlength=n)
    two = np.argsort(-W)[:2]
    if n < 2 or W[two[1]] < 0.6 * W[two[0]] or n > 2 and np.sort(W)[-3] > 0.3 * W[two[1]]:
        return front
    v = np.zeros(2)
    for k in two:
        q = i[c == k]
        a, b = q[z[q] < 0.035 * H], q[z[q] > 0.07 * H]
        if not len(a) or not len(b) or np.ptp(P[a][:, :2], axis=0).max() > 0.3 * size:
            return front
        v += 0.5 * (np.average(P[a][:, :2], axis=0, weights=A[a]) - np.average(P[b][:, :2], axis=0, weights=A[b]))
    v /= max(np.linalg.norm(v), 0.012 * size)
    return np.r_[v, 0.0] / np.linalg.norm(v) if v[1] > 0.3 else front      # nur, wenn die Figur deutlich nach hinten schaut


def gaze(P, A, d, front):
    """Blickrichtung eines Kopfes (waagerecht): er ist links und rechts gleich, sie liegt also in der Spiegelebene. d: vom Koerper zum Kopf"""
    size, c = np.ptp(P, axis=0).max(), np.median(P, 0)
    for _i in range(4):                                           # nur der runde Kopf: Ohren und Zoepfe stehen oft verschieden
        e = np.linalg.norm(P - c, axis=1)
        m = e < 1.3 * np.median(e)
        c = (P[m] * A[m, None]).sum(0) / A[m].sum()
    P, A = P[m], A[m]
    k = np.random.default_rng(3).choice(len(P), min(1500, len(P)), p=A / A.sum())
    Q, t = P[k] - c, cKDTree(P - c)
    w = np.radians(np.arange(0, 180, 5))
    n = np.stack([-np.sin(w), np.cos(w), 0 * w], 1)
    r = np.array([np.median(t.query(Q - 2 * (Q @ v)[:, None] * v)[0]) for v in n]) + 0.004 * size
    best = None
    for i in np.flatnonzero(r < 1.35 * r.min()):
        for s in (1, -1):
            f = s * np.array([np.cos(w[i]), np.sin(w[i]), 0])
            v = 1.5 * f @ d + f @ front - 1.5 * (r[i] / r.min() - 1)      # gleich gut: vom Koerper weg, sonst nach vorn
            if best is None or v > best[0]:
                best = v, f
    return best[1]


def guess_face(P, N, A, parts, lab=None, spot=None):
    """Vorschlag, wo das Gesicht ist: Vorderseite des Kopfes. P, N, A: Punkte, Normalen, Flaechen; parts: [(bool je Punkt, Guete, Nahtlaenge)].
    Kopf = hoch sitzendes Teil ohne Gegenstueck auf der anderen Seite. Vorn = weg vom Koerper (Tiere im Profil), sonst vorn im Raum (-y).
    -> ((Mitte, Blickrichtung, Radius, Grenze), sicher?) oder None"""
    from scipy import ndimage
    tot, lo, hi = A.sum(), P.min(0), P.max(0)
    size = float((hi - lo).max())
    mean = (P * A[:, None]).sum(0) / tot
    L, limb, neck = [], [], 9.0
    for m, q, length in parts:
        s = A[m].sum()
        if q <= 1.3 and 0.012 < s / tot < 0.62 and s * 4 * np.pi / max(length, 1e-9) ** 2 > 1.9:
            c = (P[m] * A[m, None]).sum(0) / s
            L.append((m, q, s / tot, c, float(np.quantile(P[m][:, 2], 0.9))))
            limb.append(s * 4 * np.pi / max(length, 1e-9) ** 2)
    name = lab                                                    # Teil je Punkt
    form = []                                                     # Ausdehnung in den drei Hauptrichtungen: ein Fluegel ist flach, ein Kopf nicht
    for m, _q, s, c, _t in L:
        X = (P[m] - c) * np.sqrt(A[m] / (s * tot))[:, None]
        form.append(np.sqrt(np.maximum(np.linalg.eigvalsh(X.T @ X), 1e-9 * size * size)))
    twin = [any(j != i and not (m & t[0]).any() and 0.6 < t[2] / s < 1.66 and abs(t[3][2] - c[2]) < 0.12 * size and
                np.linalg.norm(t[3][:2] - c[:2]) > 0.12 * size and abs(t[1] - q) < 0.6 and
                (np.abs(np.log(form[i] / form[j])) < 0.25).all() for j, t in enumerate(L)) for i, (m, q, s, c, top) in enumerate(L)]
    good = []
    for i, (m, q, s, c, top) in enumerate(L):
        if twin[i]:
            continue
        w = [(L[j][0] & m).sum() / m.sum() if L[j][2] > 2.8 * s else 0.0 for j in range(len(L)) if twin[j]]       # Teil eines Fluegels
        pair = np.zeros(len(P), bool)
        for j in range(len(L)):
            if twin[j] and 0.2 * s < L[j][2] < s and (L[j][0] & ~m).sum() < 0.05 * L[j][0].sum():
                pair |= L[j][0]
        if max(w, default=0) < 0.9 and A[pair].sum() < 0.5 * s * tot:      # beide Fluegel samt Hals sind kein Kopf
            good.append((c[2] + 0.35 * (top - c[2]) + 0.05 * size * np.sqrt(s) - 0.45 * np.hypot(*(c - mean)[:2]), i))
    m = None
    if good:
        k = max(good)[1]
        m = L[k][0]
        inner = [i for _z, i in good if L[i][2] >= 0.3 * L[k][2] and (L[i][0] & ~m).sum() < 0.02 * L[i][0].sum() and L[i][3][2] > L[k][3][2]]
        if inner:                                                 # Kopf statt Kopf mit Hals und Brust
            k = min(inner, key=lambda i: L[i][2])
            m = L[k][0]
        neck = limb[k]
    m = m if spot is None else spot
    sure = hi[2] - lo[2] > 0.5 * size                              # liegt die Figur, ist oben nicht am Kopf
    if m is None or P[m][:, 2].max() < lo[2] + 0.6 * (hi[2] - lo[2]):
        sure = False
        near = np.hypot(*(P - mean)[:, :2].T) < 0.24 * size       # kein Kopf gefunden: das obere Ende ueber der Mitte, ohne Fluegel und Arme
        for j in range(len(L)):
            near &= ~L[j][0] if twin[j] and L[j][2] < 0.4 else True
        if near.sum() < 30:
            return None
        m = near & (P[:, 2] > P[near][:, 2].max() - 0.14 * size)
    head = False
    if lab is not None:                                           # ist der Kopf schon abgetrennt, dann zaehlt das ganze Teil
        W, top = np.bincount(lab, weights=A), []
        for k in np.flatnonzero(W > 0.012 * tot):
            if k:
                q = lab == k
                x = (P[q] * A[q, None]).sum(0) / W[k]
                e = np.sqrt(np.maximum(np.linalg.eigvalsh(np.cov((P[q] - x).T, aweights=A[q])), 1e-12))
                top.append((k, x, W[k], e))
        good = [(x[2] - 0.45 * np.hypot(*(x - mean)[:2]), k) for k, x, a, e in top if x[2] > mean[2] and e[0] > 0.3 * e[2] and
                not any(j != k and 0.6 < b / a < 1.66 and abs(y[2] - x[2]) < 0.12 * size and np.abs(np.log(e / g)).max() < 0.3 for j, y, b, g in top)]
        k = max(good)[1] if good else 0
        if not k:                                                 # kein klarer Kopf unter den Teilen: das Teil, zu dem der Vorschlag gehoert
            k = int(np.argmax(np.bincount(lab[m], weights=A[m])))
            k = k if A[m & (lab == k)].sum() > 0.5 * A[m].sum() else 0
        carry = 0
        if k:                                                     # haengt es an einem anderen Teil (Feuer im Maul, Hut)? Dann ist jenes der Kopf
            o = np.flatnonzero(lab != k)
            w = cKDTree(P[lab == k]).query(P[o])[0]
            carry = int(np.argmax(np.bincount(lab[o[np.argsort(w)[:25]]])))
            carry = carry if any(carry == t[0] and t[1][2] > mean[2] for t in top) else 0
        if carry:
            k, m = carry, lab == carry
        if k and not (A[m & (lab == k)].sum() > 0.5 * A[m].sum() and A[m].sum() < 0.35 * W[k] and neck > NAPE):      # Oberkoerper samt Kopf: da bleibt es beim Kopf
            m = lab == k
            head = True
            sure = hi[2] - lo[2] > 0.5 * size and P[m][:, 2].max() > lo[2] + 0.6 * (hi[2] - lo[2])
            a, b = P[m][:, 2].min(), P[m][:, 2].max()
            if b - a > 0.42 * (hi[2] - lo[2]):                    # Haare oder Kragen reichen weit hinunter: der Kopf ist nur das obere Ende
                x, tip = (P[m] * A[m, None]).sum(0) / A[m].sum(), []
                for t, _q, length in parts:
                    u = t & m
                    s = A[u].sum()
                    if s > 0.9 * A[t].sum() and 0.12 * A[m].sum() < s < 0.4 * A[m].sum() and 1.9 < s * 4 * np.pi / max(length, 1e-9) ** 2 < 8 and \
                            P[u][:, 2].max() > b - 0.04 * (b - a) and 0.25 < np.ptp(P[u][:, 2]) / (b - a) < 0.65:
                        y = (P[u] * A[u, None]).sum(0) / s
                        if np.hypot(*(y - x)[:2]) < 0.22 * (b - a):
                            tip.append((s, len(tip), u))
                if tip:
                    m, sure = max(tip)[2], False                  # nur vermutet: nachfragen
    c = (P[m] * A[m, None]).sum(0) / A[m].sum()
    rest = (P[~m] * A[~m, None]).sum(0) / max(A[~m].sum(), 1e-12)
    d = c - rest
    f = front = toes(P, A)
    if np.hypot(d[0], d[1]) > 0.75 * abs(d[2]):
        f = np.array([d[0], d[1], 0.0]) / np.hypot(d[0], d[1])
    elif max(hi[:2] - lo[:2]) > 1.25 * (hi[2] - lo[2]):           # breites Wesen, Kopf mitten darueber (mehrere Koepfe?): wohin es blickt, ist geraten
        sure = False
    whole = m if head else None
    if head:
        f = gaze(P[m], A[m], d / np.linalg.norm(d), front)
    s = np.cross(f, [0, 0, 1.0])
    long, wide = (np.ptp(np.quantile(P[m] @ e, (0.08, 0.92))) for e in (f, s))
    snout = long > 1.35 * wide                                    # Schnauze: laenger als breit, die Augen sitzen an der Seite
    h = 1.6 * float(np.sqrt(np.median(A)))                        # groesster Kreis im Umriss von vorn: Ohren, Fuehler und Hutspitzen zaehlen so nicht mit
    g = np.stack([P[m] @ s, P[m][:, 2]], 1)
    n = max(2, round(0.04 * size / h))                            # Rillen und Riemen (Brille, Helm) schliessen
    g0 = g.min(0) - (n + 2) * h
    I = np.zeros(((g.max(0) - g0) / h).astype(int) + n + 4, bool)
    I[tuple(((g - g0) / h).astype(int).T)] = True
    e = ndimage.distance_transform_edt(ndimage.binary_fill_holes(ndimage.binary_closing(I, iterations=n)))
    at = np.unravel_index(int(np.argmax(e + 0.35 * np.arange(e.shape[1]) * (e > 0.7 * e.max()))), e.shape)      # Kopf ueber der Brust: lieber oben
    lab, _k = ndimage.label(e > 0.94 * e[at])
    big, sure = h * e[at], sure and np.pi * e[at] ** 2 > 0.3 * I.sum()      # ein Kopf ist rund: sonst lieber nachfragen
    q = g0 + h * (np.argwhere(lab == lab[at]).mean(0) + 0.5)
    b = P[m][:, 2].min(), np.ptp(P[m][:, 2])
    if not (head or name is None) and b[1] > 0.6 * size and q[1] < b[0] + 0.35 * b[1]:
        t = (name == 0) & (np.hypot(*(P - mean)[:, :2].T) < 0.24 * size)      # weites Kleid: das ist nicht der Kopf, der sitzt ganz oben
        z = P[t][:, 2].max(initial=lo[2]) - P[:, 2]
        x = t & (z < 0.14 * size)
        x &= np.hypot(*(P - (P[t & (z < 0.03 * size)] if x.any() else P).mean(0))[:, :2].T) < 0.1 * size
        if x.sum() > 60:
            q = guess_face(P, N, A, (), None, x)
            return None if q is None else (q[0], False)
    c = c + (q[0] - c @ s) * s + np.array([0, 0, q[1] - c[2]])
    k = m & (np.hypot((P - c) @ s, P[:, 2] - c[2]) < 1.15 * big)
    if k.sum() > 30:
        m = k
        sure = sure and np.ptp(np.quantile(P[m] @ f, (0.1, 0.9))) > 0.9 * big      # ein Fluegel ist flach
        c = c + f * float(((P[m] - c) @ f * A[m]).sum() / A[m].sum())
        long, wide = (np.ptp(np.quantile(P[m] @ e, (0.08, 0.92))) for e in (f, s))      # ohne Ohren und Zoepfe
        snout = snout and long > 1.35 * wide
    Q, w = P[m] - c, A[m]
    see = N[m] @ f > 0.1
    if see.sum() < 10:
        return None
    u, v = Q[see] @ s, Q[see][:, 2]
    r = float(np.sqrt((w[see] * (N[m][see] @ f)).sum() / np.pi))  # so gross wie der Kopf von vorn
    side = float(np.sqrt((w * np.abs(N[m] @ s)).sum() / 2 / np.pi))
    mid = (np.abs(u) < 0.45 * r) & (np.abs(v) < 0.45 * r)
    if mid.sum() < 3:
        mid = np.hypot(u, v) <= np.quantile(np.hypot(u, v), 0.1)
    x = P[m][see][mid]
    sure = sure and r < 0.37 * size
    c, r = c + f * float(np.quantile((x - c) @ f, 0.85)), max(1.3 * side, 0.8 * long) if snout else 0.95 * min(r, 1.1 * big)
    while snout and whole is not None and A[whole & in_face(P, N, [(c, f, r, -0.5)])].sum() > MUG * A[whole].sum():      # langer Hals am Kopf: der gehoert nicht zum Gesicht
        r *= 0.95
    return (c, f, r, -0.5 if snout else 0.05), bool(sure)


UPS = (((1, 0, 0), (0, 0, -1), (0, 1, 0)), ((1, 0, 0), (0, 0, 1), (0, -1, 0)), ((0, 1, 0), (0, 0, -1), (-1, 0, 0)), ((0, -1, 0), (0, 0, -1), (1, 0, 0)))


def stands(P, A):
    """Wie sicher steht die Figur so (z oben)? Abstand des Schwerpunkts vom Rand der Standflaeche, geteilt durch die Groesse; negativ: sie kippt um"""
    from scipy.spatial import ConvexHull, QhullError
    size = float(np.ptp(P, axis=0).max())
    try:
        h = ConvexHull(P[P[:, 2] < P[:, 2].min() + 0.04 * size][:, :2])
    except (QhullError, ValueError):
        return -1.0
    return float(-(h.equations[:, :2] @ ((P * A[:, None]).sum(0)[:2] / A.sum()) + h.equations[:, 2]).max() / size)


def find_face(P, N, A, parts, lab=None):
    """Wie guess_face, auch fuer liegend gespeicherte Figuren (viele Programme nehmen y als oben): dann jede aufrechte Haltung versuchen"""
    R = np.array(UPS[0], float)
    if stands(P, A) < 0 and stands(P @ R.T, A) > 0.05:             # kippt so um, steht mit y oben aber sicher: liegend gespeichert
        q = guess_face(P @ R.T, N @ R.T, A, parts, lab)
        if q is not None:
            return (R.T @ q[0][0], R.T @ q[0][1], *q[0][2:]), q[1]
    r = guess_face(P, N, A, parts, lab)
    e = np.ptp(P, axis=0)
    if r is not None and r[1] or e[2] > 0.8 * e.max():
        return r
    for R in np.array(UPS, float):
        if np.abs(R[2]) @ e > 0.8 * e.max():
            q = guess_face(P @ R.T, N @ R.T, A, parts, lab)
            if q is not None:
                (c, f, a, m), ok = q
                q = (R.T @ c, R.T @ f, a, m), ok
                if ok or R[2][1] > 0:                             # y als oben ist ueblich: gilt auch ohne Gewissheit
                    return q
                r = r or q
    return r
