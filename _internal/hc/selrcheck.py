# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Guetepruefung des selektiven Glaettens (seit 0.168.0): kein Ergebnis wird uebernommen, ohne dass es hier besteht.

Verglichen wird das scharfe Netz T0 mit dem Ergebnis T1 an den GEWAEHLTEN Kanten (Endpunkte, beide Flaechenrichtungen, aussen /
innen, Radius, Schritte). Bekannt ist, wie die Rundung quer zur Kante aussehen muss (Kreisbogen, der beide Flaechen beruehrt; Fase:
gerade Linie). Gemessen wird:
  zu      das Netz ist geschlossen
  teile   Zahl der Einzelkoerper (vorher, nachher)
  soll    Anteil der gewaehlten Kantenlaenge, an dem die Flaeche auf dem Sollbogen liegt
  scharf  Anteil der gewaehlten Kantenlaenge, an dem die Kante noch steht (nichts passiert)
  tief    groesster Fehler gegen den Sollbogen (x r)
  fern    groesste Abweichung vom Original ausserhalb des Bereichs, den die Rundung beruehren darf (mm)
  stelle  Laenge der Stuecke, die sichtbar neben dem Sollbogen liegen (mm)
  ueber   so weit steht eine Hohlkehle ueber ihre Wand hinaus in die Luft (mm)
  luecke  Laenge winziger Luecken zwischen zwei gewaehlten Kanten, in denen die Kante nicht rund ist (mm)
  ecke    Laenge scharfer Stuecke an einer Ecke, deren Kanten alle gerundet sind (mm)
  neu     Laenge neuer Knicke (> 35 Grad), die weder auf einer alten Kante noch am Ende der Kette liegen (mm)
  falten  Laenge umgeschlagener Flaechen (> 150 Grad), die es im Original nicht gab (mm)"""
import math

import numpy as np

SPLIT = 0.02              # mm: duennere Dreiecke sieht man nicht, ihre Richtung ist Zufall - ueber sie hinweg wird gemessen
KINK = 35.0


def tri_array(polys):
    return np.asarray([(p.v[0], p.v[i], p.v[i + 1]) for p in polys for i in range(1, len(p.v) - 1)], dtype=np.float64).reshape(-1, 3, 3)


def edge_list(edges, chosen, bogen=None):
    """gewaehlte Kanten -> [(C0, C1, n1, n2, konvex, r, Schritte, Bogen)]
    bogen: {Kante: (7 Punkte auf dem Sollbogen in Kantenmitte, Weg von der Kante bis zum Bogenende, ersetztes Stueck des Umrisses)}, wo die
    Nachbarwaende krumm oder kurz sind (planefillet._saeule); sonst gilt der Bogen zwischen zwei ebenen Flaechen."""
    return [(edges[j]['C0'], edges[j]['C1'], edges[j]['n1'], edges[j]['n2'], bool(edges[j].get('convex', True)), float(v[0]), int(v[1]),
             (bogen or {}).get(j)) for j, v in chosen.items() if j < len(edges)]


ECKE = 6.5                # so weit (x Radius) darf eine einzeln gerundete Ecke in die Kanten auslaufen


LUECKE = 0.2             # mm: so kurze Stuecke zwischen zwei gewaehlten Kanten waehlt niemand mit Absicht ab


def _unit(a):
    return a / np.maximum(np.sqrt((a * a).sum(-1)), 1e-30)[..., None]


def kinks(v, f, min_deg, hmin=SPLIT):
    """Knicke eines Netzes; ueber Splitter-Dreiecke (Hoehe < hmin) hinweg wird zwischen den ordentlichen Nachbarn gemessen.
    -> (Mitten (k,3), Winkel (k,), Laengen (k,), Richtungen (k,3)); jede Kante erscheint von beiden Seiten mit halber Laenge"""
    p = v[f]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    a2 = np.sqrt((n * n).sum(1))
    el = np.stack([np.sqrt(((p[:, (k + 1) % 3] - p[:, k]) ** 2).sum(1)) for k in range(3)], 1)
    sl = a2 / np.maximum(el.max(1), 1e-30) < hmin
    nu = n / np.maximum(a2, 1e-30)[:, None]
    nt = len(f)
    a, b = f.ravel(), f[:, [1, 2, 0]].ravel()
    key = np.minimum(a, b) * (len(v) + 1) + np.maximum(a, b)
    o = np.argsort(key, kind='stable')
    ks = key[o]
    st = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    two = st[np.diff(np.r_[st, len(ks)]) == 2]
    mate = np.full(3 * nt, -1, dtype=np.int64)
    mate[o[two]], mate[o[two + 1]] = o[two + 1], o[two]
    k, t = np.arange(3 * nt) % 3, np.arange(3 * nt) // 3
    e1, e2 = el[t, (k + 1) % 3], el[t, (k + 2) % 3]
    jump = 3 * t + np.where(e1 >= e2, (k + 1) % 3, (k + 2) % 3)      # im Splitter zur laengeren der beiden anderen Kanten
    src = np.flatnonzero(~sl[t])
    cur = mate[src]
    for _ in range(12):
        m = (cur >= 0) & sl[np.maximum(cur, 0) // 3]
        if not m.any():
            break
        cur[m] = mate[jump[cur[m]]]
    ok = (cur >= 0) & ~sl[np.maximum(cur, 0) // 3]
    src, cur = src[ok], cur[ok]
    ang = np.degrees(np.arccos(np.clip((nu[src // 3] * nu[cur // 3]).sum(1), -1.0, 1.0)))
    ln = el.ravel()[src]
    s = (ang >= min_deg) & (ln > 1e-9)
    A, B = v[a[src[s]]], v[b[src[s]]]
    return (A + B) / 2.0, ang[s], 0.5 * ln[s], _unit(B - A)


def _seg_voll(P, A, B):
    """Abstand jedes Punktes zur naechsten Strecke: jeder mit jeder (in Portionen, auf allen Kernen)"""
    out = np.full(len(P), np.inf)
    ab = B - A
    l2 = np.maximum((ab * ab).sum(1), 1e-30)
    step = max(1, int(3e5 / max(len(A), 1)))

    def teil(i):
        q = P[i:i + step]
        t = np.clip(((q[:, None, :] - A[None]) * ab[None]).sum(2) / l2[None], 0.0, 1.0)
        out[i:i + step] = np.sqrt(((q[:, None, :] - (A[None] + t[..., None] * ab[None])) ** 2).sum(2).min(1))
    from . import kerne
    kerne.map_ordered(teil, range(0, len(P), step))
    return out


def _seg_dist(P, A, B, extra=None, grenz=np.inf):
    """Abstand jedes Punktes P zur naechsten Strecke A-B. grenz: weiter entfernte Punkte duerfen als unendlich gelten (macht grosse
    Netze schnell). extra (je Strecke): stattdessen <= 0, wenn der Punkt innerhalb der Reichweite einer Strecke liegt."""
    P, A, B = np.asarray(P, dtype=np.float64), np.asarray(A, dtype=np.float64), np.asarray(B, dtype=np.float64)
    out = np.full(len(P), np.inf)
    if not len(A) or not len(P):
        return out
    if extra is not None:
        ex = np.asarray(extra, dtype=np.float64)
        st = np.ceil(np.log(np.maximum(ex, 1e-6)) / 0.04)   # Reichweiten in Stufen von 4 % (aufgerundet) zusammenfassen
        for k in np.unique(st):
            g = float(math.exp(0.04 * k))
            m = st == k
            offen = np.flatnonzero(out > 0)
            out[offen] = np.minimum(out[offen], _seg_dist(P[offen], A[m], B[m], None, g) - g)
        return out
    if len(P) * len(A) <= 400000 or not math.isfinite(grenz):
        return _seg_voll(P, A, B)
    # Strecken in kurze Stuecke teilen, die naechsten Stueckmitten suchen, dort genau rechnen
    from scipy.spatial import cKDTree
    d = B - A
    L = np.sqrt((d * d).sum(1))
    h = max(grenz / 40.0, float(L.sum()) / 50000.0, 1e-6)
    nk = np.maximum(1, np.ceil(L / h)).astype(np.int64)
    own = np.repeat(np.arange(len(A)), nk)
    k0 = np.arange(len(own)) - np.repeat(np.cumsum(nk) - nk, nk)
    C = A[own] + ((k0 + 0.5) / nk[own])[:, None] * d[own]
    K = min(16, len(own))
    dm, ii = cKDTree(C).query(P, k=K, distance_upper_bound=grenz + 0.5 * h + 1e-9, workers=-1)
    dm, ii = dm.reshape(len(P), K), ii.reshape(len(P), K)
    z = np.flatnonzero(np.isfinite(dm[:, 0]))
    if not len(z):
        return out
    dm, ii = dm[z], ii[z]
    o = own[np.minimum(ii, len(own) - 1)]
    a, e = A[o], d[o]
    w = P[z][:, None, :] - a
    t = np.clip((w * e).sum(2) / np.maximum((e * e).sum(2), 1e-30), 0.0, 1.0)
    q = np.sqrt(((w - t[..., None] * e) ** 2).sum(2))
    q = np.where(np.isfinite(dm), q, np.inf).min(1)
    out[z] = q
    unsicher = np.isfinite(dm[:, -1]) & (q > dm[:, -1] - 0.5 * h) & (K < len(own))
    if unsicher.any():
        out[z[unsicher]] = _seg_voll(P[z[unsicher]], A, B)
    return out


def _seg_all(P, A, B):
    """Abstaende (Punkte, Strecken) und die naechsten Punkte"""
    ab = B - A
    t = np.clip(((P[:, None, :] - A[None]) * ab[None]).sum(2) / np.maximum((ab * ab).sum(1), 1e-30)[None], 0.0, 1.0)
    C = A[None] + t[..., None] * ab[None]
    return np.sqrt(((P[:, None, :] - C) ** 2).sum(2)), C


def _grat(P, A, B, H, tol):
    """Liegt P gleich weit von zwei verschiedenen Stellen der gewaehlten Kanten? Dort laufen zwei Rundungen auf Gehrung zusammen.
    H = Winkelhalbierende der beiden Flaechen je Kante (verschiedene Stellen: weit auseinander oder anders gerichtet)"""
    out = np.zeros(len(P), dtype=bool)
    step = max(1, int(2e6 / max(len(A), 1)))
    for i in range(0, len(P), step):
        d, C = _seg_all(P[i:i + step], A, B)
        j = d.argmin(1)
        r = np.arange(len(d))
        d1 = d[r, j]
        fern = np.sqrt(((C - C[r, j][:, None, :]) ** 2).sum(2)) > 0.35 * d1[:, None] + 1e-6
        fern |= (H[j] @ H.T) < 0.9
        out[i:i + step] = (np.where(fern, d, np.inf).min(1) < d1 + tol) & (d1 > 1e-6)
    return out


def _strich(P, A, B, H, tol, ecke=None):
    """Liegt P auf dem Grat eines schmalen Strichs - gleich weit von zwei gewaehlten Kanten, deren Waende einander gegenueberliegen?
    Dort treffen sich die beiden Randrundungen, der Grat gehoert so (Strichende eines Buchstabens).
    ecke: Kanten einer Ecke - ein Paar, das nur aus ihnen besteht, zaehlt nicht (ihre Rundungen gehen ineinander ueber)"""
    out = np.zeros(len(P), dtype=bool)
    step = max(1, int(2e6 / max(len(A), 1)))
    for i in range(0, len(P), step):
        d, _C = _seg_all(P[i:i + step], A, B)
        j = d.argmin(1)
        geg = (H[j] @ H.T) < 0.2
        if ecke is not None:
            geg &= ~(np.isin(j, ecke)[:, None] & np.isin(np.arange(len(A)), ecke)[None])
        out[i:i + step] = np.where(geg, d, np.inf).min(1) < d.min(1) + tol
    return out


def _profile(M, n1, n2, conv, r, steps, k=7):
    """Sollpunkte quer zur Kante im Punkt M: Kreisbogen vom Beruehrpunkt der einen zur anderen Flaeche (Fase: Strecke)."""
    s = 1.0 if conv else -1.0
    c = max(-0.9999, min(1.0, float(n1 @ n2)))
    phi = math.acos(c)
    ts = (np.arange(k) + 0.5) / k
    if steps <= 0:                                          # Fase: beide Punkte im Abstand r auf den Flaechen
        h = (n1 + n2) / max(1e-9, math.sqrt(2.0 + 2.0 * c))
        q = _unit(n1 - n2)
        ca, sa = math.cos(phi / 2.0), math.sin(phi / 2.0)
        a = M - s * r * sa * h + r * ca * q                 # (Flaechen fallen von der Kante aus um phi/2 ab)
        b = M - s * r * sa * h - r * ca * q
        return a[None] + ts[:, None] * (b - a)[None]
    C = M - s * r * (n1 + n2) / (1.0 + c)
    w1, w2 = np.sin((1 - ts) * phi) / math.sin(phi), np.sin(ts * phi) / math.sin(phi)
    return C + s * r * (w1[:, None] * n1[None] + w2[:, None] * n2[None])


def _drin(T, X):
    """Liegen die Punkte im Koerper? (Strahl in eine krumme Richtung, Durchstoesse zaehlen)"""
    w = np.array([0.31415927, 0.21718281, 0.92388])
    w = w / math.sqrt(float(w @ w))
    u = _unit(np.cross(w, [1.0, 0.0, 0.0]))
    v = np.cross(w, u)
    A, B, C = (np.stack([T[:, k] @ u, T[:, k] @ v], 1) for k in range(3))
    h = [T[:, k] @ w for k in range(3)]
    n = (B[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (B[:, 1] - A[:, 1]) * (C[:, 0] - A[:, 0])
    ok = np.abs(n) > 1e-14
    A, B, C, n = A[ok], B[ok], C[ok], n[ok]
    h = [x[ok] for x in h]
    aus = np.zeros(len(X), dtype=bool)
    for i, p in enumerate(X):
        x, y, z = float(p @ u), float(p @ v), float(p @ w)
        b = ((x - A[:, 0]) * (C[:, 1] - A[:, 1]) - (y - A[:, 1]) * (C[:, 0] - A[:, 0])) / n
        c = ((B[:, 0] - A[:, 0]) * (y - A[:, 1]) - (B[:, 1] - A[:, 1]) * (x - A[:, 0])) / n
        g = (b >= 0) & (c >= 0) & (b + c <= 1)
        aus[i] = bool(int((h[0][g] + b[g] * (h[1][g] - h[0][g]) + c[g] * (h[2][g] - h[0][g]) > z).sum()) & 1)
    return aus


def _echte_kante(T, z):
    """Ist die Luecke wirklich eine Kante des Koerpers? (An einem schmalen Hals - der Arm eines k am Stamm - liegen zwei Kettenenden auch
    dicht beieinander, dazwischen ist aber glatte Flaeche)"""
    M = (np.asarray(z[0], dtype=np.float64) + np.asarray(z[1], dtype=np.float64)) / 2.0
    a, b = (_unit(np.asarray(z[k], dtype=np.float64)) * 0.005 for k in (2, 3))
    d = _drin(T, np.stack([M + a - b, M - a + b]))
    return not d.any() if z[4] else bool(d.all())


def bruecken(kanten, lim=LUECKE):
    """Winzige Luecken zwischen zwei gewaehlten Kanten, die einander gerade fortsetzen -> [Kante wie in edge_list()]. Dort hoert die
    Auswahl nicht auf: auch dieses Stueck muss gerundet sein (0.168.1: ein 0,09 mm kurzes Randstueck fehlte in der Auswahl, an der
    Ecke des Deckels blieb die scharfe Kante stehen)."""
    if len(kanten) < 2:
        return []
    from scipy.spatial import cKDTree
    A = np.asarray([k[0] for k in kanten], dtype=np.float64)
    B = np.asarray([k[1] for k in kanten], dtype=np.float64)
    U = _unit(B - A)
    P, R = np.concatenate([A, B]), np.concatenate([-U, U])  # Enden und Richtung aus der Kante heraus
    n = len(kanten)
    baum = cKDTree(P)
    an = np.asarray([len(q) for q in baum.query_ball_point(P, 0.01)])
    out = []
    for i, j in baum.query_pairs(lim):
        if i % n == j % n or an[i] > 1 or an[j] > 1 or kanten[i % n][4] != kanten[j % n][4]:
            continue
        d = P[j] - P[i]
        ln = float(np.sqrt(d @ d))
        if ln < 0.01 or float(d @ R[i]) < 0.8 * ln or float(-d @ R[j]) < 0.8 * ln or float(R[i] @ R[j]) > -0.8:
            continue
        a, b = kanten[i % n], kanten[j % n]
        gl = max(float(np.dot(x, y)) for x in a[2:4] for y in b[2:4])
        if gl > 0.999:                                      # am Rand derselben Flaeche
            out.append((tuple(P[i]), tuple(P[j])) + tuple(a[2:]))
    return out


def measure(T0, T1, kanten, ecken=()):
    """-> dict der Messwerte (siehe oben). T0, T1: Dreiecksfelder (n,3,3) in der Welt; kanten aus edge_list();
    ecken: [(Punkt, Radius)] zusaetzlich gewaehlte Ecken (dort darf sich etwas aendern)."""
    from . import ballround as br
    from . import deform as df
    T0 = np.asarray(T0, dtype=np.float64).reshape(-1, 3, 3)
    T1 = np.asarray(T1, dtype=np.float64).reshape(-1, 3, 3)
    out = dict(zu=False, teile=(0, 0), soll=0.0, scharf=1.0, tief=99.0, fern=0.0, neu=0.0, falten=0.0, laenge=0.0, vol=(0.0, 0.0))
    if not len(T1) or not len(kanten):
        return out
    m0, m1 = br.from_tris(T0), br.from_tris(T1)
    out['zu'] = m1 is not None
    if m1 is None:
        return out
    # (Einzelteile unter einem Tausendstel des groessten zaehlen nicht)
    def teile(m):
        vs = [abs(x.volume()) for x in m.decompose()]
        return sum(1 for x in vs if x > 1e-3 * max(vs)) if vs else 0
    out['teile'] = (teile(m0) if m0 is not None else 0, teile(m1))
    out['vol'] = (float(m0.volume()) if m0 is not None else 0.0, float(m1.volume()))
    zu = [z for z in bruecken(kanten) if _echte_kante(T0, z)]
    kanten = list(kanten) + zu
    A = np.asarray([k[0] for k in kanten], dtype=np.float64)
    B = np.asarray([k[1] for k in kanten], dtype=np.float64)
    N1 = _unit(np.asarray([k[2] for k in kanten], dtype=np.float64))
    N2 = _unit(np.asarray([k[3] for k in kanten], dtype=np.float64))
    R = np.asarray([k[5] for k in kanten], dtype=np.float64)
    L = np.sqrt(((B - A) ** 2).sum(1))
    phi = np.arccos(np.clip((N1 * N2).sum(1), -1.0, 1.0))
    D = np.where(np.asarray([k[6] for k in kanten]) <= 0, R, R * np.tan(np.minimum(phi, math.radians(172.0)) / 2.0))     # Abstand der Beruehrlinie von der Kante
    tief = np.abs(R * (1.0 / np.maximum(np.cos(phi / 2.0), 0.05) - 1.0))                    # Abstand der Kante vom Bogen
    bogen = {i: k[7] for i, k in enumerate(kanten) if len(k) > 7 and k[7] is not None}
    for i, (P, w, _alt) in bogen.items():
        D[i] = max(D[i], float(w))
        tief[i] = float(np.sqrt(((np.asarray(P) - (A[i] + B[i]) / 2.0) ** 2).sum(1)).min())
    U = _unit(B - A)
    H = _unit(N1 + N2)
    # Enden: Knick zur naechsten gewaehlten Kante (gerade weiter = 0), kein Nachbar = offenes Ende
    key = lambda P: (round(float(P[0]), 2), round(float(P[1]), 2), round(float(P[2]), 2))
    at = {}
    for i in range(len(kanten)):
        for e, P in ((0, A[i]), (1, B[i])):
            at.setdefault(key(P), []).append((i, e))
    turn = np.full((len(kanten), 2), math.pi)
    weit = np.repeat(D[:, None], 2, 1)                      # so weit vom Ende her redet eine Nachbarrundung mit (spitze Zacke: weit ueber ihren Radius)
    ends, voll = [], []
    for lst in at.values():
        for i, e in lst:
            di = U[i] if e == 1 else -U[i]                  # aus der Kante heraus
            for j, g in lst:
                if j != i:
                    dj = U[j] if g == 0 else -U[j]
                    w_ = math.acos(max(-1.0, min(1.0, float(di @ dj))))
                    turn[i, e] = min(turn[i, e], w_)
                    weit[i, e] = max(weit[i, e], D[j] / max(0.2, math.sin(w_)) if w_ > math.radians(28.0) else 0.0)
        i, e = lst[0]
        # (Innenkante geht gerade in eine Aussenkante ueber, Wand neben einer Oeffnung: beide enden dort, jede mit ihrem Bogen - 0.171.0)
        if len(lst) != 2 or turn[i, e] > math.radians(28.0) or bool(kanten[lst[0][0]][4]) != bool(kanten[lst[1][0]][4]):
            ends.append((A[i] if e == 0 else B[i], max(D[j] for j, _g in lst)))
            rs = [R[j] for j, _g in lst]
            # (Eckkante unter dem halben Radius des Randes: der Rand laeuft dort mit Absicht auf Gehrung zusammen, siehe planefillet passt())
            if len(lst) >= 3 and len({bool(kanten[j][4]) for j, _g in lst}) == 1 and min(kanten[j][6] for j, _g in lst) >= 6 \
                    and sum(1 for x in rs if x > 1.999 * min(rs)) < 2:
                voll.append((len(ends) - 1, [j for j, _g in lst]))
            # Aussen- und Innenkanten an einer Ecke mit drei Kanten (0.173.1: Rand einer Oeffnung um ihre runde Innenecke): der Rand laeuft
            # aussen um den Bogen herum, sein Radius waechst dabei - dort bleibt nie etwas Scharfes, gleich mit welchen Massen
            elif len(lst) == 3 and len({bool(kanten[j][4]) for j, _g in lst}) == 2 and min(kanten[j][6] for j, _g in lst) >= 6:
                voll.append((len(ends) - 1, [j for j, _g in lst]))
    ends += [(np.asarray(P, dtype=np.float64), 0.5 * ECKE * r) for P, r in ecken]
    # ---- 1. Sollbogen: je Kante bis zu drei Stellen; Stellen, an denen die Nachbarkante mitredet (Gehrung, Kugelecke), zaehlen nicht
    # (und nur dort, wo beide Nachbarflaechen bis zur Beruehrlinie eben sind - an krummen, facettierten Waenden beruehrt der Kreis
    # andere Facetten)
    pts, gew, idx, mid = [], [], [], []
    eben = np.ones(len(kanten), dtype=bool)
    o0 = br._Oracle(T0)
    s_ = np.where(np.asarray([bool(k[4]) for k in kanten]), 1.0, -1.0)[:, None]
    MM = (A + B) / 2.0
    for na, nb in ((N1, N2), (N2, N1)):
        t = _unit(nb - na * (na * nb).sum(1)[:, None])      # in der Flaeche na quer zur Kante, zur anderen Flaeche hin
        for q in (0.5, 0.97):
            X = MM - s_ * q * D[:, None] * t
            eben &= np.sqrt(((X - o0.nearest(X)) ** 2).sum(1)) < 0.01 + 0.03 * R
    eben[list(bogen)] = True                                # (dort ist der Bogen genau bekannt)
    # Kanten ohne gemeinsame Ebene (die Eckkante neben einem Randbogen): so weit ihre Rundung reicht, ist der Rand dort schon weg
    W1, W2 = (N1 * A).sum(1), (N2 * A).sum(1)

    rund = np.asarray([k[6] for k in kanten]) > 0
    aus = np.asarray([bool(k[4]) for k in kanten])
    CO = np.maximum(1.0 + (N1 * N2).sum(1), 1e-6)

    def weggenommen(p, i):
        """Liegt der Punkt in dem Stueck, das eine andere gewaehlte Aussenkante als i wegnimmt?"""
        if not aus[i]:
            return False
        w = p - A
        t = (w * U).sum(1)
        g = aus & (t > -0.01) & (t < L + 0.01) & ((w * w).sum(1) - t * t < (1.05 * D) ** 2)
        g[i] = False
        g[list(bogen)] = False
        k = np.flatnonzero(g)
        if not len(k):
            return False
        w = w[k] - t[k, None] * U[k]                        # quer zur Kante, vom Kantenpunkt aus
        fas = (w * H[k]).sum(1) > 0.003 - R[k] * np.sin(phi[k] / 2.0)
        w = w + (N1[k] + N2[k]) * (R[k] / CO[k])[:, None]   # vom Mittelpunkt des Bogens aus
        a, b, c = (w * N1[k]).sum(1), (w * N2[k]).sum(1), (N1[k] * N2[k]).sum(1)
        kr = ((w * w).sum(1) > (R[k] + 0.003) ** 2) & (a - b * c > -1e-6) & (b - a * c > -1e-6)
        return bool(np.where(rund[k], kr, fas).any())

    def auf_bogen(p):
        """Liegt der Punkt genau auf dem Bogen einer gewaehlten Aussenkante?"""
        w = p - A
        t = (w * U).sum(1)
        g = aus & rund & (t > -0.01) & (t < L + 0.01) & ((w * w).sum(1) - t * t < (1.05 * D) ** 2)
        g[list(bogen)] = False
        k = np.flatnonzero(g)
        if not len(k):
            return False
        w = w[k] - t[k, None] * U[k] + (N1[k] + N2[k]) * (R[k] / CO[k])[:, None]
        a, b, c = (w * N1[k]).sum(1), (w * N2[k]).sum(1), (N1[k] * N2[k]).sum(1)
        return bool(((np.abs(np.sqrt((w * w).sum(1)) - R[k]) < 0.003 + 0.005 * R[k]) & (a - b * c > -1e-6) & (b - a * c > -1e-6)).any())

    def quer(i, M):
        for k, (_P, _w, alt) in bogen.items():              # genau bekannt: liegt die Stelle auf dem ersetzten Stueck des Umrisses?
            if k != i and abs(float(U[k] @ U[i])) < 0.88:
                X = M + U[k] * float(((A[k] + B[k]) / 2.0 - M) @ U[k])
                if _seg_dist(X[None], alt[:-1], alt[1:])[0] < 0.01:
                    return True
        g = np.abs(U @ U[i]) < math.cos(math.radians(28.0))
        g[list(bogen)] = False
        for na, wa in ((N1[i], W1[i]), (N2[i], W2[i])):
            for nb, wb in ((N1, W1), (N2, W2)):
                g &= ~((nb @ na > 0.9998) & (np.abs(wb - wa) < 0.02))
        if not g.any():
            return False
        d = M - A[g]
        t = np.clip((d * U[g]).sum(1), 0.0, L[g])
        return bool((np.sqrt(((d - t[:, None] * U[g]) ** 2).sum(1)) < 1.05 * D[g]).any())
    for i in range(len(kanten)):
        ps = [0.5] if L[i] < 1.5 * D[i] else [0.2, 0.5, 0.8]
        for t in ps:
            frei = all(turn[i, e] < math.radians(28.0) or (t if e == 0 else 1.0 - t) * L[i] > 1.05 * weit[i, e] for e in (0, 1))
            M = A[i] + t * (B[i] - A[i])
            if not frei or quer(i, M):
                continue
            pts.append(np.asarray(bogen[i][0]) + (t - 0.5) * (B[i] - A[i]) if i in bogen else _profile(M, N1[i], N2[i], kanten[i][4], R[i], kanten[i][6]))
            mid.append(M)
            gew.append(L[i] / len(ps))
            idx.append(i)
    o1 = br._Oracle(T1)
    out['laenge'] = float(L.sum())
    if zu:                                                  # steht in einer winzigen Luecke der Auswahl die scharfe Kante noch?
        k = len(kanten) - len(zu)
        tiefe = tief[k:]
        out['luecke'] = float(L[k:][np.sqrt(((MM[k:] - o1.nearest(MM[k:])) ** 2).sum(1)) < 0.3 * tiefe].sum())
    if pts and not eben.all():
        g = eben[np.asarray(idx)]
        if not g.any():
            dm = np.sqrt(((MM - o1.nearest(MM)) ** 2).sum(1))
            for t in (0.3, 0.7):                            # ... an drei Stellen: genau in der Mitte kann ein Loch die Kante beruehren (0.171.0)
                Q = A + t * (B - A)
                dm = np.where(L > 1.0, np.maximum(dm, np.sqrt(((Q - o1.nearest(Q)) ** 2).sum(1))), dm)
            out['soll'], out['tief'], out['scharf'] = -1.0, 0.0, float(L[dm < 0.15 * tief].sum() / L.sum())
        pts, gew, idx, mid = [[x for x, y in zip(q, g) if y] for q in (pts, gew, idx, mid)]
        leer = not pts
    else:
        leer = False
    if pts:
        P = np.asarray(pts)
        d = np.sqrt(((P.reshape(-1, 3) - o1.nearest(P.reshape(-1, 3))) ** 2).sum(1)).reshape(P.shape[:2])
        idx, gew, mid = np.asarray(idx), np.asarray(gew), np.asarray(mid)
        tol = np.maximum(0.03, 0.10 * R[idx])
        # Sollpunkte, die naeher an einer anderen gewaehlten Kante liegen, gehoeren zu deren Rundung (Gehrung, Grat einer Spitze)
        q = P.reshape(-1, 3)
        own = np.repeat(idx, P.shape[1])
        ab = (B - A)[own]
        t = np.clip(((q - A[own]) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-30), 0.0, 1.0)
        d_own = np.sqrt(((q - A[own] - t[:, None] * ab) ** 2).sum(1))
        fremd = (_seg_dist(q, A, B, None, float(d_own.max()) + 1e-6) < d_own - 1e-3 * R[own]).reshape(d.shape)
        d = np.where(fremd, 0.0, d)
        # Sollpunkte, die die Rundung einer anderen gewaehlten Kante schon weggenommen hat (duenne Leiste zwischen zwei Rundungen mit
        # verschiedenem Radius: der groessere Bogen laeuft ueber den kleineren hinweg)
        schlecht = np.flatnonzero((d > np.maximum(0.03, 0.07 * R[idx])[:, None]).any(1))
        for z in schlecht[:4000].tolist():
            for s in np.flatnonzero(d[z] > 0.01).tolist():
                if weggenommen(P[z, s], int(idx[z])):
                    d[z, s] = 0.0
        # ... und solche, die nie im Koerper lagen: an einer Leiste, die schmaler ist als der Radius, laeuft der Bogen auf der anderen
        # Seite ins Freie
        zs = np.argwhere((d > 0.01) & np.isin(np.arange(len(d)), schlecht)[:, None] & aus[idx][:, None])
        if 0 < len(zs) <= 3000:
            X = P[zs[:, 0], zs[:, 1]]
            frei = ~_drin(T0, X) & (np.sqrt(((X - o0.nearest(X)) ** 2).sum(1)) > 2e-3)
            d[zs[frei, 0], zs[frei, 1]] = 0.0
        worst = d.max(1)
        tiefe = tief[idx]
        dm = np.sqrt(((mid - o1.nearest(mid)) ** 2).sum(1))
        # oertlich: ein kurzes Stueck neben dem Sollbogen faellt im Anteil an der ganzen Laenge nicht auf, dem Auge schon. Gemessen an 434
        # guten Ergebnissen (0,3 bis 2 mm): groesste Abweichung 0,029 mm; die scharf gebliebene Eckfacette lag bei 0,043 mm.
        out['stelle'] = float(gew[worst > np.maximum(0.035, 0.07 * R[idx])].sum())
        out['soll'] = float(gew[worst < tol].sum() / gew.sum())
        if zu:
            out['luecke'] = max(out['luecke'], float(gew[(worst >= tol) & (idx >= len(kanten) - len(zu))].sum()))
        out['scharf'] = float(gew[dm < 0.3 * np.where(np.asarray([kanten[i][6] for i in idx]) <= 0, R[idx] * np.sin(phi[idx] / 2.0), tiefe)].sum() / gew.sum())
        out['tief'] = float((worst / R[idx]).max())
        out['schlecht'] = [tuple(np.round(m, 2)) for m in mid[worst >= tol][:6]]
    elif not leer:                                          # nur kurze Kanten zwischen scharfen Ecken: der Bogen ist nirgends rein messbar
        out['soll'], out['scharf'], out['tief'] = -1.0, 0.0, 0.0
    # ---- 1b. Ueberstand (0.172.0): eine Hohlkehle braucht auf beiden Seiten eine Wand. Wo die Wand niedriger ist als die Rundung (das
    # winzige Endstueck einer anderen Rundung), stand sonst ein Klotz in der Luft: senkrecht auf die Wand gesehen ist dort nichts
    out['ueber'] = 0.0
    zi = np.flatnonzero(~aus & (L > 1e-3))[:3000]
    if len(zi):
        lo, hi = np.minimum(A[zi], B[zi]).min(0) - 1.3 * D[zi].max(), np.maximum(A[zi], B[zi]).max(0) + 1.3 * D[zi].max()
        t = T1[((T1.max(1) >= lo) & (T1.min(1) <= hi)).all(1)]
        g = np.asarray([(1, 1, 1), (4, 1, 1), (1, 4, 1), (1, 1, 4), (2, 2, 1), (1, 2, 2), (2, 1, 2)], dtype=np.float64)
        X = np.einsum('kj,njc->nkc', g / g.sum(1)[:, None], t[:: 1 + len(t) // 20000]).reshape(-1, 3)
        X = X[((X >= lo) & (X <= hi)).all(1)]
        X = X[np.sqrt(((X - o0.nearest(X)) ** 2).sum(1)) > 0.01] if len(X) else X      # (nur neue Flaeche)
        X = X[:: 1 + len(X) // 20000]
        for k in range(0, len(X), 2000):
            x = X[k:k + 2000]
            w = x[:, None] - A[zi][None]
            s1 = (w * U[zi][None]).sum(2)
            q = np.sqrt(np.maximum((w * w).sum(2) - s1 * s1, 0.0))
            q = np.where((s1 > 0) & (s1 < L[zi][None]) & (q < 1.3 * D[zi][None]), q, np.inf)
            j = q.argmin(1)
            m = np.isfinite(q[np.arange(len(x)), j])
            x, i, s1 = x[m], zi[j[m]], s1[np.arange(len(j)), j][m]
            for na, nb in ((N1, N2), (N2, N1)) if len(x) else ():
                e = x - A[i] - s1[:, None] * U[i]            # quer zur Kante
                e = e - (e * na[i]).sum(1)[:, None] * na[i]  # senkrecht auf die Flaeche na
                h = np.sqrt((e * e).sum(1))
                z = ((e * nb[i]).sum(1) > 0) & (h > 0.02)    # (liegt vor der Wand, nicht hinter ihr)
                if z.any():
                    y = (A[i] + s1[:, None] * U[i] + e)[z]
                    d = np.sqrt(((y - o0.nearest(y)) ** 2).sum(1))
                    d = d[d > 0.5 * h[z]]                    # (gewoelbte Waende weichen auch zurueck, aber viel weniger)
                    if len(d):
                        out['ueber'] = max(out['ueber'], float(d.max()))
    # ---- 2. abseits: nichts darf sich geaendert haben
    v1, f1, _ok = df.weld(T1)
    v0, f0, _ok = df.weld(T0)
    reach = 1.25 * np.maximum(D, 0.5 * R) + 0.05
    reach = np.where(eben, reach, np.maximum(reach, 2.2 * R + 0.05))
    if len(ends):
        E, Er = np.asarray([e[0] for e in ends]), np.asarray([2.0 * e[1] + 0.1 for e in ends])
    else:
        E, Er = np.zeros((0, 3)), np.zeros(0)

    def aussen(P):
        a = _seg_dist(P, A, B, reach) > 0
        return a & (_seg_dist(P, E, E, Er) > 0) if len(E) else a
    cen = T1.mean(1)
    X = np.concatenate([v1, cen])
    X = X[aussen(X)]
    if len(X):
        out['fern'] = float(np.sqrt(((X - o0.nearest(X)) ** 2).sum(1)).max())
    X = np.concatenate([v0, T0.mean(1)])
    X = X[aussen(X)]
    if len(X):
        out['fern'] = max(out['fern'], float(np.sqrt(((X - o1.nearest(X)) ** 2).sum(1)).max()))
    # ---- 3. neue Knicke und Falten
    # (feine Rundungen: ihre Streifen sind selbst sehr schmal und duerfen nicht als Splitter gelten)
    hmin = max(5e-4, min(SPLIT, 0.4 * float((R * phi / np.maximum(32, [k[6] for k in kanten])).min())))
    M1, a1, l1, u1 = kinks(v1, f1, KINK, hmin)
    if len(M1):
        # weit weg von den gewaehlten Kanten hat sich nichts geaendert (siehe 'fern'), dort zaehlen auch keine Knicke
        nah = _seg_dist(M1, A, B, 2.0 * reach + 0.2) <= 0
        M1, a1, l1, u1 = M1[nah], a1[nah], l1[nah], u1[nah]
    if len(M1):
        M0, a0, l0, u0 = kinks(v0, f0, 18.0, 1e-5)
        dist = _seg_dist(M1, M0 - u0 * l0[:, None], M0 + u0 * l0[:, None], None, 0.03) if len(M0) else np.full(len(M1), np.inf)
        neu = dist > 0.02
        if neu.any() and len(M0):
            # neu aufgeteilte ebene Flaeche: ueber ihre Randsplitter hinweg gemessen liegt eine ALTE Kante ein paar Hundertstel daneben
            alle, st = np.flatnonzero(neu), max(1, 1000000 // len(M0))
            for z in (alle[k:k + st] for k in range(0, min(len(alle), 40 * st), st)):      # (haeppchenweise: grosse Netze)
                w = M1[z][:, None] - M0[None]
                t = np.clip((w * u0[None]).sum(2), -l0[None], l0[None])
                d0 = np.sqrt(((w - t[..., None] * u0[None]) ** 2).sum(2))
                neu[z[((d0 < 0.06) & (np.abs(a0[None] - a1[z][:, None]) < 5.0) & (np.abs(u1[z] @ u0.T) > 0.999)).any(1)]] = False
        falt = (a1 > 150.0) & neu
        if falt.any():                                      # Grat ueber einer Nadelspitze: so spitz war die Kante schon vorher
            z = np.flatnonzero(falt)
            falt[z[_grat(M1[z], A, B, H, 0.02 + 0.08 * float(R.max())) & (a1[z] < min(177.0, (float(a0.max()) if len(a0) else 0.0) + 3.0))]] = False
        if falt.any() and len(M0):                          # Messerschneide, die es dicht daneben genauso spitz schon gab: sie ist nur gewandert
            z = np.flatnonzero(falt)
            sp = a0 > 140.0
            if sp.any():
                d0 = np.sqrt(((M1[z][:, None] - (M0[sp] + u0[sp] * np.clip(((M1[z][:, None] - M0[sp][None]) * u0[sp][None]).sum(2), -l0[sp][None], l0[sp][None])[..., None])) ** 2).sum(2))
                falt[z[((d0 < 1.5 * float(D.max()) + 0.05) & (a0[sp][None] > a1[z][:, None] - 8.0)).any(1)]] = False
        fa = np.asarray([k[6] for k in kanten]) <= 0
        if fa.any():                                        # Fase: ihre beiden Raender SIND Kanten
            neu &= np.abs(_seg_dist(M1, A[fa], B[fa]) - float(R[fa].max())) > 0.35 * float(R[fa].max())
        # auf einer gewaehlten Kante stehen gebliebene Stuecke zaehlen bei 'scharf'; am Ende der Kette endet der Bogen in der
        # Nachbarflaeche (dort MUSS eine neue Kante entstehen)
        # Ecke, an der ALLE Kanten gerundet sind: dort bleibt nichts Scharfes stehen (Seiten 4 mm, Rand 1,5 mm: der Rand laeuft um die Ecke,
        # statt sie abzuschneiden)
        def ganz(z, js):
            if not len(M0):
                return True
            an = np.minimum(((M0 - u0 * l0[:, None] - E[z]) ** 2).sum(1), ((M0 + u0 * l0[:, None] - E[z]) ** 2).sum(1)) < 2.5e-5
            return not an.any() or not (_seg_dist(M0[an], A[js], B[js]) > 5e-3).any()       # (sonst: eine scharfe Kante dieser Ecke ist nicht gewaehlt)
        voll = [v for v in voll if ganz(*v)] if neu.any() else []
        rest = [y for y in range(len(E)) if y not in {z for z, _js in voll}]
        for z, js in voll:
            g = neu & (np.sqrt(((M1 - E[z]) ** 2).sum(1)) < Er[z]) & (_seg_dist(M1, A[js], B[js]) < 1.1 * float(D[js].max()))
            if g.any() and rest:
                g &= _seg_dist(M1, E[rest], E[rest], Er[rest]) > 0
            if g.any() and len({bool(kanten[j][4]) for j in js}) == 2:
                y = np.flatnonzero(g)
                g[y[_strich(M1[y], A, B, H, 0.02 + 0.08 * float(R[js].max()), js)]] = False
            elif g.any():
                y = np.flatnonzero(g)
                y = y[_strich(M1[y], A, B, H, 0.02 + 0.08 * float(R[js].max()))]
                for j in js:                                # (naeher an der Ecke als die Achse der gerundeten Seitenkante gibt es keinen Grat)
                    a = -s_[j] * (N1[j] + N2[j]) * (R[j] / CO[j])
                    if len({round(float(R[i]), 6) for i in js if i != j}) == 1:
                        y = y[(M1[y] - E[z]) @ a > 0.85 * float(a @ a)]
                g[y] = False
            if float(l1[g].sum()) > out.get('ecke', 0.0):
                out['ecke'], out['ecke_pt'] = float(l1[g].sum()), M1[np.flatnonzero(g)[int(np.argmax(l1[g]))]].tolist()
            out.setdefault('ecke', 0.0)
        if len(E):
            neu &= _seg_dist(M1, E, E, Er) > 0
        if neu.any():
            z = np.flatnonzero(neu)
            neu[z[_grat(M1[z], A, B, H, 0.02 + 0.08 * float(R.max()))]] = False
        if neu.any() and len(M0):
            # Leiste, die schmaler ist als der Radius: der Bogen laeuft auf der anderen Seite in die alte Wand hinaus, deren Rand liegt
            # dort nur etwas tiefer als vorher
            frei = np.flatnonzero(_seg_dist(M0, A, B) > 1e-3)
            z = np.flatnonzero(neu)[:2000]
            z = z[np.sqrt(((M1[z] - o0.nearest(M1[z])) ** 2).sum(1)) < 2e-3]
            for i in z.tolist() if len(frei) else []:
                w = M1[i] - M0[frei]
                t = np.clip((w * u0[frei]).sum(1), -l0[frei], l0[frei])
                d0 = np.sqrt(((w - t[:, None] * u0[frei]) ** 2).sum(1))
                if ((d0 < 0.5 * float(R.max())) & (np.abs(u0[frei] @ u1[i]) > 0.9)).any() and auf_bogen(M1[i]):
                    neu[i] = False
        out['neu'], out['falten'] = float(l1[neu].sum()), float(l1[falt].sum())
        out['falt_pts'] = [tuple(np.round(q, 2)) for q in M1[falt][:6]]
        out['neu_pts'] = [tuple(np.round(q, 2)) for q in M1[neu][:6]]
    return out


def steht(T1, kanten):
    """Welche der Kanten aus edge_list() stehen in T1 noch unveraendert scharf da? -> Feld bool. Gemessen an drei Stellen je Kante gegen
    die Tiefe des Sollbogens; unmessbar flache oder winzige Kanten zaehlen nie. (0.171.0: measure ueberspringt Kanten, an denen Loecher
    oder andere Kanten zu nah liegen - so galt eine Kante als gerundet, die OpenCascade einfach ausgelassen hatte)"""
    from . import ballround as br
    if not len(kanten):
        return np.zeros(0, bool)
    A, B = (np.asarray([k[i] for k in kanten], dtype=np.float64) for i in (0, 1))
    N1, N2 = (_unit(np.asarray([k[i] for k in kanten], dtype=np.float64)) for i in (2, 3))
    R = np.asarray([k[5] for k in kanten], dtype=np.float64)
    phi = np.arccos(np.clip((N1 * N2).sum(1), -1.0, 1.0))
    tief = np.where(np.asarray([k[6] for k in kanten]) <= 0, R * np.sin(phi / 2.0),
                    np.abs(R * (1.0 / np.maximum(np.cos(phi / 2.0), 0.05) - 1.0)))
    M = np.stack([A + t * (B - A) for t in (0.3, 0.5, 0.7)], 1)
    d = np.sqrt(((M.reshape(-1, 3) - br._Oracle(np.asarray(T1, dtype=np.float64)).nearest(M.reshape(-1, 3))) ** 2).sum(1)).reshape(-1, 3)
    return (d.max(1) < 0.15 * tief) & (tief > 0.01) & (np.sqrt(((B - A) ** 2).sum(1)) > 0.2)


def corner_ok(T0, T1, P, r):
    """Einzelne Ecke gerundet (Ecken-Modus): geschlossen, gleich viele Teile, Eckspitze weg, weiter
    weg als ECKE x r nichts geaendert, keine Falten.
    -> Liste der Fehler (leer = in Ordnung)"""
    from . import ballround as br
    from . import deform as df
    T0 = np.asarray(T0, dtype=np.float64).reshape(-1, 3, 3)
    T1 = np.asarray(T1, dtype=np.float64).reshape(-1, 3, 3)
    P = np.asarray(P, dtype=np.float64)
    m0, m1 = br.from_tris(T0), br.from_tris(T1)
    if m1 is None:
        return ['offen'] if m0 is not None else []
    f = []

    def teile(m):
        vs = [abs(x.volume()) for x in m.decompose()]
        return sum(1 for x in vs if x > 1e-3 * max(vs)) if vs else 0
    if m0 is not None and teile(m0) != teile(m1):
        f.append('teile')
    v0, f0, _ok = df.weld(T0)
    v1, f1, _ok = df.weld(T1)
    if float(np.sqrt(((br._Oracle(T1).nearest(P[None]) - P) ** 2).sum())) < 0.03 * r:
        f.append('nichts')
    weit = ECKE * r + 0.1
    fern = 0.0
    for X, T in ((v1, T0), (v0, T1)):
        X = X[np.sqrt(((X - P) ** 2).sum(1)) > weit]
        if len(X):
            fern = max(fern, float(np.sqrt(((X - br._Oracle(T).nearest(X)) ** 2).sum(1)).max()))
    if fern > 0.02 + 0.03 * r:
        f.append('fern')
    M1, a1, l1, _u = kinks(v1, f1, 150.0, 5e-4)
    if len(M1):
        g = np.sqrt(((M1 - P) ** 2).sum(1)) <= weit
        M1, l1 = M1[g], l1[g]
    if len(M1):
        M0, _a0, l0, u0 = kinks(v0, f0, 140.0, 1e-5)
        neu = _seg_dist(M1, M0 - u0 * l0[:, None], M0 + u0 * l0[:, None], None, 0.03) > 0.02 if len(M0) else np.ones(len(M1), dtype=bool)
        if float(l1[neu].sum()) > max(0.05, 0.1 * r):
            f.append('falten')
    return f


def reste(T1, edges, chosen, grad=25.0):
    """Laenge (mm) der scharfen Grate, die an Ecken stehen blieben, an denen ALLE Kanten gewaehlt sind (0.174.0). Der Ebenen-Weg laesst bei
    verschiedenen Radien oder vier Kanten dort Grate stehen, die ueber keinem Sollmass liegen - die Pruefung muss sie durchlassen,
    eine glattere Loesung (OpenCascade) ist aber vorzuziehen."""
    from . import deform
    an = {}
    for j, e in enumerate(edges):
        for P in (e['C0'], e['C1']):
            an.setdefault((round(float(P[0]), 2), round(float(P[1]), 2), round(float(P[2]), 2)), []).append(j)
    K = [(P, max(float(chosen[j][0]) for j in js)) for P, js in an.items()
         if len(js) >= 3 and all(j in chosen and int(chosen[j][1]) >= 6 for j in js)]
    if not K:
        return 0.0
    v, f, _k = deform.weld(np.asarray(T1, dtype=np.float64).reshape(-1, 3, 3))
    M, _a, L, _u = kinks(v, f, grad, 1e-3)
    if not len(M):
        return 0.0
    P, R = np.asarray([k[0] for k in K]), np.asarray([k[1] for k in K])
    nah = np.zeros(len(M), dtype=bool)
    for p, r in zip(P, R):
        nah |= ((M - p) ** 2).sum(1) < (2.2 * r + 0.05) ** 2
    un = [e for j, e in enumerate(edges) if j not in chosen]
    if un and nah.any():                                    # (Kanten, die scharf bleiben sollen, zaehlen nicht)
        w = np.flatnonzero(nah)
        d = _seg_dist(M[w], np.asarray([e['C0'] for e in un], dtype=np.float64), np.asarray([e['C1'] for e in un], dtype=np.float64))
        nah[w[d < 5e-3]] = False
    return float(L[nah].sum())


def verdict(q, r):
    """Messwerte -> Liste der Fehler (leer = in Ordnung)"""
    f = []
    if not q['zu']:
        return ['offen']
    if q['teile'][1] != q['teile'][0] and q['teile'][0]:
        f.append('teile')
    if q['falten'] > max(0.05, 0.1 * r):
        f.append('falten')
    if q['fern'] > 0.02 + 0.03 * r:
        f.append('fern')
    if q.get('luecke', 0.0) > 0.0:
        f.append('luecke')
    if q.get('stelle', 0.0) > 0.02 and q['scharf'] <= 0.5:
        f.append('stelle')
    if q['scharf'] > 0.5:
        f.append('nichts')
    elif q['soll'] >= 0 and q['soll'] < 0.9:
        f.append('form')
    if q.get('ecke', 0.0) > max(0.05, 0.15 * r):
        f.append('ecke')
    if q.get('ueber', 0.0) > 0.02 + 0.05 * r:
        f.append('ueberstand')
    if q['neu'] > max(0.5 * r, 0.01 * q['laenge'], 0.1):
        f.append('knicke')
    return f
