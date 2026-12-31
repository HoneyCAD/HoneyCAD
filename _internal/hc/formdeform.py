# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Verformen fertiger Netze nach der Hoehe (Vorbild: layerling "Verjuengung" / "Verdrehung & Neigung", eigener Code):
erst die GERADE Form bauen (auch mit Kantenabrundung - schnell, exakt), dann das Netz in Hoehenbaender schneiden und jeden
Punkt nach seiner Hoehe verformen. So bleiben Rundung, Verjuengung, Verdrehung und Biegung unabhaengig voneinander aenderbar.

Parameter einer Grundform (alle optional, nur gesetzt, wenn wirksam):
    params['taper']  = (kx_oben, ky_oben, kx_unten, ky_unten)  Faktoren fuer Laenge (X) / Breite (Y), 1 = unveraendert
    params['ftwist'] = Grad, linear von unten (0) nach oben (voller Wert), um die Mitte der Form
    params['shear']  = (dx, dy) mm Versatz der Oberseite (Neigung), linear ueber die Hoehe
Ausserdem laufen hier gebogene/verdrehte Roehren, Zylinder und Quader (hc.tubebend: params['bends'/'twists']) MIT
Kantenabrundung: gerundet wird die gerade Form, danach wird das Netz entlang derselben Mittellinie gebogen (bend_map).

