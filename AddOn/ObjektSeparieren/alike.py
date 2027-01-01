# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Alle gleichen Stellen (seit 0.192.0): Ist EINE Stelle markiert, zum Beispiel eine rote Scheibe, findet dies alle anderen in derselben Farbe.

Zuerst entscheidet die Farbe, welche Flecken infrage kommen: Jede Farbe der Figur gehoert entweder eher zum Markierten oder eher zum Rest (Haeufigkeit in
beiden, Schatten zaehlt wenig). Den genauen Rand legt dann die Form fest, mit denselben Falten und Kanten wie beim Magischen Pinsel (magic.py): ein
kleinster Schnitt zwischen beiden Farben. Was keinen belegten Rand hat (verlaufene Farbe auf dem Rahmen), bleibt aus. Eine zweite Runde lernt die Farben
aus allen sicher gefundenen Stellen dazu: Dunklere Scheiben, deren Ton in der markierten nicht vorkommt, werden erst so ganz."""
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from hc import bigmesh, kerne

from . import magic, seams

LEAST, SLIM = 4.0, 0.4        # mm2, mm: kleinere und schmalere Flecken lassen sich weder drucken noch einsetzen
BIN = 4.0                     # Kantenlaenge eines Farbfachs
SURE = 4.0                    # so viel Mal haeufiger als im Rest: dann gehoert eine Farbe sicher dazu
PURE, EDGE = 0.55, 0.28       # so viel der gefundenen Stelle hat die Farbe; so deutlich ist ihr Rand im Mittel mindestens
FLAT = 0.35                   # so flach ist sie mindestens im Vergleich zur markierten (1 = eben, 0 = rundherum geschlossen, zum Beispiel ein duenner Stab)
PULL = 0.5, 1.0, 2.0          # wie stark die Farbe gegen den Rand zaehlt (2: ein Fleck ohne Falte ringsum zaehlt erst ab dem Pinselhalbmesser). Wenig laesst
                              # kleine Flecken aus, viel schneidet an dunklen Schatten ab: Es gilt je Stelle der Rand, der am besten belegt ist
MOST = 60000                  # so viele Knoten hat ein Ausschnitt hoechstens
NEXT = 0.1                    # grenzt so viel vom Rand an eine schon gefundene Stelle, ist es nur die eingefaerbte Wand daneben
RARE = 0.5                    # so viel der Farbe liegt auf den gefundenen Stellen, dann ist sie selten genug (rote Scheiben), sonst (Messing ueberall) zaehlt:
ALIKE = 2.5, 1.5              # hoechstens so viel Mal groesser oder kleiner und so viel Mal breiter oder schmaler als eine der markierten Stellen
SAFE = 0.45                   # ab dieser Note (Beleg des Randes weniger der Anteil ohne Beleg) ist eine Stelle sicher: Aus ihr lernt die zweite Runde


def shade(rgb, grey):
    """Farbe fast ohne Schatten: Buntheit im Verhaeltnis zur Helligkeit; die Helligkeit selbst zaehlt nur bei grauen Stellen viel"""
    X = seams.lab(rgb)
    k = 50.0 / (np.maximum(X[:, 0], 0.0) + 20.0)
    return np.stack([(0.7 if grey else 0.25) * X[:, 0], X[:, 1] * k, X[:, 2] * k], 1)


def same_color(rgb, ar, on, rim):
    """Wie sehr hat jedes Dreieck die Farbe der Auswahl? -> -1 (sicher nicht) bis 1 (sicher), um 0: sagt nichts (dunkle Schatten, seltene Farben).
    rgb (n, 3) von 0 bis 1, ar = Flaeche, on = Auswahl, rim = ihre Umgebung"""
    q = np.minimum((np.asarray(rgb) * 64.0).astype(np.int32), 63)
    code = q[:, 0] * 4096 + q[:, 1] * 64 + q[:, 2]
    W = [np.bincount(code[m], weights=ar[m], minlength=262144) for m in (on, rim & ~on, ~on)]
    use = np.flatnonzero(W[0] + W[2])
    c = (np.stack([use // 4096, use // 64 % 64, use % 64], 1) + 0.5) / 64.0
    W = [w[use] for w in W]
    X = shade(c, False)
    grey = float(np.average(np.hypot(X[:, 1], X[:, 2]), weights=W[0])) < 15.0
    X = shade(c, grey)
    k = np.rint((X - X.min(0)) / BIN).astype(np.int64) + 1
    n = k.max(0) + 2
    k = (k[:, 0] * n[1] + k[:, 1]) * n[2] + k[:, 2]

    def dense(w):
        return ndi.gaussian_filter(np.bincount(k, weights=w, minlength=int(n.prod())).reshape(n), 1.0, mode='constant').ravel()[k] / max(float(w.sum()), 1e-12)
    a, like = dense(W[0]), np.zeros(len(use), bool)
    for _ in range(5):                                            # der Rest ohne das, was schon dazuzaehlt
        b = np.maximum(dense(W[1] * ~like), dense(W[2] * ~like))
        new = (a > b) & (a > 0.01 * a.max())
        if (new == like).all():
            break
        like = new
    few = 0.02 * a.max()                                          # Farben, die es hier wie dort kaum gibt, sagen nichts
    t = np.zeros(262144, np.float32)
    t[use] = np.clip(np.log((a + few) / (b + few)) / np.log(SURE), -1.0, 1.0)
    return t[code]


def calm(F, ar, f, n, turns, least=0.5):
    """Einzelne falsche Dreiecke verschwinden: bool je Dreieck, ueber die Nachbarn gemittelt"""
    w = np.maximum(bigmesh.tri_sum(F, ar, n), 1e-30)
    x = f.astype(np.float64)
    for _ in range(turns):
        x = (bigmesh.tri_sum(F, ar * x, n) / w)[F].mean(1)
    return x > least


class Cells:
    """Ausschnitte eines grossen Netzes schnell finden: Dreiecke nach Wuerfeln sortiert"""
    def __init__(self, V, F, size):
        self.V, self.F, self.size = V, F, size
        self.lo = V.min(0)
        c = ((V[F[:, 0]] - self.lo) / size).astype(np.int64)
        self.n = c.max(0) + 1
        c = (c[:, 0] * self.n[1] + c[:, 1]) * self.n[2] + c[:, 2]
        self.order = np.argsort(c, kind='stable')
        self.at = np.searchsorted(c[self.order], np.arange(int(self.n.prod()) + 1))

    def near(self, lo, hi):
        """Alle Dreiecke, die ganz in lo..hi liegen (und ein paar mehr), aufsteigend"""
        a = np.clip(((lo - self.lo) / self.size).astype(np.int64), 0, self.n - 1)
        b = np.clip(((hi - self.lo) / self.size).astype(np.int64), 0, self.n - 1)
        L = []
        for x in range(a[0], b[0] + 1):
            for y in range(a[1], b[1] + 1):
                k = (x * self.n[1] + y) * self.n[2]
                L.append(self.order[self.at[k + a[2]]:self.at[k + b[2] + 1]])
        return np.sort(np.concatenate(L))


class Fill(magic.Find):
    """Wie die Suche des Magischen Pinsels, nur sagt hier die Farbe, was dazugehoert: je Zug (PULL) ein kleinster Schnitt zwischen beiden Farben,
    der am liebsten in Falten und Kanten laeuft. parts = [(bool je Punkt des Ausschnitts, Beleg des Randes, Note)], je Stelle meist mehrere Fassungen"""
    def __init__(self, V, F, at, r, like, off, kind='auto', side=0):
        """at = Punkte ueberall auf dem Flecken, r = Pinselhalbmesser, like = Farbe je Dreieck (same_color), off = Dreiecke, die schon markiert sind,
        side = Art des Randes (border)"""
        self.r, self.at, self.out, self.kind = r, at, at[:0], kind
        self.p = p = magic.Patch(V, F, at, 3.5 * r)
        self.e = p.edges(r, kind, side=side)
        self.net = net = magic.Net(p, self.e, MOST)
        own = np.where(off[p.fi], -1.0, like[p.fi])
        pull = np.bincount(p.T.ravel(), weights=np.repeat(own * p.ar / 3.0, 3), minlength=p.n)
        pull = np.bincount(net.lb, weights=pull, minlength=net.n) / r
        no = np.zeros(p.n, bool)
        no[p.T[off[p.fi]]] = True
        snk = net.rim | (np.bincount(net.lb, weights=no, minlength=net.n) > 0)
        self.parts = []
        for w in PULL:
            m = net.cut(np.zeros(net.n, bool), snk, w * pull)
            cc = self._parts(m)
            for k in np.unique(cc[m]):
                q = m & (cc == k)
                c = q[net.a] != q[net.b]
                l, e = net.l[c], net.e[c]
                if l.sum() and l[net.rim[net.a[c]] | net.rim[net.b[c]]].sum() < 0.02 * l.sum() \
                        and l[snk[net.a[c]] | snk[net.b[c]]].sum() < NEXT * l.sum():      # sonst laeuft sie aus dem Ausschnitt: ein Nachbar sieht sie ganz
                    edge = float((l * e).sum() / l.sum())
                    self.parts.append((q[net.lb], edge, edge - float(l[e < 0.2].sum() / l.sum())))


def border(V, F, on, r, kind='auto'):
    """Liegt der Rand der Auswahl in Falten (1, zum Beispiel eine Scheibe im Rahmen), auf Kanten (-1) oder beides (0)?"""
    at = sparse(V[F[on, 0]], 0.7 * r)
    p = magic.Patch(V, F, at, 2.0 * r)
    e = p.edges(r, kind)
    m = bigmesh.tri_sum(p.T, on[p.fi].astype(float), p.n) > 0.5 * bigmesh.tri_sum(p.T, np.ones(len(p.T)), p.n)
    a, b = p.E[:, 0], p.E[:, 1]
    c = m[a] != m[b]
    w, h = p.dl[c] * (e[a[c]] + e[b[c]]), p.h[a[c]] + p.h[b[c]]
    s = float(w[h > 0].sum()) / max(float(w.sum()), 1e-30)
    return 1 if s > 0.85 else -1 if s < 0.15 else 0


def flat(V, T):
    """Wie eben ist diese Flaeche? 1 = eben, 0 = rundherum geschlossen"""
    N = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    return float(np.linalg.norm(N.sum(0)) / max(np.linalg.norm(N, axis=1).sum(), 1e-30))


def spots(V, F, ar, like, f, r, scale):
    """Flecken f (bool je Dreieck, grosszuegig) mit genug Farbe like -> [Punkte ueberall darauf], groesste zuerst"""
    i = np.flatnonzero(f)
    if not len(i):
        return []
    u, c = np.unique(bigmesh.tri_comps(F[i], len(V))[1][F[i, 0]], return_inverse=True)
    area = np.bincount(c, weights=ar[i] * like[i]) * scale ** 2
    o = np.argsort(c, kind='stable')
    i, at = i[o], np.searchsorted(c[o], np.arange(len(u) + 1))
    out = []
    for j in np.argsort(-area, kind='stable'):
        if area[j] < LEAST:
            break
        out.append(V[F[i[at[j]:at[j + 1]], 0]])
    return out


def sparse(P, gap):
    """Punkte ausduennen: je Wuerfel der Kantenlaenge gap einer"""
    k = np.floor((P - P.min(0)) / gap).astype(np.int64)
    n = k.max(0) + 1
    return P[np.unique((k[:, 0] * n[1] + k[:, 1]) * n[2] + k[:, 2], return_index=True)[1]]


def forms(V, T, lb):
    """Groesse und Breite der Auswahlen T (Dreiecke) mit den Nummern lb -> {Nummer: (Flaeche, groesster Abstand vom Rand / Wurzel der Flaeche)}"""
    out, A = {}, 0.5 * np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
    o = np.argsort(lb, kind='stable')
    u, at = np.unique(lb[o], return_index=True)
    for k, i in zip(u, np.split(o, at[1:])):
        e = np.sort(T[i][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), 1)
        e, c = np.unique(e[:, 0] * len(V) + e[:, 1], return_counts=True)
        e = e[c == 1]
        a = float(A[i].sum())
        P = 0.5 * (V[e // len(V)] + V[e % len(V)])
        out[int(k)] = a, float(cKDTree(P).query(V[np.unique(T[i])])[0].max()) / max(a, 1e-30) ** 0.5 if len(e) else 0.0
    return out


def inner(p, m, r):
    """-> (Punkte tief im Inneren der Stelle m, wie ein Strich hindurch; groesste Tiefe)"""
    E, (i,) = p.E, np.nonzero(m)
    c = m[E[:, 0]] != m[E[:, 1]]
    if not c.any():
        return p.P[i[:1]], 0.0
    d = cKDTree(0.5 * (p.P[E[c, 0]] + p.P[E[c, 1]])).query(p.P[i])[0]
    P = p.P[i[np.argsort(-d, kind='stable')]]
    d = np.sort(d)[::-1]
    P, keep = P[d >= 0.55 * d[0]], [0]
    w = np.linalg.norm(P - P[0], axis=1)
    while len(keep) < 40 and w.max() > 0.8 * r:
        keep.append(int(np.argmax(w)))
        w = np.minimum(w, np.linalg.norm(P - P[keep[-1]], axis=1))
    return P[keep], float(d[0])


def find(V, F, ar, rgb, on, part, r, scale, kind='auto', tell=None):
    """Alle Stellen in der Farbe der Auswahl on (bool je Dreieck) auf den Dreiecken part; r = Pinselhalbmesser der Auswahl
    -> [(Strich durch die Stelle, Punkte, Rand je Punkt (> 0 innen), Beleg des Randes)]"""
    n, step = len(V), float(np.sqrt(np.median(ar[::max(1, len(ar) // 100000)]) * 2.3))
    va, grid, done = bigmesh.tri_sum(F, ar, n), Cells(V, F, 8.0 * r), []
    side, level = border(V, F, on, r, kind), FLAT * flat(V, F[on])
    sure, rim = on & part, _around(V, F, grid, [V[F[on]].reshape(-1, 3)], r)
    for turn in (0, 1):
        like = np.where(part, same_color(rgb, ar, sure, rim & part & ~sure), -1.0)
        off = sure | ~part
        f = calm(F, ar, like > 0, n, int(np.clip((0.12 * r / step) ** 2, 2, 12)), 0.3) & ~off
        new = _round(V, F, ar, like, off, spots(V, F, ar, like > 0, f, r, scale), grid, r, scale, kind, side, level, tell and (lambda i, m, t=turn: tell(t * m + i, 2 * m)))
        used, res = np.zeros(n, bool), []
        for q in sorted(done + new, key=lambda q: -q[4]):         # was im Ausschnitt eines Nachbarn auch zu sehen war, nur einmal: das mit dem besten Rand
            k = q[1][q[2] > 0]
            if va[k[used[k]]].sum() < 0.1 * va[k].sum():
                used[k] = True
                res.append(q)
        done = res
        best = [q for q in done if q[4] >= SAFE]
        if turn or not best:
            break
        m = np.zeros(n, bool)
        for q in best:
            m[q[1][q[2] > 0]] = True
        sure = sure | (bigmesh.tri_count(F, m) >= 2) & part
        rim |= _around(V, F, grid, [V[q[1][q[2] > 0]] for q in best], r)
    done = [q[:4] for q in sorted(done, key=lambda q: -float(va[q[1][q[2] > 0]].sum()))]
    lb = np.full(n, -1)
    for i, q in enumerate(done):
        lb[q[1][q[2] > 0]] = i
    t = bigmesh.tri_count(F, lb >= 0) >= 2
    if float(ar[(like > 0) & (t | on)].sum()) < RARE * float(ar[like > 0].sum()):      # die Farbe ist haeufig: dann muss auch die Form stimmen
        got = forms(V, F[t], lb[F[t]].max(1))
        own = [q for q in forms(V, F[on], bigmesh.tri_comps(F[on], n)[1][F[on, 0]]).values() if q[0] * scale ** 2 >= LEAST]
        done = [q for i, q in enumerate(done) if i in got and any(max(got[i][0], a) < ALIKE[0] * min(got[i][0], a) and max(got[i][1], b) < ALIKE[1] * min(got[i][1], b) for a, b in own)]
    return done


def _around(V, F, grid, L, r):
    """Dreiecke rund um die Punktmengen L (je Quader, 1.5 Pinselhalbmesser weiter) -> bool je Dreieck"""
    out = np.zeros(len(F), bool)
    for P in L:
        lo, hi = P.min(0) - 1.5 * r, P.max(0) + 1.5 * r
        t = grid.near(lo, hi)
        Q = V[F[t]]
        out[t[((Q > lo) & (Q < hi)).all((1, 2))]] = True
    return out


def _round(V, F, ar, like, off, L, grid, r, scale, kind, side, level, tell):
    """Eine Runde: Flecken L -> [(Strich, Punkte, Rand je Punkt, Beleg, Note)]"""
    n, good, out = len(V), like > 0, []

    def one(P):
        at = sparse(P, 0.7 * r)
        t = grid.near(at.min(0) - 5.0 * r, at.max(0) + 5.0 * r)
        u, G = bigmesh.compact(F[t], n)
        try:
            f, out = Fill(V[u], G, at, r, like[t], off[t], kind, side), []
        except (IndexError, KeyError, ValueError):                # Dreiecke viel groesser als der Pinsel: kein Ausschnitt, die anderen Stellen gehen weiter
            return []
        p, A, whole = f.p, ar[t][f.p.fi], np.zeros(f.p.n, bool)
        for m, edge, note in sorted(f.parts, key=lambda q: -q[2]):
            a = float(p.va[m].sum())
            if any(float(p.va[m & q[1]].sum()) > 0.1 * min(a, q[3]) for q in out):      # eine besser belegte Fassung gibt es schon
                continue
            k = bigmesh.tri_count(p.T, m) >= 2
            a = float(A[k].sum())
            Q, deep = inner(p, m, r)
            if edge < EDGE or note < 0.0 or a * scale ** 2 < LEAST or deep * scale < SLIM or float(A[k & good[t][p.fi]].sum()) < PURE * a \
                    or flat(V, F[t[p.fi[k]]]) < level:
                continue
            whole |= m
            out.append((Q, m, edge, float(p.va[m].sum()), note))
        if not out:
            return []
        f.at = np.concatenate([q[0] for q in out])
        x = f._line(whole)
        cc = bigmesh.mask_comps(p.E[:, 0], p.E[:, 1], x > 0)[1]
        res = []
        for Q, m, edge, _a, note in out:                          # jede Stelle fuer sich, damit man sie einzeln wegnehmen kann
            mine = np.isin(cc, np.unique(cc[m & (x > 0)])) & (x > 0)
            y = np.where((x > 0) & ~mine, -x, x)
            k = np.zeros(p.n, bool)
            k[p.E[mine[p.E].any(1)]] = True
            res.append((Q, u[p.ix[k]], y[k], edge, note))
        return res
    for i in range(0, len(L), 16):
        for x in kerne.map_ordered(one, L[i:i + 16]):
            out += x
        if tell:
            tell(min(i + 16, len(L)), len(L))
    return out
