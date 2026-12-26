# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenrundung als nachtraeglich aenderbares MERKMAL einer Grundform (nicht destruktiv, wie die Zeitleiste in Fusion 360).

Das Objekt bleibt z. B. ein Zylinder; in params['rnd'] steht nur, WELCHE Kanten mit welchem Radius gerundet sind:
    params['rnd'] = ((Kennung, r, Schritte), ...)
Aendert man danach Details, Groesse oder Seitenzahl, wird die Grundform neu erzeugt und die Rundung neu berechnet.

Gerundet wird wie in CAD-Kernen mit der ROLLKUGEL (Rolling Ball) auf den echten Flaechen der Grundform - nicht auf Facetten:
  * Rotationskoerper (Zylinder, Kegel, Roehre, Halbkugel mit >= 16 Seiten): die Rundung eines Randes ist im Meridianschnitt
    exakt ein Kreis, der beide Profilkurven beruehrt. Das 2D-Profil wird gerundet (morphologisches Oeffnen/Schliessen nur an
    den gewaehlten Ecken) und danach mit der Detailzahl des Objekts gedreht -> gleiches Ergebnis bei 20 und 256 Details.
    Kennung: ('rev', z, rho) der Profilecke in Einheitskoordinaten.
  * Konvexe Koerper (Quader, Pyramide, Keil, Dach, Ikosaeder, Prismen/Kegel mit wenigen Seiten): je gewaehlter Kante ein
    exaktes Schneidwerkzeug (Ecke zwischen den Tangentialpunkten minus Zylinder), an Ecken, an denen sich drei oder mehr
    gewaehlte Kanten treffen und deren Flaechen alle beteiligt sind, eine Kugelecke. Kennung: ('cvx', n1, n2) = Normalen der
    beiden Flaechen in Einheitskoordinaten.
