# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Toleranz (Versatz): ein Koerper wird rundum groesser oder kleiner - jede Flaeche wandert um d mm entlang ihrer Normale
(d > 0 nach aussen, d < 0 nach innen). Loecher im Koerper werden dabei entsprechend kleiner bzw. groesser.

Nutzer 2026-12-12: Zeile "Tolleranz:" mit Feld (Vorgabe seit 0.174.1: 0,15 mm) und Knoepfen + / - zwischen den Groessen und den
Form-Parametern: ein Quader 20 mm wird mit + zu 20,12 mm (B, T und H), mit - zu 19,88 mm; beim Text waechst bzw. schrumpft
der Rand, bei komplexeren Figuren ebenso. Je Druck aendert sich also jedes Mass um den Wert, jede Flaeche um die Haelfte.

Verfahren (Recherche 2026-12-12: Clipper2-Versatz mit Gehrung in manifold3d, Minkowski-Summe, "Robust and
Feature-Preserving Offset Meshing" (arXiv 2412.15564): Versatz je Element, Selbstschnitte per Boolean aufloesen):
 1. Quader, runder Zylinder, Kugel ohne weitere Merkmale: nur die Masse (B, T, H) aendern - exakt, bleibt parametrisch
    (apply, Weg 'size'); ein Quader/Zylinder mit Kantenabrundung bekommt dazu den Radius + d.
 2. alles andere bekommt das Merkmal params['offs'] = d (mm je Seite, Summe aller Druecke). Das Netz wird zuletzt in
    Obj.base_polys versetzt (base_polys hier, wie Aushoehlen/Oberflaeche): Groesse und Form bleiben einstellbar, + und
    danach - ergibt wieder genau das Original. Die Felder B/T/H zeigen die wirkliche Groesse (size + 2 d).
    a) gerader Koerper (Text, Prismen, Platten mit Loechern - entlang z, x oder y gleicher Querschnitt): Umriss in 2D mit
       Gehrung versetzen (Clipper2, Gehrungsgrenze 2 wie dort ueblich), Hoehe oben und unten um d - exakt, schnell.
    b) sonst jeder Punkt so verschoben, dass jede anliegende Flaeche genau um d wandert (Gehrung: kleinste Fehlerquadrate
       ueber die Flaechennormalen, Laenge hoechstens 2 |d|). Ebene Flaechen und scharfe Kanten bleiben exakt.
    c) Pruefung: verkehrte Dreiecke und Selbstueberschneidungen (numba, Gitter). Wo der Versatz sich selbst schneidet
       (enge Rillen, duenne Waende, feine Spitzen - z. B. viele Stellen an Evoli), bleibt das Netz am Original stehen und
       genau diese Flaechen werden mit einer kleinen Kugel (Minkowski-Huelle je Dreieck) vereinigt (+) bzw. abgezogen (-):
       exakt, robust, nur oertlich. Ergebnis immer ohne Selbstueberschneidung (geprueft).

