# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Lokal verschneiden (seit 0.191.0): Ein Loch in einem riesigen Netz ändert nur einen Fleck. Bis 0.190.1 wurde für jedes Loch das GANZE
Netz neu aufgebaut (Lampe, 2.26 Mio. Dreiecke: 1.4 s Stillstand und 1.2 GB mehr Speicher). Spiele der 80er malten aus demselben Grund nur
die Stelle neu, an der sich etwas bewegt hatte.

So geht es, je Fleck (= Quader um das kleine Teil und alles, was es berührt):
  1. Die Dreiecke des großen Netzes, die den Quader berühren, sind der Fleck. Ihr Rand liegt ganz außerhalb des Quaders. Ein schräges,
     langes Loch bekommt einen Quader in seiner eigenen Richtung, sonst wäre fast das ganze Netz darin.
  2. manifold3d verschneidet nur geschlossene Körper. Darum bekommt der Fleck einen Deckel: Jede Randkante wandert vom Quader weg nach
     außen (kann ihn so nie treffen), weit draußen laufen alle in einer Spitze zusammen. Wo der Deckel liegt, ist gleichgültig, solange
     er den Quader nicht berührt - im Quader ist der Körper derselbe wie das große Netz, höchstens innen und außen sind vertauscht
     gezählt. Das berichtigt ein Quader um den Fleck herum (Umlaufzahl eines Punkts im großen Netz und im Fleck vergleichen).
  3. Verschneiden, Deckel wegwerfen, das Ergebnis an die Stelle des Flecks setzen. Die Punkte am Rand sind unverändert, Bit für Bit.
  4. Probe: Die Quersumme aller Randkanten vorher und nachher ist gleich - dann ist das neue Netz so geschlossen wie das alte.