Alles andere (STL, zusammengefuegte Objekte, Sonderformen) rundet weiter das Netzverfahren (bevel2).
"""
import math

import numpy as np

from . import csg

SMOOTH_SIDES = 16          # ab so vielen Seiten gilt ein Zylinder/Kegel als rund (Rotationskoerper)
REV_KINDS = ('cylinder', 'cone', 'tube', 'dome')
CVX_KINDS = ('box', 'pyramid', 'wedge', 'roof', 'icosa', 'cylinder', 'cone')
LAST = {'missing': 0, 'info': '', 'eff': {}}
SKIP_LOOSE = False         # True: lose Splitterteile nach der Rundung NICHT entfernen (nur zur Fehlersuche)
_CACHE = {}
_EFF = {}                  # wie _CACHE: {Kennung: verwendeter Radius}, wo er kleiner ist als gewuenscht
_NETZ = {}                 # wie _CACHE: {Kennung: fillet.LAST['netz']} - wie gut das Runden ueber das Netz ging (seit 0.185.1)
_PREV = {}                 # (kind, params) -> letztes Ergebnis (Einheitskoordinaten) fuer die Vorschau beim Ziehen
PREVIEW = False            # True waehrend Ziehen an Griffen: nur das letzte Ergebnis skalieren (schnell), Ui rechnet beim Loslassen
PREVIEW_SHARP = False      # dazu (Verlauf-Regler, 0.112.5): gibt es noch kein Ergebnis zum Skalieren, die Form ungerundet zeigen


# ---------------------------------------------------------------- welches Modell?
def _plain(params):
    return {k: v for k, v in params.items() if k not in ('rnd', 'rnda', 'rndx', 'surf', 'offs', 'tolg')}


def _same_key(a, b, tol=1e-4):
    """Gleiche Kanten-Kennung? (bei 'cvx' duerfen die beiden Flaechennormalen vertauscht sein)"""
    if a[0] != b[0] or len(a) != len(b):
        return False
    if all(abs(x - y) < tol for x, y in zip(a[1:], b[1:])):
        return True
    if a[0] == 'cvx' and len(a) == 7:
        sw = tuple(b[4:7]) + tuple(b[1:4])
        return all(abs(x - y) < tol for x, y in zip(a[1:], sw))
    return False


def max_radius(o, mt=None):
    """Groesster sinnvoller Radius fuer 'alle Kanten' (mm): konvexe Form = 0,9 x Inkugelradius; sonst 0,45 x kleinstes Mass."""
    mt = mt or model_type(o)
    lim = 0.45 * min(float(v) for v in o.size)
    if mt == 'cvx':
        try:
            from scipy.optimize import linprog
            faces, _e, _V = _cvx_faces(o)
            A = np.asarray([list(F[0]) + [1.0] for F in faces])
            b = np.asarray([F[1] for F in faces])
            res = linprog([0, 0, 0, -1.0], A_ub=A, b_ub=b, bounds=[(None, None)] * 3 + [(0, None)])
            if res.success:
                lim = min(lim, 0.9 * float(res.x[3]))
        except Exception:  # noqa
            pass
    return max(lim, 1e-3)


def all_items(o, r, steps, mt=None):
    """Merkmal-Liste fuer ALLE Kanten der Grundform (Kantenabrundung in den Eigenschaften)."""
    mt = mt or model_type(o)
    if mt == 'rev':
        return tuple((('rev', round(z, 6), round(rho, 6)), float(r), int(steps)) for z, rho, _mm, _cv in rev_corners(o))
    if mt == 'cvx':
        faces, edges, _V = _cvx_faces(o)
        out = []
        for (i, j, _a, _b) in edges:
            k = ('cvx',) + tuple(round(float(x), 6) for x in faces[i][2]) + tuple(round(float(x), 6) for x in faces[j][2])
            out.append((k, float(r), int(steps)))
        return tuple(out)
    return ()


def items_of(o, mt=None):
    """Wirksame Merkmale: params['rnda'] = (r, Schritte) rundet ALLE Kanten (wird bei jeder Aenderung der Grundform neu
    bestimmt), einzelne Eintraege aus params['rnd'] (Selektives Glaetten) behalten ihren eigenen Radius."""
    rnd = tuple(o.params.get('rnd') or ())
    ra = o.params.get('rnda')
    if not ra:
        return rnd
    mt = mt or model_type(o)
    if mt is None:
        return rnd
    r = min(float(ra[0]), max_radius(o, mt))
    skip = [tuple(k) for k in (o.params.get('rndx') or ())]
    out = []
    for it in all_items(o, r, int(ra[1]), mt):
        if any(_same_key(k, it[0]) for k in skip):
            continue                                            # Kante liegt buendig an einem Nachbarteil der Gruppe
        for e in rnd:
            if _same_key(tuple(e[0]), it[0]):
                it = (it[0], float(e[1]), int(e[2]))
                break
        out.append(it)
    return tuple(out)


# ---------------------------------------------------------------- Gruppen: buendige / verdeckte Kanten auslassen
def _probes(o, mt):
    """Je Kante Messpunkte in lokalen mm: [(Kennung, [(p, n1, w1, n2, w2), ...])] - p auf der Kante, n = Flaechennormale,
    w = Richtung in der Flaeche von der Kante weg."""
    out = []
    if mt == 'cvx':
        faces, edges, _V = _cvx_faces(o)
        for (i, j, a, b) in edges:
            n1, n2 = faces[i][0], faces[j][0]
            d = b - a
            L = float(np.linalg.norm(d))
            if L < 1e-9:
                continue
            d = d / L
            w1, w2 = np.cross(n1, d), np.cross(n2, d)
            if np.dot(w1, n2) > 0:
                w1 = -w1
            if np.dot(w2, n1) > 0:
                w2 = -w2
            k = ('cvx',) + tuple(round(float(x), 6) for x in faces[i][2]) + tuple(round(float(x), 6) for x in faces[j][2])
            out.append((k, [(a + d * (L * t), n1, w1, n2, w2) for t in (0.1, 0.3, 0.5, 0.7, 0.9)]))
    elif mt == 'rev':
        f = _rev_frame(o)
        prof = [(r * f['sr'], (z - f['zc']) * f['sz']) for r, z in f['prof']]
        m = len(prof)
        for zu, ru, (rmm, zmm), _cv in rev_corners(o):
            k0 = min(range(m), key=lambda q: abs(prof[q][0] - rmm) + abs(prof[q][1] - zmm))
            pa, pc, pb = np.asarray(prof[k0 - 1]), np.asarray(prof[k0]), np.asarray(prof[(k0 + 1) % m])
            d1, d2 = pc - pa, pb - pc
            d1, d2 = d1 / max(np.linalg.norm(d1), 1e-12), d2 / max(np.linalg.norm(d2), 1e-12)
            sm = []
            for q in range(8):
                a = 2 * math.pi * (q + 0.37) / 8
                ca, sa = math.cos(a), math.sin(a)

                def v3(v2, pt=False):
                    x = np.array([v2[0] * ca, v2[0] * sa, v2[1]])
                    return x - np.array([f['cx'], f['cy'], 0.0]) if pt else x
                sm.append((v3(pc, True), v3((d1[1], -d1[0])), v3(-d1), v3((d2[1], -d2[0])), v3(d2)))
            out.append((('rev', round(zu, 6), round(ru, 6)), sm))
    return out


def _inside(T, P):
    """Punkte P (n,3) im geschlossenen Dreiecksnetz T (m,3,3)? (Strahlentest, ungerade Trefferzahl)"""
    P = np.asarray(P, dtype=np.float64)
    T = np.asarray(T, dtype=np.float64)
    if not len(T) or not len(P):
        return np.zeros(len(P), dtype=bool)
    d = np.array([0.5377, 0.2713, 0.7982])
    d /= np.linalg.norm(d)
    v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    ok = np.abs(a) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
    out = np.zeros(len(P), dtype=bool)
    for i, p in enumerate(P):
        s_ = p - v0
        u = inv * (s_ * h).sum(1)
        q = np.cross(s_, e1)
        v = inv * (q @ d)
        t = inv * (q * e2).sum(1)
        out[i] = bool(np.count_nonzero(ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)) % 2)
    return out


def flush_keys(o, others, eps=2e-3):
    """Kanten von o, die in der Gruppe nirgends frei liegen (buendig auf/an einem Nachbarteil oder ganz darin): diese werden
    bei der Gruppen-Rundung ausgelassen - sonst entstuende an der Naht (Wuerfel + Dach, Zylinder auf Platte) eine Rille.
    others: Liste von Dreiecksfeldern (m,3,3) der anderen Vollkoerper im selben Koordinatensystem wie o."""
    mt = model_type(o)
    if mt is None or not others:
        return ()
    sharp = o.clone()
    sharp.params = _plain(o.params)
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    F = np.asarray(o.flip, dtype=np.float64)
    pos = np.asarray(o.pos, dtype=np.float64)
    keys = []
    for key, sm in _probes(sharp, mt):
        pts = []
        for (p, n1, w1, n2, w2) in sm:
            for n, w in ((n1, w1), (n2, w2)):
                pts.append(R @ ((p + eps * n + 10 * eps * w) * F) + pos)
        pts = np.asarray(pts)
        ins = np.zeros(len(pts), dtype=bool)
        for T in others:
            mn, mx = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
            cand = np.all((pts >= mn) & (pts <= mx), axis=1) & ~ins
            if cand.any():
                ins[cand] = _inside(T, pts[cand])
        ins = ins.reshape(-1, 2)
        if np.all(ins[:, 0] | ins[:, 1]):
            keys.append(key)
    return tuple(keys)


def can_round(o):
    """Kann die Kantenabrundung dieses Objekt als Merkmal runden?"""
    return model_type(o) is not None or mesh_feature(o)


MESH_SKIP = ('group', 'mesh', 'text', 'screw')


def mesh_feature(o):
    """Grundform ohne exaktes Rundungsmodell ('rev'/'cvx'): Kantenabrundung trotzdem als MERKMAL (params['rnda']) - gerundet
    wird die gerade Form ueber das Netzverfahren (fillet.round_obj), das Ergebnis haengt als Netz an den Parametern. Das
    Objekt bleibt Grundform (Wanddicke, Biegen, Verdrehen, Verjuengung ... weiter aenderbar)."""
    if o.kind in MESH_SKIP or o.wrap is not None:
        return False
    return model_type(o) is None


def _strip_form(params):
    """Parameter der geraden, unverformten Form (ohne Biegung/Verdrehung/Verjuengung)."""
    from . import formdeform
    return {k: v for k, v in params.items() if k not in formdeform.KEYS and k not in formdeform.BEND_KEYS and k != 'twist_end'}


def _msh_build(o):
    """Gerade Grundform ueber das Netzverfahren runden -> Vielecke in Einheitskoordinaten [[(x, y, z), ...], ...] oder None."""
    from . import scene as sc, fillet
    r, steps = o.params['rnda']
    fase, steps = int(steps) <= 0, max(1, int(steps))       # (Schritte 0 = Fase)
    S = sc.Obj(o.kind, (0.0, 0.0, 0.0), o.size, (0.0, 0.0, 0.0), params=_plain(o.params), new_id=False)
    mn, mx = S.aabb()
    r = min(float(r), 0.45 * min(mx[i] - mn[i] for i in range(3)))
    if r <= 1e-6:
        return None
    res, n = fillet.round_obj(S, r, steps=int(steps), fase=fase)
    LAST['netz'] = fillet.LAST.get('netz')
    if not n or not res:
        return None
    sz = [float(v) if abs(v) > 1e-12 else 1.0 for v in o.size]
    return [[(a[0] / sz[0], a[1] / sz[1], a[2] / sz[2]) for a in q.v] for q in res if len(q.v) >= 3]


def _brp_build(o):
    """Gerade Grundform EXAKT runden (hc.brep, OpenCascade): fuer Formen ohne eigenes Rundungsmodell, vor allem hohle (Quader
    und Zylinder / Sechskant mit Wand - auch innen), dazu ovale Zylinder, Stern. -> Dreiecke in Einheitskoordinaten oder None."""
    from . import scene as sc, brep
    if not brep.available():
        return None
    r, steps = o.params['rnda']
    S = sc.Obj(o.kind, (0.0, 0.0, 0.0), [abs(float(v)) for v in o.size], (0.0, 0.0, 0.0), params=_plain(o.params), new_id=False)
    if not brep.can_shape(S):
        return None
    T, info = brep.round_job([S], float(r), int(steps))
    if T is None or not info.get('edges'):                  # nichts zu runden (z. B. Kugel): wie bisher 'keine scharfen Kanten'
        return None
    LAST['brep'] = dict(info, brep=True, km=1.0)
    sz = np.asarray([float(v) if abs(v) > 1e-12 else 1.0 for v in S.size], dtype=np.float64)
    U = (np.asarray(T, dtype=np.float64) / sz).tolist()
    return [[tuple(a), tuple(b), tuple(c)] for a, b, c in U]


def model_type(o):
    """'rev', 'cvx' oder None (dann Netzverfahren)."""
    if o.kind in ('group', 'mesh') or o.wrap is not None:
        return None
    p = o.params
    if p.get('bends') or p.get('twists'):
        return None
    if any(p.get(k) for k in ('taper', 'ftwist', 'shear', 'slope', 'sdrop', 'narrow')):        # verformt: gerundet wird die gerade Form (formdeform)
        return None
    if o.kind in ('box', 'cylinder') and float(p.get('inner', 0) or 0) > 0:
        return None
    if o.kind == 'box' and p.get('wall_mm'):
        return None
    sides = int(p.get('sides', 0) or 0)
    if o.kind in REV_KINDS and (o.kind == 'dome' or sides >= SMOOTH_SIDES):
        if abs(o.size[0] - o.size[1]) <= 1e-6 * max(o.size[0], o.size[1], 1e-9):
            return 'rev'
        return None
    if o.kind in CVX_KINDS and (o.kind not in ('cylinder', 'cone') or sides < SMOOTH_SIDES):
        return 'cvx'
    return None


# ---------------------------------------------------------------- Rotationskoerper
def _rev_profile(kind, p):
    """Rohprofil (rho, z) - CCW, rho >= 0, so wie geom die Form erzeugt (vor normalize) - und die Winkel der Ringe."""
    if kind == 'cylinder':
        n = max(3, int(p.get('sides', 32)))
        return [(0.0, -0.5), (0.5, -0.5), (0.5, 0.5), (0.0, 0.5)], n, 0.0, None
    if kind == 'cone':
        n = max(3, int(p.get('sides', 32)))
        top = float(p.get('top', 0.0) or 0.0)
        if top <= 1e-6:
            return [(0.0, -0.5), (0.5, -0.5), (0.0, 0.5)], n, 0.0, None
        return [(0.0, -0.5), (0.5, -0.5), (0.5 * min(top, 0.95), 0.5), (0.0, 0.5)], n, 0.0, None
    if kind == 'tube':
        n = max(3, int(p.get('sides', 32)))
        ri = 0.5 * max(0.001, min(0.95, float(p.get('inner', 0.6))))
        return [(ri, -0.5), (0.5, -0.5), (0.5, 0.5), (ri, 0.5)], n, 0.0, 'hole'
    if kind == 'dome':
        seg = max(6, int(p.get('detail', 20)))
        rings = max(4, seg // 2)
        steps = max(2, rings // 2)
        prof = [(0.0, 0.0)]
        for j in range(steps + 1):
            phi = (math.pi / 2) * j / steps
            r, z = 0.5 * math.cos(phi), 0.5 * math.sin(phi)
            if j == steps:
                r, z = 0.0, 0.5
            prof.append((r, z))
        return prof, seg, 0.0, None
    return None


def _revolve(prof, n, start, kx=1.0, ky=1.0):
    """Profil (rho, z) CCW (rho >= 0; Punkte auf der Achse rho ~ 0) um Z drehen -> Polygone (Flaechen nach aussen)."""
    ang = [start + 2 * math.pi * i / n for i in range(n)]
    cs = [(math.cos(a) * kx, math.sin(a) * ky) for a in ang]
    polys = []
    m = len(prof)
    for k in range(m):
        (r0, z0), (r1, z1) = prof[k], prof[(k + 1) % m]
        a0, a1 = r0 < 1e-9, r1 < 1e-9
        if a0 and a1:
            continue                                            # Strecke auf der Achse
        if abs(z0 - z1) < 1e-12 and (a0 or a1):                 # ebene Kreisscheibe: ein n-Eck
            r = r1 if a0 else r0
            ring = [(r * c, r * s, z0) for c, s in cs]
            polys.append(ring[::-1] if a1 else ring)            # Umlauf passend zur Profilrichtung
            continue
        for i in range(n):
            j = (i + 1) % n
            p00 = (r0 * cs[i][0], r0 * cs[i][1], z0)
            p01 = (r0 * cs[j][0], r0 * cs[j][1], z0)
            p10 = (r1 * cs[i][0], r1 * cs[i][1], z1)
            p11 = (r1 * cs[j][0], r1 * cs[j][1], z1)
            if a0:
                polys.append([p00, p11, p10][::-1])
            elif a1:
                polys.append([p00, p01, p10][::-1])
            else:
                polys.append([p00, p01, p11, p10][::-1])
    # Ausrichtung pruefen (Volumen > 0), sonst alle umdrehen
    vol = 0.0
    for q in polys:
        for t in range(1, len(q) - 1):
            a, b, c = q[0], q[t], q[t + 1]
            vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]))
    if vol < 0:
        polys = [q[::-1] for q in polys]
    return polys


def _rev_frame(o):
    """Rohprofil -> mm: (rho_mm = rho * sr, z_mm = (z - zc) * sz) aus dem Hüllquader der scharfen Rohform (wie normalize)."""
    kind, p = o.kind, _plain(o.params)
    prof, n, start, hole = _rev_profile(kind, p)
    ang = [start + 2 * math.pi * i / n for i in range(n)]
    rmax = max(r for r, _z in prof)
    xs = [rmax * math.cos(a) for a in ang]
    ys = [rmax * math.sin(a) for a in ang]
    ex, ey = max(xs) - min(xs), max(ys) - min(ys)
    zs = [z for _r, z in prof]
    z0, z1 = min(zs), max(zs)
    W, D, H = o.size
    sx, sy = W / max(ex, 1e-12), D / max(ey, 1e-12)
    sr = 0.5 * (sx + sy)
    sz = H / max(z1 - z0, 1e-12)
    cx, cy = 0.5 * (max(xs) + min(xs)), 0.5 * (max(ys) + min(ys))
    return dict(prof=prof, n=n, start=start, hole=hole, sr=sr, kx=sx / sr, ky=sy / sr, sz=sz, zc=0.5 * (z0 + z1),
                cx=cx * sx, cy=cy * sy, size=(W, D, H))


def rev_corners(o):
    """Ecken des Profils (ohne Achspunkte): [(z_unit, rho_unit, (rho_mm, z_mm), konvex)]."""
    f = _rev_frame(o)
    prof = f['prof']
    m = len(prof)
    out = []
    for k in range(m):
        r, z = prof[k]
        if r < 1e-9:
            continue
        a, b = np.subtract(prof[k], prof[k - 1]), np.subtract(prof[(k + 1) % m], prof[k])
        a = a * (f['sr'], f['sz'])
        b = b * (f['sr'], f['sz'])
        cr = a[0] * b[1] - a[1] * b[0]
        ang = math.degrees(math.atan2(abs(cr), float(np.dot(a, b))))
        if ang < 20.0:
            continue                                            # Facettenknick einer Rundung (Halbkugel) - keine Kante
        out.append(((z - f['zc']) * f['sz'] / f['size'][2], r * f['sr'] / max(f['size'][0], 1e-12),
                    (r * f['sr'], (z - f['zc']) * f['sz']), cr > 0))
    return out


def _cs(contours):
    from .csg import _mf
    return _mf.CrossSection([np.asarray(c, dtype=np.float64) for c in contours])


def _fase_poly(prof, pt, d, picked):
    """Fase an der Profilecke pt: das Vieleck zwischen dem Profil und der Fasenlinie. Die Fasenlinie verbindet die Punkte, die
    entlang des Profils d von der Ecke entfernt liegen (an einem Bogen - Halbkugel - der Bogenlaenge nach). Reicht eine
    Seite nicht (naechste Ecke naeher als d), wird d fuer beide Seiten gleich verkleinert; liegt dort auch eine gewaehlte
    Ecke, bekommt jede die Haelfte. -> (Punkte, wirksames d) oder None."""
    P = [np.asarray(q, dtype=np.float64) for q in prof]
    m = len(P)
    if m < 3:
        return None
    k = int(np.argmin([float(np.linalg.norm(q - np.asarray(pt, dtype=np.float64))) for q in P]))

    def run(step):
        """-> (Punkte ab der Ecke, Laengen bis zu jedem Punkt, endet an gewaehlter Ecke?)"""
        pts, acc, tot = [P[k]], [0.0], 0.0
        i = k
        for _n in range(m - 1):
            j = (i + step) % m
            tot += float(np.linalg.norm(P[j] - P[i]))
            pts.append(P[j])
            acc.append(tot)
            a, b = P[j] - P[i], P[(j + step) % m] - P[j]
            turn = math.degrees(math.atan2(abs(float(a[0] * b[1] - a[1] * b[0])), float(np.dot(a, b))))
            if turn >= 20.0 or P[j][0] < 1e-9:
                return pts, acc, any(float(np.linalg.norm(P[j] - np.asarray(q))) < 1e-6 for q in picked)
            if tot > d:
                break
            i = j
        return pts, acc, False

    ra, rb = run(-1), run(1)
    de = float(d)
    for pts, acc, both in (ra, rb):
        if acc[-1] <= de * 1.0001 or both:
            de = min(de, acc[-1] * (0.485 if both else 0.97))
    if de < 1e-6:
        return None

    def cut(pts, acc):
        out = [pts[0]]
        for n in range(1, len(pts)):
            if acc[n] >= de:
                t = (de - acc[n - 1]) / max(acc[n] - acc[n - 1], 1e-12)
                out.append(pts[n - 1] + t * (pts[n] - pts[n - 1]))
                return out
            out.append(pts[n])
        return out

    A, B = cut(ra[0], ra[1]), cut(rb[0], rb[1])
    poly = A[::-1] + B[1:]
    ar = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))
    if abs(ar) < 1e-12:
        return None
    if ar < 0:
        poly = poly[::-1]
    return [(float(q[0]), float(q[1])) for q in poly], de


def _round_profile_2d(prof_mm, hole, picks, steps):
    """2D-Rollkugel nur an den gewaehlten Profilecken. prof_mm: [(rho, z)] mm. picks: [((rho, z), r)].
    Ergebnis: Konturliste (rho >= 0)."""
    from .csg import _mf
    JT = _mf.JoinType
    full = [list(prof_mm)]
    mirr = [(-r, z) for r, z in prof_mm][::-1]
    if hole:
        full.append(mirr)                                       # Roehre: zwei getrennte Querschnitte
        A = _cs(full)
    else:
        # Querschnitt ueber die Achse spiegeln: die Achse ist dann keine Kante (keine Scheinrundung dort)
        right = [q for q in prof_mm]
        A = _cs([right]) + _cs([mirr])
        A = A.offset(1e-7, JT.Miter).offset(-1e-7, JT.Miter)
    seg = max(16, 4 * int(steps)) * 1
    res = A
    for (rho, z), r, st_ in picks:
        if int(st_) <= 0:
            # Fase: die Profilecke gerade abschneiden (Aussenecke) bzw. gerade auffuellen (Innenecke)
            fp = _fase_poly(prof_mm, (rho, z), r, [q[0] for q in picks if q[0] != (rho, z)])
            if fp is None:
                continue
            for sgn in (1.0, -1.0):
                if sgn < 0 and hole is None and abs(rho) < 1e-9:
                    continue
                pl = [(sgn * x, y) for x, y in fp[0]]
                T2 = _cs([pl if sgn > 0 else pl[::-1]])
                if (A ^ T2).area() > 0.5 * T2.area():
                    res = res - T2
                else:
                    res = res + T2
            continue
        cseg = max(8, int(4 * st_))                  # Feinheit: Schritte je Viertelkreis
        # passt die Kugel nicht hinein (Wand duenner als 2 r), oertlich kleiner: sonst verschwaende das Oeffnen die ganze Wand
        for _k in range(200):
            near = A.offset(-r, JT.Round, 2.0, cseg) ^ _mf.CrossSection.circle(3.0 * r + 1e-3, 64).translate((rho, z))
            if near.area() > 1e-4 * r * r or r < 1e-3:
                break
            r *= 0.95
        O = A.offset(-r, JT.Round, 2.0, cseg).offset(r, JT.Round, 2.0, cseg)          # Oeffnen (konvexe Ecken)
        C = A.offset(r, JT.Round, 2.0, cseg).offset(-r, JT.Round, 2.0, cseg)          # Schliessen (konkave Ecken)
        # nur das Teilstueck, das an DIESER Ecke liegt (nicht per Suchkreis: der reicht bei spitzen Formen bis zur naechsten Ecke)
        cut = (A - O).offset(-1e-6, JT.Miter).offset(1e-6, JT.Miter)
        add = (C - A).offset(-1e-6, JT.Miter).offset(1e-6, JT.Miter)
        for sgn in (1.0, -1.0):
            if sgn < 0 and hole is None and abs(rho) < 1e-9:
                continue
            pt = np.array([sgn * rho, z])
            for piece in cut.decompose():
                if _near(piece, pt):
                    res = res - piece
            for piece in add.decompose():
                if _near(piece, pt):
                    res = res + piece
    _ = seg
    half = _cs([[(0.0, -1e6), (1e6, -1e6), (1e6, 1e6), (0.0, 1e6)]])
    res = res ^ half
    return [np.asarray(c) for c in res.to_polygons()]


def _area(c):
    c = np.asarray(c, dtype=np.float64)
    return 0.5 * float(np.sum(c[:, 0] * np.roll(c[:, 1], -1) - np.roll(c[:, 0], -1) * c[:, 1]))


def _near(cs, pt, tol=1e-3):
    """Liegt der Punkt an/in diesem Teilstueck (Abstand zum Umriss < tol)?"""
    for c in cs.to_polygons():
        c = np.asarray(c)
        a, b = c, np.roll(c, -1, axis=0)
        e = b - a
        t = np.clip(((pt - a) * e).sum(1) / np.maximum((e * e).sum(1), 1e-30), 0, 1)
        if float(np.min(np.linalg.norm(a + e * t[:, None] - pt, axis=1))) < tol:
            return True
    return False


SPIKE_W = 2e-5            # mm: so schmal gilt ein hin- und zuruecklaufendes Stueck des Profils als Haar


def _clean_contour(c, tol=1e-7):
    out = []
    for q in c:
        q = (float(q[0]), float(q[1]))
        if out and abs(out[-1][0] - q[0]) < tol and abs(out[-1][1] - q[1]) < tol:
            continue
        out.append(q)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) < tol and abs(out[0][1] - out[-1][1]) < tol:
        out.pop()
    # Punkte auf der Achse exakt auf 0, kollineare Zwischenpunkte entfernen
    out = [(0.0 if abs(r) < 1e-6 else r, z) for r, z in out]
    k = 0
    while len(out) > 3 and k < len(out):
        a, b, c2 = out[k - 1], out[k], out[(k + 1) % len(out)]
        cr = (b[0] - a[0]) * (c2[1] - b[1]) - (b[1] - a[1]) * (c2[0] - b[0])
        ln = math.hypot(b[0] - a[0], b[1] - a[1]) * math.hypot(c2[0] - b[0], c2[1] - b[1])
        dot = (b[0] - a[0]) * (c2[0] - b[0]) + (b[1] - a[1]) * (c2[1] - b[1])
        if abs(cr) <= 1e-9 * max(ln, 1e-30) and dot > 0:
            out.pop(k)
        elif dot < 0 and abs(cr) <= SPIKE_W * max(math.hypot(b[0] - a[0], b[1] - a[1]), math.hypot(c2[0] - b[0], c2[1] - b[1])):
            # Haar: der Umriss laeuft zu b hin und auf derselben Linie wieder zurueck (bleibt stehen, wenn die 2D-Rechnung
            # das abgerundete Eckstueck abzieht - seit 0.105.1). Gedreht ergaebe es einen Ring verkehrt liegender Dreiecke
            # und die Kante saehe ungerundet aus.
            out.pop(k)
            k = max(k - 1, 0)
        else:
            k += 1
    return out


def _rev_build(o, items):
    f = _rev_frame(o)
    corners = rev_corners(o)
    picks, steps, missing = [], 2, 0
    for (desc, r, st) in items:
        _t, zu, ru = desc
        best = None
        for zc_, rc_, mm, _cv in corners:
            d = abs(zc_ - zu) + abs(rc_ - ru)
            if best is None or d < best[0]:
                best = (d, mm)
        if best is None or best[0] > 0.08:
            missing += 1
            continue
        picks.append((best[1], float(r), max(2, int(st)) if int(st) > 0 else 0))        # (Schritte 0 = Fase)
        steps = max(steps, int(st))
    LAST['missing'] = missing
    prof_mm = [(r * f['sr'], (z - f['zc']) * f['sz']) for r, z in f['prof']]
    if picks:
        conts = _round_profile_2d(prof_mm, f['hole'], picks, steps)
    else:
        conts = [prof_mm]
    if not conts or sum(abs(_area(c)) for c in conts) < 0.5 * sum(abs(_area(c)) for c in ([prof_mm] if not f['hole'] else [prof_mm])):
        raise ValueError('Profil nach dem Runden leer')
    polys = []
    for c in conts:
        c = _clean_contour(c)
        if len(c) >= 3:
            # CCW sicherstellen
            ar = sum(c[i][0] * c[(i + 1) % len(c)][1] - c[(i + 1) % len(c)][0] * c[i][1] for i in range(len(c)))
            if ar < 0:
                c = c[::-1]
            polys += _revolve(c, f['n'], f['start'], f['kx'], f['ky'])
    W, D, H = f['size']
    out = []
    for q in polys:
        out.append([((x - f['cx']) / W, (y - f['cy']) / D, z / H) for x, y, z in q])
    return out


# ---------------------------------------------------------------- konvexe Koerper
def _cvx_faces(o):
    """Flaechen (mm): [(n_mm, h, n_unit, Punkte)] und Kanten [(fi, fj, a, b)] der konvexen Form."""
    from .geom import get_mesh
    base = get_mesh(o.kind, _plain(o.params))
    S = np.asarray(o.size, dtype=np.float64)
    faces = []
    for verts, _c in base:
        P = np.asarray(verts, dtype=np.float64) * S
        n = np.zeros(3)
        for i in range(len(P)):
            n += np.cross(P[i], P[(i + 1) % len(P)])
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        h = float(np.dot(n, P[0]))
        for F in faces:
            if float(np.dot(F[0], n)) > 1 - 1e-9 and abs(F[1] - h) < 1e-7 * max(1.0, float(S.max())):
                F[3].extend(P.tolist())
                break
        else:
            nu = n * S
            nu /= np.linalg.norm(nu)
            faces.append([n, h, nu, P.tolist()])
    V = np.unique(np.round(np.asarray([q for F in faces for q in F[3]]), 9), axis=0)
    tol = 1e-6 * max(1.0, float(S.max()))
    on = [np.nonzero(np.abs(V @ F[0] - F[1]) < tol)[0] for F in faces]
    edges = []
    for i in range(len(faces)):
        si = set(on[i].tolist())
        for j in range(i + 1, len(faces)):
            c = sorted(si & set(on[j].tolist()))
            if len(c) >= 2:
                pts = V[c]
                d = np.cross(faces[i][0], faces[j][0])
                if np.linalg.norm(d) < 1e-9:
                    continue
                t = pts @ d
                edges.append((i, j, pts[int(np.argmin(t))], pts[int(np.argmax(t))]))
    return faces, edges, V


def _edge_tool(n1, h1, n2, h2, a, b, r, steps, span):
    """Schneidwerkzeug fuer die Kante zwischen den Ebenen (n1, h1) und (n2, h2): Ecke ausserhalb des Rollkugel-Zylinders."""
    from .csg import _mf
    d = np.cross(n1, n2)
    d /= np.linalg.norm(d)
    # Mittelpunkt der Rollkugel im Querschnitt: auf beiden um r eingerueckten Ebenen
    u = n1 - np.dot(n1, d) * d
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    A = np.array([[np.dot(n1, u), np.dot(n1, v)], [np.dot(n2, u), np.dot(n2, v)]])
    o0 = a                                                      # Punkt auf der Kante
    rhs = np.array([h1 - np.dot(n1, o0), h2 - np.dot(n2, o0)])
    e2 = np.linalg.solve(A, rhs)                                # Kante im Querschnitt (nahe 0)
    c2 = np.linalg.solve(A, rhs - r)                            # Kugelmittelpunkt
    m1, m2 = A[0], A[1]                                         # Normalen im Querschnitt
    t1, t2 = c2 + r * m1, c2 + r * m2                           # Tangentialpunkte
    big = 2.0 * r + 1.0
    a1 = math.atan2(m1[1], m1[0])
    a2 = math.atan2(m2[1], m2[0])
    da = (a1 - a2 + math.pi) % (2 * math.pi) - math.pi          # kurzer Bogen von m2 nach m1
    nseg = max(2, int(steps))
    arc = [c2 + r * np.array([math.cos(a2 + da * k / nseg), math.sin(a2 + da * k / nseg)]) for k in range(nseg + 1)]
    poly = [t1 + m1 * 1e-9, t1 + m1 * big, e2 + (m1 + m2) * big, t2 + m2 * big] + arc[:-1]
    if int(steps) <= 0:
        # Fase (Schritte 0): die neue Kante liegt auf jeder der beiden Flaechen im Abstand r von der alten (in Fusion 'Equal
        # Distance') - bei 90 Grad dasselbe wie die Sehne der Rundung, bei schiefen Kanten nicht
        w1 = np.array([-m1[1], m1[0]])
        if float(np.dot(w1, m2)) > 0:
            w1 = -w1
        w2 = np.array([-m2[1], m2[0]])
        if float(np.dot(w2, m1)) > 0:
            w2 = -w2
        f1, f2 = e2 + r * w1, e2 + r * w2
        poly = [f1, f1 + m1 * big, e2 + (m1 + m2) * big, f2 + m2 * big, f2]
    poly = [tuple(p) for p in poly]
    # Umlauf CCW
    ar = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))
    if ar < 0:
        poly = poly[::-1]
    cs = _mf.CrossSection([np.asarray(poly, dtype=np.float64)])
    L = 2.0 * span
    m = _mf.Manifold.extrude(cs, L)
    mid = 0.5 * (a + b)
    t0 = float(np.dot(mid - o0, d)) - span
    R = np.column_stack([u, v, d])
    T = o0 + d * t0
    M = np.column_stack([R, T])
    return m.transform(M.tolist())


def _fase_corner(faces, edges, sel, chosen, V):
    """Drei Fasen treffen sich an der Ecke V: das Eck-Dreieck (wie das Fasen-Werkzeug von OpenCascade und Fusions Eckform
    'Chamfer'). Seine Ecken liegen auf den drei Flaechen dort, wo sich die neuen Kanten zweier Fasen schneiden.
    -> Schneidkoerper (alles jenseits der Ebene durch diese drei Punkte) oder None."""
    from .csg import _mf
    us = {}
    for k in sel:
        _i, _j, a, b = edges[k]
        far = b if float(np.linalg.norm(np.asarray(a) - V)) < float(np.linalg.norm(np.asarray(b) - V)) else a
        u = np.asarray(far, dtype=np.float64) - V
        ln = float(np.linalg.norm(u))
        if ln < 1e-9:
            return None
        us[k] = u / ln
    Q = []
    for x in range(len(sel)):
        for y in range(x + 1, len(sel)):
            ka, kb = sel[x], sel[y]
            if not (set(edges[ka][:2]) & set(edges[kb][:2])):
                continue                                    # keine gemeinsame Flaeche
            sn = float(np.linalg.norm(np.cross(us[ka], us[kb])))
            if sn < 1e-6:
                return None
            Q.append(V + (chosen[kb][0] * us[ka] + chosen[ka][0] * us[kb]) / sn)
    if len(Q) != 3:
        return None
    Q = np.asarray(Q)
    c = Q.mean(0)
    if float(np.linalg.norm(np.cross(Q[1] - Q[0], Q[2] - Q[0]))) < 1e-9:
        return None
    pts = np.concatenate([c[None] + 3.0 * (Q - c[None]), (c + 3.0 * (V - c))[None]])
    return _mf.Manifold.hull_points(pts)


def _treffen(edges, chosen):
    """(Treffen sich gewaehlte Kanten an einer Ecke? Und dort Verschiedenes: andere Radien, Fase neben Rundung?) Dort schneiden sich die
    Kantenwerkzeuge in einer Spitze."""
    an = {}
    for k, (r, st) in chosen.items():
        for p in edges[k][2:4]:
            an.setdefault(tuple(np.round(p, 6)), []).append((round(r, 6), st <= 0))
    return any(len(v) > 1 for v in an.values()), any(len(set(v)) > 1 for v in an.values())


def _cvx_kanten(P, edges, chosen):
    """-> (scharfes Netz, Kanten wie in der Oberflaeche, {Kante: (r, Schritte)}, {Kante: Nummer in edges}) in mm oder None"""
    from . import selrcheck, fillet
    P = [p for p in (csg.make_poly(list(p.v), None) for p in P) if p is not None]                # (mit Flaechenrichtung)
    E = fillet.find_sharp_edges(P, 5.0)
    ch, zu = {}, {}
    for k, v in chosen.items():
        a, b = np.asarray(edges[k][2]), np.asarray(edges[k][3])
        d = b - a
        L2 = max(float(d @ d), 1e-18)
        n = 0
        for i, e in enumerate(E):
            if all(float(np.linalg.norm(np.asarray(q) - a - d * min(1.0, max(0.0, float((np.asarray(q) - a) @ d) / L2)))) < 1e-4
                   for q in (e['C0'], e['C1'])):
                ch[i], zu[i] = v, k
                n += 1
        if not n:
            return None
    return selrcheck.tri_array(P), E, ch, zu


def _cvx_gut(T0, T1, E, ch, zu, eff=None, bogen=None):
    from . import selrcheck
    ch = {i: ((eff or {}).get(zu[i], v[0]), v[1]) for i, v in ch.items()}
    return not selrcheck.verdict(selrcheck.measure(T0, T1, selrcheck.edge_list(E, ch, bogen)), min(v[0] for v in ch.values()))


def _cvx_plane(K, desc):
    """Verschiedene Radien an einer Ecke: die Seitenkante zuerst, der Rand laeuft dann um sie herum (hc.planefillet, seit 0.170.2).
    K: aus _cvx_kanten. -> (Punkte, Dreiecke, {Kennung: verwendeter Radius}) in mm oder None"""
    from . import planefillet, reconstruct
    if K is None:
        return None
    T0, E, ch, zu = K
    for lagen in (False, True):
        T1, info = planefillet.round_edges(T0, E, ch, lagen)
        eff = {}
        for i, x in info.get('eff', {}).items():
            if i in ch and float(x) < 0.999 * ch[i][0]:
                eff[zu[i]] = min(float(x), eff.get(zu[i], 1e9))
        if T1 is not None and _cvx_gut(T0, T1, E, ch, zu, eff, info.get('bogen')):
            break
    else:
        return None
    V, F = reconstruct._weld(np.asarray(T1, dtype=np.float64), 1e-6)
    return V, F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])], {desc[k]: x for k, x in eff.items()}


def _cvx_build(o, items):
    from .csg import _mf
    faces, edges, V = _cvx_faces(o)
    S = np.asarray(o.size, dtype=np.float64)
    chosen, steps, missing, desc_ = {}, 2, 0, {}
    for (desc, r, st) in items:
        n1u, n2u = np.asarray(desc[1:4]), np.asarray(desc[4:7])
        hit = None
        for k, (i, j, a, b) in enumerate(edges):
            fi, fj = faces[i][2], faces[j][2]
            if (np.dot(fi, n1u) > 1 - 1e-6 and np.dot(fj, n2u) > 1 - 1e-6) or (np.dot(fi, n2u) > 1 - 1e-6 and np.dot(fj, n1u) > 1 - 1e-6):
                hit = k
                break
        if hit is None:
            missing += 1
            continue
        chosen[hit] = (float(r), max(2, int(st)) if int(st) > 0 else 0)     # Radius und Feinheit je Kante (Schritte 0 = Fase)
        desc_[hit] = tuple(desc)
        steps = max(steps, int(st))
    LAST['missing'] = missing
    from .geom import get_mesh
    base = get_mesh(o.kind, _plain(o.params))
    if not chosen:
        return [list(v) for v, _c in base]
    P = [csg.CPoly([tuple(np.asarray(q) * S) for q in v], None, None, None) for v, _c in base]
    ecke, gemischt = _treffen(edges, chosen)
    K = _cvx_kanten(P, edges, chosen) if ecke else None
    eben = _cvx_plane(K, desc_) if gemischt else None
    pm = _mf.Manifold.hull_points(np.asarray(V))
    span = float(np.linalg.norm(V.max(0) - V.min(0))) + 1.0
    tools = []
    for k, (r, st) in chosen.items() if eben is None else ():
        i, j, a, b = edges[k]
        tools.append(_edge_tool(faces[i][0], faces[i][1], faces[j][0], faces[j][1], a, b, r, st, span))
    # Kugelecken: Punkt mit >= 3 gewaehlten Kanten, deren Flaechen ALLE Flaechen an diesem Punkt sind
    vinc = {}
    for k, (i, j, a, b) in enumerate(edges):
        for p_ in (a, b):
            key = tuple(np.round(p_, 6))
            vinc.setdefault(key, []).append(k)
    for key, ks in vinc.items() if eben is None else ():
        sel = [k for k in ks if k in chosen]
        if len(sel) < 3:
            continue
        fall = {f for k in ks for f in edges[k][:2]}
        fsel = {f for k in sel for f in edges[k][:2]}
        if fall != fsel or len(sel) != len(ks):
            continue                                   # Kugelecke nur, wenn ALLE Kanten an diesem Punkt gerundet werden
        nf = sum(1 for k in sel if chosen[k][1] <= 0)
        if nf:                                          # Fasen an dieser Ecke
            if nf == len(sel) and len(sel) == 3:
                tl = _fase_corner(faces, edges, sel, chosen, np.asarray(key, dtype=np.float64))
                if tl is not None:
                    tools.append(tl)
            continue                                    # Fase und Rundung gemischt: keine Eckform, die Schnitte treffen sich
        r = min(chosen[k][0] for k in sel)
        steps = max(chosen[k][1] for k in sel)
        N = np.asarray([faces[f][0] for f in fall])
        h = np.asarray([faces[f][1] - r for f in fall])
        c, *_ = np.linalg.lstsq(N, h, rcond=None)
        # exakte Rollkugel-Ecke: Q = Form mit den Flaechen dieser Ecke um r eingerueckt, Q + Kugel = Huelle von Kugeln um die
        # Ecken von Q (Minkowski-Summe). Nur in der Umgebung der Ecke anwenden (dort ragen die Kantenzylinder sonst ueber
        # den Kugelmittelpunkt hinaus).
        Q = pm
        for f in fall:
            Q = Q.trim_by_plane((-faces[f][0]).tolist(), float(-(faces[f][1] - r)))
        if Q.is_empty():
            continue
        qv = np.asarray(Q.to_mesh().vert_properties)[:, :3]
        sph = np.asarray(_mf.Manifold.sphere(r, max(16, 4 * steps)).to_mesh().vert_properties)[:, :3]
        hull = _mf.Manifold.hull_points((qv[:, None, :] + sph[None, :, :]).reshape(-1, 3))
        vpt = np.asarray(key, dtype=np.float64)
        rho = float(np.linalg.norm(vpt - c)) + r
        near = pm ^ _mf.Manifold.sphere(rho, 96).translate(vpt.tolist())
        tools.append(near - hull)
    res = pm - _mf.Manifold.batch_boolean(tools, _mf.OpType.Add) if tools else pm
    try:
        res = res.simplify(1e-6 * max(1.0, float(S.max())))      # flaechenlose Splitter der Booleschen Operationen entfernen
    except Exception:  # noqa
        pass
    mesh = res.to_mesh()
    Vr = np.asarray(mesh.vert_properties)[:, :3]
    Tr = np.asarray(mesh.tri_verts)
    if eben is not None:
        Vr, Tr = eben[0], eben[1]
        LAST['eff'] = eben[2]
    # Bereinigung mit der ersten Toleranz (mm), die ein geschlossenes Netz ergibt - auch nach dem Speichern in float32 an einer
    # beliebigen Position (Pruefung verschoben, float32 ist weit vom Ursprung groeber)
    off = np.array([123.4, -77.7, 55.5])

    def clean(Vx, Tx):
        """-> (Vielecke in Einheitskoordinaten, Manifold) mit der ersten Toleranz, die ein geschlossenes Netz ergibt, sonst None"""
        for eps, k in ((1e-4, 1), (2e-4, 1), (5e-5, 2), (4e-4, 1), (1e-3, 1), (2e-5, 1)):
            faces = _clean_tris(Vx, Tx, eps, k)
            test = [csg.CPoly([tuple(Vx[x] + off) for x in f], None, None, None) for f in faces]
            mt_ = csg._to_manifold(test, {})
            if mt_ is not None:
                return [[tuple(Vx[x] / S) for x in f] for f in faces], mt_
        return None

    first = clean(Vr, Tr)
    if first is None:
        raise ValueError('Rundung ergibt kein geschlossenes Netz')
    polys, mt_ = first
    if SKIP_LOOSE:
        return polys
    if K is not None and not gemischt:                      # gleiche Radien: sauber? Sonst auch ueber die Flaechen
        T1 = np.asarray([(v[0], v[i], v[i + 1]) for v in polys for i in range(1, len(v) - 1)], dtype=np.float64).reshape(-1, 3, 3) * S
        if not _cvx_gut(K[0], T1, *K[1:]):
            eben = _cvx_plane(K, desc_)
            zwei = clean(eben[0], eben[1]) if eben is not None else None
            if zwei is not None:
                LAST['eff'] = eben[2]
                return zwei[0]
    # lose, flaechenlose Splitterteile (flachgedrueckte Reste der Booleschen Operationen, haengen hoechstens an einer Kante):
    # nur die Teile mit Volumen behalten - und das Ergebnis NOCH EINMAL durch dieselbe Toleranz-Bereinigung schicken (sonst
    # hat es wieder fast deckungsgleiche Punkte und faellt in float32 auseinander). Nur uebernehmen, wenn es wirklich besser ist.
    try:
        parts = mt_.decompose()
        if len(parts) > 1:
            big = max(abs(p_.volume()) for p_ in parts)
            keep = [p_ for p_ in parts if abs(p_.volume()) > 1e-7 * big]
            if 0 < len(keep) < len(parts):
                m2 = _mf.Manifold.compose(keep).to_mesh()
                V2 = np.asarray(m2.vert_properties)[:, :3] - off
                second = clean(V2, np.asarray(m2.tri_verts))
                if second is not None and len(second[1].decompose()) < len(parts):
                    return second[0]
    except Exception:  # noqa
        pass
    return polys


def _clean_tris(V, T, eps, k=10):
    """Flaechenlose Splitter der Booleschen Operationen entfernen (sie erscheinen sonst als dunkle Kantenlinien): doppelte Punkte
    verschmelzen, Dreiecke mit einem Punkt auf der gegenueberliegenden Kante in die Nachbarflaeche einfuegen - Form unveraendert."""
    from scipy.spatial import cKDTree
    rep = np.arange(len(V))
    for a, b in cKDTree(V).query_pairs(eps, output_type='ndarray').tolist():
        ra, rb = rep[a], rep[b]
        while rep[ra] != ra:
            ra = rep[ra]
        while rep[rb] != rb:
            rb = rep[rb]
        if ra != rb:
            rep[max(ra, rb)] = min(ra, rb)
    for i in range(len(rep)):
        r_ = i
        while rep[r_] != r_:
            r_ = rep[r_]
        rep[i] = r_
    faces = []
    for t in T.tolist():
        f = [int(rep[x]) for x in t]
        if len(set(f)) == 3:
            faces.append(f)
    from .bevel2 import _fix_slivers
    faces, _c, _n = _fix_slivers(V, faces, [None] * len(faces), [None] * len(faces), eps, lim=eps * k)
    return faces


def _drop_loose(V, faces):
    """Lose Teile ohne Volumen entfernen (ein flaechenloses Splitterteil neben dem Koerper - z. B. bei Kegel und Keil): Flaechen
    ueber gemeinsame Kanten zu Teilen verbinden, Teile mit (fast) keinem Volumen gegenueber dem groessten fallen weg."""
    # flachgedrueckte Splitter haengen oft an einer Kante am Koerper: ihre beiden Seiten sind dann deckungsgleiche Flaechen
    # (gleiche Punkte, gegenlaeufig) - beide entfernen
    seen = {}
    for i, f in enumerate(faces):
        seen.setdefault(frozenset(f), []).append(i)
    dup = {i for ids in seen.values() if len(ids) > 1 for i in ids}
    if dup:
        faces = [f for i, f in enumerate(faces) if i not in dup]
    n = len(faces)
    if n < 8:
        return faces
    par = list(range(n))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    em = {}
    for i, f in enumerate(faces):
        for j in range(len(f)):
            a_, b_ = f[j], f[(j + 1) % len(f)]
            key = (a_, b_) if a_ < b_ else (b_, a_)
            k_ = em.get(key)
            if k_ is None:
                em[key] = i
            else:
                ra, rb = find(i), find(k_)
                if ra != rb:
                    par[max(ra, rb)] = min(ra, rb)
    vol = {}
    P = np.asarray(V, dtype=np.float64)
    for i, f in enumerate(faces):
        r_ = find(i)
        p0 = P[f[0]]
        v_ = 0.0
        for j in range(1, len(f) - 1):
            v_ += float(np.dot(p0, np.cross(P[f[j]], P[f[j + 1]]))) / 6.0
        vol[r_] = vol.get(r_, 0.0) + v_
    if len(vol) < 2:
        return faces
    big = max(abs(v_) for v_ in vol.values())
    drop = {r_ for r_, v_ in vol.items() if abs(v_) < 1e-6 * big}
    if not drop:
        return faces
    return [f for i, f in enumerate(faces) if find(i) not in drop]


# ---------------------------------------------------------------- oeffentliche Schnittstelle
def _kennung(o, mt):
    pkey = (o.kind, tuple(sorted((k, v) for k, v in o.params.items() if k not in ('surf', 'offs', 'tolg'))), mt)   # (die Oberflaeche kommt spaeter drauf)
    return pkey, pkey + (tuple(round(s, 9) for s in o.size),)


def auf_mass(o, r):
    """params['rnda'] auf das wirklich gerechnete Mass r setzen (es war mit dem gewuenschten nicht sauber zu machen, seit 0.185.1); das
    fertige Ergebnis bleibt im Zwischenspeicher, gerechnet wird nichts"""
    alt = _kennung(o, 'msh')
    o.params['rnda'] = (float(r), int(o.params['rnda'][1]))
    neu = _kennung(o, 'msh')
    for d, i in ((_CACHE, 1), (_EFF, 1), (_NETZ, 1), (_PREV, 0)):
        if alt[i] in d:
            d[neu[i]] = d[alt[i]]
    if neu[1] in _NETZ:
        _NETZ[neu[1]] = None                                # (dieses Mass ist jetzt das gewuenschte)
    o.touch()


def base_polys(o):
    """Einheits-Polygone [(verts, None)] der gerundeten Grundform (gecacht), oder None (kein Merkmal / nicht unterstuetzt)."""
    LAST['netz'] = None
    if not (o.params.get('rnd') or o.params.get('rnda')):
        return None
    from . import formdeform
    if formdeform.needs(o):                           # verformt/gebogen: dort wird die gerade Form gerundet und dann verformt
        return formdeform.base_polys(o, strict=True)
    mt = model_type(o)
    ra_ = o.params.get('rnda')
    if ra_ and int(ra_[1]) <= 0 and o.kind not in MESH_SKIP and o.wrap is None:
        mt = 'msh'                                          # Fase (Schritte 0): immer ueber den exakten Weg (hc.brep), siehe _brp_build
    elif mt is None and ra_ and mesh_feature(o):
        mt = 'msh'
    if mt is None:
        LAST['missing'] = len(o.params.get('rnd') or ()) or 1
        return None
    pkey, key = _kennung(o, mt)
    c = _CACHE.get(key)
    LAST['eff'] = _EFF.get(key, {}) if c is not None else {}
    if c is not None:
        LAST['netz'] = _NETZ.get(key)
        return c
    if PREVIEW and pkey in _PREV:
        o._cache['rf_prev'] = True
        return _PREV[pkey]
    if PREVIEW and PREVIEW_SHARP:                            # nichts zum Skalieren da: vorerst scharf (genau beim Loslassen)
        o._cache['rf_prev'] = True
        return None
    try:
        polys = None
        if mt == 'msh':
            polys = _brp_build(o)                           # zuerst exakt (rundet hohle Formen auch innen)
        if mt == 'msh' and polys is None:
            polys = _msh_build(o)
            if polys is None:
                LAST['info'] = 'Keine scharfen Kanten gefunden'
                return None
        elif mt != 'msh':
            items = items_of(o, mt)
            ok_items = tuple(it for it in items if it[0][0] == mt)
            polys = _rev_build(o, ok_items) if mt == 'rev' else _cvx_build(o, ok_items)
            LAST['missing'] += len(items) - len(ok_items)
    except Exception as ex:  # noqa - Merkmal nicht berechenbar: scharfe Form zeigen statt abzustuerzen
        LAST['info'] = 'Rundung fehlgeschlagen: %s' % ex
        return None
    m = [(q, None) for q in polys]
    if len(_CACHE) > 64:
        _CACHE.clear()
        _EFF.clear()
        _NETZ.clear()
    _CACHE[key], _EFF[key], _NETZ[key] = m, LAST['eff'], LAST.get('netz')
    if len(_PREV) > 64:
        _PREV.clear()
    _PREV[pkey] = m
    return m


def _local(o, p):
    """Weltpunkt -> lokale mm-Koordinaten (ohne Spiegelung)."""
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    x = R.T @ (np.asarray(p, dtype=np.float64) - np.asarray(o.pos, dtype=np.float64))
    return x * np.asarray(o.flip, dtype=np.float64)


def describe(o, E, chosen):
    """Gewaehlte Kanten (Indizes in E = find_sharp_edges der SCHARFEN Form, Weltkoordinaten) -> Merkmal-Liste oder None,
    wenn eine Kante nicht als Kante der Grundform erkannt wird. chosen: {Index: (r, Schritte)}."""
    mt = model_type(o)
    if mt is None or not chosen:
        return None
    out = {}
    if mt == 'rev':
        f = _rev_frame(o)
        corners = rev_corners(o)
        for i, (r, st) in chosen.items():
            e = E[i]
            pts = [_local(o, e['C0']), _local(o, e['C1'])]
            best = None
            for zc_, rc_, (rmm, zmm), _cv in corners:
                d = max(abs(math.hypot(p[0] + f['cx'], p[1] + f['cy']) - rmm) + abs(p[2] - zmm) for p in pts)
                if best is None or d < best[0]:
                    best = (d, ('rev', round(zc_, 6), round(rc_, 6)))
            if best is None or best[0] > 0.02 + 1e-3 * max(o.size):
                return None
            k = best[1]
            out[k] = (max(out[k][0], r), max(out[k][1], st)) if k in out else (r, st)
    else:
        faces, edges, _V = _cvx_faces(o)
        for i, (r, st) in chosen.items():
            e = E[i]
            pa, pb = _local(o, e['C0']), _local(o, e['C1'])
            hit = None
            for (fi, fj, a, b) in edges:
                d = b - a
                L = float(np.linalg.norm(d))
                if L < 1e-9:
                    continue
                d /= L
                ok = True
                for p in (pa, pb):
                    w = p - a
                    t = float(np.dot(w, d))
                    if t < -1e-3 or t > L + 1e-3 or np.linalg.norm(w - t * d) > 1e-3 * max(1.0, max(o.size)):
                        ok = False
                        break
                if ok:
                    hit = (fi, fj)
                    break
            if hit is None:
                return None
            n1, n2 = faces[hit[0]][2], faces[hit[1]][2]
            k = ('cvx',) + tuple(round(float(x), 6) for x in n1) + tuple(round(float(x), 6) for x in n2)
            out[k] = (max(out[k][0], r), max(out[k][1], st)) if k in out else (r, st)
    return tuple((k, float(r), int(st)) for k, (r, st) in out.items())


def chosen_of(o, E):
    """Umkehrung: welche Kanten in E (scharfe Form) gehoeren zu den gespeicherten Merkmalen -> {Index: (r, Schritte)}."""
    items = items_of(o)
    if not items:
        return {}
    sharp = o.clone()
    sharp.params = _plain(o.params)
    out = {}
    for i in range(len(E)):
        d = describe(sharp, E, {i: (1.0, 8)})
        if not d:
            continue
        k = d[0][0]
        for (desc, r, st) in items:
            if tuple(desc) == k or _same_key(tuple(desc), k):
                out[i] = (float(r), int(st))
    return out