Achsen ausnehmen (0.181.0, Nutzer: "Block: X, Y, Z ... Ist eines angekreuzt, wird bei X, Y oder Z keine toleranz angewendet"): offs ist
dann ein Tupel (dx, dy, dz) entlang der eigenen Achsen des Objekts (gleiche Werte: weiter die eine Zahl - alte Projekte unveraendert).
Statt der Kugel wandert eine flache Scheibe (eine Achse aus), eine Strecke (zwei aus) bzw. ein Ellipsoid (verschiedene Werte) ueber die
Oberflaeche: mit gesperrtem Z wird also JEDER waagerechte Schnitt um d versetzt und jede Hoehe bleibt, wie sie ist - auch Schraegen und
Rundungen. Verschiedene Vorzeichen: erst alles Groessere, dann alles Kleinere.
"""
import hashlib
import math
import time

import numpy as np

from . import csg

try:
    import manifold3d as mf
except Exception:   # noqa
    mf = None

try:
    from numba import njit
    HAVE_NUMBA = True
except Exception:   # noqa - ohne numba: nur gerade Koerper und kleine Netze (ganze Minkowski-Rechnung)
    HAVE_NUMBA = False

DEFAULT_STEP = 0.15          # mm: Vorgabe im Feld bei jedem Programmstart (Nutzer 2026-12-23, vorher 0,12)
STEP_MIN = 0.01              # mm: kleinster Wert im Feld (Nutzer 2026-12-25: "0.005mm wären unsinn"), darunter ein freundlicher Hinweis
STEP_MAX = 10.0              # mm: groesster Wert im Feld
MITER_LIMIT = 2.0            # Gehrung hoechstens 2 |d| lang (wie Clipper2), sonst gekappt
KERNEL_FINE = 0.1            # mm je Seite: bis hier reicht die grobe Kugel (18 Ecken, +-7,4 % von d), darueber die feine (66 Ecken, +-1,8 %)
RINGS = 0                    # Problemstellen um so viele Dreiecksringe erweitert (die Runden erweitern bei Bedarf selbst)
GROUP = 256                  # Huellen raeumlich geordnet in Gruppen vereinigen (Evoli: 9,4 s -> 4,9 s)
MAX_ROUNDS = 30
MAX_HULLS = 150000           # mehr Problemflaechen: zu fein fuer diese Toleranz (Meldung statt minutenlang rechnen)
PREVIEW_MAX = 3000           # beim Ziehen an Griffen: groessere Netze vorerst ohne Versatz (genau beim Loslassen)
MINK_MAX_TRIS = 60000        # ohne numba: ganze Minkowski-Rechnung nur bis hier
LAST = dict(error='', info=None)
FEATURE_KEYS = ('bends', 'twists', 'taper', 'ftwist', 'shear', 'slope', 'sdrop', 'narrow', 'surf', 'shell', 'tbend', 'rnd',
                'rndx', 'rndg', 'offs', 'd0', 'sign', 'chain', 'mech', 'mech_c')


class OffsetError(Exception):
    pass


def _tick(frac, text):
    """Fortschritt fuer die Anzeige unten links (hc.busy, nur wenn das Programm eine lange Rechnung angemeldet hat)."""
    from . import busy
    if busy.tick(frac, text):
        raise busy.Cancelled()


def _de(v, nd=2):
    """Zahl mit mindestens zwei Nachkommastellen (0,12; 0,125) - auf Deutsch mit Komma, auf Englisch mit Punkt."""
    s = ('%.6f' % v).rstrip('0')
    if '.' in s and len(s.split('.')[1]) < nd:
        s = '%.*f' % (nd, v)
    s = s.rstrip('.')
    try:
        from . import i18n
        if i18n.LANG != 'de':
            return s
    except Exception:  # noqa
        pass
    return s.replace('.', ',')


# ------------------------------------------------------------------ numba: Selbstschnitte, naechstes Dreieck
if HAVE_NUMBA:
    @njit(cache=True)
    def _orient(a0, a1, a2, b0, b1, b2, c0, c1, c2, d0, d1, d2):
        ux, uy, uz = b0 - a0, b1 - a1, b2 - a2
        vx, vy, vz = c0 - a0, c1 - a1, c2 - a2
        wx, wy, wz = d0 - a0, d1 - a1, d2 - a2
        return ux * (vy * wz - vz * wy) - uy * (vx * wz - vz * wx) + uz * (vx * wy - vy * wx)

    @njit(cache=True)
    def _seg_tri(V, p, q, a, b, c, eps):
        """Durchstoesst die Strecke pq das Dreieck abc echt (nur Beruehren zaehlt nicht)?"""
        s1 = _orient(V[a, 0], V[a, 1], V[a, 2], V[b, 0], V[b, 1], V[b, 2], V[c, 0], V[c, 1], V[c, 2], V[p, 0], V[p, 1], V[p, 2])
        s2 = _orient(V[a, 0], V[a, 1], V[a, 2], V[b, 0], V[b, 1], V[b, 2], V[c, 0], V[c, 1], V[c, 2], V[q, 0], V[q, 1], V[q, 2])
        if (s1 > -eps and s2 > -eps) or (s1 < eps and s2 < eps):
            return False
        t1 = _orient(V[p, 0], V[p, 1], V[p, 2], V[q, 0], V[q, 1], V[q, 2], V[a, 0], V[a, 1], V[a, 2], V[b, 0], V[b, 1], V[b, 2])
        t2 = _orient(V[p, 0], V[p, 1], V[p, 2], V[q, 0], V[q, 1], V[q, 2], V[b, 0], V[b, 1], V[b, 2], V[c, 0], V[c, 1], V[c, 2])
        t3 = _orient(V[p, 0], V[p, 1], V[p, 2], V[q, 0], V[q, 1], V[q, 2], V[c, 0], V[c, 1], V[c, 2], V[a, 0], V[a, 1], V[a, 2])
        return (t1 > eps and t2 > eps and t3 > eps) or (t1 < -eps and t2 < -eps and t3 < -eps)

    @njit(cache=True)
    def _pair(V, T, i, j, eps):
        a0, a1, a2 = T[i, 0], T[i, 1], T[i, 2]
        b0, b1, b2 = T[j, 0], T[j, 1], T[j, 2]
        sh = 0
        if a0 == b0 or a0 == b1 or a0 == b2:
            sh += 1
        if a1 == b0 or a1 == b1 or a1 == b2:
            sh += 1
        if a2 == b0 or a2 == b1 or a2 == b2:
            sh += 1
        if sh >= 2:
            return False                     # gemeinsame Kante: Falten zeigt die Pruefung auf verkehrte Dreiecke
        for k in range(3):
            p, q = T[i, k], T[i, (k + 1) % 3]
            if sh == 1 and (p == b0 or p == b1 or p == b2 or q == b0 or q == b1 or q == b2):
                continue                     # Kante an der gemeinsamen Ecke beruehrt das andere Dreieck immer
            if _seg_tri(V, p, q, b0, b1, b2, eps):
                return True
        for k in range(3):
            p, q = T[j, k], T[j, (k + 1) % 3]
            if sh == 1 and (p == a0 or p == a1 or p == a2 or q == a0 or q == a1 or q == a2):
                continue
            if _seg_tri(V, p, q, a0, a1, a2, eps):
                return True
        return False

    @njit(cache=True)
    def _grid(V, T, h, pad):
        m = T.shape[0]
        lo = np.empty((m, 3))
        hi = np.empty((m, 3))
        for t in range(m):
            for k in range(3):
                lo[t, k] = min(V[T[t, 0], k], V[T[t, 1], k], V[T[t, 2], k])
                hi[t, k] = max(V[T[t, 0], k], V[T[t, 1], k], V[T[t, 2], k])
        g0 = np.empty(3)
        n = np.empty(3, np.int64)
        for k in range(3):
            g0[k] = lo[:, k].min() - pad
            n[k] = int((hi[:, k].max() + pad - g0[k]) / h) + 2
        cnt = 0
        for t in range(m):
            c = 1
            for k in range(3):
                c *= int((hi[t, k] - g0[k]) / h) - int((lo[t, k] - g0[k]) / h) + 1
            cnt += c
        keys = np.empty(cnt, np.int64)
        tri = np.empty(cnt, np.int64)
        w = 0
        for t in range(m):
            i0 = int((lo[t, 0] - g0[0]) / h)
            i1 = int((hi[t, 0] - g0[0]) / h)
            j0 = int((lo[t, 1] - g0[1]) / h)
            j1 = int((hi[t, 1] - g0[1]) / h)
            k0 = int((lo[t, 2] - g0[2]) / h)
            k1 = int((hi[t, 2] - g0[2]) / h)
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    for k in range(k0, k1 + 1):
                        keys[w] = i + n[0] * (j + n[1] * k)
                        tri[w] = t
                        w += 1
        order = np.argsort(keys)
        return lo, hi, g0, n, keys[order], tri[order]

    @njit(cache=True)
    def _self_hits(V, T, h, eps, maxout, act):
        """Paare sich durchdringender Dreiecke (nicht benachbart) -> (Paare (k, 2), Anzahl). Nur Paare mit mindestens einem
        Dreieck aus act (True) werden geprueft."""
        lo, hi, g0, n, ks, ts = _grid(V, T, h, 0.0)
        cnt = ks.shape[0]
        out = np.empty((maxout, 2), np.int64)
        no = 0
        s = 0
        while s < cnt:
            e = s
            key = ks[s]
            while e < cnt and ks[e] == key:
                e += 1
            for a in range(s, e):
                ta = ts[a]
                for b in range(a + 1, e):
                    tb = ts[b]
                    if not act[ta] and not act[tb]:
                        continue
                    if (lo[ta, 0] > hi[tb, 0] or lo[tb, 0] > hi[ta, 0] or lo[ta, 1] > hi[tb, 1] or lo[tb, 1] > hi[ta, 1]
                            or lo[ta, 2] > hi[tb, 2] or lo[tb, 2] > hi[ta, 2]):
                        continue
                    cx = int((max(lo[ta, 0], lo[tb, 0]) - g0[0]) / h)          # Paar nur in einer Zelle zaehlen
                    cy = int((max(lo[ta, 1], lo[tb, 1]) - g0[1]) / h)
                    cz = int((max(lo[ta, 2], lo[tb, 2]) - g0[2]) / h)
                    if cx + n[0] * (cy + n[1] * cz) != key:
                        continue
                    if _pair(V, T, ta, tb, eps):
                        if no < maxout:
                            out[no, 0] = min(ta, tb)
                            out[no, 1] = max(ta, tb)
                        no += 1
            s = e
        return out[:min(no, maxout)], no

    @njit(cache=True)
    def _pt_tri(px, py, pz, ax, ay, az, bx, by, bz, cx, cy, cz):
        """Quadrat des Abstands Punkt - Dreieck (Ericson, Real-Time Collision Detection 5.1.5)."""
        abx, aby, abz = bx - ax, by - ay, bz - az
        acx, acy, acz = cx - ax, cy - ay, cz - az
        apx, apy, apz = px - ax, py - ay, pz - az
        d1 = abx * apx + aby * apy + abz * apz
        d2 = acx * apx + acy * apy + acz * apz
        if d1 <= 0 and d2 <= 0:
            return apx * apx + apy * apy + apz * apz
        bpx, bpy, bpz = px - bx, py - by, pz - bz
        d3 = abx * bpx + aby * bpy + abz * bpz
        d4 = acx * bpx + acy * bpy + acz * bpz
        if d3 >= 0 and d4 <= d3:
            return bpx * bpx + bpy * bpy + bpz * bpz
        vc = d1 * d4 - d3 * d2
        if vc <= 0 and d1 >= 0 and d3 <= 0:
            v = d1 / (d1 - d3) if d1 - d3 > 0 else 0.0
            qx, qy, qz = ax + v * abx - px, ay + v * aby - py, az + v * abz - pz
            return qx * qx + qy * qy + qz * qz
        cpx, cpy, cpz = px - cx, py - cy, pz - cz
        d5 = abx * cpx + aby * cpy + abz * cpz
        d6 = acx * cpx + acy * cpy + acz * cpz
        if d6 >= 0 and d5 <= d6:
            return cpx * cpx + cpy * cpy + cpz * cpz
        vb = d5 * d2 - d1 * d6
        if vb <= 0 and d2 >= 0 and d6 <= 0:
            w = d2 / (d2 - d6) if d2 - d6 > 0 else 0.0
            qx, qy, qz = ax + w * acx - px, ay + w * acy - py, az + w * acz - pz
            return qx * qx + qy * qy + qz * qz
        va = d3 * d6 - d5 * d4
        if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
            w = (d4 - d3) / ((d4 - d3) + (d5 - d6)) if (d4 - d3) + (d5 - d6) > 0 else 0.0
            qx, qy, qz = bx + w * (cx - bx) - px, by + w * (cy - by) - py, bz + w * (cz - bz) - pz
            return qx * qx + qy * qy + qz * qz
        if va + vb + vc <= 0.0:                 # flaechenloses Dreieck: naechste Ecke (die Nachbarn decken die Strecke ab)
            return min(apx * apx + apy * apy + apz * apz, bpx * bpx + bpy * bpy + bpz * bpz, cpx * cpx + cpy * cpy + cpz * cpz)
        den = 1.0 / (va + vb + vc)
        v = vb * den
        w = vc * den
        qx = ax + abx * v + acx * w - px
        qy = ay + aby * v + acy * w - py
        qz = az + abz * v + acz * w - pz
        return qx * qx + qy * qy + qz * qz

    @njit(cache=True)
    def _nearest(P, V, T, h, rmax, ex):
        """Je Punkt: Abstand zum Netz (hoechstens rmax) und Nummer des naechsten Dreiecks (-1: keins in rmax); das Dreieck
        ex[q] zaehlt fuer Punkt q nicht (-1: keins ausgenommen)."""
        lo, hi, g0, n, ks, ts = _grid(V, T, h, rmax)
        cnt = ks.shape[0]
        dist = np.empty(P.shape[0])
        idx = np.empty(P.shape[0], np.int64)
        for q in range(P.shape[0]):
            best = rmax * rmax
            bi = -1
            # nur die Zellen, die die Kugel mit Radius rmax beruehrt (bei kleinem rmax meist eine einzige)
            i0 = max(int((P[q, 0] - rmax - g0[0]) / h), 0)
            i1 = min(int((P[q, 0] + rmax - g0[0]) / h), n[0] - 1)
            j0 = max(int((P[q, 1] - rmax - g0[1]) / h), 0)
            j1 = min(int((P[q, 1] + rmax - g0[1]) / h), n[1] - 1)
            k0 = max(int((P[q, 2] - rmax - g0[2]) / h), 0)
            k1 = min(int((P[q, 2] + rmax - g0[2]) / h), n[2] - 1)
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    for k in range(k0, k1 + 1):
                        key = i + n[0] * (j + n[1] * k)
                        a = np.searchsorted(ks, key)
                        while a < cnt and ks[a] == key:
                            t = ts[a]
                            if t == ex[q]:
                                a += 1
                                continue
                            dd = _pt_tri(P[q, 0], P[q, 1], P[q, 2], V[T[t, 0], 0], V[T[t, 0], 1], V[T[t, 0], 2],
                                         V[T[t, 1], 0], V[T[t, 1], 1], V[T[t, 1], 2], V[T[t, 2], 0], V[T[t, 2], 1], V[T[t, 2], 2])
                            if dd < best:
                                best = dd
                                bi = t
                            a += 1
            dist[q] = math.sqrt(best)
            idx[q] = bi
        return dist, idx


def _cell(V, T, pad=0.0):
    """Zellgroesse des Suchgitters: etwa doppelte mittlere Kantenlaenge, aber so gross, dass alle Dreiecke zusammen hoechstens
    ~8 Zellen je Dreieck belegen (sonst belegt eine einzige 20-mm-Flaeche neben 0,02-mm-Rundungsdreiecken Millionen Zellen -
    Pyramide nach der Reparatur: die Pruefung hing)."""
    if not len(T):
        return 1.0
    E = np.linalg.norm(V[T[:, 1]] - V[T[:, 0]], axis=1)
    ext = float(np.max(V.max(0) - V.min(0))) if len(V) else 1.0
    h = max(float(np.median(E)) * 2.0, ext / 400.0, 1e-4)
    P = V[T]
    span = P.max(1) - P.min(1) + 2.0 * pad                 # Huelle je Dreieck (k, 3)
    budget = 8.0 * len(T) + 1e5                            # (span/h + 1)^3 ~ belegte Zellen je Dreieck, mindestens 1
    for _ in range(40):
        if float(np.prod(span / h + 1.0, axis=1).sum()) <= budget:
            break
        h *= 1.5
    return h


def self_hits(V, T, maxout=200000, active=None):
    """Selbstueberschneidungen eines geschlossenen Netzes -> (Paare (k, 2), Anzahl). Gemeinsame Kanten zaehlen nicht.
    active: nur Paare pruefen, an denen eines dieser Dreiecke (bool je Dreieck) beteiligt ist."""
    if not HAVE_NUMBA or len(T) < 2:
        return np.zeros((0, 2), np.int64), 0
    V = np.ascontiguousarray(V, dtype=np.float64)
    T = np.ascontiguousarray(T, dtype=np.int64)
    act = np.ones(len(T), np.bool_) if active is None else np.ascontiguousarray(active, dtype=np.bool_)
    scale = max(float(np.abs(V).max()), 1e-3)
    return _self_hits(V, T, _cell(V, T), 1e-13 * scale ** 3, maxout, act)


def nearest(P, V, T, rmax, exclude=None):
    """-> (Abstand je Punkt (hoechstens rmax), naechstes Dreieck oder -1); exclude: je Punkt ein Dreieck, das nicht zaehlt."""
    V = np.ascontiguousarray(V, dtype=np.float64)
    T = np.ascontiguousarray(T, dtype=np.int64)
    P = np.ascontiguousarray(P, dtype=np.float64).reshape(-1, 3)
    ex = (np.full(len(P), -1, np.int64) if exclude is None else np.ascontiguousarray(exclude, dtype=np.int64))
    return _nearest(P, V, T, max(_cell(V, T, rmax), rmax / 3.0), float(rmax), ex)


# ------------------------------------------------------------------ Netz-Hilfen
def _face_normals(V, T):
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    return n / np.maximum(ln, 1e-300)[:, None], 0.5 * ln


def _corner_angles(V, T):
    out = np.empty(T.shape)
    for k in range(3):
        p = V[T[:, k]]
        u = V[T[:, (k + 1) % 3]] - p
        w = V[T[:, (k + 2) % 3]] - p
        cu = np.einsum('ij,ij->i', u, w) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(w, axis=1), 1e-300)
        out[:, k] = np.arccos(np.clip(cu, -1.0, 1.0))
    return out


def miter(V, T, d, limit=MITER_LIMIT, tau=0.02, with_clamp=False, D=None):
    """Verschiebung je Punkt (Gehrung): kleinste Fehlerquadrate n_f . x = d ueber die anliegenden Flaechen (Gewicht =
    Eckwinkel); Richtungen mit kleinem Eigenwert (< tau * groesster, fast gleiche Normalen) zaehlen nicht, die Laenge ist auf
    limit * |d| begrenzt (feine Spitzen). Ebene Flaechen wandern genau um d, scharfe Kanten bleiben scharf.
    D = (dx, dy, dz) >= 0 mit max = |d|: je Achse eigene Werte - gerechnet in den Koordinaten, in denen die Scheibe/das Ellipsoid eine
    Kugel ist (Normale n -> D n / |D n|); Flaechen quer zu einer gesperrten Achse haben kein Gewicht, dort bleibt jeder Punkt liegen."""
    N, _ar = _face_normals(V, T)
    W = _corner_angles(V, T)
    if D is not None:
        nn = N
        N = N * (np.asarray(D, dtype=np.float64) / abs(d))
        g = np.linalg.norm(N, axis=1)
        g = np.where(g > FLAT, g, 0.0)
        N = N / np.where(g > 0.0, g, 1.0)[:, None]
        W = W * (g * g)[:, None]
    nV = len(V)
    comp = ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))
    S = np.zeros((nV, 6))
    b = np.zeros((nV, 3))
    for k in range(3):
        idx = T[:, k]
        w = W[:, k]
        for c, (i, j) in enumerate(comp):
            S[:, c] += np.bincount(idx, weights=w * N[:, i] * N[:, j], minlength=nV)
        for i in range(3):
            b[:, i] += np.bincount(idx, weights=w * N[:, i], minlength=nV)
    A = np.empty((nV, 3, 3))
    A[:, 0, 0], A[:, 1, 1], A[:, 2, 2] = S[:, 0], S[:, 1], S[:, 2]
    A[:, 0, 1] = A[:, 1, 0] = S[:, 3]
    A[:, 0, 2] = A[:, 2, 0] = S[:, 4]
    A[:, 1, 2] = A[:, 2, 1] = S[:, 5]
    lam, U = np.linalg.eigh(A)
    keep = lam >= tau * np.maximum(lam[:, 2:3], 1e-300)
    coef = np.einsum('vki,vk->vi', U, b) / np.where(keep, lam, 1.0)
    X = np.einsum('vki,vi->vk', U, np.where(keep, coef, 0.0)) * d
    L = np.linalg.norm(X, axis=1)
    cap = limit * abs(d)
    s = np.where(L > cap, cap / np.maximum(L, 1e-300), 1.0)
    if D is not None:
        # zurueck in mm; Problemstelle = eine anliegende Flaeche verfehlt ihren Abstand (First, Umriss quer zur Achse: dort muesste
        # sich der Punkt teilen) - fast ebene Kuppen (Fehler unter 1/10 der Toleranz) nicht
        lim = 0.1 * abs(d)
        X = X * s[:, None] * (np.asarray(D, dtype=np.float64) / abs(d))
        bad = L > cap * (1.0 + 1e-9)
        for k in range(3):
            r = np.abs(np.einsum('ij,ij->i', nn, X[T[:, k]]) - d * g)
            bad[T[(r > lim) & (g > 0.0), k]] = True
        return (X, bad) if with_clamp else X
    if with_clamp:
        return X * s[:, None], L > cap * (1.0 + 1e-9)
    return X * s[:, None]


def _flipped(V0, V1, T, N0=None, a0=None):
    """Dreiecke, die durch den Versatz umgeklappt oder zu nichts geschrumpft sind. Schon im Original flaechenlose Dreiecke
    (drei Punkte auf einer Linie, nach Boolean-Rechnungen ueblich - Wichtel: 0,9 %) zaehlen nicht: ihre Normale gibt es nicht."""
    if N0 is None or a0 is None:
        N0, a0 = _face_normals(V0, T)
    N1, a1 = _face_normals(V1, T)
    ext = float(np.max(V0.max(0) - V0.min(0))) if len(V0) else 1.0
    tiny = 1e-14 * ext * ext
    return np.nonzero((a0 > tiny) & ((np.einsum('ij,ij->i', N0, N1) < 0.0) | (a1 < tiny)))[0]


def _vert_faces(T, nV):
    f = np.repeat(np.arange(len(T), dtype=np.int64), 3)
    v = T.ravel()
    o = np.argsort(v, kind='stable')
    ptr = np.zeros(nV + 1, np.int64)
    ptr[1:] = np.cumsum(np.bincount(v, minlength=nV))
    return ptr, f[o]


def _grow(T, sel, rings, ptr, idx):
    sel = sel.copy()
    for _ in range(rings):
        vs = np.unique(T[sel].ravel())
        if not len(vs):
            break
        cnt = ptr[vs + 1] - ptr[vs]
        starts = np.repeat(ptr[vs], cnt)
        off = np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        sel[idx[starts + off]] = True
    return sel


def kernel_points(r, level=None, balanced=True):
    """Ecken einer Kugel aus unterteiltem Oktaeder (Ecken auf den Achsen, auch +-z). Stufe 1 (18 Ecken) bis |r| <= KERNEL_FINE,
    sonst 2 (66 Ecken). balanced: so vergroessert, dass seine Flaechen hoechstens so weit innerhalb der Kugel liegen wie seine
    Ecken ausserhalb (Fehler gleich verteilt: Stufe 1 +-7,4 %, Stufe 2 +-1,8 % von r); sonst Ecken genau auf der Kugel."""
    if level is None:
        level = 1 if abs(r) <= KERNEL_FINE else 2
    P = [np.array(p, float) for p in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    F = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    for _ in range(level):
        mid = {}

        def m(a, b):
            k = (min(a, b), max(a, b))
            if k not in mid:
                v = P[a] + P[b]
                P.append(v / np.linalg.norm(v))
                mid[k] = len(P) - 1
            return mid[k]
        F = [t for a, b, c in F for t in ((a, m(a, b), m(c, a)), (m(a, b), b, m(b, c)), (m(c, a), m(b, c), c),
                                          (m(a, b), m(b, c), m(c, a)))]
    P = np.array(P)
    Fa = np.array(F)
    n = np.cross(P[Fa[:, 1]] - P[Fa[:, 0]], P[Fa[:, 2]] - P[Fa[:, 0]])
    h = np.abs(np.einsum('ij,ij->i', n / np.linalg.norm(n, axis=1)[:, None], P[Fa[:, 0]])).min()
    return P * (float(r) * (2.0 / (1.0 + h) if balanced else 1.0))


FLAT = 1e-3                  # Flaechen fast quer zu einer gesperrten Achse (Versatz unter 1/1000 der Toleranz): bleiben liegen


def _man(V, T):
    return mf.Manifold(mf.Mesh(vert_properties=np.ascontiguousarray(V, dtype=np.float32),
                               tri_verts=np.ascontiguousarray(T, dtype=np.uint32)))


def _arrays(M):
    mesh = M.to_mesh()
    P = np.asarray(mesh.vert_properties, dtype=np.float64)
    V = P[:, :3]
    T = np.asarray(mesh.tri_verts, dtype=np.int64)
    if P.shape[1] > 3 and len(mesh.merge_from_vert):           # Naehte (Eigenschafts-Punkte) schliessen
        rep = np.arange(len(V))
        rep[np.asarray(mesh.merge_from_vert, dtype=np.int64)] = np.asarray(mesh.merge_to_vert, dtype=np.int64)
        T = rep[T]
        used, T = np.unique(T, return_inverse=True)
        V = V[used]
        T = T.reshape(-1, 3)
    return V, T


def _weld(A):
    """Dreiecksfeld (n,3,3) -> (V, T) wie csg (Punkte auf 1e-5 mm zusammengelegt), Reihenfolge der Dreiecke bleibt."""
    pos = np.ascontiguousarray(A, dtype=np.float64).reshape(-1, 3)
    q = np.round(pos * 1e5).astype(np.int64)
    _u, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return pos[first], inv.reshape(-1, 3).astype(np.int64)


# ------------------------------------------------------------------ gerader Koerper: Versatz in 2D
def _is_prism(R):
    """Ist R (Achse = z) exakt ein gerader Koerper? Jede Flaeche steht senkrecht (Normale quer zu z) oder liegt ganz in der
    Boden- bzw. Deckebene. (Fruehere Stichprobe mit 5 Schnitten wie beim Aushoehlen hielt Koerper mit kleinen seitlichen
    Bohrungen fuer gerade - die Bohrung verschwand; Pruefung 2026-12-12.)"""
    V, T = _arrays(R)
    if not len(T):
        return False
    N, a = _face_normals(V, T)
    z = V[:, 2]
    z0, z1 = float(z.min()), float(z.max())
    ext = max(float(np.max(V.max(0) - V.min(0))), 1e-6)
    if z1 - z0 <= 1e-6 * ext:
        return False
    tz = 1e-6 * ext + 1e-7
    zt = z[T]
    cap = (np.abs(N[:, 2]) > 1.0 - 1e-6) & (np.all(np.abs(zt - z0) <= tz, axis=1) | np.all(np.abs(zt - z1) <= tz, axis=1))
    side = np.abs(N[:, 2]) <= 1e-6
    flat = a <= 1e-14 * ext * ext                         # flaechenlose Dreiecke aendern die Form nicht
    return bool(np.all(cap | side | flat))


def _off2(cs, d, du, dv):
    """Umriss um d (Vorzeichen; |d| = groesster Wert) versetzen, entlang u und v aber nur um du bzw. dv: dafuer so gestreckt, dass beide
    gleich sind. Gesperrte Achse: sehr weit gestreckt (Fehler unter 1e-6 mm)."""
    m = max(du, dv)
    if m <= 0.0:
        return cs
    fu, fv = (min(m / max(q, 1e-300), 1e5) for q in (du, dv))
    c = cs.scale((fu, fv)) if (fu, fv) != (1.0, 1.0) else cs
    c = c.offset(math.copysign(m, d), mf.JoinType.Miter, MITER_LIMIT, 0)
    return c.scale((1.0 / fu, 1.0 / fv)) if (fu, fv) != (1.0, 1.0) else c


def _prism(M, d, D=None):
    """Gerader Koerper (gleicher Querschnitt entlang z, x oder y): Umriss mit Gehrung versetzt, Hoehe +-d. -> Manifold/None"""
    from . import hollow
    for ax in (2, 0, 1):
        R, back = hollow._to_z(M, ax)
        if not _is_prism(R):
            continue
        b = R.bounding_box()
        cs = R.slice(0.5 * (b[2] + b[5]))
        if cs.is_empty():
            continue
        du, dv, dz = (abs(d),) * 3 if D is None else (np.abs(np.array(hollow._PERM[ax], dtype=np.float64)) @ np.asarray(D, dtype=np.float64)).tolist()
        dz = math.copysign(dz, d)
        z0, z1 = b[2] - dz, b[5] + dz
        if z1 - z0 <= 1e-4:
            raise OffsetError('Der Körper ist zu dünn für diese Toleranz.')
        c2 = cs.offset(d, mf.JoinType.Miter, MITER_LIMIT, 0) if D is None else _off2(cs, d, du, dv)
        if c2.is_empty() or c2.area() <= 1e-9:
            raise OffsetError('Bei dieser Toleranz bleibt vom Körper nichts übrig.')
        return back(mf.Manifold.extrude(c2, z1 - z0).translate((0.0, 0.0, z0)))
    return None


# ------------------------------------------------------------------ Kern
def _slim(L, tol, v0):
    """Splitter der Vereinigung entfernen (manifold.simplify) - mit Gegenprobe (0.181.0): an fast flachen Splittern zog es in seltenen
    Faellen eine ganze Flaeche um ein Vielfaches von tol mit (gedrehter Quader: 5 % der Toleranz fehlten), ebenso das Wiedereinlesen der
    Dreiecke beim Export. Genommen wird die erste Fassung, deren Inhalt auch eingelesen auf 1/200 des Versatzes stimmt, sonst die beste.
    L = gleichwertige Koerper, v0 = Inhalt des Originals."""
    v = L[0].volume()
    best = None
    for R in L:
        for t in (tol, 0.1 * tol, 0.01 * tol, 0.0):
            S = R.simplify(t) if t else R
            if S.status() != mf.Error.NoError or S.is_empty():
                continue
            f = max(abs(S.volume() - v), abs(_man(*_weld_vt(*_arrays(S))).volume() - v))
            if f <= 0.005 * abs(v - v0):
                return S
            if best is None or f < best[0]:
                best = (f, S)
    return best[1] if best is not None else L[0]


def _weld_vt(V, T):
    """Punkte wie beim Einlesen zusammenlegen (csg: 1e-5 mm), zusammengefallene Dreiecke weg"""
    W, U = _weld(V[T])
    return W, U[(U[:, 0] != U[:, 1]) & (U[:, 1] != U[:, 2]) & (U[:, 0] != U[:, 2])]


def _kernel(d, D):
    """Ecken des Koerpers, der ueber die Problemstellen wandert: Kugel, Scheibe (32 Ecken), Strecke oder Ellipsoid"""
    if D is None:
        return kernel_points(abs(d), balanced=False)
    D = np.asarray(D, dtype=np.float64)
    ax = np.nonzero(D > 0.0)[0]
    if len(ax) == 3:
        return kernel_points(1.0, level=2, balanced=False) * D
    n = 2 if len(ax) == 1 else 32
    w = np.arange(n) * (2.0 * math.pi / n)
    K = np.zeros((n, 3))
    K[:, ax[0]] = np.round(np.cos(w), 12) * D[ax[0]]
    if len(ax) == 2:
        K[:, ax[1]] = np.round(np.sin(w), 12) * D[ax[1]]
    return K


def offset_vt(V, T, d, info=None, E=None):
    """Versatz eines geschlossenen Netzes (V, T) um d mm. -> (V', T', gleiche_dreiecke) - gleiche_dreiecke=True heisst:
    T' ist T (jedes Dreieck behaelt seine Nummer, Farben bleiben). E = (dx, dy, dz): je Achse eigene Werte (D bei miter). Wirft OffsetError."""
    info = info if info is not None else {}
    t0 = time.time()
    _tick(0.05, 'Toleranz: Oberfläche wird versetzt ...')
    X, clamped = miter(V, T, d, with_clamp=True, D=E)
    D = V + X
    N0, a0 = _face_normals(V, T)
    if not HAVE_NUMBA:
        M = _man(V, T)
        if len(T) > MINK_MAX_TRIS:
            raise OffsetError('Für diese Form fehlt numba (Prüfung auf Überschneidungen).')
        K = mf.Manifold.hull_points(kernel_points(abs(d)) if E is None else
                                    np.concatenate([_kernel(d, E) + q for q in np.vstack([np.eye(3), -np.eye(3)]) * (1e-4 * abs(d))]))
        R = M.minkowski_sum(K) if d > 0 else M.minkowski_difference(K)
        info.update(method='minkowski')
        Vr, Tr = _check_result(R, info)
        return Vr, Tr, False
    _tick(0.15, 'Toleranz: Überschneidungen werden gesucht ...')
    fl = _flipped(V, D, T, N0, a0)
    pairs, n = self_hits(D, T)
    # Punkte, deren Flaechen sich gegenseitig aufheben (Messerkanten, Wand an Wand): sie wuerden stehen bleiben -> Problemstelle
    weak = np.linalg.norm(X, axis=1) < 0.5 * abs(d) if E is None else np.zeros(len(V), bool)       # (mit E steckt das schon in clamped)
    # gekappte Spitzen (Gehrung laenger als 2 |d|, z. B. Pyramiden-/Kegelspitze): sonst kippten alle anliegenden Flaechen
    # (Pyramide: Flaechen nur 0,050 statt 0,060 weiter) - wie Problemstellen oertlich exakt mit der Kugel
    weak_f = np.nonzero(np.any((weak | clamped)[T], axis=1) & (a0 > 0))[0]
    fl = np.union1d(fl, weak_f)
    # ganze Huellen, die durch den Versatz umgestuelpt sind (Inhalt wechselt das Vorzeichen) oder zu nichts werden: ein kleines
    # Teil beim Verkleinern bzw. ein kleiner Hohlraum beim Vergroessern - die Spiegelung an der Mitte laesst die Normalen
    # unveraendert, nur das Volumen verraet es (Pruefung 2026-12-12: Perle r 0,25 bei -0,3 blieb als umgestuelpte Huelle)
    inv = _inverted_shells(V, D, T)
    if len(inv):
        fl = np.union1d(fl, inv)
    info.update(flips=int(len(fl)), hits=int(n), weak=int(weak[np.unique(T)].sum()), clamped=int(clamped.sum()),
                inverted=int(len(inv)))
    if n == 0 and not len(fl):
        info.update(method='gehrung', t=time.time() - t0)
        return D, T, True
    # Problemstellen: dort bleibt das Netz am Original, die Flaechen kommen per Minkowski-Huelle dazu (bzw. weg)
    bp, bn = self_hits(V, T)
    nT = np.int64(len(T))
    base_keys = set((bp[:, 0] * nT + bp[:, 1]).tolist()) if bn else set()     # Paare, die schon im Original sich schneiden
    info['orig_hits'] = int(bn)
    bad = np.zeros(len(T), bool)
    bad[fl] = True
    if n:
        bad[pairs.ravel()] = True
    if bn:
        bad[bp.ravel()] = True        # (winzige Falten nach Boolean-Rechnungen, Wichtel: 8) gleich mit ausgleichen
    ptr, idx = _vert_faces(T, len(V))
    P = _grow(T, bad, RINGS, ptr, idx)
    ok = False
    for rnd in range(MAX_ROUNDS):
        _tick(0.25 + 0.03 * rnd, 'Toleranz: Problemstellen werden eingegrenzt ...')
        pin = np.zeros(len(V), bool)
        pin[T[P].ravel()] = True
        Dp = np.where(pin[:, None], V, D)
        fl2 = _flipped(V, Dp, T, N0, a0)
        p2, n2 = self_hits(Dp, T)
        nb = np.zeros(len(T), bool)
        nb[fl2] = True
        if n2 and base_keys:
            p2 = p2[~np.isin(p2[:, 0] * nT + p2[:, 1], np.fromiter(base_keys, np.int64))]
        if len(p2):
            nb[p2.ravel()] = True
        info['rounds'] = rnd + 1
        if not nb.any():
            ok = True
            break
        # ab der dritten Runde jede neue Problemstelle um einen Ring erweitern: breite Problemzonen (Text-Schild "Hallo" bei -0,15)
        # wuchsen sonst je Runde nur um eine Dreiecksreihe und wurden in 8 Runden nicht fertig
        P = P | _grow(T, nb, RINGS if rnd < 2 else 1, ptr, idx)
        if P.sum() > MAX_HULLS:
            break
    if not ok or P.sum() > MAX_HULLS:
        if P.sum() > MAX_HULLS:
            raise OffsetError('Diese Form ist für die Toleranz zu fein (%d Problemstellen). Nimm einen kleineren Wert.'
                              % int(P.sum()))
        raise OffsetError('Die Toleranz ließ sich an dieser Form nicht sauber berechnen.')
    Pf = np.nonzero(np.any(pin[T], axis=1))[0]
    if E is not None:                                      # Flaechen quer zur gesperrten Achse: die Scheibe liegt darin, nichts dazu
        Pf = Pf[np.linalg.norm(N0[Pf] * (np.asarray(E) / abs(d)), axis=1) > FLAT]
    # je Dreieck die Huelle aus Dreieck + Kugel (Ecken genau auf der Kugel, fuer alle gleich ausgerichtet - so passen die Huellen
    # benachbarter Dreiecke aufeinander und die Vereinigung bleibt schlank) und dazu das Dreieck +- d entlang seiner Normale: die
    # Flaeche selbst wandert damit exakt um d (auch grosse, z. B. Pyramide), nur die Rundung an Kanten und Spitzen ist
    # angenaehert - deren Punkte schiebt _snap danach genau auf den Abstand d. (Eine je Flaeche gedrehte Kugel machte Evoli
    # 597 000 statt 356 000 Dreiecke und doppelt so langsam.)
    K = _kernel(d, E)
    tri = V[T[Pf]]                                         # (k, 3, 3)
    nf = N0[Pf]
    nf = np.where(np.linalg.norm(nf, axis=1)[:, None] > 0.5, nf, 0.0) * abs(d)
    if E is not None:                                      # Punkt der Scheibe/des Ellipsoids, der am weitesten in Richtung der Normale liegt
        q = N0[Pf] * np.asarray(E)
        nf = q * np.asarray(E) / np.maximum(np.linalg.norm(q, axis=1), 1e-300)[:, None]
    prism = np.concatenate([tri + nf[:, None, :], tri - nf[:, None, :]], axis=1)       # (k, 6, 3)
    # nur grosse Dreiecke (Kante > 10 |d|) bekommen die exakten Flaechenpunkte: bei kleinen (Evoli) erzeugten sie in der
    # Vereinigung viele Splitter (580 000 statt 352 000 Dreiecke, 22 statt 12 s) - dort setzt _snap die Punkte ohnehin genau
    big = np.max(np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2), axis=1) > 10.0 * abs(d)
    order = _morton(tri.mean(1))                           # raeumlich geordnet: Nachbarn werden zuerst vereinigt

    def hulls(shake):
        rng = np.random.default_rng(1)

        def one(i):
            P = (tri[i][:, None, :] + K[None, :, :]).reshape(-1, 3)
            if big[i]:
                P = np.concatenate([P, prism[i]])
            return mf.Manifold.hull_points(P + rng.uniform(-shake, shake, P.shape) if shake else P)
        groups = []
        for s in range(0, len(order), GROUP):
            _tick(0.45 + 0.4 * s / max(len(order), 1), 'Toleranz: Problemstellen werden ausgeglichen ...')
            gm = mf.Manifold.batch_boolean([one(i) for i in order[s:s + GROUP]], mf.OpType.Add)
            gm.num_tri()                                   # gleich auswerten (sonst rechnet manifold alles auf einmal - langsamer)
            groups.append(gm)
        _tick(0.86, 'Toleranz: wird zusammengefügt ...')
        while len(groups) > 1:
            groups = [mf.Manifold.batch_boolean(groups[s:s + 8], mf.OpType.Add) for s in range(0, len(groups), 8)]
            for gm in groups:
                gm.num_tri()
        return groups[0] if groups else mf.Manifold()
    S1 = _man(Dp, T)
    done = []
    for shake in ((0.0,) if E is None else (0.0, 1e-6, 2e-6, 1e-5, 1e-4)):
        S2 = hulls(shake)
        R = S1 + S2 if d > 0 else S1 - S2
        if E is None:
            break
        # Scheibe und Strecke beruehren die alten Flaechen genau (anders als die Kugel); lag eine Flaeche nur um Haaresbreite schraeg zur
        # Achse, ging das Zusammenrechnen in etwa 1 % der Faelle daneben (gedrehter Quader: 15 % zu wenig). Darum zweimal: genau und
        # mit um 1e-6 mm verwackelten Punkten - es gilt das erste Ergebnis, das ein zweites bestaetigt.
        ok_ = R.status() == mf.Error.NoError
        same = [q for q in done if ok_ and abs(q[0] - R.volume()) <= 1e-4 * abs(d) * S1.surface_area()]     # (1/10000 des ganzen Versatzes)
        if same:
            R = same[0][1]
            break
        if ok_:
            done.append((R.volume(), R))
        info['shake'] = shake
    else:
        raise OffsetError('Die Toleranz ließ sich an dieser Form nicht sauber berechnen.')
    info.update(method='repariert', hulls=int(len(Pf)))
    if R.status() == mf.Error.NoError:
        R = _slim([R] + ([q for _v, q in done if q is not R] if E is not None else []), min(0.002, 0.03 * abs(d)), _man(V, T).volume())   # Splitter der Vereinigung weg (auf 0,002 mm genau)
    Vr, Tr = _check_result(R, info)
    _tick(0.92, 'Toleranz: Oberfläche wird geglättet ...')
    if E is None:                                          # (Scheibe: 32 Ecken genau auf dem Kreis - genau genug ohne Nachschieben)
        Vr = _snap(Vr, Tr, V, T, d, Dp[~pin], info)
    info['t'] = time.time() - t0
    return Vr, Tr, False