Passt irgendetwas nicht (Netz offen, Fleck zu groß, Deckel findet keinen Weg), rechnet csg wie bisher mit dem ganzen Netz."""
import numpy as np

from . import bigmesh

AB = 60000                                 # Dreiecke: kleinere Netze sind auch ganz schnell verschnitten
ANTEIL = 0.35                              # höchstens so viel des großen Netzes darf der Fleck sein
FLECKE = 24                                # höchstens so viele einzelne Stellen
GERADE = 0.02                              # nimmt der gerade Quader mehr als diesen Anteil mit, lohnt sich die Suche nach einem schrägen
RAND = 1e-3                                # mm Abstand zwischen dem kleinen Teil und allem, was der Deckel tut
WEIT = 1000.0                              # so viele halbe Quader weit draußen liegt der Deckel
GENAU = 1e-4                               # mm³: so weit darf die Gegenrechnung danebenliegen (gemessen höchstens 4e-6)
# Von diesem Punkt im Quader aus wandert der Rand nach außen (Mitte = 0, Wand = 1). Krumm, weil Löcher oft genau auf einer Kante oder Ebene
# sitzen: von der Mitte aus lägen manche Deckelflächen dann flach in ihrer eigenen Kante, und manifold3d klappt an flächenlosen Dreiecken
# Kanten um.
SCHIEF = np.array([0.12342, -0.08713, 0.10571])


class _Ganz(Exception):
    """lokal geht es nicht, das ganze Netz verschneiden"""


def _haufen(K):
    """Quader (n, 6), die sich berühren, gehören zu einer Stelle -> Listen von Nummern"""
    offen, aus = list(range(len(K))), []
    while offen:
        h = [offen.pop(0)]
        q = K[h[0]].copy()
        while True:
            neu = [i for i in offen if (K[i, :3] <= q[3:] + 2 * RAND).all() and (q[:3] <= K[i, 3:] + 2 * RAND).all()]
            if not neu:
                break
            h += neu
            offen = [i for i in offen if i not in neu]
            q[:3], q[3:] = np.minimum(q[:3], K[neu, :3].min(0)), np.maximum(q[3:], K[neu, 3:].max(0))
        aus.append((sorted(h), q))
    return aus


def _achsen(X):
    """Kleinster Quader um die Dreiecke X (n, 3, 3) unter einigen naheliegenden Richtungen -> (Achsen als Zeilen oder None = gerade, lo, hi)"""
    P = X.reshape(-1, 3)
    Y = P - P.mean(0)
    D = [np.eye(3), np.linalg.eigh(Y.T @ Y)[1].T]        # gerade; längs der größten Ausdehnung
    n = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
    nn = np.einsum('ij,ij->i', n, n)
    for i in np.argsort(-nn, kind='stable')[:12]:        # längs der größten Flächen
        e = X[i] - X[i][[1, 2, 0]]
        e = e[np.argmax(np.einsum('ij,ij->i', e, e))]
        if nn[i] > 0:
            q = np.array([n[i], e, np.cross(n[i], e)])
            D.append(q / np.linalg.norm(q, axis=1)[:, None])
    aus, bestes = None, np.inf
    for k, d in enumerate(D):
        U = P @ d.T
        lo, hi = U.min(0), U.max(0)
        v = float(np.prod(hi - lo + 0.01))
        if v < (0.7 if aus is not None and aus[0] is None else 0.999) * bestes:
            aus, bestes = (d * [[1.0], [1.0], [np.linalg.det(d)]] if k else None, lo, hi), v
    if aus[0] is not None:                               # gespiegelte Achse: ihre Grenzen neu
        U = P @ aus[0].T
        aus = aus[0], U.min(0), U.max(0)
    return aus


def _abstand(a, b, c):
    """kleinster Abstand der Dreiecke (a, b, c) vom Ursprung, je Dreieck"""
    def strecke(p, q):
        d = q - p
        t = np.clip(-np.einsum('ij,ij->i', p, d) / np.maximum(np.einsum('ij,ij->i', d, d), 1e-300), 0.0, 1.0)
        return np.linalg.norm(p + t[:, None] * d, axis=1)
    r = np.minimum(np.minimum(strecke(a, b), strecke(b, c)), strecke(c, a))
    n = np.cross(b - a, c - a)
    nn = np.maximum(np.einsum('ij,ij->i', n, n), 1e-300)
    h = np.einsum('ij,ij->i', a, n)
    f = n * (h / nn)[:, None]                            # Lotfußpunkt des Ursprungs
    innen = np.ones(len(a), dtype=bool)
    for p, q in ((a, b), (b, c), (c, a)):
        innen &= np.einsum('ij,ij->i', np.cross(q - p, f - p), n) >= 0
    return np.where(innen, np.minimum(r, np.abs(h) / np.sqrt(nn)), r)


def _spitzen():
    """Richtungen für die Spitze des Deckels, die einfachen zuerst"""
    yield from ([0, 0, 1], [0, 0, -1], [0, 1, 0], [0, -1, 0], [1, 0, 0], [-1, 0, 0])
    r = np.random.default_rng(1)
    for _i in range(40):
        yield r.normal(size=3)


def _deckel(V, von, nach, mitte, halb, D):
    """Deckel für die offenen Kanten von -> nach (Nummern in V) -> (neue Punkte, Dreiecke; neue Punkte zählen ab len(V))"""
    wer, k = np.unique(np.concatenate((von, nach)), return_inverse=True)
    a, b = k[:len(von)], k[len(von):]
    N = (V[wer] @ D.T - mitte) / halb                    # im Maßstab des Quaders: er reicht von -1 bis 1
    if not (np.abs(N).max(1) >= 1.0).all():
        raise _Ganz('Rand im Quader')
    N -= SCHIEF                                          # nicht genau von der Mitte aus, siehe SCHIEF
    l_ = np.linalg.norm(N, axis=1)
    W = N * (np.maximum(WEIT, 2.0 * l_) / l_)[:, None]   # jeder Randpunkt wandert auf seinem Strahl nach außen
    weit = np.linalg.norm(W, axis=1).max()
    for s in _spitzen():
        z = np.asarray(s, dtype=np.float64)
        z *= weit / np.linalg.norm(z)
        if _abstand(W[a], W[b], np.broadcast_to(z, W[a].shape)).min() > 4.0:
            break
    else:
        raise _Ganz('keine Spitze')
    n0 = len(V)
    fa, fb, sp = n0 + a, n0 + b, np.full(len(a), n0 + len(W))
    T = np.concatenate((np.c_[von, nach, fb], np.c_[von, fb, fa], np.c_[fa, fb, sp]))
    return ((np.vstack((W, z)) + SCHIEF) * halb + mitte) @ D, T


_WUERFEL = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5],
                     [3, 7, 5]])
_ECKEN = np.array([[(i & 1) * 2 - 1, (i >> 1 & 1) * 2 - 1, (i >> 2 & 1) * 2 - 1] for i in range(8)], dtype=np.float64) * 2.0


def _koerper(P, c, A, lo, hi, D, fein):
    """Fleck P (n, 3, 3) mit Farben c -> (geschlossener Körper, der im Quader lo..hi (längs der Achsen D) wie das große Netz A aussieht,
    Nummer des Deckels). fein = Punkte zum Zählen, wie oft das Netz sie umschließt"""
    import manifold3d as mf
    from . import csg
    R = bigmesh.R
    mitte, halb = (lo + hi) / 2, (hi - lo) / 2
    if len(P):
        bits = np.ascontiguousarray(P.reshape(-1, 3) + 0.0).view(np.int64)
        first, inv = bigmesh.uniq_rows(bits)
        V, T = P.reshape(-1, 3)[first], inv.reshape(-1, 3)
        # offene Kanten: vorwärts und rückwärts gegeneinander aufrechnen
        a, b = T.ravel(), T[:, [1, 2, 0]].ravel()
        n = len(V)
        _u, e1, k = bigmesh.uniq(np.minimum(a, b) * n + np.maximum(a, b))
        d = np.rint(np.bincount(k, np.sign(b - a), len(e1))).astype(np.int64)
        da = np.nonzero(d)[0]
        kl, gr = np.minimum(a, b)[e1[da]], np.maximum(a, b)[e1[da]]
        vor = d[da] > 0                                  # im Fleck läuft sie kl -> gr, der Deckel braucht sie rückwärts
        von, nach = np.where(vor, gr, kl), np.where(vor, kl, gr)
        von, nach = np.repeat(von, np.abs(d[da])), np.repeat(nach, np.abs(d[da]))
    else:
        V, T, von = np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), []
    VD, TD = _deckel(V, von, nach, mitte, halb, D) if len(von) else (np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
    X, TX = np.vstack((V, VD)), np.vstack((T, TD))
    for q in fein:                                       # ein Punkt, der auf keiner Fläche liegt
        w = R.umlauf(A.reshape(-1, 3), tuple(q)), (R.umlauf(X[TX].reshape(-1, 3), tuple(q)) if len(TX) else 0.0)
        if max(abs(x - round(x)) for x in w) < 1e-4:
            break
    else:
        raise _Ganz('Netz offen')
    fehlt = round(w[0]) - round(w[1])
    if abs(fehlt) > 8:
        raise _Ganz('Umlauf %d' % fehlt)
    for _i in range(abs(fehlt)):
        TX = np.vstack((TX, (_WUERFEL if fehlt > 0 else _WUERFEL[:, ::-1]) + len(X)))
        X = np.vstack((X, (_ECKEN * halb + mitte) @ D))
    if not len(TX):
        return None, 0
    # je Punkt und Farbe ein Eintrag; wo sich Farben treffen, sagt "merge", dass es derselbe Ort ist
    f = np.concatenate((c, np.zeros(len(TX) - len(T), dtype=np.int64)))
    erste = np.zeros(len(X), dtype=np.int64)
    erste[T.ravel()] = np.repeat(c, 3)
    fe = np.repeat(f, 3)
    fe[3 * len(T):] = erste[TX[len(T):].ravel()]         # die Farbe des Deckels sieht niemand
    e = TX.ravel()
    anders = np.nonzero(fe != erste[e])[0]
    von_, nach_ = np.zeros(0, dtype=np.uint64), np.zeros(0, dtype=np.uint64)
    if len(anders):
        m = int(fe.max()) + 1
        paar, nr = np.unique(e[anders] * m + fe[anders], return_inverse=True)
        e = e.copy()
        e[anders] = len(X) + nr
        von_, nach_ = np.arange(len(X), len(X) + len(paar), dtype=np.uint64), (paar // m).astype(np.uint64)
        X, erste = np.vstack((X, X[paar // m])), np.concatenate((erste, paar % m))
    nr = mf.Manifold.reserve_ids(2)
    K = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(np.c_[X, erste.astype(np.float64)]),
                              tri_verts=np.ascontiguousarray(e.reshape(-1, 3).astype(np.uint64)), merge_from_vert=von_, merge_to_vert=nach_,
                              run_index=np.array([0, 3 * len(T), 3 * len(TX)], dtype=np.uint64),
                              run_original_id=np.array([nr, nr + 1], dtype=np.uint32), **csg._farbkanten(f)))
    if K.status() != mf.Error.NoError:
        raise _Ganz('Fleck: %s' % K.status())
    return K, nr + 1


def _raum(X, o):
    """Rauminhalt unter den Dreiecken X, von o aus (zwei Flächen mit demselben Rand: der Unterschied ist der Raum dazwischen)"""
    return float(np.einsum('ij,ij->', X[:, 0] - o, np.cross(X[:, 1] - o, X[:, 2] - o))) / 6.0


def _stelle(P, c, A, lo, hi, D, plus, minus):
    """Den Fleck verschneiden -> (Dreiecke (k, 3, 3), Farben (k,))"""
    from . import csg
    import manifold3d as mf
    R = bigmesh.R
    r = np.random.default_rng(3)                         # Punkte mitten in einem der kleinen Teile (dort hat noch keine andere Stelle geschnitten)
    E = (plus + minus)[0][0].reshape(-1, 3)
    fein = [r.dirichlet(np.ones(8)) @ E[r.integers(0, len(E), 8)] for _i in range(6)]
    K, weg = _koerper(P, c, A, lo - RAND, hi + RAND, D, fein)
    def bau(L):
        ms = [csg.manifold_from_arrays(B, cb, repair=True) for B, cb in L]
        if any(m is None for m in ms):
            raise _Ganz('kleines Teil offen')
        return ms
    def eins(L):
        return mf.Manifold.batch_boolean(L, mf.OpType.Add) if len(L) > 1 else L[0] if L else None
    S, H = bau(plus), eins(bau(minus))
    M = eins(([K] if K is not None else []) + S)
    if M is None:
        return np.zeros((0, 3, 3)), np.zeros(0, dtype=np.int64)
    if H is not None:
        M = M - H
    m = M.to_mesh64()
    if M.status() != mf.Error.NoError:
        raise _Ganz('Ergebnis: %s' % M.status())
    T, vp = np.asarray(m.tri_verts).astype(np.int64), np.asarray(m.vert_properties)
    gut = np.ones(len(T), dtype=bool)
    ri = np.asarray(m.run_index).astype(np.int64) // 3
    for i, nr in enumerate(np.asarray(m.run_original_id).tolist()):
        if K is not None and nr == weg:
            gut[ri[i]:ri[i + 1]] = False
    T = T[gut]
    N = vp[:, :3][T]
    if R.kantensumme(np.ascontiguousarray(N.reshape(-1, 3))) != R.kantensumme(P.reshape(-1, 3)):
        raise _Ganz('Rand verändert')
    if K is not None:                                    # Gegenrechnung: was dazukommt und was wegfällt, einzeln verschnitten
        dazu = eins(S)
        soll = 0.0
        if dazu is not None:
            soll += (dazu - K if H is None else dazu - K - H).volume()
        if H is not None:
            soll -= (K ^ H).volume()
        global PROBE
        PROBE = abs(_raum(N, fein[0]) - _raum(P, fein[0]) - soll)
        if PROBE > GENAU * max(1.0, abs(soll) * 0.01):
            raise _Ganz('Rauminhalt %.1e mm³ daneben' % PROBE)
    return N, np.rint(vp[T[:, 0], 3]).astype(np.int64)


def netz(solids, holes):
    """Wie csg.netz_evaluate -> (Punkte (3 M, 3) float32, Nummern (M, 3) uint32, Farbindex je Dreieck) oder None (ganz rechnen).
    solids/holes = [(Dreiecke (T, 3, 3) float64, Farbnummer je Dreieck), ...]"""
    try:
        return _netz(solids, holes)
    except _Ganz as ex:
        global GRUND
        GRUND = str(ex)
        return None


GRUND, PROBE = '', 0.0                     # warum es zuletzt nicht lokal ging; Ergebnis der letzten Gegenrechnung (Fehlersuche, Tests)


def _netz(solids, holes):
    R = bigmesh.R
    if not solids or not hasattr(R, 'ersetzt'):
        raise _Ganz('kein großer Körper')
    g = max(range(len(solids)), key=lambda i: len(solids[i][0]))
    A, ci = solids[g]
    klein = [(B, cb, True) for i, (B, cb) in enumerate(solids) if i != g] + [(B, cb, False) for B, cb in holes]
    if len(A) < AB or not klein or sum(len(k[0]) for k in klein) > ANTEIL * len(A):
        raise _Ganz('kein großer Körper mit kleinen Teilen')
    st = _haufen(np.array([np.r_[B.min((0, 1)), B.max((0, 1))] for B, _c, _p in klein]))
    if len(st) > FLECKE:
        raise _Ganz('zu viele Stellen')
    A = np.ascontiguousarray(A, dtype=np.float64)
    E = A.reshape(-1, 3)
    ci = np.asarray(ci, dtype=np.int64)
    if R.kantensumme(E) != (0, 0):
        raise _Ganz('Netz offen')
    from . import biti
    if biti.kern('netz_masse')(ecken=A, lage=np.eye(3, 4)).raum <= 0:
        raise _Ganz('Netz verkehrt herum')
    weg, neu = np.zeros(0, dtype=np.int64), (np.zeros((0, 3, 3)), np.zeros(0, dtype=np.int64))
    for h, q in st:
        D, lo, hi = None, q[:3], q[3:]
        i = R.im_quader(E, tuple(lo - 2 * RAND), tuple(hi + 2 * RAND))
        if len(i) > GERADE * len(A):
            D, lo, hi = _achsen(np.concatenate([klein[k][0] for k in h]))
            if D is not None:
                i = R.im_quader(E, tuple(lo - 2 * RAND), tuple(hi + 2 * RAND), D.tolist())
        i = i[~np.isin(i, weg)] if len(weg) else i
        if len(i) + len(weg) > ANTEIL * len(A):
            raise _Ganz('Fleck zu groß')
        j = R.im_quader(np.ascontiguousarray(neu[0].reshape(-1, 3)), tuple(lo - 2 * RAND), tuple(hi + 2 * RAND),
                        None if D is None else D.tolist())                             # was eine Stelle davor schon neu gemacht hat
        rest = np.ones(len(neu[0]), dtype=bool)
        rest[j] = False
        N, cn = _stelle(np.concatenate((A[i], neu[0][j])), np.concatenate((ci[i], neu[1][j])), A, lo, hi, np.eye(3) if D is None else D,
                        [klein[k][:2] for k in h if klein[k][2]], [klein[k][:2] for k in h if not klein[k][2]])
        weg = np.union1d(weg, i)
        neu = np.concatenate((neu[0][rest], N)), np.concatenate((neu[1][rest], cn))
    V = R.ersetzt(E, weg, np.ascontiguousarray(neu[0].reshape(-1, 3)))
    return V, np.arange(len(V), dtype=np.uint32).reshape(-1, 3), np.concatenate((np.delete(ci, weg) if len(weg) else ci, neu[1]))