Reihenfolge: gerade Form (ggf. gerundet) -> Verjuengung/Verdrehung/Neigung -> Biegung."""
import bisect
import math

import numpy as np

from . import bigmesh, biti, npmesh

KEYS = ('taper', 'ftwist', 'shear', 'slope', 'sdrop', 'narrow')      # die letzten drei: Gefaelle/Zulaufen in der Laenge (hc.alongdeform)
BEND_KEYS = ('bends', 'twists', 'd0', '_k')
TWIST_STEP = 4.0          # Grad Verdrehung je Hoehenband
FACET_DEG = 5.0           # verdrehte Flaechen: Normalen benachbarter Facetten weichen hoechstens so viel ab (quer zur Hoehe)
FACET_MIN = 0.8           # ... aber nicht feiner als das (mm)
FACET_MAX_CUTS = 60       # ... und hoechstens so viele Schnitte je Richtung
TWIST_MAX = 720.0
SHEAR_MAX = 500.0
TAPER_MIN, TAPER_MAX = 0.01, 20.0
GENERIC = ('group', 'mesh', 'text', 'screw')      # kein gerades Grundmodell: das fertige Netz wird verformt (deform_generic)
GENERIC_MAX_SLICE = 60000                          # Netze mit mehr Dreiecken werden nicht mehr geschnitten (sind fein genug)
_CACHE = npmesh.Vorrat(2000000, schwach=True)
_PCACHE = npmesh.Vorrat(200000)      # Netze mit nur skalierter Rundung (Vorschau beim Ziehen, roundfeat.PREVIEW) - getrennt vom fertigen Netz
LAST = {}


# ---------------------------------------------------------------- Parameter
def taper_of(p):
    t = p.get('taper')
    if not t:
        return None
    t = tuple(min(TAPER_MAX, max(TAPER_MIN, float(v))) for v in t)
    return None if all(abs(v - 1.0) < 1e-9 for v in t) else t


def twist_of(p):
    v = float(p.get('ftwist') or 0.0)
    return 0.0 if abs(v) < 1e-9 else max(-TWIST_MAX, min(TWIST_MAX, v))


def shear_of(p):
    s = p.get('shear')
    if not s:
        return None
    s = (float(s[0]), float(s[1]))
    return None if abs(s[0]) < 1e-9 and abs(s[1]) < 1e-9 else s


def has(p):
    """Hat die Form eine Verjuengung, Verdrehung oder Neigung?"""
    return taper_of(p) is not None or twist_of(p) != 0.0 or shear_of(p) is not None


def has_along(p):
    """Hat die Form ein Gefaelle, abgesenkte Seiten oder laeuft sie zu (hc.alongdeform)? Ihre Huelle bleibt dabei die der Grundform."""
    from . import alongdeform
    return alongdeform.has(p)


def has_any(p):
    return has(p) or has_along(p)


def generic(o):
    """Wird dieses Objekt als fertiges Netz verformt (Gruppe, Netz, Text, Schraube, angeschmiegter Text)?"""
    return o.kind in GENERIC or getattr(o, 'wrap', None) is not None


def supports(o):
    """Verjuengung/Verdrehung/Neigung gibt es fuer jedes einzelne Objekt - nicht fuer Bild-Ebenen (Vorlagen, imgplane)."""
    return getattr(o, 'kind', None) != 'image'


def set_params(o, taper=None, twist=None, shear=None):
    """Werte setzen (None = unveraendert); neutrale Werte entfernen den Parameter."""
    p = o.params
    if taper is not None:
        t = tuple(min(TAPER_MAX, max(TAPER_MIN, float(v))) for v in taper)
        if all(abs(v - 1.0) < 1e-9 for v in t):
            p.pop('taper', None)
        else:
            p['taper'] = t
    if twist is not None:
        v = max(-TWIST_MAX, min(TWIST_MAX, float(twist)))
        if abs(v) < 1e-9:
            p.pop('ftwist', None)
        else:
            p['ftwist'] = v
    if shear is not None:
        s = tuple(max(-SHEAR_MAX, min(SHEAR_MAX, float(v))) for v in shear)
        if abs(s[0]) < 1e-9 and abs(s[1]) < 1e-9:
            p.pop('shear', None)
        else:
            p['shear'] = s
    o.touch()


def _bent(o):
    from . import scene as sc, tubebend
    return o.kind in sc.BENDABLE and tubebend.is_bent(o.params)


def needs(o):
    """Muss das Netz dieser GRUNDFORM hier gebaut werden? (Verformung, oder Biegung zusammen mit Kantenabrundung/Verdrehung)"""
    if generic(o):
        return False
    p = o.params
    if has_any(p):
        return True
    if not _bent(o):
        return False
    return bool(p.get('rnd') or p.get('rnda') or p.get('twists'))


# ---------------------------------------------------------------- Netz schneiden
def _cut(a, b, L, ax=2):
    """Schnittpunkt der Kante a-b mit der Ebene Koordinate[ax] = L - aus sortierten Endpunkten, damit beide Nachbarn einer
    Kante exakt denselben Punkt bekommen (geschlossenes Netz)."""
    p, q = (a, b) if a <= b else (b, a)
    t = (L - p[ax]) / (q[ax] - p[ax])
    x = [p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), p[2] + t * (q[2] - p[2])]
    x[ax] = L
    return tuple(x)


def _clip_band(poly, lo, hi, ax=2):
    """Konvexes Vieleck (Liste von 3-Tupeln) auf das Band [lo, hi] der Koordinate ax beschneiden (None = offene Seite)."""
    for L, keep_above in ((lo, True), (hi, False)):
        if L is None or len(poly) < 3:
            continue
        d = [v[ax] - L for v in poly]
        d = [0.0 if abs(x) < 1e-9 else (x if keep_above else -x) for x in d]
        if all(x >= 0 for x in d):
            continue
        out = []
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            da, db = d[i], d[(i + 1) % n]
            if da >= 0:
                out.append(a)
            if da * db < 0:
                out.append(_cut(a, b, L, ax))
        poly = out
    return poly


def slice_polys(polys, levels, ax=2):
    """Konvexe Vielecke (Listen von 3-Tupeln, mm) an den Werten `levels` der Koordinate ax (2 = Hoehe) in Baender schneiden.
    Ein Vieleck, das ueber mehrere Werte reicht, wird je Band EIN Vieleck (eine lange Wandflaeche = ein Viereck je Band,
    nicht viele Splitter). -> (Vielecke, Nummer des alten Vielecks je neuem). Gegenstueck zu baender.rs (Rueckfall, Vergleichstest)"""
    levels = sorted(set(float(v) for v in levels))
    out, von = [], []
    for k, poly in enumerate(polys):
        zs = [v[ax] for v in poly]
        z0, z1 = min(zs), max(zs)
        a = bisect.bisect_left(levels, z0 + 1e-9)
        b = bisect.bisect_left(levels, z1 - 1e-9)
        if b <= a:
            out.append(poly); von.append(k)
            continue
        cuts = [None] + levels[a:b] + [None]
        for lo, hi in zip(cuts[:-1], cuts[1:]):
            q = _clip_band(poly, lo, hi, ax)
            if len(q) >= 3:
                out.append(q); von.append(k)
    return out, von


# Viele Vielecke als Felder (seit 0.191.0): Ecken V (m, 3), Anfaenge F (k + 1) - Vieleck i sind V[F[i]:F[i + 1]] -, Herkunft Q (k)
def felder(polys):
    """Vielecke als Listen -> (V, F)"""
    from itertools import chain
    k = np.fromiter((len(q) for q in polys), dtype=np.int64, count=len(polys))
    V = np.fromiter(chain.from_iterable(chain.from_iterable(polys)), dtype=np.float64, count=3 * int(k.sum())).reshape(-1, 3)
    return V, np.concatenate([[0], np.cumsum(k)])


def schneiden(V, F, Q, levels, ax=2):
    """slice_polys fuer Felder -> (V, F, Q)"""
    levels = np.unique(np.asarray(levels, dtype=np.float64))
    if not len(levels) or len(F) < 2:
        return V, F, Q
    if hasattr(bigmesh.R, 'baender'):
        V, F, von = bigmesh.R.baender(np.ascontiguousarray(V), F, levels, ax)
    else:
        L = V.tolist()
        polys, von = slice_polys([[tuple(v) for v in L[a:b]] for a, b in zip(F[:-1].tolist(), F[1:].tolist())], levels.tolist(), ax)
        V, F = felder(polys)
    return V, F, Q[von]


def faecher(V, F, Q):
    """Vielecke -> (Dreiecke (n, 3, 3), Herkunft je Dreieck): je Vieleck ein Faecher ab der ersten Ecke"""
    m = np.diff(F) - 2
    if (m == 1).all():
        return V.reshape(-1, 3, 3), Q
    q = np.repeat(np.arange(len(m)), m)
    i = np.arange(len(q)) - np.repeat(np.cumsum(m) - m, m) + 1
    z = F[q]
    return V[np.stack([z, z + i, z + i + 1], 1)], Q[q]


def _distinct(T):
    """Dreiecke mit drei verschiedenen Punkten. Flaechenlose Dreiecke, deren Punkte auf einer Linie liegen, BLEIBEN: sie
    verbinden die Kanten ihrer Nachbarn (ohne sie waere das Netz dort offen) - nur zusammengefallene fallen weg."""
    return ~((T[:, 0] == T[:, 1]).all(1) | (T[:, 1] == T[:, 2]).all(1) | (T[:, 0] == T[:, 2]).all(1))


def _drop_flat(T):
    """Zusammengefallene Dreiecke entfernen."""
    return T[_distinct(T)]


# ---------------------------------------------------------------- Verjuengung / Verdrehung / Neigung
def deform_levels(size, p):
    """Hoehen (mm, Mitte = 0), an denen fuer die Verdrehung geschnitten werden muss."""
    tw = twist_of(p)
    if not tw:
        return []
    H = max(float(size[2]), 1e-9)
    n = int(min(180, max(2, math.ceil(abs(tw) / TWIST_STEP))))
    return [-H / 2 + H * k / n for k in range(1, n)]


def _grid(lo, hi, step):
    """Schnittwerte zwischen lo und hi im Abstand step, mittig ausgerichtet (0 ist dabei, wenn es dazwischen liegt)."""
    if step <= 0 or hi - lo <= step:
        return []
    n = int(min(FACET_MAX_CUTS, math.floor((hi - lo) / step)))
    step = (hi - lo) / (n + 1) if n >= FACET_MAX_CUTS else step
    k0 = int(math.ceil((lo + 1e-6) / step))
    k1 = int(math.floor((hi - 1e-6) / step))
    return [k * step for k in range(k0, k1 + 1)]


def facet_step(rate):
    """Breite der Streifen (mm), in die verdrehte Flaechen quer zur Hoehe geteilt werden: eine ebene Flaeche wird beim
    Verdrehen zur Schraubenflaeche, ihre Normale kippt quer um `rate` (Bogenmass je mm Hoehe) je mm Abstand zur Achse."""
    if rate <= 1e-9:
        return 0.0
    return max(FACET_MIN, math.radians(FACET_DEG) / rate)


def cross_cut(V, F, Q, rate):
    """Stehende Vielecke fuer eine Verdrehung mit `rate` (rad/mm) quer in Streifen schneiden (X und Y) - sonst zeigt jede
    verdrehte Flaeche je Hoehenband eine sichtbare Falte."""
    st = facet_step(rate)
    if st <= 0 or not len(V):
        return V, F, Q
    lo, hi = V.min(0).tolist(), V.max(0).tolist()
    # alle Vielecke schneiden (auch Boden/Deckel): nur so bekommen Nachbarn an gemeinsamen Kanten dieselben Punkte
    for ax in (0, 1):
        V, F, Q = schneiden(V, F, Q, _grid(lo[ax], hi[ax], st), ax)
    return V, F, Q


def twist_rate(size, p):
    """groesste Verdrehung je mm Hoehe (rad/mm) aus Verdrehung (ftwist) und Verdreh-Zonen (tubebend twists)."""
    rate = 0.0
    tw = twist_of(p)
    if tw:
        rate = abs(math.radians(tw)) / max(float(size[2]), 1e-9)
    for (_h, d, l) in (p.get('twists') or ()):
        k = 1.5 if p.get('twist_end') else math.pi          # steilste Stelle: Smoothstep 1,5 d/l bzw. sin^2: pi d/l
        rate = max(rate, k * abs(math.radians(float(d))) / max(0.5, float(l)))
    return rate


def deform_mm(T, size, p):
    """Dreiecke T (n,3,3) in mm (schon in Hoehenbaender geschnitten, siehe deform_levels), Form mittig um den Ursprung
    (z von -H/2 bis H/2) -> verformt (die Grundflaeche bleibt, wo sie ist)."""
    tp, tw, sh = taper_of(p), twist_of(p), shear_of(p)
    H = max(float(size[2]), 1e-9)
    T = np.array(T, dtype=np.float64)
    V = T.reshape(-1, 3)
    t = np.clip((V[:, 2] + H / 2) / H, 0.0, 1.0)
    x, y = V[:, 0].copy(), V[:, 1].copy()
    if tp:
        x = x * (tp[2] + (tp[0] - tp[2]) * t)
        y = y * (tp[3] + (tp[1] - tp[3]) * t)
    if tw:
        a = math.radians(tw) * t
        c, s = np.cos(a), np.sin(a)
        x, y = x * c - y * s, x * s + y * c
    if sh:
        x = x + sh[0] * t
        y = y + sh[1] * t
    V[:, 0], V[:, 1] = x, y
    return T


def verformen(P, lage, size, p):
    """Dieselbe Rechnung mit Biti fuer grosse Netze: Punkte P (n, 3), `lage` bringt sie in mm -> Anteile von size, float32 (n, 3)"""
    tp, sh = taper_of(p) or (1.0, 1.0, 1.0, 1.0), shear_of(p) or (0.0, 0.0)
    return biti.kern('verformen')(ecken=P, lage=lage, masse=np.maximum(size, 1e-9), oben=(tp[0], tp[1], 1.0), unten=(tp[2], tp[3], 1.0),
                                  winkel=math.radians(twist_of(p)), schub=(sh[0], sh[1], 0.0)).form


# ---------------------------------------------------------------- Biegen entlang der Mittellinie (tubebend)
def bend_levels(p):
    """Hoehen (mm, Mitte der geraden Form = 0), an denen fuer Biegung/Verdrehung (tubebend) geschnitten werden muss."""
    from . import tubebend as tb
    H = float(p['d0'][2])
    levels = set()
    for s in tb.path(p):
        if s[0] == 'line':
            levels.add(s[1]); levels.add(s[2])
            levels.update(tb._breaks(p, s[1], s[2]))
        else:
            levels.add(s[1])
    return [v - H / 2.0 for v in levels if 1e-9 < v < H - 1e-9]


def bend_map(T, p):
    """Gerades Netz T (n,3,3) in mm (mittig, z von -H/2 bis H/2, H = p['d0'][2]; schon geschnitten, siehe bend_levels) entlang
    der Mittellinie von hc.tubebend biegen/verdrehen -> Netz im lokalen System der gebogenen Form (Ursprung = Mitte der
    Grundflaeche)."""
    from . import tubebend as tb
    H = float(p['d0'][2])
    outer, _inner = tb.profile(p)
    cx, cy = tb._centroid(outer)
    segs = tb.path(p)
    lines = [s for s in segs if s[0] == 'line']
    arcs = [s for s in segs if s[0] == 'arc']
    T = np.array(T, dtype=np.float64)
    T[:, :, 2] += H / 2.0                                   # Hoehe ab der Grundflaeche
    # das gerade Netz liegt mittig in seiner Box; das Profil von tubebend hat seinen eigenen Ursprung (Dreieck: nicht mittig)
    T[:, :, 0] += (max(q[0] for q in outer) + min(q[0] for q in outer)) / 2.0 - cx
    T[:, :, 1] += (max(q[1] for q in outer) + min(q[1] for q in outer)) / 2.0 - cy
    snap = sorted(v + H / 2.0 for v in bend_levels(p))      # Schnitthoehen nach dem Verschieben wieder exakt
    if snap:
        z = T[:, :, 2]
        idx = np.clip(np.searchsorted(snap, z), 0, len(snap) - 1)
        for cand in (idx, np.maximum(idx - 1, 0)):
            lv = np.asarray(snap)[cand]
            near = np.abs(z - lv) < 1e-7
            z[near] = lv[near]
    hc = T[:, :, 2].mean(1)
    out = np.zeros_like(T)
    done = np.zeros(len(T), dtype=bool)
    spin_cache = {}
    twisted = bool(tb.twists(p))

    def spin(h):
        k = round(h, 9)
        v = spin_cache.get(k)
        if v is None:
            v = spin_cache[k] = tb.spin(p, h)
        return v

    def map_pts(P, seg):
        _, h0, h1, P0, P1, F, Fb, ref = seg
        tdir = np.asarray(tb.col(Fb, 2))
        X, Y = np.asarray(tb.col(Fb, 0)), np.asarray(tb.col(Fb, 1))
        h = P[:, 2]
        if twisted:
            a = np.asarray([spin(float(v)) for v in h]) - ref
        else:                                               # ohne Verdrehung: kein Drehwinkel je Punkt (spart ein Viertel der Zeit)
            a = np.full(len(h), -ref)
        c, s = np.cos(a), np.sin(a)
        ex = c[:, None] * X + s[:, None] * Y                 # Rahmen um die Roehrenachse gedreht (wie tubebend.rz)
        ey = -s[:, None] * X + c[:, None] * Y
        return np.asarray(P0) + tdir * (h - h0)[:, None] + ex * P[:, :1] + ey * P[:, 1:2]

    for seg in lines:
        sel = (~done) & (hc >= seg[1] - 1e-9) & (hc <= seg[2] + 1e-9)
        if sel.any():
            out[sel] = map_pts(T[sel].reshape(-1, 3), seg).reshape(-1, 3, 3)
            done |= sel
    if not done.all():
        # Rest: knapp unter dem Boden / ueber dem Ende (die exakte Rundung liefert float32 - bei krummen Laengen wie 99,42 mm liegt die
        # Unterseite ~1e-6 mm unter 0). Bis 0.116.5 kam der Rest zum LETZTEN Abschnitt: der Boden eines gebogenen, gerundeten Quaders
        # stand dann 25 mm daneben als Spitze in der Luft (Nutzer 0.116.6). Jetzt zum naechstgelegenen Abschnitt.
        rest = np.where(~done)[0]
        hr = hc[rest]
        dist = np.stack([np.maximum(0.0, seg[1] - hr) + np.maximum(0.0, hr - seg[2]) for seg in lines], 1)
        pick = dist.argmin(1)
        for j, seg in enumerate(lines):
            s = rest[pick == j]
            if len(s):
                out[s] = map_pts(T[s].reshape(-1, 3), seg).reshape(-1, 3, 3)
    extra = []
    for seg in arcs:
        _, hb, P0, P1, Fa, Fb, C, axis, th, rb = seg
        low = hc <= hb + 1e-9
        Tl = T[low] if low.any() else T[:0]
        # Randkanten des unteren Teils in der Ankerhoehe (gegenlaeufige Paare = Inneres einer waagrechten Flaeche heben sich auf)
        edges = {}
        for tri in Tl.tolist():
            for i in range(3):
                a, b = tuple(tri[i]), tuple(tri[(i + 1) % 3])
                if abs(a[2] - hb) < 1e-9 and abs(b[2] - hb) < 1e-9:
                    if (b, a) in edges:
                        del edges[(b, a)]
                    else:
                        edges[(a, b)] = 1
        flip = False
        if not edges:                                        # Anker ganz unten ohne Boden darunter: Kanten des oberen Teils
            flip = True
            for tri in T[~low].tolist():
                for i in range(3):
                    a, b = tuple(tri[i]), tuple(tri[(i + 1) % 3])
                    if abs(a[2] - hb) < 1e-9 and abs(b[2] - hb) < 1e-9:
                        if (b, a) in edges:
                            del edges[(b, a)]
                        else:
                            edges[(a, b)] = 1
        if not edges:
            continue
        E = np.asarray(list(edges.keys()), dtype=np.float64)          # (m, 2, 3)
        Fa_ = np.asarray(Fa)
        base = np.asarray(P0) + E[:, :, :1] * Fa_[:, 0] + E[:, :, 1:2] * Fa_[:, 1]      # Querschnitt am Bogenanfang
        K = max(2, min(90, int(math.ceil(math.degrees(th) / 6.0))))
        Cn = np.asarray(C)
        rings = [base]
        for k in range(1, K + 1):
            R = np.asarray(tb.rodrigues(axis, th * k / K))
            rings.append(Cn + (base - Cn) @ R.T)
        for A, B in zip(rings[:-1], rings[1:]):
            a0, b0, a1, b1 = A[:, 0], A[:, 1], B[:, 0], B[:, 1]
            if flip:
                extra.append(np.stack([a0, b0, b1], 1)); extra.append(np.stack([a0, b1, a1], 1))
            else:
                extra.append(np.stack([b0, a0, a1], 1)); extra.append(np.stack([b0, a1, b1], 1))
    if extra:
        out = np.concatenate([out] + extra)
    out[:, :, 0] += cx
    out[:, :, 1] += cy
    return _drop_flat(out)


# ---------------------------------------------------------------- Netz des Objekts
def _straight(o):
    """Die gerade, unverformte Form als eigenes Objekt (Masse der geraden Form, Rundung bleibt)."""
    from . import scene as sc
    # (bend_r gehoert nur zur Biegung: in der geraden Form wuerde er die Rundung bei jeder Aenderung neu rechnen lassen)
    p = {k: v for k, v in o.params.items() if k not in KEYS and k not in BEND_KEYS and k not in ('twist_end', 'surf', 'bend_r', 'offs', 'tolg')}
    size = o.size
    if _bent(o):
        # Masse wie das Profil von tubebend (z. B. Roehre mit 6 Seiten: regelmaessiges Sechseck, nicht auf die Box gestreckt)
        from . import tubebend as tb
        outer, _inner = tb.profile(o.params)
        xs, ys = [q[0] for q in outer], [q[1] for q in outer]
        size = (max(xs) - min(xs), max(ys) - min(ys), float(o.params['d0'][2]))
    return sc.Obj(o.kind, (0.0, 0.0, 0.0), size, (0.0, 0.0, 0.0), params=p, new_id=False)


def base_polys(o, strict=False):
    """Einheits-Polygone [(verts, None)] des verformten/gebogenen Objekts (gecacht) oder None (nicht moeglich).
    strict: auch None, wenn eine verlangte Kantenabrundung nicht berechnet werden konnte (sonst: unverrundet verformt)."""
    from . import geom, roundfeat, tubebend
    key = (o.kind, tuple(sorted((k, v) for k, v in o.params.items() if k not in ('surf', 'offs', 'tolg'))), tuple(round(float(s), 9) for s in o.size))
    c = _CACHE.get(key)
    if c is not None:
        return None if (strict and not c[1]) else c[0]
    if roundfeat.PREVIEW:
        c = _PCACHE.get(key)
        if c is not None:
            o._cache['rf_prev'] = True
            return None if (strict and not c[1]) else c[0]
    rounded = True
    prev = False
    try:
        S = _straight(o)
        unit = None
        if S.params.get('rnd') or S.params.get('rnda'):
            unit = roundfeat.base_polys(S)
            rounded = unit is not None
            prev = bool(S._cache.get('rf_prev'))            # nur die skalierte Vorschau der Rundung (beim Ziehen)
        if unit is None:
            unit = geom.get_mesh(S.kind, {k: v for k, v in S.params.items() if k not in ('rnd', 'rnda', 'rndx')})
        V, F = felder([verts for verts, _c in unit])
        V, Q = V * np.asarray([float(v) for v in S.size]), np.arange(len(F) - 1)
        if has_along(o.params):
            # Gefaelle / Zulaufen in der Laenge zuerst, an der geraden Form (ihre Huelle bleibt dabei gleich)
            from . import alongdeform
            f = alongdeform.Formung(o.params, V.min(0), V.max(0))
            V, F, Q = f.zerlegen(V, F, Q)
            V = f.punkte(V)
        levels = deform_levels(S.size, o.params) + (bend_levels(o.params) if _bent(o) else [])
        T, Q = faecher(*schneiden(*cross_cut(V, F, Q, twist_rate(S.size, o.params)), levels))
        T = T[_distinct(T)]
        if has(o.params):
            T = deform_mm(T, S.size, o.params)
        if _bent(o):
            T = bend_map(T, o.params)
            mn, mx = tubebend.bbox(o.params)
            mn, mx = np.asarray(mn, dtype=np.float64), np.asarray(mx, dtype=np.float64)
            U = (T - (mn + mx) / 2.0) / np.maximum(mx - mn, 1e-9)
        else:
            U = T / np.asarray(o.size, dtype=np.float64)
        m = _netz(U)
    except Exception as ex:   # noqa - lieber die unverformte Form zeigen als abstuerzen
        LAST['error'] = repr(ex)
        return None
    if prev:
        # Vorschau nicht als fertiges Netz merken (bis 0.116.5 blieb sie nach dem Loslassen stehen): das Objekt meldet sie, damit
        # ui._release es mit der exakten Rundung neu rechnet
        o._cache['rf_prev'] = True
        _PCACHE.merken(key, (m, rounded), m)
    else:
        _CACHE.merken(key, (m, rounded), m)
    return None if (strict and not rounded) else m


def _netz(U, ci=None, pal=None):
    """Dreiecke in Einheitskoordinaten (Farbe je Dreieck: Nummer ci in pal) als Netz: grosse nur als Feld (0.191.0: als Python-Liste kostete
    eine Million Dreiecke bei jedem Reglerschritt eine Sekunde und 650 MB)"""
    if len(U) > npmesh.NP_LIMIT:
        U = np.ascontiguousarray(U, dtype=np.float32)
        if biti.kern('zusammengefallen')(ecken=U).zahl:        # was erst mit float32 zusammenfaellt, stoert nur
            k = _distinct(U)
            U, ci = U[k], None if ci is None else ci[k]
        return npmesh.LazyBase(U, ci=ci, pal=pal)
    cols = [None] * len(U) if ci is None else npmesh.color_list(ci, pal)
    return npmesh.Netz(([tuple(q[0]), tuple(q[1]), tuple(q[2])], cc) for q, cc in zip(U.tolist(), cols))


def deform_generic(o, base):
    """Fertiges Netz (Gruppe, Netz, Text, Schraube: base = [(verts, Farbe)] in Einheitskoordinaten) verjuengen/verdrehen/neigen
    -> neues Netz [(Dreieck, Farbe)] (gemerkt am Objekt, scene.Obj._netz) oder None."""
    from . import alongdeform
    along = has_along(o.params)
    try:
        size = np.asarray([float(v) for v in o.size], dtype=np.float64)
        E = npmesh.tri_array(base)
        ci, pal = npmesh.face_colors(base) or (None, None)
        P, lage = E.reshape(-1, 3), npmesh.lage(np.eye(3), size, 0.0)
        f = None
        if along:
            lo, hi = npmesh.grenzen(P)
            f = alongdeform.Formung(o.params, lo * size, hi * size)
        levels = deform_levels(o.size, o.params)
        if (along or levels) and len(E) <= GENERIC_MAX_SLICE:
            # (sehr grosse Netze werden nicht geschnitten: sie sind fein genug)
            V, F, Q = P * size, np.arange(0, len(P) + 1, 3), np.arange(len(E))
            if along:
                V, F, Q = f.zerlegen(V, F, Q)
                T, Q = faecher(f.punkte(V), F, Q)
                V, F = T.reshape(-1, 3), np.arange(0, 3 * len(T) + 1, 3)
            if levels and len(F) <= GENERIC_MAX_SLICE + 1:
                T, Q = faecher(*schneiden(*cross_cut(V, F, Q, twist_rate(o.size, o.params)), levels))
                V = T.reshape(-1, 3)
            P, lage, ci = V, np.eye(3, 4), None if ci is None else ci[Q]
        elif along:
            P, lage = f.punkte(P, lage), np.eye(3, 4)
        if len(P) > 3 * npmesh.NP_LIMIT:
            m = _netz(verformen(P, lage, size, o.params).reshape(-1, 3, 3), ci, pal)
        else:
            T = (P * np.diag(lage)).reshape(-1, 3, 3)
            k = _distinct(T)
            T = T[k]
            m = _netz((deform_mm(T, o.size, o.params) if has(o.params) else T) / size, None if ci is None else ci[k], pal)
    except Exception as ex:   # noqa
        LAST['error'] = repr(ex)
        return None
    return m


def extent_mm(o):
    """(min, max) der verformten Form in mm im System der Grundform (Mitte = Ursprung) - fuer Anzeigen/Grenzen."""
    e = o._cache.get('extent')                               # (wird bei jedem Bild gefragt, solange die Form gewaehlt ist)
    if e is None:
        m = o.base_polys()
        if not m:
            return None
        lo, hi = npmesh.grenzen(npmesh.tri_array(m).reshape(-1, 3) if isinstance(m, npmesh.LazyBase) else felder([q for q, _c in m])[0])
        e = o._cache['extent'] = lo * np.asarray(o.size, dtype=np.float64), hi * np.asarray(o.size, dtype=np.float64)
    return e