def _shell_labels(T, nV):
    """Zusammenhaengende Huelle je Dreieck (ueber gemeinsame Punkte)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    r = np.concatenate([T[:, 0], T[:, 1], T[:, 2]])
    c = np.concatenate([T[:, 1], T[:, 2], T[:, 0]])
    g = coo_matrix((np.ones(len(r), np.int8), (r, c)), shape=(nV, nV))
    _n, lab = connected_components(g, directed=False)
    return lab[T[:, 0]]


def _inverted_shells(V, D, T):
    """Dreiecke der Huellen, deren Inhalt durch den Versatz das Vorzeichen wechselt oder fast verschwindet."""
    if not len(T):
        return np.zeros(0, np.int64)
    lab = _shell_labels(T, len(V))
    nl = int(lab.max()) + 1

    def vol(P):
        a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        return np.bincount(lab, weights=np.einsum('ij,ij->i', a, np.cross(b, c)) / 6.0, minlength=nl)
    v0, v1 = vol(V), vol(D)
    bad = (np.sign(v0) != np.sign(v1)) | (np.abs(v1) <= 1e-9 * np.maximum(np.abs(v0), 1e-12))
    return np.nonzero(bad[lab])[0]


def _closest(P, V, T, idx):
    """Naechster Punkt auf dem Dreieck T[idx[i]] zu P[i] (Ericson 5.1.5, mit numpy fuer alle auf einmal)."""
    a, b, c = V[T[idx, 0]], V[T[idx, 1]], V[T[idx, 2]]
    ab, ac, ap = b - a, c - a, P - a
    d1, d2 = np.einsum('ij,ij->i', ab, ap), np.einsum('ij,ij->i', ac, ap)
    bp = P - b
    d3, d4 = np.einsum('ij,ij->i', ab, bp), np.einsum('ij,ij->i', ac, bp)
    cp = P - c
    d5, d6 = np.einsum('ij,ij->i', ab, cp), np.einsum('ij,ij->i', ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    den = va + vb + vc
    sden = np.where(np.abs(den) > 1e-300, den, 1.0)
    v_, w_ = vb / sden, vc / sden
    out = a + ab * v_[:, None] + ac * w_[:, None]                         # innen
    sdiv = lambda x, y: x / np.where(np.abs(y) > 1e-300, y, 1.0)      # noqa: E731
    m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)               # Kante bc
    out[m] = (b + (c - b) * sdiv(d4 - d3, (d4 - d3) + (d5 - d6))[:, None])[m]
    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)                             # Kante ac
    out[m] = (a + ac * sdiv(d2, d2 - d6)[:, None])[m]
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)                             # Kante ab
    out[m] = (a + ab * sdiv(d1, d1 - d3)[:, None])[m]
    m = (d6 >= 0) & (d5 <= d6)
    out[m] = c[m]
    m = (d3 >= 0) & (d4 <= d3)
    out[m] = b[m]
    m = (d1 <= 0) & (d2 <= 0)
    out[m] = a[m]
    return out


def _snap(Vr, Tr, V, T, d, kept, info):
    """Neue Punkte der Reparatur (von den Kugel-Huellen und ihren Schnittkanten) genau auf Abstand |d| zum Original schieben:
    die kleine Kugel ist ein Vielflaechner (+-7,4 % von d) - so liegen die Punkte auf der echten, glatten Versatzflaeche statt
    auf Kugel-Facetten (sonst feine Knicke, die die Kantenlinien der Ansicht zeigen). Punkte des gehrungsversetzten Netzes
    bleiben, wo sie sind; was danach kippen oder sich schneiden wuerde, bleibt ebenfalls."""
    if not HAVE_NUMBA or not len(Vr):
        return Vr
    q = lambda P: np.ascontiguousarray(np.asarray(P, dtype=np.float32)).view(np.dtype((np.void, 12))).ravel()  # noqa: E731
    new = np.nonzero(~np.isin(q(Vr), q(kept)))[0]
    used = np.zeros(len(Vr), bool)
    used[Tr.ravel()] = True
    new = new[used[new]]
    if not len(new):
        return Vr
    dist, idx = nearest(Vr[new], V, T, 4.0 * abs(d))
    ok = (idx >= 0) & (dist > 1e-9)
    new, dist, idx = new[ok], dist[ok], idx[ok]
    P = _closest(Vr[new], V, T, idx)
    dirn = Vr[new] - P
    ln = np.linalg.norm(dirn, axis=1)
    good = ln > 1e-9
    tgt = Vr.copy()
    tgt[new[good]] = P[good] + dirn[good] * (abs(d) / ln[good])[:, None]
    W = tgt.copy()
    f = np.ones(len(Vr))                                   # Anteil des Wegs je Punkt: bei Problemen halbiert (1, 1/2, 1/4, 0)
    nT = np.int64(len(Tr))
    moved = np.zeros(len(Vr), bool)
    moved[new[good]] = True
    act = np.any(moved[Tr], axis=1)                        # nur Dreiecke an verschobenen Punkten koennen neu kippen/schneiden
    bp, bn = self_hits(Vr, Tr, active=act)                 # (schon vorhandene Beruehrungen der Boolean-Rechnung zaehlen nicht)
    base = np.fromiter(set((bp[:, 0] * nT + bp[:, 1]).tolist()), np.int64) if bn else np.zeros(0, np.int64)
    N0, a0 = _face_normals(Vr, Tr)
    hist = []
    for _ in range(40):                                    # Kippen oder Schneiden: diese Punkte nur ein Stueck (zuletzt gar nicht)
        fl = _flipped(Vr, W, Tr, N0, a0)
        pairs, n = self_hits(W, Tr, active=act)
        if n:
            pairs = pairs[~np.isin(pairs[:, 0] * nT + pairs[:, 1], base)]
        hist.append((len(fl), len(pairs)))
        if not len(fl) and not len(pairs):
            break
        bad = np.unique(np.concatenate([Tr[fl].ravel(), Tr[pairs.ravel()].ravel()]))
        f[bad] = np.where(f[bad] > 0.3, f[bad] * 0.5, 0.0)
        W[bad] = Vr[bad] + (tgt[bad] - Vr[bad]) * f[bad, None]
    else:
        info['snap'] = 'aus %s' % hist
        return Vr
    info['snap'] = int(len(new))
    info['snap_back'] = int((f[new] == 0.0).sum())
    info['snap_part'] = int(((f[new] > 0.0) & (f[new] < 1.0)).sum())
    info['snap_rounds'] = hist
    return W


def _reverse(P):
    V, T = _arrays(P)
    return _man(V, T[:, ::-1])


def _merge_shells(M):
    """Sich beruehrende oder ueberschneidende Huellen zu einem Koerper vereinigen - Hohlraeume (innere Huellen mit negativem
    Inhalt, z. B. Magnet-Tasche, rundum geschlossene Aushoehlung) bleiben dabei erhalten, Inseln in Hohlraeumen auch.
    -> neues Manifold oder None (nichts zu tun). (Erste Fassung vereinigte alle Huellen samt Hohlraum: der Hohlraum war weg.)"""
    parts = M.decompose()
    if len(parts) < 2:
        return None
    vols = [p.volume() for p in parts]
    pos = [p for p, v in zip(parts, vols) if v > 0]
    neg = [p for p, v in zip(parts, vols) if v < 0]
    if len(pos) < 2:
        return None
    boxes = [np.asarray(p.bounding_box(), dtype=np.float64) for p in pos]
    eps = 1e-4
    touch = False
    for i in range(len(pos)):
        for j in range(i + 1, len(pos)):
            a, b = boxes[i], boxes[j]
            if np.any(a[:3] > b[3:] + eps) or np.any(b[:3] > a[3:] + eps):
                continue
            if pos[i].min_gap(pos[j], eps) <= 1e-6:
                touch = True
                break
        if touch:
            break
    if not touch:
        return None
    U = mf.Manifold.batch_boolean(pos, mf.OpType.Add)
    if neg:
        C = mf.Manifold.batch_boolean([_reverse(p) for p in neg], mf.OpType.Add)
        inner = [p for p in pos if (p ^ C).volume() > 0.999 * p.volume()]     # Inseln in einem Hohlraum
        U = U - C
        if inner:
            U = U + mf.Manifold.batch_boolean(inner, mf.OpType.Add)
    if U.status() != mf.Error.NoError or U.is_empty():
        return None
    return U


CRACK_EPS = 1e-3            # mm: Risse der Breite null (zwei Waende genau aufeinander) mit einer so kleinen Kugel fuellen


def _fill_cracks(M, info=None):
    """Risse und Lamellen der Breite null fuellen: zwei Waende liegen genau aufeinander (z. B. zwischen den Farbteilen einer
    Gruppe - Wichtel: 382 Punkte). Dort heben sich die Flaechen-Richtungen auf; beim Verkleinern ginge der Riss zu einem
    Schlitz auf, beim Vergroessern bliebe eine Naht. Die Flaechen werden mit einer 0,001-mm-Kugel vereinigt (Minkowski-Huelle
    je Dreieck): der Riss ist zu, der Koerper sonst unveraendert (hoechstens 0,001 mm an der Rissmuendung)."""
    V, T = _arrays(M)
    if not len(T):
        return M
    if not HAVE_NUMBA:
        return M
    X = miter(V, T, 1.0)
    weak = np.linalg.norm(X, axis=1) < 0.5
    N, a = _face_normals(V, T)
    ext = float(np.max(V.max(0) - V.min(0)))
    ok = a > 1e-14 * ext * ext
    # Haut = die Mitte eines Dreiecks liegt genau auf einem anderen, entgegengesetzt gerichteten Dreieck (auch wenn beide
    # Waende eigene Punkte haben - Wichtel: Schlitze zwischen den Farbteilen)
    cand = np.nonzero(ok)[0]
    tol = max(1e-6 * ext, 1e-6)
    dd, other = nearest(V[T[cand]].mean(1), V, T, 4.0 * tol, exclude=cand)
    hit = (other >= 0) & (dd <= tol)
    hit[hit] = np.einsum('ij,ij->i', N[cand[hit]], N[other[hit]]) < -0.9
    sheet = np.zeros(len(T), bool)
    sheet[cand[hit]] = True
    sheet[other[hit]] = True
    sheet |= np.all(weak[T], axis=1)
    F = np.nonzero(sheet & ok)[0]
    if not len(F):
        return M
    K = kernel_points(CRACK_EPS, 1)
    hs = [mf.Manifold.hull_points((t[:, None, :] + K[None, :, :]).reshape(-1, 3)) for t in V[T[F]]]
    R = M + mf.Manifold.batch_boolean(hs, mf.OpType.Add)
    if R.status() != mf.Error.NoError or R.is_empty():
        return M
    if info is not None:
        info['cracks'] = int(len(F))
    return R


STRETCH = 20.0              # so verschieden duerfen drei Werte hoechstens sein, um in gestreckten Koordinaten zu rechnen


def offset_manifold(M, d):
    """Geschlossener Koerper (manifold3d) um d mm versetzt -> Manifold (fuer den 3MF-Export der Teile einer Gruppe)."""
    V, T = _arrays(M)
    if not len(T):
        return M
    Ar, _rc, _info = offset_tris(V[T], d)
    R = csg.manifold_from_arrays(Ar, np.zeros(len(Ar), dtype=np.int64))
    if R is None:
        raise OffsetError('Die Toleranz ergab keinen geschlossenen Körper.')
    return R


def _morton(c):
    """Reihenfolge der Punkte entlang einer Z-Kurve (raeumlich benachbart = in der Liste benachbart)."""
    if not len(c):
        return np.zeros(0, np.int64)
    q = ((c - c.min(0)) / max(float((c.max(0) - c.min(0)).max()), 1e-12) * 1023).astype(np.int64)

    def spread(x):
        x = x & 0x3ff
        x = (x | (x << 16)) & 0x30000ff
        x = (x | (x << 8)) & 0x300f00f
        x = (x | (x << 4)) & 0x30c30c3
        return (x | (x << 2)) & 0x9249249
    return np.argsort(spread(q[:, 0]) | (spread(q[:, 1]) << 1) | (spread(q[:, 2]) << 2), kind='stable')


def _check_result(R, info):
    if R.status() != mf.Error.NoError:
        raise OffsetError('Die Toleranz ergab keinen geschlossenen Körper (%s).' % R.status())
    parts = R.decompose() if not R.is_empty() else []
    if len(parts) > 1:
        keep = [p for p in parts if abs(p.volume()) > 1e-6]  # Reste ohne Inhalt (Wand genau so dick wie 2 |d|) weglassen
        if len(keep) < len(parts):
            info['dropped'] = len(parts) - len(keep)
            R = mf.Manifold.compose(keep) if keep else mf.Manifold()
    if R.is_empty() or R.volume() <= 1e-6:
        raise OffsetError('Bei dieser Toleranz bleibt vom Körper nichts übrig.')
    V, T = _arrays(R)
    info['tris'] = int(len(T))
    return V, T


def offset_tris(A, d, cols=None):
    """Dreiecksfeld A (n,3,3) in mm (geschlossen) um d mm versetzen. -> (A', Farben je Dreieck oder None, info).
    Farben: bleibt jedes Dreieck erhalten, wandert seine Farbe mit; sonst bekommt jedes neue Dreieck die Farbe des naechsten
    alten (Mehrfarbige Gruppen). d = Zahl oder (dx, dy, dz) (siehe oben: Achsen ausnehmen)."""
    if mf is None:
        raise OffsetError('manifold3d fehlt')
    d = clean(d) or 0.0
    D = None
    if isinstance(d, tuple):
        up, dn = tuple(max(v, 0.0) for v in d), tuple(min(v, 0.0) for v in d)
        if any(up) and any(dn):                            # erst groesser, dann kleiner
            B, rc, info = offset_tris(A, up, cols)
            B, rc, i2 = offset_tris(B, dn, rc)
            i2['t_total'] += info['t_total']
            return B, rc, i2
        D = np.abs(np.asarray(d, dtype=np.float64))
        if D.min() * STRETCH >= D.max():                   # alle drei Achsen, verschiedene Werte: gestreckt ist es wieder eine Kugel
            f = D.max() / D
            Ar, rc, info = offset_tris(np.asarray(A, dtype=np.float64).reshape(-1, 3, 3) * f, math.copysign(D.max(), sum(d)), cols)
            return Ar / f, rc, dict(info, d=d)
        d = math.copysign(D.max(), sum(d))
    info = dict(d=float(d), n_in=int(len(A)))
    t0 = time.time()
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
    V, T = _weld(A)
    good = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
    M = _man(V, T[good]) if good.any() else None
    same_order = bool(good.all())
    if M is None or M.status() != mf.Error.NoError or M.is_empty() or M.volume() <= 0:
        M = csg.manifold_from_arrays(A, np.zeros(len(A), dtype=np.int64), repair=True)
        if M is None:
            raise OffsetError('Der Körper ist nicht geschlossen. Schließe oder repariere ihn zuerst.')
        V, T = _arrays(M)
        same_order = False
    else:
        T = T[good]
    U = _merge_shells(M)
    if U is not None:
        # mehrere sich beruehrende Huellen (Teile einer mehrfarbigen Gruppe Wand an Wand, Wichtel: 9): die Toleranz gilt fuer
        # den ganzen Koerper - erst vereinigen, sonst heben sich an den inneren Waenden die Richtungen auf
        M = U
        V, T = _arrays(M)
        same_order = False
    Mf = _fill_cracks(M, info)                           # (die Vereinigung hinterlaesst oft Haeute ohne Dicke zwischen den Teilen)
    if Mf is not M:
        M = Mf
        V, T = _arrays(M)
        same_order = False
    R = _prism(M, d, D)
    if R is not None:
        info.update(method='prisma')
        Vr, Tr = _check_result(R, info)
        same = False
    else:
        Vr, Tr, same = offset_vt(V, T, d, info, D)
    Ar = Vr[Tr]
    rc = None
    if cols is not None:
        cols = list(cols)
        if same and same_order:
            rc = cols
        else:
            V0, T0 = _weld(A)
            keep = (T0[:, 0] != T0[:, 1]) & (T0[:, 1] != T0[:, 2]) & (T0[:, 0] != T0[:, 2])
            src = np.nonzero(keep)[0]
            if HAVE_NUMBA:
                _dd, near = nearest(Ar.mean(1), V0, T0[keep], 3.0 * abs(d) + 0.05)
            else:
                near = np.zeros(len(Ar), np.int64)
            rc = [cols[int(src[i])] if i >= 0 else cols[0] for i in near.tolist()]
    info['t_total'] = time.time() - t0
    return Ar, rc, info


# ------------------------------------------------------------------ am Objekt
def clean(v):
    """Gueltiger, hashbarer Wert des Merkmals offs: None (keine Toleranz), eine Zahl (alle Achsen gleich) oder (dx, dy, dz)"""
    try:
        q = tuple(float(x) for x in v) if isinstance(v, (tuple, list, np.ndarray)) else (float(v or 0.0),) * 3
    except (TypeError, ValueError):
        return None
    if len(q) != 3 or any(x != x or abs(x) > 1e3 for x in q):
        return None
    q = tuple(0.0 if abs(x) < 1e-9 else x for x in q)
    if not any(q):
        return None
    return q[0] if max(q) - min(q) < 1e-9 else q


def vec(o):
    """Toleranz je Seite entlang der eigenen Achsen (dx, dy, dz) in mm"""
    v = clean(o.params.get('offs'))
    return v if isinstance(v, tuple) else (v or 0.0,) * 3


def offs(o):
    """Toleranz je Seite: die Zahl bzw. (je Achse verschieden) der Wert mit dem groessten Betrag - 0.0 heisst: keine Toleranz"""
    return max(vec(o), key=abs)


def actual_size(o):
    """Groesse, wie die Felder B/T/H sie zeigen: mit Toleranz (size + 2 d)."""
    return [float(v) + 2.0 * d for v, d in zip(o.size, vec(o))]


def own_axes(o):
    """Zu jeder Raumachse X, Y, Z die eigene Achse des Objekts: gedreht um 90 Grad genau die passende, schraeg gedreht die naechstliegende"""
    import itertools
    R = np.abs(np.asarray(o.rot_mat(), dtype=np.float64))        # Spalte j = eigene Achse j im Raum
    return max(itertools.permutations(range(3)), key=lambda q: round(sum(R[i, q[i]] for i in range(3)), 9))


def own_block(o, block):
    """Gesperrte Achsen: im Raum gemeint (X, Y, Z wie auf der Arbeitsflaeche), gerechnet wird in den eigenen Achsen des Objekts -> je
    eigene Achse True/False."""
    out = [False] * 3
    for i, j in enumerate(own_axes(o)):
        out[j] = bool(block[i])
    return tuple(out)


# Quader, Zylinder und Kugel tragen die Toleranz in ihren Massen. Damit "Zuruecksetzen" sie wieder herausrechnen kann (0.181.0), merken sie
# sich ihren Anteil: params['tolg'] = (dx, dy, dz) je Seite, mit Kantenabrundung dazu (Radius vorher, jetzt, Schritte).
IN_SIZE = ('box', 'cylinder', 'sphere')


def clean_g(v):
    """Gueltiger, hashbarer Wert von tolg oder None"""
    try:
        q = tuple(float(x) for x in v)
    except (TypeError, ValueError):
        return None
    if len(q) not in (3, 6) or any(x != x or abs(x) > 1e3 for x in q):
        return None
    q = tuple(0.0 if abs(x) < 1e-9 else x for x in q[:3]) + q[3:]
    if len(q) == 6:
        q = q[:5] + (int(q[5]),)
        if abs(q[3] - q[4]) < 1e-9:
            q = q[:3]
    return q if len(q) == 6 or any(q) else None


def in_size(o):
    """Anteil der Toleranz, der in den Massen steckt (je Seite, eigene Achsen), und der Eintrag zur Kantenabrundung oder None"""
    q = clean_g(o.params.get('tolg')) if o.kind in IN_SIZE and o.params.get('tolg') else None
    return (q[:3], q[3:] or None) if q else ((0.0, 0.0, 0.0), None)


def _round_ok(o, rec):
    """Gehoert der gemerkte Radius noch zur Abrundung des Objekts (niemand hat sie inzwischen geaendert)?"""
    ra = o.params.get('rnda')
    if not ra:
        return rec[1] < 0.05
    return abs(float(ra[0]) - rec[1]) < 1e-6 and int(ra[1]) == rec[2]


def total(o):
    """Ganze Toleranz des Objekts: Aenderung der Masse in mm entlang X, Y, Z (Raum)"""
    t = [2.0 * (a + b) for a, b in zip(vec(o), in_size(o)[0])]
    return [0.0 if abs(t[j]) < 1e-9 else t[j] for j in own_axes(o)]


def reset(o):
    """Toleranz ganz entfernen: das Objekt ist wieder so gross wie ohne (Knopf "Zuruecksetzen"). Die Unterseite bleibt liegen. -> False,
    wenn es keine hat"""
    if not any(total(o)):
        return False
    g, rec = in_size(o)
    dz = g[2] + vec(o)[2]
    o.size = [max(0.1, round(float(v) - 2.0 * d, 9)) for v, d in zip(o.size, g)]
    if rec is not None and _round_ok(o, rec):
        o.params['rnda'] = (rec[0], rec[2])
    o.params.pop('tolg', None)
    o.params.pop('offs', None)
    if not _tilted(o):
        o.pos[2] -= dz
    o.touch()
    return True


def _tilted(o):
    return abs(o.rot[0]) > 1e-9 or abs(o.rot[1]) > 1e-9


def exact_size_kind(o, block=None):
    """Ist "Masse um die Toleranz aendern" schon der exakte Versatz? (Quader, runder Zylinder, Kugel ohne Merkmale) block = gesperrte
    eigene Achsen: dann nur der scharfkantige Quader und der Zylinder, dessen Kreis rund bleibt."""
    p = o.params
    if block is not None and any(block) and (p.get('rnda') or not (o.kind == 'box' or (o.kind == 'cylinder' and block[0] == block[1]))):
        return False
    if (o.wrap is not None or o.sel_base is not None or o.fillet_src is not None or o.merge_members
            or any(p.get(k) for k in FEATURE_KEYS)):
        return False
    if o.kind == 'box':
        return not p.get('inner')
    if o.kind == 'cylinder':
        return not p.get('inner') and int(p.get('sides', 32) or 32) >= 24 and abs(o.size[0] - o.size[1]) < 1e-6
    if o.kind == 'sphere':
        return int(p.get('detail', 20) or 20) >= 16 and max(o.size) - min(o.size) < 1e-6
    return False


from collections import OrderedDict
_CACHE = OrderedDict()      # (id(Netz), Groesse, d) -> (Netz, Ergebnis, Meldung); mehrere Objekte mit demselben Netz stoeren sich nicht
CACHE_MAX = 48              # so viele bleiben immer ...
CACHE_BYTES = 200 * 1024 * 1024      # ... mehr nur, solange sie zusammen nicht groesser sind
HEAVY = 3000                # ab so vielen Dreiecken rechnet das Programm die Toleranz mit Fortschritt (ui._tol_prepare)
_DISK = dict(on=True)
_RUN = [0]                  # laeuft gerade eine Toleranz-Rechnung? (die Fortschrittsanzeige zeichnet zwischendurch neu)


def _ckey(base, o):
    return (id(base), tuple(round(abs(float(v)), 6) for v in o.size), tuple(round(v, 9) for v in vec(o)))


def _mem(o, base):
    """Zuletzt gerechnetes Netz dieses Objekts (Netz, Ergebnis, Meldung), wenn es noch gilt. Seit 0.181.0 merkt es sich jedes Objekt selbst:
    der gemeinsame Zwischenspeicher fasste 48 Netze - ab 49 Objekten mit Toleranz rechnete jedes Bild alle neu (Nutzer: "verlangsamt
    objekte massiv ... bei größeren projekten")."""
    q = getattr(o, '_tolm', None)
    return q if q is not None and q[0] is base and q[3] == _ckey(base, o) else None


def _put(o, key, base, m, msg):
    from . import npmesh
    o._tolm = (base, m, msg, key)
    n = 0 if m is None else len(m)
    _CACHE[key] = (base, m, msg, n * (100 if n > npmesh.NP_LIMIT else 700))         # grob geschaetzte Bytes
    _CACHE.move_to_end(key)
    tot = sum(c[3] for c in _CACHE.values())
    while len(_CACHE) > CACHE_MAX and (tot > CACHE_BYTES or len(_CACHE) > 4000):
        tot -= _CACHE.popitem(last=False)[1][3]


def _preview(o, base):
    """Waehrend des Ziehens an Griffen: nichts neu rechnen - das zuletzt gerechnete Netz (sonst die Form ohne Toleranz) so gestreckt, dass
    die Aussenmasse stimmen. Der Rand ist dabei um hoechstens ein paar Hundertstel falsch; genau gerechnet wird beim Loslassen
    (drop_previews, ui._tol_prepare)."""
    from . import npmesh
    d2 = 2.0 * np.asarray(vec(o))
    s = np.asarray([abs(float(v)) for v in o.size], dtype=np.float64)
    q = getattr(o, '_tolm', None)
    ok = q is not None and q[0] is base and q[1] is not None and q[3][2] == _ckey(base, o)[2]
    o._cache['of_prev'] = True
    if len(base) > PREVIEW_MAX:
        return q[1] if ok else None                      # grosse Netze: das vorige unveraendert (es liegt schon in der Grafikkarte)
    src, f = base, (s + d2) / s
    if ok:
        s0 = np.asarray(q[3][1])
        src, f = q[1], (s + d2) / s * s0 / (s0 + d2)
    U = npmesh.tri_array(src)
    return npmesh.LazyBase((np.asarray(U, dtype=np.float64).reshape(-1, 3, 3) * f).astype(np.float32), npmesh.tri_colors(src))


def drop_previews(objs):
    """Nach dem Ziehen: Vorschau-Netze verwerfen, das naechste Bild nimmt die genauen"""
    for o in objs:
        if o._cache.get('of_prev'):
            o._cache.clear()                             # (Rueckgaengig-Schritte teilen sich diesen Speicher)
            o.touch()


def cached(o):
    """Liegt das Netz mit der Toleranz von o fertig im Zwischenspeicher (oder hat o keine Toleranz)?"""
    if abs(offs(o)) < 1e-12 or mf is None:
        return True
    m = o._base_unoffset()
    c = _mem(o, m) or _CACHE.get(_ckey(m, o))
    return c is not None and c[0] is m


def _disk_key(base, size, d):
    from . import npmesh
    U = np.ascontiguousarray(npmesh.tri_array(base), dtype=np.float32)
    h = hashlib.sha1(b'versatz2')
    h.update(U.tobytes())
    cols = npmesh.tri_colors(base)
    if cols is not None:
        h.update(repr(cols).encode('utf-8'))
    h.update(repr((tuple(round(float(v), 6) for v in size),
                   tuple(round(float(v), 9) for v in d) if isinstance(d, tuple) else round(float(d), 9))).encode('ascii'))
    return 'v_' + h.hexdigest()


def base_polys(o, base, strict=False):
    """Einheits-Netz des Objekts mit Toleranz (gecacht je Grundnetz, Groesse und d; grosse Ergebnisse auch auf der Platte im
    Gruppen-Zwischenspeicher, damit das Oeffnen nicht neu rechnet). Geht es nicht: None (Koerper ohne Toleranz) bzw. mit
    strict die Meldung als OffsetError."""
    from . import npmesh, roundfeat
    d = clean(o.params.get('offs'))
    if d is None or mf is None or not base:
        return None
    size = np.asarray([abs(float(v)) for v in o.size], dtype=np.float64)
    c = _mem(o, base)
    if c is None:
        key = _ckey(base, o)
        c = _CACHE.get(key)
        if c is not None and c[0] is base:
            _CACHE.move_to_end(key)
            o._tolm = c[:3] + (key,)
        else:
            c = None
    if c is not None:
        if strict and c[2]:
            raise OffsetError(c[2])
        return c[1]
    if _RUN[0] and not strict:
        # waehrend einer laufenden Rechnung zeichnet die Fortschrittsanzeige neu: dann nicht noch einmal ineinander rechnen
        # (Evoli nach Groessenaenderung: sonst 47 s statt 11 s und "Abbrechen" wirkungslos) - vorerst ohne Toleranz zeigen
        return None
    if roundfeat.PREVIEW and not strict:
        return _preview(o, base)
    U0 = npmesh.tri_array(base)
    m, msg = None, ''
    cols = npmesh.tri_colors(base)
    dk = None
    try:
        from . import scene as sc
        if _DISK['on'] and len(U0) > 20000:
            dk = _disk_key(base, size, d)
            hit = sc._gcache_get(dk)
            if hit is not None:
                Ah, ci, cl = hit
                rc = None if (len(cl) == 1 and cl[0] is None) else [cl[i] for i in ci.tolist()]
                m = npmesh.LazyBase(Ah.astype(np.float32), rc)
        if m is None:
            A = np.asarray(U0, dtype=np.float64).reshape(-1, 3, 3) * size
            _RUN[0] += 1
            try:
                Ar, rc, info = offset_tris(A, d, cols)
            finally:
                _RUN[0] -= 1
            LAST['info'] = info
            U = (Ar / size).astype(np.float32)
            if len(U) > npmesh.NP_LIMIT:
                m = npmesh.LazyBase(U, rc)
            else:
                P = list(map(tuple, U.astype(np.float64).reshape(-1, 3).tolist()))
                it = iter(P)
                rcl = rc if rc is not None else [None] * len(U)
                m = [([a, b, c_], col) for a, b, c_, col in zip(it, it, it, rcl)]
            if dk is not None:
                if rc is None:
                    sc._gcache_put(dk, U, np.zeros(len(U), dtype=np.int64), [None])
                else:
                    names = sorted(set(rc), key=lambda x: str(x))
                    pos = {n: i for i, n in enumerate(names)}
                    sc._gcache_put(dk, U, np.asarray([pos[x] for x in rc], dtype=np.int64), names)
    except OffsetError as ex:
        msg = str(ex)
    except Exception as ex:   # noqa - lieber ohne Toleranz zeigen als abstuerzen
        msg = 'Die Toleranz konnte nicht berechnet werden (%s).' % repr(ex)[:120]
    LAST['error'] = msg
    _put(o, key, base, m, msg)
    if strict and msg:
        raise OffsetError(msg)
    return m


def pending(o, limit=None):
    """Hat o eine Toleranz, deren Netz noch nicht berechnet ist, und ist das Netz gross (Rechnung dauert merklich)?"""
    if abs(offs(o)) < 1e-12 or mf is None:
        return False
    m = o._base_unoffset()
    if not m or len(m) <= (HEAVY if limit is None else limit):
        return False
    c = _mem(o, m) or _CACHE.get(_ckey(m, o))
    return not (c is not None and c[0] is m)


def apply(o, delta, block=(False, False, False)):
    """Toleranz-Knopf: jedes Mass von o um delta mm aendern (+ groesser, - kleiner), d. h. jede Flaeche um delta / 2.
    Die Unterseite bleibt liegen (wie beim Feld H), ausser das Objekt ist um X/Y gekippt. block = Raumachsen X, Y, Z ohne Toleranz.
    -> dict(way, d_total, old, new, dd, block). Wirft OffsetError - dann ist o unveraendert."""
    d = 0.5 * float(delta)
    if all(block):
        raise OffsetError('X, Y und Z sind alle ausgenommen - so gibt es nichts zu ändern.')
    own = own_block(o, block)
    dv = [0.0 if b else d for b in own]
    if o.kind == 'image':
        raise OffsetError('Bild-Ebenen haben keine Toleranz.')
    old = actual_size(o)
    new = [v + 2.0 * q for v, q in zip(old, dv)]
    if min(v for v, b in zip(new, own) if not b) < 0.1:
        raise OffsetError('Das Objekt ist zu klein für diese Toleranz (kleinstes Maß %s mm).' % _de(min(old)))
    keep = (list(o.size), list(o.pos), dict(o.params))
    try:
        if exact_size_kind(o, own) and not (any(own) and offs(o)):
            way = 'size'
            o.size = [float(v) + 2.0 * q for v, q in zip(o.size, dv)]
            g, rec = in_size(o)
            ra = o.params.get('rnda')
            if rec is None or not _round_ok(o, rec):
                rec = (float(ra[0]), float(ra[0]), int(ra[1])) if ra else None
            if rec:                                        # Kantenabrundung waechst mit (bzw. schrumpft; unter 0,05 mm: scharf)
                # Rundung: Radius + d; Fase (0 Schritte, 45 Grad): die Fasenflaeche wandert um d, ihr Schenkel um (2 - Wurzel 2) d
                r = rec[1] + (d if rec[2] > 0 else (2.0 - math.sqrt(2.0)) * d)
                rec = (rec[0], r if abs(r - rec[0]) > 1e-9 else rec[0], rec[2])
                if r < 0.05:
                    o.params.pop('rnda', None)
                else:
                    o.params['rnda'] = (rec[1], rec[2])
            g = clean_g(tuple(a + b for a, b in zip(g, dv)) + (rec or ()))
            if g is None:
                o.params.pop('tolg', None)
            else:
                o.params['tolg'] = g
        else:
            way = 'offs'
            t = clean([v + q for v, q in zip(vec(o), dv)])
            if t is None:
                o.params.pop('offs', None)
            else:
                o.params['offs'] = t
        if not _tilted(o):
            o.pos[2] += dv[2]                              # Unterseite bleibt liegen
        o.touch()
        if way == 'offs' and offs(o):
            _strict(o)
    except Exception:
        o.size, o.pos, o.params = keep
        o.touch()
        raise
    return dict(way=way, d_total=offs(o), old=old, new=actual_size(o), dd=float(delta), block=tuple(bool(b) for b in block))


def _strict(o):
    """Toleranz am Objekt sofort rechnen (Fehler -> OffsetError), Ergebnis liegt danach im Zwischenspeicher."""
    m = o._base_unoffset()
    if not m:
        raise OffsetError('Das Objekt hat keine Flächen.')
    base_polys(o, m, strict=True)


def note(res):
    """Statuszeile nach dem Knopf: 'Toleranz +0,12 mm: 20 x 20 x 20 -> 20,12 x 20,12 x 20,12 mm (Rand je Seite +0,06 mm)'"""
    from .i18n import T
    a, b = res['old'], res['new']
    dd = res['dd']
    txt = T('Toleranz %s mm: %s → %s mm (Rand je Seite %s mm)') % (
        ('+' if dd > 0 else '−') + _de(abs(dd)),
        ' × '.join(_de(round(v, 3)) for v in a), ' × '.join(_de(round(v, 3)) for v in b),
        ('+' if dd > 0 else '−') + _de(abs(dd) / 2.0))
    aus = ', '.join('XYZ'[i] for i in range(3) if res['block'][i])
    if aus:
        txt += '  ' + T('ohne %s') % aus
    if res['way'] == 'offs':
        t = res['d_total']
        txt += '  ' + (T('insgesamt %s mm') % (('+' if t > 0 else '−') + _de(abs(2.0 * t))) if abs(t) > 1e-9
                       else T('Toleranz wieder entfernt'))
    return txt
