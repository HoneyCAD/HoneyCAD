# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Exakte Rollkugel fuer Netze: rundet scharfe Kanten - auch Schnittkanten zusammengefuegter Koerper und Knoten, an denen
mehrere Kanten zusammenlaufen - ohne Sonderfaelle fuer Ketten, Enden oder Ecken.

Zwei Schritte:
  1. FORM (grob, schnell, manifold Minkowski): erst wird in den konkaven Kanten gefuellt, was eine aussen rollende Kugel nicht
     erreicht (Schliessen), dann an den konvexen Kanten abgetragen, was eine innen rollende Kugel nicht erreicht (Oeffnen).
     Alle Rechnungen gehen vom SCHARFEN Koerper aus: das Abtragen des geschlossenen Koerpers ist dasselbe wie die Aussenluft
     (mindestens r entfernt) um 2r aufzutragen - so muss nie ein schon gerundetes, feines Netz durch die teure Rechnung.
     Die Kugel hat dafuer nur wenige Flaechen. Aufgetragen wird mit einer um 'delta' groesseren Kugel: ebene Flaechen des
     Koerpers bleiben dann sicher erhalten, das Werkzeug ragt ueberall ueber - keine deckungsgleichen Flaechen, keine Haeute.
  2. GENAUIGKEIT (exakt): jeder Punkt der groben Rundungsflaechen wird auf die echte Rollkugel-Flaeche gesetzt. Die Kugelmitte
     ist der naechste Punkt, der ueberall mindestens r von der Oberflaeche entfernt ist (kleine Ausgleichsrechnung ueber die
     dort anliegenden Flaechen, Abstaende aus dem exakten Abstandsfeld); der Punkt kommt auf die Kugel um diese Mitte,
     Randpunkte auf den Beruehrpunkt in ihrer Flaeche. Danach wird nur dort verfeinert, wo eine Kante noch von der echten
     Flaeche abweicht (entlang gerader Kanten also nicht).
Ergebnis: Zylinderstreifen an Kanten, Kugelstuecke an Ecken, stetige Uebergaenge - unabhaengig von der groben Kugel."""
import math
import time

import numpy as np

from . import bigmesh, rustcore

KERN = True               # Kugelmitten in Rust suchen (False: Python-Fassung, fuer Tests)
MIN_DEG = 22.0            # ab diesem Knick gilt eine Kante als scharf
SOFT_CAP = 0.025          # groesste Zugabe (x r); deckt weiche Knicke bis zur Grenze MIN_DEG
SOFT_MIN = 0.0005         # kleinste Zugabe (x r)
COARSE_SEG = 16           # Kugel fuer die Form (Segmente am Umfang)
BIG_SEG = 12              # ... bei grossen Netzen
BIG_TRIS = 3000
MAX_TRIS = 40000          # darueber aufgeben (Rechenzeit)
PLANES = 4                # anliegende Flaechen je Punkt in der Ausgleichsrechnung
SAME_COS = math.cos(math.radians(12.0))      # so aehnliche Flaechen gelten als dieselbe (gewoelbte) Flaeche
CLOSE_ITERS = 12
REFINE_ROUNDS = 6
SIMPLIFY = 0.0001         # Zwischenkoerper vereinfachen (x r): fasst die vielen deckungsgleichen Teilflaechen der Minkowski-
                          # Rechnung zusammen - die Folgeschritte werden um ein Mehrfaches schneller. Muss KLEINER als die
                          # Zugabe (SOFT_MIN) bleiben, sonst frisst das Werkzeug Rillen in Flaechen, die bleiben sollen
CLEAN_LEN = 0.05          # Ergebnis: kuerzere Kanten der Rundungsflaechen zusammenziehen (x r)
CLEAN_H = 0.03            # ... und flachere Dreiecke aufloesen (x r)
GUARD_SMALL = 0.05        # (x r) so kurz gilt eine Kante nach dem Versetzen als 'zwei Punkte an derselben Stelle'
SHAM_SNAP = False         # Punkte von Scheinflaechen auf die bleibende Flaeche setzen: brachte an Uebergaengen Nachteile
FILL_K = 1.0              # Fuellung mit der einfachen Zugabe (mehr brachte keine Vorteile, an Uebergaengen Nachteile)
LAST = {}
DEBUG = None              # dict -> Zwischenwerte fuer die Untersuchung


def _mf():
    try:
        import manifold3d as m
    except ImportError:                                     # Hilfsprozess: Paketordner neben dem Programm
        import os
        import sys
        libs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs')
        if libs not in sys.path:
            sys.path.insert(0, libs)
        import manifold3d as m
    return m


def from_tris(tris):
    """Dreiecksfeld (n,3,3) -> Manifold oder None."""
    from . import deform as df
    m = _mf()
    v, f, _ok = df.weld(np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3))
    if len(f) == 0:
        return None
    man = m.Manifold(m.Mesh(vert_properties=np.ascontiguousarray(v, dtype=np.float32), tri_verts=np.ascontiguousarray(f, dtype=np.uint32)))
    if man.status() != m.Error.NoError or man.is_empty():
        return None
    return man


def _mesh(man):
    me = man.to_mesh64() if hasattr(man, 'to_mesh64') else man.to_mesh()
    return np.asarray(me.vert_properties, dtype=np.float64)[:, :3].copy(), np.asarray(me.tri_verts).astype(np.int64), me


def to_tris(man):
    v, f, _me = _mesh(man)
    return v[f]


def _face_ids(me, nf):
    """Herkunft je Dreieck (original_id des Koerpers, von dem die Flaeche stammt)."""
    ri = np.asarray(me.run_index).astype(np.int64) // 3
    ro = np.asarray(me.run_original_id).astype(np.int64)
    out = np.zeros(nf, dtype=np.int64)
    for k in range(len(ro)):
        out[ri[k]:ri[k + 1]] = ro[k]
    return out


def _unit(a):
    ln = np.sqrt((a * a).sum(-1))
    return a / np.where(ln > 1e-14, ln, 1.0)[..., None]


def edges_of(v, f, min_deg=MIN_DEG):
    """Scharfe Kanten eines Netzes. -> dict(p0, p1 (k,3), ang (Grad), convex, length, soft = groesster weicher Knick)."""
    p = v[f]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    ln = np.sqrt((n * n).sum(1))
    good = ln > 1e-14
    n[good] /= ln[good][:, None]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    es = np.sort(e, axis=1)
    key = es[:, 0] * (len(v) + 1) + es[:, 1]
    fi = np.tile(np.arange(len(f)), 3)
    o = np.argsort(key, kind='stable')
    ks, fs = key[o], fi[o]
    st = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    two = st[np.diff(np.r_[st, len(ks)]) == 2]
    f1, f2 = fs[two], fs[two + 1]
    ev = es[o][two]
    ang = np.degrees(np.arccos(np.clip((n[f1] * n[f2]).sum(1), -1.0, 1.0)))
    length = np.sqrt(((v[ev[:, 0]] - v[ev[:, 1]]) ** 2).sum(1))
    conv = ((p[f2].mean(1) - v[ev[:, 0]]) * n[f1]).sum(1) < 0
    ok = good[f1] & good[f2] & (length > 1e-9)
    soft = ok & (ang < min_deg) & (ang > 0.05)
    sharp = ok & (ang >= min_deg)
    return dict(p0=v[ev[sharp, 0]], p1=v[ev[sharp, 1]], ang=ang[sharp], convex=conv[sharp], length=length[sharp],
                soft=float(ang[soft].max()) if soft.any() else 0.0)


def sharp_length(tris, min_deg=30.0):
    """(Laenge konvexer, Laenge konkaver scharfer Kanten) eines Dreiecksfelds - zum Messen."""
    from . import deform as df
    v, f, _ok = df.weld(np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3))
    ed = edges_of(v, f, min_deg)
    return float(ed['length'][ed['convex']].sum()), float(ed['length'][~ed['convex']].sum())


KINK_DEG = 35.0           # ab diesem Knick gilt eine Kante IN einer Rundungsflaeche als Fehler (Stufe, Zacke)
FOLD_DEG = 150.0          # ab hier als Falte (umgeschlagene Flaeche)
FAULT_H = 0.0075          # (x r) duennere Dreiecke sind Splitter: ueber sie hinweg wird gemessen (ihre Richtung ist Zufall)
FOLD_MAX = 0.25           # (x r) so viel Faltenlaenge wird hingenommen
KINK_MAX = 1.5            # (x r) so viel Knicklaenge wird hingenommen - oder KINK_REL der gerundeten Kantenlaenge
KINK_REL = 0.02
RETRY_TIME = 12.0         # s: ist schon so viel Zeit vergangen, gibt es keinen weiteren Versuch (Wartezeit)


THIN_WALL = 1.1           # (x r) Vorab-Pruefung: duennste Wand unter diesem Mass ...
THIN_SHARE = 0.04         # ... und mindestens dieser Anteil der Oberflaeche an Waenden duenner als 1,85 r -> aussichtslos
#                           (Rundkorpus 0.105.1, 900 Faelle: dort 3 von 75 sauber, 15 'gefressen', im Mittel 20 s Rechenzeit)


def thin_walls(tris, r):
    """Vorab-Pruefung in Millisekunden (seit 0.105.1): Wie duenn ist der Koerper gemessen am Radius? Von jeder Flaechenmitte
    geht es nach innen; liegt in der Tiefe t eine GEGENUEBER liegende Flaeche naeher als 0,85 t, ist die Wand dort hoechstens
    1,85 t dick. -> (duennste Wand in mm (hoechstens 2 r), Anteil der Oberflaeche an Waenden duenner als 1,85 r)."""
    T = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    a = np.sqrt((n * n).sum(1))
    ok = a > 1e-12
    if not ok.any():
        return 2.0 * r, 0.0
    orc = _Oracle(T)
    if not orc.ok:
        return 2.0 * r, 0.0
    n, c, a = n[ok] / a[ok][:, None], T[ok].mean(1), 0.5 * a[ok]
    wall = np.full(len(c), np.inf)
    for t in np.arange(1.0, 0.049, -0.05):
        d, g, _v = orc.rt.query(np.ascontiguousarray(c - n * (t * r)), 1e18)
        d = np.asarray(d)
        w = -d[:, None] * np.asarray(g).reshape(-1, 3)      # Weg zum naechsten Punkt der Oberflaeche
        hit = (np.abs(d) < 0.85 * t * r) & ((w * n).sum(1) < -0.5 * np.abs(d))       # ... und der liegt gegenueber
        wall[hit] = 1.85 * t * r
    thin = np.isfinite(wall)
    return float(wall.min()) if thin.any() else 2.0 * r, float(a[thin].sum() / max(a.sum(), 1e-30))


def _einzeln(k):
    """np.unique(k) fuer ganze Zahlen, bei grossen Feldern auf allen Kernen (hc.bigmesh)"""
    return np.asarray(bigmesh.uniq(k)[0])


def _paare(e, nv):
    """np.unique(e, axis=0) fuer Zeilen (a, b) aus Punktnummern unter nv"""
    k = _einzeln(e[:, 0] * nv + e[:, 1])
    return np.stack([k // nv, k % nv], 1)


def round_faults(v, f, cls, r, steps=8, verts=False):
    """Guete der Rundungsflaechen (seit 0.105.1): Laenge (mm) der Falten und der Knicke an Kanten, an denen mindestens ein
    Rundungsdreieck (cls != 0) liegt. Ueber Splitter-Dreiecke (Hoehe < FAULT_H r) hinweg zaehlt der Knick zwischen den beiden
    ordentlichen Nachbarn. Ein Bogenstueck knickt um 90/steps Grad - erst deutlich mehr gilt als Fehler.
    -> (Falten mm, Knicke mm)"""
    if not len(f):
        return 0.0, 0.0
    p = v[f]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    a2 = np.sqrt((n * n).sum(1))
    el = np.stack([np.sqrt(((p[:, (k + 1) % 3] - p[:, k]) ** 2).sum(1)) for k in range(3)], 1)       # Kante k: Punkt k -> k+1
    sl = a2 / np.maximum(el.max(1), 1e-30) < FAULT_H * r
    nu = n / np.maximum(a2, 1e-30)[:, None]
    nt = len(f)
    ha, hb = f.ravel(), f[:, [1, 2, 0]].ravel()
    key = np.minimum(ha, hb) * (len(v) + 1) + np.maximum(ha, hb)
    o = np.asarray(bigmesh.argsort(key))
    ks = key[o]
    neu = np.r_[True, ks[1:] != ks[:-1], True]              # hier beginnt die naechste Kante; genau zwei gleiche hintereinander = Paar
    same = np.flatnonzero(neu[:-2] & ~neu[1:-1] & neu[2:])
    mate = np.full(3 * nt, -1, dtype=np.int64)
    mate[o[same]], mate[o[same + 1]] = o[same + 1], o[same]
    k = np.arange(3 * nt) % 3
    t = np.arange(3 * nt) // 3
    jump = 3 * t + np.where(el[t, (k + 1) % 3] >= el[t, (k + 2) % 3], (k + 1) % 3, (k + 2) % 3)   # im Splitter: zur laengeren Kante
    src = np.flatnonzero(~sl[t])
    cur = mate[src]
    for _ in range(8):
        m_ = (cur >= 0) & sl[np.maximum(cur, 0) // 3]
        if not m_.any():
            break
        cur[m_] = mate[jump[cur[m_]]]
    good = (cur >= 0) & ~sl[np.maximum(cur, 0) // 3]
    src, cur = src[good], cur[good]
    t1, t2 = src // 3, cur // 3
    on = (cls[t1] != 0) | (cls[t2] != 0)
    ang = np.degrees(np.arccos(np.clip((nu[t1] * nu[t2]).sum(1), -1.0, 1.0)))
    length = 0.5 * el.ravel()[src]                          # jede Kante kommt von beiden Seiten
    lim = max(KINK_DEG, 1.8 * 90.0 / max(1, int(steps)))
    fold = on & (ang > FOLD_DEG)
    kink = on & (ang > lim) & ~fold
    if verts:                                               # ... und die Punkte der fehlerhaften Kanten
        bad = src[fold | kink]
        return float(length[fold].sum()), float(length[kink].sum()), np.unique(np.r_[ha[bad], hb[bad]])
    return float(length[fold].sum()), float(length[kink].sum())


# ------------------------------------------------------------------ Schritt 1: Form
TUBES = True             # Werkzeug und Fuellung nur in der Naehe scharfer Kanten wirken lassen
SEL_PAD = 0.5             # ... beim Runden nur gewaehlter Kanten (knapper: weniger Mitnahme an den Nachbarkanten)
TUBE_PAD = 0.6            # Schlauch um eine Kante: so weit (x r) ueber die Beruehrlinie der Rundung hinaus
JOINT = 3.2               # Kugel (x r) um die Stelle, an der eine einspringende auf eine vorspringende Kante trifft


def _tubes(m, ed, sel, r, joints=None, pad=None):
    """Schlaeuche um die scharfen Kanten ed[sel] - dort (und nur dort) duerfen Werkzeug bzw. Fuellung wirken. Der Halbmesser
    reicht ueber die Beruehrlinie der Rundung (r tan(Knick/2) von der Kante) hinaus. joints: Punkte, um die zusaetzlich eine
    Kugel gelegt wird. -> Manifold oder None."""
    idx = np.flatnonzero(sel)
    if not len(idx) and (joints is None or not len(joints)):
        return None
    sv = np.asarray(m.Manifold.sphere(1.0, 8).to_mesh().vert_properties, dtype=np.float64)[:, :3]
    parts = []
    rad = r * (np.tan(np.radians(np.minimum(ed['ang'][idx], 160.0)) / 2.0) + (TUBE_PAD if pad is None else pad)) * 1.05
    for k, i in enumerate(idx.tolist()):
        parts.append(m.Manifold.hull_points(np.vstack([ed['p0'][i] + rad[k] * sv, ed['p1'][i] + rad[k] * sv])))
    if joints is not None:
        for p in np.asarray(joints, dtype=np.float64).reshape(-1, 3):
            parts.append(m.Manifold.hull_points(p + JOINT * r * sv))
    if not parts:
        return None
    return m.Manifold.batch_boolean(parts, m.OpType.Add)


def _joints(ed):
    """Punkte, an denen eine einspringende scharfe Kante auf eine vorspringende trifft (dort entsteht beim Fuellen eine neue
    vorspringende Kante - das Ende der Kehle -, die das Werkzeug runden muss)."""
    cv, cc = ed['convex'], ~ed['convex']
    if not cv.any() or not cc.any():
        return np.zeros((0, 3))
    a = np.round(np.concatenate([ed['p0'][cv], ed['p1'][cv]]), 5)
    b = np.round(np.concatenate([ed['p0'][cc], ed['p1'][cc]]), 5)
    sa = {tuple(x) for x in a.tolist()}
    return np.asarray([x for x in {tuple(y) for y in b.tolist()} if x in sa], dtype=np.float64).reshape(-1, 3)


# ------------------------------------------------------------------ Schritt 1 (seit 0.106.0): Form aus dem Abstandsfeld
# Dieselbe Rollkugel-Mathematik wie die Minkowski-Rechnung unten, aber auf einem Raster ueber das exakte Abstandsfeld des
# Rust-Kerns ('Implicit Surface / SDF', Vorschlag des Nutzers; gemessen im Rundkorpus als Prototyp tools/rundkorpus/sdf.py):
#   d  = Abstandsfeld des Koerpers (< 0 innen)
#   D  = {d < r}  aufgedickter Koerper (seine Flaeche = Lage der Kugelmitten aussen), e1 = Abstandsfeld von D
#   dc = e1 + r   = Abstandsfeld des GESCHLOSSENEN Koerpers (Kehlen gefuellt)
#   E  = {dc < -r} (Lage der Kugelmitten innen), e2 = Abstandsfeld von E;  e2 - r = Abstandsfeld des gerundeten Koerpers
# Die Flaeche wird mit Marching Cubes herausgezogen (_round_grid): EIN durchgehendes Netz, kein Schneiden und Fuegen.
# (Versucht und verworfen, 0.106.0: nur die grobe Form aus dem Raster nehmen und weiter schneiden/fuegen wie bisher - die
#  dichten Raster-Dreiecke passen nicht zur Nachfuehrung _exact: schlechter und langsamer als Minkowski.)
FORM = 'sdf'              # 'sdf' = Form aus dem Abstandsfeld (Rueckfall: Minkowski), 'minkowski' = nur der bisherige Weg
SDF_FINE = 4.0            # Rasterweite h = r / SDF_FINE ...
SDF_MAX_PTS = 5e6         # ... solange das Raster nicht mehr Punkte bekommt
SDF_COARSEST = 0.45       # (x r) ein groeberes Raster loest die Rundung nicht mehr auf -> Minkowski
#                           (0.191.0 versucht und verworfen: als letzter Versuch ein Raster mit 26 Mio. Punkten - 0.3 mm an 56 mm gibt dann
#                           zwar ein Ergebnis, aus der Naehe aber Saegezaehne; dann lieber nur die Teile runden)


ISO_SNAP = 0.1            # (x h) siehe _iso_solid


class _NoSdf(Exception):
    pass


def _iso_solid(m, vol, level, lo, h):
    """Koerper {vol < level} aus dem Raster (Marching Cubes) als Manifold. Der Rand des Rasters gilt als aussen (dort wird
    der Koerper mit einer Flaeche geschlossen - nur bei einem Raster, das nicht den ganzen Koerper umfasst)."""
    from skimage.measure import marching_cubes
    a = np.array(vol, dtype=np.float32, copy=True)
    out = np.float32(level + h)
    for ax in range(3):
        for k in (0, -1):
            sl = [slice(None)] * 3
            sl[ax] = k
            a[tuple(sl)] = np.maximum(a[tuple(sl)], out)
    if ISO_SNAP > 0:
        # Liegt die Flaeche fast genau auf einem Rasterpunkt, entstuenden dort hauchduenne Splitter-Dreiecke: den Wert ein
        # Stueck von der Flaeche wegschieben (die Flaeche rueckt hoechstens ISO_SNAP h - die Punkte werden danach exakt gesetzt)
        eps = np.float32(ISO_SNAP * h)
        nearl = np.abs(a - np.float32(level)) < eps
        a[nearl] = np.where(a[nearl] < level, np.float32(level) - eps, np.float32(level) + eps)
    if not (float(a.min()) < level < float(a.max())):
        return m.Manifold()
    v, f, _n, _val = marching_cubes(a, level=float(level), spacing=(h, h, h), allow_degenerate=False)
    v = v.astype(np.float64) + lo
    f = f.astype(np.int64)
    p = v[f]
    if float(np.einsum('ij,ij->i', p[:, 0] - v[0], np.cross(p[:, 1] - v[0], p[:, 2] - v[0])).sum()) < 0.0:
        f = f[:, ::-1]
    man = m.Manifold(m.Mesh(vert_properties=np.ascontiguousarray(v, dtype=np.float32), tri_verts=np.ascontiguousarray(f, dtype=np.uint32)))
    if man.status() != m.Error.NoError:
        raise _NoSdf('Raster-Flaeche ist kein geschlossener Koerper')
    return man


GRID_TAU = 2e-4           # (x r) so nah an der bleibenden Flaeche gilt ein Punkt als 'nicht gerundet'
GRID_ROUNDS = 4           # Verfeinerungsrunden (Kanten teilen, deren Mitte von der echten Flaeche abweicht)
GRID_MAX_TRIS = 400000
GRID_RINGS = 2            # Uebergangszone: so viele Nachbar-Ringe um einen auffaelligen Punkt
GRID_SMOOTH = 6           # ... und so oft wird der Versatz dort gemittelt
GRID_OUT = 0.035          # (x r) so weit darf der Versatz eines Punktes von dem seiner Nachbarn abweichen
GRID_FIT = 1.2            # Kugelmitten duerfen hoechstens so viel weiter auseinander liegen als ihre Punkte
GRID_PRE = 0.0            # (x h) Raster-Flaeche vor dem Setzen zusammenfassen (die Punkte werden danach exakt gesetzt)
GRID_KINK = 0.3           # (x r) bis zu so viel Knicklaenge gilt das Raster-Ergebnis als makellos ...
GRID_KINK_REL = 0.004     # ... oder dieser Anteil der gerundeten Kantenlaenge
GRID_RECLOSE = False      # nach dem Abtragen noch einmal fuellen (Rillen zwischen zwei Rundungen)
GRID_FAR = 0.08           # (x r) abseits der Kanten: so nah an der alten Flaeche gilt ein Punkt als unveraendert
GRID_RINGS_WIDE = 6       # Stufe A2: so viele Ringe um eine Stelle mit Knick
GRID_SMOOTH_ALL = 12      # Stufe B: so oft wird der Versatz in allen Rundungen gemittelt
GRID_EXACT_FIRST = True   # erst die exakte Stufe versuchen
GRID_DEEP = 0.004         # (x r) so tief unter der Fuellung gilt ein Punkt als abgetragen (die Bezugsflaeche hat 0,3 Pfeilhoehen Fehler)
GRID_NEAR = 0.02          # (x r) so nah muss die exakte Lage eines unterteilten Punktes an der gemittelten liegen
GRID_RAW = False          # nur zur Untersuchung: Punkte NICHT exakt setzen (reine Raster-Flaeche)
GRID_MERGE = 0.25         # (x Pfeilhoehe) so weit duerfen sich Flaechen beim Zusammenfassen bewegen


def _grid_setup(T0, r, max_pts=None):
    """Raster um den Koerper: (lo, h, n) - wirft _NoSdf, wenn es fuer diesen Radius zu grob wuerde."""
    V = T0.reshape(-1, 3)
    lo, hi = V.min(0) - 2.6 * r, V.max(0) + 2.6 * r
    h = max(r / SDF_FINE, float(np.prod(hi - lo) / (max_pts or SDF_MAX_PTS)) ** (1.0 / 3.0))
    if h > SDF_COARSEST * r:
        raise _NoSdf('Raster zu grob (%.2f r)' % (h / r))
    return lo, h, np.ceil((hi - lo) / h).astype(int) + 1


def _grid_field(orc, lo, h, n):
    """Abstandsfeld (mit Vorzeichen) an allen Rasterpunkten, scheibenweise (Speicher)."""
    ax = [lo[i] + h * np.arange(n[i]) for i in range(3)]
    Y, Z = np.meshgrid(ax[1], ax[2], indexing='ij')
    P = np.empty((n[1] * n[2], 3))
    P[:, 1], P[:, 2] = Y.ravel(), Z.ravel()
    d = np.empty(tuple(n), dtype=np.float32)
    for i in range(n[0]):
        P[:, 0] = ax[0][i]
        d[i] = np.asarray(orc.rt.query(P, 1e18)[0]).reshape(n[1], n[2])
    return d


def _round_grid(man, r, steps=8, min_deg=MIN_DEG, convex=True, concave=True):
    """Rollkugel am ganzen Koerper ueber das Abstandsfeld (seit 0.106.0): EIN durchgehendes Netz statt Schneiden und Fuegen.
    1. Raster: d -> D = {d < r} -> dc = Feld des geschlossenen Koerpers -> E = {dc < -r} -> df = Feld des gerundeten Koerpers;
       Flaeche df = 0 mit Marching Cubes (geschlossen, ohne Falten, ohne Naehte).
    2. Jeder Punkt wird exakt gesetzt: auf bleibenden Flaechen auf den naechsten Punkt des Koerpers, in Rundungen auf die Kugel
       um seine exakte Mitte (_closest, dieselbe Rechnung wie bisher) - das nimmt die Raster-Stufen wieder heraus.
    3. Verfeinern: Kanten der Rundungen teilen, deren Mitte mehr als die Pfeilhoehe eines Bogenstuecks abweicht (steps).
    4. Zusammenfassen: was innerhalb eines Bruchteils der Pfeilhoehe eben ist, wird ein Dreieck (manifold.simplify).
    -> (v, f, cls, info) oder (None, None, None, info)"""
    m = _mf()
    t0 = time.perf_counter()
    info = dict(r=r, steps=[], seg=0, form='gitter')
    v0, f0, _me = _mesh(man)
    T0 = v0[f0]
    ed = edges_of(v0, f0, min_deg)
    info['soft'] = ed['soft']
    info['convex'] = float(ed['length'][ed['convex']].sum())
    info['concave'] = float(ed['length'][~ed['convex']].sum())
    convex = convex and info['convex'] > 1e-6
    concave = concave and info['concave'] > 1e-6
    if not convex and not concave:
        info['fail'] = 'keine scharfen Kanten'
        return None, None, None, info
    orc = _Oracle(T0)
    if not orc.ok:
        raise _NoSdf('kein Abstandsfeld')
    lo, h, n = _grid_setup(T0, r)
    info['h'] = h
    d = _grid_field(orc, lo, h, n)
    band = np.flatnonzero(np.abs(d.ravel()) < 3.0 * r + 3.0 * h)
    Pb = np.empty((len(band), 3))
    Pb[:, 0] = lo[0] + h * (band // (n[1] * n[2]))
    Pb[:, 1] = lo[1] + h * ((band // n[2]) % n[1])
    Pb[:, 2] = lo[2] + h * (band % n[2])

    def query(o_, P):
        res = np.empty(len(P))
        for a in range(0, len(P), 2000000):
            res[a:a + 2000000] = np.asarray(o_.rt.query(np.ascontiguousarray(P[a:a + 2000000]), 1e18)[0])
        return res

    tau = GRID_TAU * r + 1e-6
    tube_tree, tube_rad = None, None
    if len(ed['length']):                                   # Schlaeuche um die scharfen Kanten (wie _tubes), als Punktwolke
        from scipy.spatial import cKDTree
        nseg = np.maximum(2, np.ceil(ed['length'] / (0.25 * r)).astype(np.int64) + 1)
        idx_ = np.repeat(np.arange(len(nseg)), nseg)
        t_ = (np.arange(len(idx_)) - (np.cumsum(nseg) - nseg)[idx_]) / (nseg[idx_] - 1.0)
        pts_ = ed['p0'][idx_] + (ed['p1'][idx_] - ed['p0'][idx_]) * t_[:, None]
        rad_ = (r * (np.tan(np.radians(np.minimum(ed['ang'], 160.0)) / 2.0) + TUBE_PAD) * 1.05 + 0.15 * r)[idx_]
        jn = _joints(ed)
        if len(jn):
            pts_ = np.vstack([pts_, jn])
            rad_ = np.r_[rad_, np.full(len(jn), JOINT * r)]
        tube_tree, tube_rad = cKDTree(pts_), rad_
    soft_pts = []                                           # Punkte in nachgefuellten Rillen (keine exakte Lage)
    gtol = -1.0                                             # Mittensuche IMMER vom groben Mittenkoerper aus beginnen (siehe _closest)
    tol = r * (1.0 - math.cos(math.pi / (4.0 * max(1, steps)))) * 1.05        # Pfeilhoehe eines Bogenstuecks
    lmin = 0.05 * r

    def level_tris(o_, body, level):
        """Dreiecke eines Raster-Koerpers, die Punkte genau auf die Flaeche 'Abstand = level' des exakten Feldes gerueckt."""
        vb, fb, _mb = _mesh(body)
        for _ in range(2):
            dd, gg, _vv = o_.rt.query(np.ascontiguousarray(vb), 1e18)
            vb = vb - (np.asarray(dd) - level)[:, None] * np.asarray(gg).reshape(-1, 3)
        return vb[fb]

    def touch_center(o_, x, nx, km):
        """Mitte der Kugel, die die bleibende Flaeche im Punkt x beruehrt (km +1: innen, -1: aussen). Die Flaechenrichtung
        kommt aus dem exakten Feld ein Stueck neben der Flaeche (nx = ungefaehre Richtung nach aussen)."""
        if not len(x):
            return x
        side = -km[:, None].astype(np.float64)
        g = np.asarray(o_.rt.query(np.ascontiguousarray(x + side * 0.3 * r * nx), 1e18)[1]).reshape(-1, 3)
        return x + side * r * g

    def put(o_, x, sgn, guide):
        """Punkte x auf die Kugel um ihre exakte Mitte (sgn +1 abgetragen / -1 gefuellt). -> (neue Lage, gefunden, Mitte)"""
        if not len(x):
            return x, np.zeros(0, dtype=bool), x
        c, ok, _N, _B, _cnt = _closest(o_, x, np.full(len(x), float(sgn)), r, guide)
        u = x - c
        ln = np.sqrt((u * u).sum(1))
        good = ok & (ln > 0.4 * r) & (ln < 1.6 * r)          # (die Raster-Flaeche liegt an Ecken bis 0,2 r neben der echten)
        return np.where(good[:, None], c + r * u / np.where(ln > 1e-12, ln, 1.0)[:, None], x), good, c

    def finish(v, f, place, kind_of, flat_center, tol_, smooth=True):
        """Punkte exakt setzen und die Rundungen verfeinern. -> (v, f, Art je Punkt, nicht gefunden, umgeklappt)"""
        n_old = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        xn, vt, good, cen = place(v)
        if GRID_RAW:
            xn = v.copy()
        # Ausreisser: Wo zwei Kugellagen fast gleich nah sind (Ende einer Kehle, Zusammentreffen von Rundungen), springen
        # Nachbarpunkte auf verschiedene Lagen - das gaebe Zacken. Die Raster-Flaeche ist dort glatt: ein Punkt, dessen
        # Versatz (entlang der Flaechenrichtung) vom mittleren seiner Nachbarn abweicht, bekommt deren Versatz.
        vn_ = np.zeros((len(v), 3))
        vn_ += bigmesh.tri_sum(f, n_old, len(v))
        vn_ = _unit(vn_)
        sh = ((xn - v) * vn_).sum(1)
        e_ = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]], f[:, [1, 0]], f[:, [2, 1]], f[:, [0, 2]]])
        e_ = _paare(e_, len(v))
        cnt_ = np.bincount(e_[:, 0], minlength=len(v))
        st_ = np.cumsum(cnt_) - cnt_
        nout = 0
        if smooth and cnt_.max() > 0:
            def nb_mean(val):
                return np.bincount(e_[:, 0], weights=val[e_[:, 1]], minlength=len(v)) / np.maximum(cnt_, 1)
            rnd_ = (vt != 0) & (cnt_ > 0)
            soft = np.zeros(len(v), dtype=bool)
            if soft_pts and len(soft_pts[-1]):
                from scipy.spatial import cKDTree
                soft = rnd_ & (cKDTree(soft_pts[-1]).query(v)[0] < 1e-9)
            tri_r = (vt[f] != 0).any(1).astype(np.int64)
            # Drei Stufen, die erste saubere gilt: (A) exakt, nur auffaellige Punkte samt naher Umgebung angleichen; (A2) dazu
            # die Stellen, an denen Knicke bleiben (Uebergaenge mit mehreren fast gleich nahen Kugellagen), weitraeumig mitteln;
            # (B) den Versatz in ALLEN Rundungen mitteln: glatt wie die Raster-Flaeche, die Rundung liegt dann bis etwa
            # 0,06 r neben der exakten. Bleibende Flaechen bleiben immer exakt.
            lim_k = max(GRID_KINK * r, GRID_KINK_REL * (info['convex'] + info['concave']))
            seed = rnd_ & ((np.abs(sh - nb_mean(sh)) > GRID_OUT * r) | ~good | soft)
            for stage in range(3):
                if stage == 0:                              # A: exakt; nur auffaellige Punkte samt naher Umgebung angleichen
                    zone, rings, its = seed, GRID_RINGS, GRID_SMOOTH
                elif stage == 1:                            # A2: dazu die Stellen, an denen Knicke geblieben sind, weitraeumiger
                    zone, rings, its = seed.copy(), GRID_RINGS_WIDE, GRID_SMOOTH_ALL
                    zone[bad_v] = True
                else:                                       # B: den Versatz in ALLEN Rundungen mitteln
                    zone, rings, its = rnd_, 0, GRID_SMOOTH_ALL
                zone = rnd_ & zone
                for _ring in range(rings):
                    zone = rnd_ & (zone | (nb_mean(zone.astype(np.float64)) > 0.0))
                sh_ = sh.copy()
                x_ = xn.copy()
                c_ = cen.copy()
                if zone.any():
                    for _it in range(its):
                        sh_[zone] = nb_mean(sh_)[zone]
                    x_[zone] = v[zone] + sh_[zone, None] * vn_[zone]
                    c_[zone] = x_[zone] - (vt[zone] * r)[:, None] * vn_[zone]    # Mitte aus der Flaechenrichtung
                if stage < 2:
                    fo_, ki_, bad_v = round_faults(x_, f, tri_r, r, steps, verts=True)
                    if fo_ > 0.0 or ki_ > lim_k:
                        continue
                nout = int(zone.sum())
                info['stage'] = ('exakt', 'oertlich geglaettet', 'geglaettet')[stage]
                xn, cen = x_, c_
                break
        info['smoothed'] = info.get('smoothed', 0) + nout
        v = xn
        n_new = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        inv = int(((n_old * n_new).sum(1) < 0.0).sum())
        cl = np.zeros(len(f), dtype=np.int64)
        keep0 = (v, f, vt, cen)
        # Verfeinern OHNE neue Mittensuche (die wuerde an Uebergaengen springen): die Mitte eines Kantenmittelpunkts ist das
        # Mittel der Mitten seiner beiden Endpunkte (auf Zylinder und Kugel exakt, an Uebergaengen ein glatter Verlauf);
        # liegt ein Endpunkt auf einer bleibenden Flaeche, gilt die Mitte des anderen - sofern die Kantenmitte in der Rundung liegt.
        for _rnd in range(GRID_ROUNDS):
            if len(f) > GRID_MAX_TRIS:
                break
            nv = len(v)
            e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
            e.sort(axis=1)
            uk = _einzeln(e[:, 0] * nv + e[:, 1])
            ea, eb = uk // nv, uk % nv
            ra, rb = vt[ea] != 0, vt[eb] != 0
            cand = np.flatnonzero((ra | rb) & (((v[ea] - v[eb]) ** 2).sum(1) > lmin * lmin))
            if not len(cand):
                break
            ea, eb, ra, rb = ea[cand], eb[cand], ra[cand], rb[cand]
            mid = (v[ea] + v[eb]) / 2.0
            km = np.where(ra, vt[ea], vt[eb])
            ca, cb = cen[ea].copy(), cen[eb].copy()
            if not (ra & rb).all():                         # Endpunkt auf bleibender Flaeche: Kugel, die die Flaeche dort beruehrt
                fn_ = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
                vnn = np.zeros((nv, 3))
                vnn += bigmesh.tri_sum(f, fn_, nv)
                vnn = _unit(vnn)
                ia, ib = np.flatnonzero(~ra), np.flatnonzero(~rb)
                ca[ia] = flat_center(v[ea[ia]], vnn[ea[ia]], km[ia])
                cb[ib] = flat_center(v[eb[ib]], vnn[eb[ib]], km[ib])
            cm = (ca + cb) / 2.0
            u = mid - cm
            ln = np.sqrt((u * u).sum(1))
            xm = cm + r * u / np.where(ln > 1e-12, ln, 1.0)[:, None]
            need = (np.sqrt(((xm - mid) ** 2).sum(1)) > tol_) & (ln > 0.4 * r)
            # (an der Grenze zwischen zwei Kugellagen - echte Kante der Rundung oder Sprung - passen die Mitten nicht
            #  zusammen: dort bleibt die Raster-Aufloesung)
            need &= ((ca - cb) ** 2).sum(1) <= (GRID_FIT * np.sqrt(((v[ea] - v[eb]) ** 2).sum(1)) + 0.02 * r) ** 2
            mix = np.flatnonzero(need & ~(ra & rb))          # gemischte Kante: nur teilen, wenn die Mitte in der Rundung liegt
            if len(mix):
                need[mix] = kind_of(mid[mix]) != 0
            k = int(need.sum())
            if not k:
                break
            xm, km, cm = xm[need], km[need], cm[need]
            xe, ke, ge, ce = place(xm)                      # exakt nachsetzen - gilt nur, wenn es zur gemittelten Lage passt
            fit = ge & (ke == km) & (((xe - xm) ** 2).sum(1) < (GRID_NEAR * r) ** 2)
            xm[fit], cm[fit] = xe[fit], ce[fit]
            v = np.vstack([v, xm])
            vt = np.r_[vt, km]
            cen = np.vstack([cen, cm])
            f, cl = _split(f, cl, uk[cand[need]], np.arange(nv, nv + k), nv)
        if smooth and len(f) != len(keep0[1]):
            # Das Unterteilen darf nichts verschlechtern (an Uebergaengen passen die gemittelten Mitten nicht immer): sonst
            # bleibt die Aufloesung des Rasters.
            lim_ = max(GRID_KINK * r, GRID_KINK_REL * (info['convex'] + info['concave']))
            fo0, ki0 = round_faults(keep0[0], keep0[1], (keep0[2][keep0[1]] != 0).any(1).astype(np.int64), r, steps)
            fo1, ki1 = round_faults(v, f, (vt[f] != 0).any(1).astype(np.int64), r, steps)
            if fo1 > fo0 + 1e-9 or ki1 > max(ki0 + 1e-9, lim_):
                v, f, vt, cen = keep0
                info['refine_back'] = info.get('refine_back', 0) + 1
        # Richtungstreue: Winkel zwischen Dreieck und der Richtung zur Kugelmitte (wie fid_max im bisherigen Weg)
        cc_ = cen[f]
        tr = np.flatnonzero((vt[f] != 0).all(1) & (((cc_ - cc_.mean(1)[:, None]) ** 2).sum(2).max(1) < (0.05 * r) ** 2))
        if len(tr):                                         # (ohne Splitter: ihre Richtung ist Zufall)
            pp = v[f[tr]]
            a2_ = np.sqrt((np.cross(pp[:, 1] - pp[:, 0], pp[:, 2] - pp[:, 0]) ** 2).sum(1))
            lm_ = np.sqrt(np.maximum.reduce([((pp[:, 1] - pp[:, 0]) ** 2).sum(1), ((pp[:, 2] - pp[:, 1]) ** 2).sum(1), ((pp[:, 0] - pp[:, 2]) ** 2).sum(1)]))
            tr = tr[a2_ / np.maximum(lm_, 1e-30) > 4.0 * FAULT_H * r]
        if len(tr):
            pp = v[f[tr]]
            nn = _unit(np.cross(pp[:, 1] - pp[:, 0], pp[:, 2] - pp[:, 0]))
            rad = _unit(pp.mean(1) - cen[f[tr]].mean(1)) * vt[f[tr, 0]][:, None]
            info['fid_max'] = max(info.get('fid_max', 0.0), float(np.degrees(np.arccos(np.clip((nn * rad).sum(1), -1.0, 1.0))).max()))
        return v, f, vt, int((~good).sum()), inv

    # --- Schliessen (Kehlen fuellen): dc, und der geschlossene Koerper mit exakt gesetzten Fuellungen als Bezug fuer das Abtragen
    dc, orc_cut, guide_f = d, orc, None
    if concave:
        D = _iso_solid(m, d, r, lo, h)
        if D.is_empty():
            raise _NoSdf('Aufdickung leer')
        oD = _Oracle(to_tris(D))
        guide_f = (_Oracle(level_tris(orc, D, r)), gtol)     # Wegweiser: Flaeche der Kugelmitten aussen, Punkte exakt
        dc = d.copy()
        dc.ravel()[band] = np.minimum(query(oD, Pb) + r, d.ravel()[band])     # Schliessen fuegt nur hinzu
        # (ebene Flaechen des Bezugskoerpers zusammenfassen - sonst wird sein Abstandsfeld bei grossen Koerpern riesig)
        vc, fc, _mc = _mesh(_iso_solid(m, dc, 0.0, lo, h).simplify(1e-4 * r))

        def place_c(x):
            kind = np.zeros(len(x), dtype=np.int64)
            good = np.ones(len(x), dtype=bool)
            out = x.copy()
            cen = np.zeros((len(x), 3))
            fil = query(orc, x) > tau
            out[~fil] = orc.nearest(x[~fil])
            out[fil], good[fil], cen[fil] = put(orc, x[fil], -1.0, guide_f)
            kind[fil] = -1
            return out, kind, good, cen

        vc, fc, _vt, _ng, _ni = finish(vc, fc, place_c, lambda x: np.where(query(orc, x) > tau, -1, 0),
                                       lambda x, nx, km: touch_center(orc, x, nx, km), 0.3 * tol, smooth=False)   # Bezug: exakt, nicht glatt
        orc_cut = _Oracle(vc[fc])
        info['steps'].append(('schliessen', round(time.perf_counter() - t0, 3), len(fc)))
    # --- Oeffnen (Kanten abtragen)
    df, guide_c = dc, None
    if convex:
        E = _iso_solid(m, dc, -r, lo, h)
        if E.is_empty():
            info['fail'] = 'Radius zu gross fuer duenne Stellen des Koerpers'
            return None, None, None, info
        oE = _Oracle(to_tris(E))
        guide_c = (_Oracle(level_tris(orc_cut, E, -r)), gtol)
        df = dc.copy()
        df.ravel()[band] = np.maximum(query(oE, Pb) - r, dc.ravel()[band])    # Oeffnen nimmt nur weg
    again = None
    if convex and GRID_RECLOSE:
        # Das Abtragen kann Rillen hinterlassen (zwei Kugellagen innen treffen sich in einer einspringenden Kante). Die
        # Rollkugel aussen fuellt sie: noch einmal schliessen. Wo das etwas aendert, bleibt die (glatte) Raster-Flaeche.
        D2 = _iso_solid(m, df, r, lo, h)
        if not D2.is_empty():
            df2 = df.copy()
            df2.ravel()[band] = np.minimum(query(_Oracle(to_tris(D2)), Pb) + r, df.ravel()[band])
            again = (df - df2)
            if float(again.max()) > 0.02 * r:
                df = df2
                info['reclosed'] = int((again > 0.02 * r).sum())
            else:
                again = None
    R = _iso_solid(m, df, 0.0, lo, h)
    if R.is_empty():
        info['fail'] = 'Radius zu gross fuer duenne Stellen des Koerpers'
        return None, None, None, info
    if GRID_PRE > 0:                                        # Splitter des Rasters (Flaeche knapp neben einem Rasterpunkt) wegnehmen
        R = R.simplify(GRID_PRE * h)
    v, f, _mr = _mesh(R)
    info['steps'].append(('Raster-Flaeche (h %.3f, %d Punkte)' % (h, int(np.prod(n))), round(time.perf_counter() - t0, 3), len(f)))
    info['t_coarse'] = time.perf_counter() - t0
    info['vol0'], info['vol_coarse'] = man.volume(), R.volume()

    def in_tube(x):
        """Liegt der Punkt in der Umgebung einer scharfen Kante? Nur dort wird gerundet. Weiter weg bleibt die Flaeche, wie
        sie war - auch die Facetten einer Woelbung, die die Rollkugel sonst hauchduenn anschleifen wuerde."""
        if tube_tree is None or not len(x):
            return np.ones(len(x), dtype=bool)
        dd, ii = tube_tree.query(x, k=min(4, len(tube_rad)), workers=-1)
        if dd.ndim == 1:
            dd, ii = dd[:, None], ii[:, None]
        return (dd < tube_rad[ii]).any(1)

    def kinds(x):
        """Art je Punkt (fuer Flaechenmitten): abgetragen / gefuellt, und der Abstand zum Ausgangskoerper."""
        d0 = query(orc, x)
        cut = d0 < -tau
        if orc_cut is not orc:                              # ausserhalb des Koerpers: Fuellung - oder in eine Fuellung geschnitten
            out_ = np.flatnonzero(d0 > tau)
            cut[out_] = query(orc_cut, x[out_]) < -GRID_DEEP * r
        fil = ~cut & (d0 > tau)
        far = ~in_tube(x) & (np.abs(d0) < GRID_FAR * r)       # (ausser dort ist wirklich Stoff bewegt worden)
        return cut & ~far, fil & ~far, d0

    def place(x):
        """Punkte exakt setzen. -> (Lage, Art, gefunden, Kugelmitte)"""
        kind = np.zeros(len(x), dtype=np.int64)
        good = np.ones(len(x), dtype=bool)
        out = x.copy()
        cen = np.zeros((len(x), 3))
        d0 = query(orc, x)
        far = ~in_tube(x) & (np.abs(d0) < GRID_FAR * r)
        cut = (d0 < -tau) & ~far
        amb = (d0 > tau) & ~far                             # ausserhalb des Koerpers: auf einer Fuellung ...
        keep = ~cut & ~amb
        out[keep] = orc.nearest(x[keep])
        out[cut], good[cut], cen[cut] = put(orc_cut, x[cut], 1.0, guide_c)
        kind[cut] = 1
        ia = np.flatnonzero(amb)
        if len(ia):
            xf, gf, cf = put(orc, x[ia], -1.0, guide_f)
            out[ia], good[ia], cen[ia] = xf, gf, cf
            kind[ia] = -1
            if orc_cut is not orc and guide_c is not None:  # ... oder dort, wo das Abtragen in die Fuellung schneidet: das ist
                xc, gc, cc = put(orc_cut, x[ia], 1.0, guide_c)                  # die TIEFER liegende der beiden Kugellagen
                deep = gc & (query(orc_cut, xc) < -GRID_DEEP * r)
                w = ia[deep]
                out[w], good[w], cen[w] = xc[deep], True, cc[deep]
                kind[w] = 1
        if again is not None:                               # nachgefuellte Rille: Raster-Lage behalten (wird mit geglaettet)
            from scipy.ndimage import map_coordinates
            w = map_coordinates(again, ((x - lo) / h).T, order=1, mode='nearest') > 0.01 * r
            out[w] = x[w]
            kind[w] = 1
            soft_pts.append(x[w])
        return out, kind, good, cen

    t1 = time.perf_counter()
    def kind_r(x):
        cut_, fil_, _d = kinds(x)
        return np.where(cut_, 1, np.where(fil_, -1, 0))

    v, f, vt, info['kept_coarse'], info['inverted'] = finish(
        v, f, place, kind_r, lambda x, nx, km: np.where((km > 0)[:, None], touch_center(orc_cut, x, nx, km), touch_center(orc, x, nx, km)), tol)
    info['refined'] = len(v)
    info['t_exact'] = time.perf_counter() - t1
    # --- Zusammenfassen
    t2 = time.perf_counter()
    S = m.Manifold(m.Mesh(vert_properties=np.ascontiguousarray(v, dtype=np.float32), tri_verts=np.ascontiguousarray(f, dtype=np.uint32)))
    if S.status() != m.Error.NoError or S.is_empty():
        raise _NoSdf('Netz nach dem Setzen nicht geschlossen')
    S = S.simplify(GRID_MERGE * tol)
    v, f, _ms = _mesh(S)
    cut, fil, _d0 = kinds(v[f].mean(1))
    cls = np.where(cut, 1, np.where(fil, -1, 0)).astype(np.int64)
    info['steps'].append(('zusammenfassen', round(time.perf_counter() - t2, 3), len(f)))
    p = v[f]
    info['vol1'] = float(np.einsum('ij,ij->i', p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6.0)
    info['fil_pts'] = int(len(np.unique(f[cls != 0])))
    info['fold_mm'], info['kink_mm'] = round_faults(v, f, cls, r, steps)
    try:
        info['thin_area'] = _lost_area(T0, v, f, r, ed)
    except Exception:  # noqa
        info['thin_area'] = 0.0
    info['taken_back'] = 0
    info['time'] = time.perf_counter() - t0
    info['tris'] = len(f)
    return v, f, cls, info


def _coarse(man, r, seg, delta, convex, concave, info, ed=None, only=None):
    """-> (Koerper, geschlossener Zwischenkoerper oder None, id_original, id_fuellung, id_schnitt, Wegweiser):
    Wegweiser = dict(fill=..., cut=...) mit den groben Koerpern, in denen die Kugelmitten liegen (Dreiecke) - fuer Punkte,
    die ihre Mitte allein nicht finden."""
    m = _mf()
    base = man.as_original()
    id0 = base.original_id()
    ball = m.Manifold.sphere(r, seg)
    ball_p = m.Manifold.sphere(r + delta, seg)
    bb = base.bounding_box()
    lo, hi = np.array(bb[:3]), np.array(bb[3:])

    def box(mg):
        return m.Manifold.cube((hi - lo + 2 * mg).tolist()).translate((lo - mg).tolist())

    def run(name, fn, simp=True):
        t = time.perf_counter()
        res = fn()
        if simp and SIMPLIFY > 0 and not res.is_empty():
            res = res.simplify(SIMPLIFY * r)
        info['steps'].append((name, round(time.perf_counter() - t, 3), res.num_tri()))
        return res

    def near(tool, tube, body, add):
        """Das Werkzeug (bzw. die Fuellung) nur im Schlauch um die Kanten anwenden. Weicht das Ergebnis dabei merklich vom
        vollen ab, hat es auch abseits der Kanten Stoff bewegt (duenne Waende, enge Spalten) - dann gilt das volle."""
        full = (body + tool) if add else (body - tool)
        if tube is None or not TUBES:
            return full, tool
        part = tool ^ tube
        loc = (body + part) if add else (body - part)
        if abs(loc.volume() - full.volume()) > 0.02 * r * r * max(1.0, float(ed['length'].sum())):
            info['wide'] = info.get('wide', 0) + 1
            return full, tool
        return loc, part

    body, closed, idc, idv = base, None, -1, -1
    air = None
    guide = {}
    use = (TUBES or only is not None) and ed is not None and len(ed['length'])
    pad = SEL_PAD if only is not None else None
    cvx = ed['convex'] & only if only is not None else (ed['convex'] if ed is not None else None)
    ccv = ~ed['convex'] & only if only is not None else (~ed['convex'] if ed is not None else None)
    if concave:
        air = run('Aussenluft', lambda: (box(3.0 * r) - base).minkowski_difference(ball))      # mindestens r von der Oberflaeche
        if air.is_empty():
            air = None
        else:
            oc = run('aussen rollen', lambda: air.minkowski_sum(m.Manifold.sphere(r + FILL_K * delta, seg)))
            fill = box(0.5 * r) - oc                        # was die Kugel aussen nicht erreicht (und der Koerper selbst)
            guide['fill'] = to_tris(air)
        if air is not None:
            tube = _tubes(m, ed, ccv, r, pad=pad) if use else None
            if only is not None:
                # Auswahl: nur im Schlauch um die gewaehlten Kanten. Wo der Schlauch die Fuellung abschneidet (Ende der Auswahl),
                # bleibt seine Wand als feste Stirnflaeche stehen (eigene Herkunft -> zaehlt zu den bleibenden Flaechen)
                if tube is not None:
                    fill = fill.as_original()
                    idc = fill.original_id()
                    body = base + (fill ^ tube.as_original())
                    closed = body
            else:
                _b, fill = near(fill, tube, base, True)
                fill = fill.as_original()
                idc = fill.original_id()
                body = base + fill
                closed = body
    if convex:
        if air is not None:                                # Abtragen des GESCHLOSSENEN Koerpers = Aussenluft um 2r auftragen
            e = run('abtragen', lambda: box(0.5 * r) - air.minkowski_sum(m.Manifold.sphere(2.0 * r, seg)))
        else:
            e = run('abtragen', lambda: base.minkowski_difference(ball))
        if not e.is_empty():
            guide['cut'] = to_tris(e)
            o = run('innen rollen', lambda: e.minkowski_sum(ball_p))
            tool = box(1.0 * r) - o                         # ueberall ausserhalb dessen, was die Kugel innen erreicht
            tube = _tubes(m, ed, cvx, r, None if only is not None else _joints(ed), pad=pad) if use else None
            if only is not None:
                if tube is not None:
                    tool = tool.as_original()
                    idv = tool.original_id()
                    part = tool ^ tube.as_original()
                    body = run('schneiden', lambda: body - part, False)
            else:
                _b, tool = near(tool, tube, body, False)
                tool = tool.as_original()
                idv = tool.original_id()
                body = run('schneiden', lambda: body - tool, False)
    return body, closed, id0, idc, idv, guide


# ------------------------------------------------------------------ Schritt 2: Genauigkeit
class _Oracle:
    """Exaktes Abstandsfeld eines Koerpers (Rust). Liefert zu Punkten die dort anliegende Flaeche als Bedingung fuer eine
    Kugelmitte c:  n.(c - q) <= -r  (q = naechster Punkt der Oberflaeche, n = Richtung von der Mitte zur Flaeche)."""

    def __init__(self, tris):
        from . import deform as df
        fld = df.Field(np.asarray(tris, dtype=np.float64), exact=True)
        self.rt = fld.rt
        self.ok = self.rt is not None

    def __call__(self, p, sgn, r):
        d, g, _v = self.rt.query(np.ascontiguousarray(p, dtype=np.float64), 1e18)
        d = np.asarray(d)
        g = np.asarray(g).reshape(-1, 3)
        return sgn * d + r, p - d[:, None] * g, sgn[:, None] * g

    def nearest(self, p):
        """Naechster Punkt der Oberflaeche zu jedem Punkt p."""
        d, g, _v = self.rt.query(np.ascontiguousarray(p, dtype=np.float64), 1e18)
        return p - np.asarray(d)[:, None] * np.asarray(g).reshape(-1, 3)


_SUBSETS = [(0,), (1,), (2,), (3,), (0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3), (0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)]


def _qp(x, N, B, cnt, feas):
    """Naechster Punkt zu x im Schnitt der Halbraeume N[k].c <= B[k] (k < cnt). -> (c, gefunden)."""
    n = len(x)
    best = np.full(n, np.inf)
    c = x.copy()
    T = np.einsum('nkj,nj->nk', N, x) - B                       # Verletzung von x je Ebene
    used = np.arange(N.shape[1])[None, :] < cnt[:, None]
    okx = np.all((T <= feas) | ~used, axis=1)
    best[okx] = 0.0
    for S in _SUBSETS:
        rows = np.flatnonzero((cnt > S[-1]) & ~okx)
        if not len(rows):
            continue
        sl = list(S)
        Ns = N[rows][:, sl, :]
        ts = T[rows][:, sl]
        if len(S) == 1:
            lam = ts
            good = np.ones(len(rows), dtype=bool)
        else:
            G = np.einsum('mij,mkj->mik', Ns, Ns)
            good = np.linalg.det(G) > 1e-9
            lam = np.zeros_like(ts)
            if good.any():
                lam[good] = np.linalg.solve(G[good], ts[good][..., None])[..., 0]
        good &= np.all(lam >= -1e-10, axis=1)
        if not good.any():
            continue
        rows, lam, Ns = rows[good], lam[good], Ns[good]
        cand = x[rows] - np.einsum('ms,msj->mj', lam, Ns)
        viol = np.einsum('nkj,nj->nk', N[rows], cand) - B[rows]
        fe = np.all((viol <= feas) | ~used[rows], axis=1)
        d2 = ((cand - x[rows]) ** 2).sum(1)
        take = fe & (d2 < best[rows])
        r2 = rows[take]
        c[r2] = cand[take]
        best[r2] = d2[take]
    return c, np.isfinite(best)


def _solve(oracle, x, sgn, r, state=None):
    """Eine Kugelmitte je Punkt x suchen, die ueberall mindestens r von der Oberflaeche entfernt ist und x moeglichst nahe
    liegt: Flaeche, die an der aktuellen Mitte zu nahe ist, als Ebene dazunehmen und die naechste Mitte zu allen gesammelten
    Ebenen ausrechnen - bis keine Flaeche mehr zu nahe ist. state = (N, B, Q, cnt, c) setzt eine begonnene Suche fort.
    -> (c, ok, N, B, Q, cnt)."""
    n = len(x)
    K = PLANES
    if state is None:
        N = np.zeros((n, K, 3))
        B = np.zeros((n, K))
        Q = np.zeros((n, K, 3))                             # Fusspunkte der Ebenen (fuer die Frage Mulde oder Buckel)
        cnt = np.zeros(n, dtype=np.int64)
        c = x.copy()
    else:
        N, B, Q, cnt, c = [np.array(a) for a in state]
    ok = np.zeros(n, dtype=bool)
    act = np.arange(n)
    eps = 1e-4 * r
    feas = 1e-7 * max(1.0, r)
    ar = np.arange(K)[None, :]
    for _ in range(CLOSE_ITERS):
        viol, q, nr = oracle(c[act], sgn[act], r)
        fin = viol <= eps
        ok[act[fin]] = True
        act, q, nr, viol = act[~fin], q[~fin], nr[~fin], viol[~fin]
        if not len(act):
            break
        b = (q * nr).sum(1) - r
        Na, Ba, ca = N[act], B[act], cnt[act]
        used = ar < ca[:, None]
        cosv = np.einsum('nkj,nj->nk', Na, nr)
        cosv[~used] = -2.0
        same = cosv.argmax(1)
        rows = np.arange(len(act))
        cs = cosv[rows, same]
        # aehnliche Flaeche schon dabei: an einem Buckel (Facetten einer Woelbung nach aussen: jede Stelle liegt HINTER der
        # Ebene der anderen) gelten beide Ebenen - sammeln. Sonst (Mulde, Kante einer Mulde, dieselbe Ebene) gilt nur die
        # neue Stelle - ersetzen; die alte Ebene wuerde die Mitte dort zu weit wegdruecken.
        tl = 1e-9 * max(1.0, r)
        s1 = np.einsum('nj,nj->n', Na[rows, same], q) - Ba[rows, same] - r             # neue Stelle ueber der alten Ebene
        s2 = np.einsum('nj,nj->n', nr, Q[act][rows, same]) - b - r                     # alte Stelle ueber der neuen Ebene
        is_same = (cs > SAME_COS) & ((s1 > -tl) | (s2 > -tl))
        slack = Ba - np.einsum('nkj,nj->nk', Na, c[act])               # gross = liegt nicht an
        slack[~used] = -np.inf
        loose = slack.argmax(1)
        full = ca >= K
        slot = np.where(is_same, same, np.where(full, loose, ca))
        N[act, slot] = nr
        B[act, slot] = b
        Q[act, slot] = q
        cnt[act[~is_same & ~full]] += 1
        cn, found = _qp(x[act], N[act], B[act], cnt[act], feas)
        miss = ~found
        if miss.any():                                                  # nichts Passendes: ein Schritt weg von der neuen Flaeche
            cn[miss] = c[act][miss] - viol[miss][:, None] * nr[miss]
        c[act] = cn
    return c, ok, N, B, Q, cnt


def _closest(oracle, x, sgn, r, guide=None):
    """Kugelmitten zu den Punkten x: der NAECHSTE Punkt, der ueberall mindestens r von der Oberflaeche entfernt ist.
    sgn +1: Mitte im Koerper (abgetragene Kante), -1: Mitte ausserhalb (gefuellte Kante).
    An nach innen gewoelbten Waenden gibt es mehrere gueltige Lagen (je Facette eine); _solve findet die zur Startfacette.
    Darum wird fuer jede anliegende Ebene geprueft, ob es OHNE sie eine naehere gueltige Lage gibt (an der Nachbarfacette).
    Rechnet in Rust auf allen Kernen (0.191.0, kugel.rs: derselbe Ablauf); der Rest hier ist die Vergleichsfassung.
    -> (c, ok, N, B, cnt): Mitten, gefunden, die anliegenden Ebenen (N.c <= B)."""
    if KERN and hasattr(rustcore.R, 'kugelmitten'):
        x = np.ascontiguousarray(x, dtype=np.float64)
        w, ball = (guide[0].rt, guide[1]) if guide is not None else (None, 0.0)
        c, ok, N, B, cnt = rustcore.R.kugelmitten(oracle.rt, x, np.ascontiguousarray(sgn, dtype=np.float64), r, w, ball, SAME_COS, CLOSE_ITERS)
        return c.reshape(-1, 3), ok, N.reshape(-1, PLANES, 3), B.reshape(-1, PLANES), cnt
    c, ok, N, B, Q, cnt = _solve(oracle, x, sgn, r)
    K = PLANES
    sc = max(1.0, r)
    feas = 1e-7 * sc
    if guide is not None:
        # Die Suche oben findet die Lage zur Startflaeche. Wo die Mitten nicht in EINEM zusammenhaengenden, gewoelbten Bereich
        # liegen (Ende einer Kehle: Kugel in der Kehle ODER aussen vor der Stirnflaeche; duenne Stege, in die die Kugel nicht
        # passt), kann eine andere Lage naeher sein - oder gar keine gefunden werden. Der GROBE Mittenkoerper kennt die
        # naechste Lage ungefaehr (bis auf die Abweichung der groben Kugel): ist sie deutlich naeher, dort anfangen - dort
        # liegen die richtigen Flaechen an -, deren Ebenen sammeln und damit die Mitte zum eigentlichen Punkt rechnen.
        fmain, ball = guide
        d = np.sqrt(((x - c) ** 2).sum(1))
        c0 = fmain.nearest(x)
        d0 = np.sqrt(((x - c0) ** 2).sum(1))
        lost = np.flatnonzero(~ok | (np.abs(d - r) > 0.15 * r) | (d - d0 > ball))
        if len(lost):
            xb, sb, cb = x[lost], sgn[lost], c0[lost]
            xt = cb + 0.05 * r * _unit(xb - cb)
            _ct, _okt, Nt, Bt, Qt, cntt = _solve(oracle, xt, sb, r)
            c1, _f = _qp(xb, Nt, Bt, cntt, feas)
            c2, ok2, N2, B2, Q2, cnt2 = _solve(oracle, xb, sb, r, (Nt, Bt, Qt, cntt, c1))
            d2 = np.sqrt(((xb - c2) ** 2).sum(1))
            won = ok2 & (np.abs(d2 - r) < 0.15 * r) & (~ok[lost] | (d2 < d[lost] - 5e-4 * r) | (np.abs(d[lost] - r) > 0.15 * r))
            w = lost[won]
            c[w], ok[w], N[w], B[w], Q[w], cnt[w] = c2[won], True, N2[won], B2[won], Q2[won], cnt2[won]
    keepers = [[j for j in range(K) if j != k] for k in range(K)]
    for _ in range(3):
        changed = False
        for k in range(K):
            d = np.sqrt(((x - c) ** 2).sum(1))
            gap = np.einsum('nj,nj->n', N[:, k], c) - B[:, k]
            rows = np.flatnonzero(ok & (cnt > k) & (np.abs(gap) < 1e-6 * sc) & (d > 1e-9 * sc))
            if not len(rows):
                continue
            m = len(rows)
            N2 = np.zeros((m, K, 3))
            B2 = np.zeros((m, K))
            Q2 = np.zeros((m, K, 3))
            N2[:, :K - 1] = N[rows][:, keepers[k]]
            B2[:, :K - 1] = B[rows][:, keepers[k]]
            Q2[:, :K - 1] = Q[rows][:, keepers[k]]
            cnt2 = cnt[rows] - 1
            c2, _f = _qp(x[rows], N2, B2, cnt2, feas)
            _viol, q, nr = oracle(c2, sgn[rows], r)
            b = (q * nr).sum(1) - r
            again = (np.einsum('nj,nj->n', nr, N[rows, k]) > 1.0 - 1e-10) & (np.abs(b - B[rows, k]) < 1e-7 * sc)
            go = np.flatnonzero(~again)                     # dort liegt ohne die Ebene k etwas ANDERES an (oder nichts)
            if not len(go):
                continue
            rr = rows[go]
            c3, ok3, N3, B3, Q3, cnt3 = _solve(oracle, x[rr], sgn[rr], r, (N2[go], B2[go], Q2[go], cnt2[go], c2[go]))
            better = ok3 & (np.sqrt(((x[rr] - c3) ** 2).sum(1)) < d[rr] - 5e-4 * r)
            if better.any():
                w = rr[better]
                c[w], N[w], B[w], Q[w], cnt[w] = c3[better], N3[better], B3[better], Q3[better], cnt3[better]
                changed = True
        if not changed:
            break
    return c, ok, N, B, cnt


def _project(oracle, x, sgn, r, border, nb, guide=None):
    """Punkte auf die echte Rundungsflaeche. border: Punkt liegt zugleich auf einer bleibenden Flaeche (Normale nb) -> er
    kommt auf den Beruehrpunkt der Kugel in dieser Flaeche (die Rundung beginnt dann genau an der Beruehrlinie).
    -> (neue Punkte, gefunden, Kugelmitten, Ausweichlage: jeder Punkt geradewegs auf die Kugel um seine Mitte)."""
    c, ok, N, B, cnt = _closest(oracle, x, sgn, r, guide)
    u = x - c
    ln = np.sqrt((u * u).sum(1))
    good = ok & (np.abs(ln - r) < 0.15 * r)
    onb = np.where(good[:, None], c + r * u / np.where(ln > 1e-12, ln, 1.0)[:, None], x)
    xn = onb.copy()
    bi = np.flatnonzero(good & border)
    if len(bi):
        used = np.arange(N.shape[1])[None, :] < cnt[bi][:, None]
        gap = np.einsum('nkj,nj->nk', N[bi], c[bi]) - B[bi]            # 0 = die Kugel beruehrt diese Flaeche
        al = np.einsum('nkj,nj->nk', N[bi], sgn[bi][:, None] * nb[bi])
        al[~(used & (np.abs(gap) < 5e-3 * r))] = -2.0
        k = al.argmax(1)
        rows = np.arange(len(bi))
        nk = N[bi, k]
        foot = c[bi] - (gap[rows, k] - r)[:, None] * nk                 # Fusspunkt der Mitte in der Flaeche
        hit = al[rows, k] > 0.94
        xn[bi] = np.where(hit[:, None], foot, onb[bi])
    return xn, good, c, onb


def _split(f, cls, keys, new_id, nv):
    """Dreiecke an den geteilten Kanten (sortierte Schluessel keys -> neuer Punkt new_id) passend teilen."""
    def mid(a, b):
        key = np.minimum(a, b) * nv + np.maximum(a, b)
        pos = np.minimum(np.searchsorted(keys, key), len(keys) - 1)
        return np.where(keys[pos] == key, new_id[pos], -1)

    a, b, c = f[:, 0], f[:, 1], f[:, 2]
    mids = np.stack([mid(a, b), mid(b, c), mid(c, a)], 1)
    k = (mids >= 0).sum(1)
    out, oc = [f[k == 0]], [cls[k == 0]]
    s = k == 3
    if s.any():
        A, Bv, C = f[s].T
        AB, BC, CA = mids[s].T
        out += [np.stack([A, AB, CA], 1), np.stack([AB, Bv, BC], 1), np.stack([CA, BC, C], 1), np.stack([AB, BC, CA], 1)]
        oc += [cls[s]] * 4
    s = k == 1
    if s.any():                                             # so drehen, dass die geteilte Kante (A, B) ist
        rot = (mids[s] >= 0).argmax(1)
        fr = np.take_along_axis(f[s], (rot[:, None] + np.arange(3)[None, :]) % 3, 1)
        M = np.take_along_axis(mids[s], rot[:, None], 1)[:, 0]
        A, Bv, C = fr.T
        out += [np.stack([A, M, C], 1), np.stack([M, Bv, C], 1)]
        oc += [cls[s]] * 2
    s = k == 2
    if s.any():                                             # so drehen, dass die UNgeteilte Kante (A, B) ist
        rot = (mids[s] < 0).argmax(1)
        fr = np.take_along_axis(f[s], (rot[:, None] + np.arange(3)[None, :]) % 3, 1)
        M1 = np.take_along_axis(mids[s], ((rot + 1) % 3)[:, None], 1)[:, 0]
        M2 = np.take_along_axis(mids[s], ((rot + 2) % 3)[:, None], 1)[:, 0]
        A, Bv, C = fr.T
        out += [np.stack([C, M2, M1], 1), np.stack([A, Bv, M1], 1), np.stack([A, M1, M2], 1)]
        oc += [cls[s]] * 3
    return np.concatenate(out), np.concatenate(oc)


def _guard(v_old, v_new, f, moved, hmin, vref, alt=None, alt_ok=None, small=0.0, cls=None):
    """Dreiecke, die vorher ordentlich waren (Hoehe ueber hmin - Splitter raeumt _clean weg) und durch das Versetzen umklappen
    oder zusammenfallen: ihre versetzten Punkte erst auf die Ausweichlage alt setzen (wo alt_ok), sonst zuruecknehmen.
    -> (ausgewichen, zurueckgenommen)."""
    n_alt = n_back = 0
    for _ in range(6):
        # nur Dreiecke, an denen sich wirklich etwas bewegt (an einer scharfen Kante des Koerpers steht ein Dreieck von
        # vornherein schraeg zur gemittelten Richtung seiner Punkte - das ist kein Fehler des Versetzens)
        act = moved & (((v_new - v_old) ** 2).sum(1) > 1e-18)
        idx = np.flatnonzero(act[f].any(1))
        if not len(idx):
            break
        p0, p1 = v_old[f[idx]], v_new[f[idx]]
        n0 = np.cross(p0[:, 1] - p0[:, 0], p0[:, 2] - p0[:, 0])
        n1 = np.cross(p1[:, 1] - p1[:, 0], p1[:, 2] - p1[:, 0])
        l0, l1 = np.sqrt((n0 * n0).sum(1)), np.sqrt((n1 * n1).sum(1))
        lm0 = np.sqrt(np.maximum.reduce([((p0[:, 1] - p0[:, 0]) ** 2).sum(1), ((p0[:, 2] - p0[:, 1]) ** 2).sum(1),
                                         ((p0[:, 0] - p0[:, 2]) ** 2).sum(1)]))
        lm1 = np.sqrt(np.maximum.reduce([((p1[:, 1] - p1[:, 0]) ** 2).sum(1), ((p1[:, 2] - p1[:, 1]) ** 2).sum(1),
                                         ((p1[:, 0] - p1[:, 2]) ** 2).sum(1)]))
        rs = vref[f[idx]].sum(1)
        ls = np.sqrt((rs * rs).sum(1))
        # schlecht: ein Dreieck liegt NACH dem Versetzen quer oder verkehrt zur Flaeche dort (vref: Richtung der echten Flaeche
        # in den versetzten Punkten, sonst die des groben Netzes) - oder ein ordentliches Dreieck faellt zusammen.
        # Wie weit sich ein Dreieck dabei dreht, zaehlt nicht: eine Delle des groben Netzes soll eingeebnet werden.
        dt = (n1 * rs).sum(1)
        wrong = ((dt < 0.0) & (l1 > 0.25 * hmin * lm1)) | ((dt < 0.3 * l1 * ls) & (l1 > hmin * lm1))     # verkehrt / quer
        # ... oder ein ordentliches Dreieck faellt zusammen, weil ein Punkt auf die gegenueberliegende Kante rutscht. Fallen
        # dagegen zwei seiner Punkte auf dieselbe Stelle (die abgeschraegte Ecke einer ebenen Flaeche wird zur echten Ecke
        # zwischen zwei Beruehrlinien), ist das gewollt - die Kante der Laenge null raeumt _clean weg.
        em = np.sqrt(np.minimum.reduce([((p1[:, 1] - p1[:, 0]) ** 2).sum(1), ((p1[:, 2] - p1[:, 1]) ** 2).sum(1),
                                        ((p1[:, 0] - p1[:, 2]) ** 2).sum(1)]))
        keep0 = (cls[idx] != -1) if cls is not None else np.ones(len(idx), dtype=bool)      # nicht an Fuellungen (Ende einer Kehle)
        bad = wrong | ((l0 > hmin * lm0) & (l0 > 1e-12) & (l1 < 0.02 * l0) & ~(keep0 & (em <= small)))
        if not bad.any():
            break
        fb = f[idx[bad]]
        if alt is not None:
            can = alt_ok[fb].any(1)                         # hat einen Randpunkt, der noch ausweichen kann
            sw = np.unique(fb[can])
            sw = sw[alt_ok[sw]]
            v_new[sw] = alt[sw]
            alt_ok[sw] = False
            n_alt += len(sw)
            fb = fb[~can]
        bv = np.unique(fb)
        bv = bv[moved[bv]]
        v_new[bv] = v_old[bv]
        moved[bv] = False
        n_back += len(bv)
    return n_alt, n_back


def _closed(f, nv):
    """Jede Kante genau einmal je Richtung?"""
    de = np.concatenate([f[:, 0] * nv + f[:, 1], f[:, 1] * nv + f[:, 2], f[:, 2] * nv + f[:, 0]])
    if len(np.unique(de)) != len(de):
        return False
    rev = np.concatenate([f[:, 1] * nv + f[:, 0], f[:, 2] * nv + f[:, 1], f[:, 0] * nv + f[:, 2]])
    return bool(np.array_equal(np.sort(de), np.sort(rev)))


def _clean(v, f, cls, eps_len, eps_h, vref, extra=None):
    """Splitter der Rundungsflaechen beseitigen (die Punkte liegen schon auf der echten Flaeche):
    sehr kurze Kanten zusammenziehen (der Punkt mit weniger Bindung faellt weg: Rundung < Rand < Kante des Koerpers) und
    flache Dreiecke - ein Punkt fast auf der gegenueberliegenden Kante - aufloesen: diese Kante umlegen oder, wenn das nicht
    geht, den Punkt mit seinem Nachbarn zusammenziehen.
    -> (f, cls, zusammengezogen, umgelegt) oder None, wenn das Netz dabei nicht geschlossen bliebe."""
    nv = len(v)
    fil = cls != 0
    fv = np.zeros(nv, dtype=bool)
    fv[f[fil].ravel()] = True
    if extra is not None:
        fv[:len(extra)] |= extra
    p = v[f]
    cr = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    fu = _unit(cr)
    lm = np.sqrt(np.maximum.reduce([((p[:, 1] - p[:, 0]) ** 2).sum(1), ((p[:, 2] - p[:, 1]) ** 2).sum(1), ((p[:, 0] - p[:, 2]) ** 2).sum(1)]))
    flat = np.sqrt((cr * cr).sum(1)) / np.maximum(lm, 1e-30) < eps_h
    cnt0 = np.zeros(nv)
    acc = np.zeros((nv, 3))
    s = np.flatnonzero(~fil & ~flat)                       # flache Dreiecke haben keine verlaessliche Richtung
    np.add.at(cnt0, f[s].ravel(), 1.0)
    np.add.at(acc, f[s].ravel(), np.repeat(fu[s], 3, axis=0))
    on0 = np.zeros(nv, dtype=bool)
    on0[f[~fil].ravel()] = True
    # Bindung je Punkt: 0 = nur Rundung, 1 = Rand (in einer bleibenden Flaeche), bis 2 = an einer Kante des Koerpers
    rk = np.where(cnt0 > 0, 2.0 - np.sqrt((acc * acc).sum(1)) / np.maximum(cnt0, 1.0), np.where(on0, 1.0, 0.0)).tolist()
    fl = f.tolist()
    cl = cls.tolist()
    alive = np.ones(len(fl), dtype=bool)
    vf = [set() for _ in range(nv)]
    for t, tri in enumerate(fl):
        vf[tri[0]].add(t)
        vf[tri[1]].add(t)
        vf[tri[2]].add(t)

    def collapse(a, b):
        """Punkt a faellt weg (wird zu b) - nur wenn die Flaeche dabei eine Flaeche bleibt."""
        sh = vf[a] & vf[b]
        if len(sh) != 2:
            return False
        na, nb_ = set(), set()
        for t in vf[a]:
            na.update(fl[t])
        for t in vf[b]:
            nb_.update(fl[t])
        if len((na & nb_) - {a, b}) != 2:
            return False
        pb = v[b]
        for t in vf[a] - sh:                                # kein ordentliches Dreieck darf dabei verkehrt herum zu liegen kommen
            i, j, k = (b if x == a else x for x in fl[t])
            nn = np.cross(v[j] - v[i], v[k] - v[i])
            if (nn @ (vref[i] + vref[j] + vref[k])) < 0.0:
                d1, d2, d3 = v[j] - v[i], v[k] - v[j], v[i] - v[k]
                if (nn @ nn) > (0.25 * eps_h) ** 2 * max(d1 @ d1, d2 @ d2, d3 @ d3):
                    return False
        for t in sh:
            alive[t] = False
            for x in fl[t]:
                vf[x].discard(t)
        for t in vf[a]:
            tri = fl[t]
            tri[tri.index(a)] = b
            vf[b].add(t)
        vf[a] = set()
        return True

    tiny = 0.08 * eps_len                                   # so nah beieinander gelten zwei Punkte als derselbe

    def shape(a, b, c):
        """(Hoehe ueber der laengsten Kante, laengste Kante) eines Dreiecks."""
        pa, pb, pc = v[a], v[b], v[c]
        n = np.cross(pb - pa, pc - pa)
        d1, d2, d3 = pb - pa, pc - pb, pa - pc
        lm = math.sqrt(max(d1 @ d1, d2 @ d2, d3 @ d3))
        return math.sqrt(n @ n) / max(lm, 1e-30), lm

    def flip(t, A, Bv, P, touched):
        """Kante (A, B) des flachen Dreiecks t = (A, B, P) umlegen - nur wenn es dadurch besser wird."""
        nbs = (vf[A] & vf[Bv]) - {t}
        if len(nbs) != 1:
            return False
        nbf = next(iter(nbs))
        tn = fl[nbf]
        D = tn[0] + tn[1] + tn[2] - A - Bv
        if nbf in touched or D == P or (vf[P] & vf[D]):
            return False
        nn = np.cross(v[A] - v[Bv], v[D] - v[Bv])
        n1 = np.cross(v[D] - v[A], v[P] - v[A])
        n2 = np.cross(v[Bv] - v[D], v[P] - v[D])
        l0, l1, l2 = math.sqrt(nn @ nn), math.sqrt(n1 @ n1), math.sqrt(n2 @ n2)
        if (n1 @ nn) < -0.2 * l1 * l0 or (n2 @ nn) < -0.2 * l2 * l0:
            return False                                    # wuerde umklappen
        (h0, e0), (h1, e1) = shape(A, Bv, P), shape(Bv, A, D)
        (h2, e2), (h3, e3) = shape(A, D, P), shape(D, Bv, P)
        if (h2 > 0.25 * eps_h and (n1 @ (vref[A] + vref[D] + vref[P])) < 0.0) or \
                (h3 > 0.25 * eps_h and (n2 @ (vref[D] + vref[Bv] + vref[P])) < 0.0):
            return False                                    # laege verkehrt herum
        old, new = min(h0, h1), min(h2, h3)
        if not (new > old * 1.05 + 1e-12 or (new >= old - 1e-12 and max(e2, e3) < max(e0, e1) - 1e-9)):
            return False                                    # sonst legt der naechste Lauf sie wieder zurueck
        fl[t] = [A, D, P]
        fl[nbf] = [D, Bv, P]
        cl[t] = cl[nbf]
        vf[Bv].discard(t)
        vf[D].add(t)
        vf[A].discard(nbf)
        vf[P].add(nbf)
        touched.update((t, nbf))
        return True

    def pull(A, Bv, P, la, lb, touched):
        """Den Punkt P mit dem naeheren Ende zusammenziehen (kurze Kante, oder ein Punkt mit nur drei Flaechen)."""
        for x, L in sorted(((A, la), (Bv, lb)), key=lambda q_: q_[1]):
            a, b = (x, P) if rk[x] < rk[P] else (P, x)
            if L > tiny and (rk[a] > 1.05 or not (L < 2.0 * eps_len or len(vf[a]) == 3)):
                continue                                    # (zwei Punkte an praktisch derselben Stelle duerfen immer zusammen)
            around = vf[a] | vf[b]
            if collapse(a, b):
                touched.update(around)
                return True
        return False

    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e.sort(axis=1)
    e = _paare(e, nv)
    ea, eb = e[:, 0], e[:, 1]
    length = np.sqrt(((v[ea] - v[eb]) ** 2).sum(1))
    cand = np.flatnonzero((length < eps_len) & fv[ea] & fv[eb])
    merged = flips = 0
    for j in cand[np.argsort(length[cand])].tolist():
        a, b = int(ea[j]), int(eb[j])
        if rk[a] > rk[b]:
            a, b = b, a
        if (rk[a] <= 1.05 or length[j] < tiny) and collapse(a, b):        # beide an einer Kante des Koerpers: stehen lassen
            merged += 1
    for _ in range(16):
        idx = np.flatnonzero(alive)
        ff = np.asarray([fl[t] for t in idx.tolist()], dtype=np.int64)
        p = v[ff]
        ln = np.stack([np.sqrt(((p[:, 1] - p[:, 0]) ** 2).sum(1)), np.sqrt(((p[:, 2] - p[:, 1]) ** 2).sum(1)),
                       np.sqrt(((p[:, 0] - p[:, 2]) ** 2).sum(1))], 1)
        h = np.sqrt((np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) ** 2).sum(1)) / np.maximum(ln.max(1), 1e-30)
        sel = np.flatnonzero((h < eps_h) & ((np.asarray(cl)[idx] != 0) | fv[ff].any(1)))
        if not len(sel):
            break
        kmax = ln.argmax(1)
        touched = set()
        done = 0
        for j in sel[np.argsort(h[sel])].tolist():
            t = int(idx[j])
            if not alive[t] or t in touched:
                continue
            tri = fl[t]
            k = int(kmax[j])
            A, Bv, P = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
            la, lb = float(ln[j, (k + 2) % 3]), float(ln[j, (k + 1) % 3])
            if min(la, lb) < 2.0 * eps_len:                 # Nadel (eine kurze Kante): zusammenziehen, sonst umlegen
                if pull(A, Bv, P, la, lb, touched):
                    merged += 1
                    done += 1
                elif flip(t, A, Bv, P, touched):
                    flips += 1
                    done += 1
            elif flip(t, A, Bv, P, touched):
                flips += 1
                done += 1
            elif pull(A, Bv, P, la, lb, touched):
                merged += 1
                done += 1
        if not done:
            break
    f2 = np.asarray(fl, dtype=np.int64)[alive]
    c2 = np.asarray(cl, dtype=np.int64)[alive]
    if not _closed(f2, nv):
        return None
    return f2, c2, merged, flips


def _fidelity(v, vn, a, b, c):
    """Wie gut liegt das Dreieck (a, b, c) an der echten Flaeche an: kleinster Kosinus zwischen seiner Richtung und den
    Richtungen der echten Flaeche in seinen drei Punkten (-1 = entartet)."""
    n = np.cross(v[b] - v[a], v[c] - v[a])
    ln = np.sqrt((n * n).sum(1))
    nu = n / np.where(ln > 1e-14, ln, 1.0)[:, None]
    d = np.minimum.reduce([(nu * vn[a]).sum(1), (nu * vn[b]).sum(1), (nu * vn[c]).sum(1)])
    d[ln <= 1e-14] = -1.0
    return d


def _fair(v, f, cls, vn, gain=1.0):
    """Kanten innerhalb der Rundungsflaechen umlegen, wenn die beiden Dreiecke danach besser an der echten Flaeche anliegen
    (lange Kanten laufen dann entlang der Rundung statt quer darueber - keine schief stehenden schmalen Dreiecke).
    -> (f, Anzahl)."""
    nv = len(v)
    f = f.copy()
    total = 0
    for _ in range(12):
        nf = len(f)
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        opp = np.concatenate([f[:, 2], f[:, 0], f[:, 1]])
        fi = np.tile(np.arange(nf), 3)
        key = np.minimum(e[:, 0], e[:, 1]) * nv + np.maximum(e[:, 0], e[:, 1])
        o = np.asarray(bigmesh.argsort(key))
        ks = key[o]
        pair = np.flatnonzero(ks[1:] == ks[:-1])
        h1, h2 = o[pair], o[pair + 1]
        t1, t2 = fi[h1], fi[h2]
        sel = (cls[t1] != 0) & (cls[t1] == cls[t2])
        h1, h2, t1, t2 = h1[sel], h2[sel], t1[sel], t2[sel]
        if not len(h1):
            break
        A, B, Pp, D = e[h1, 0], e[h1, 1], opp[h1], opp[h2]
        old = np.minimum(_fidelity(v, vn, A, B, Pp), _fidelity(v, vn, B, A, D))
        new = np.minimum(_fidelity(v, vn, A, D, Pp), _fidelity(v, vn, D, B, Pp))
        ga = np.degrees(np.arccos(np.clip(old, -1.0, 1.0)) - np.arccos(np.clip(new, -1.0, 1.0)))
        nk = np.minimum(Pp, D) * nv + np.maximum(Pp, D)
        cand = np.flatnonzero((ga > gain) & (Pp != D) & ~np.isin(nk, ks))
        if not len(cand):
            break
        used = np.zeros(nf, dtype=bool)
        seen = set()
        take = []
        t1l, t2l, nkl = t1.tolist(), t2.tolist(), nk.tolist()
        for j in cand[np.argsort(-ga[cand])].tolist():      # groesster Gewinn zuerst, kein Dreieck zweimal
            a, b = t1l[j], t2l[j]
            if used[a] or used[b] or nkl[j] in seen:
                continue
            used[a] = used[b] = True
            seen.add(nkl[j])
            take.append(j)
        take = np.asarray(take, dtype=np.int64)
        f[t1[take]] = np.stack([A[take], D[take], Pp[take]], 1)
        f[t2[take]] = np.stack([D[take], B[take], Pp[take]], 1)
        total += len(take)
    return f, total


def _islands(f, cls, g, depth, kappa):
    """Dreiecke der Klasse g, deren zusammenhaengende Flaeche nirgends tiefer als kappa liegt (depth je Punkt)."""
    out = np.zeros(len(f), dtype=bool)
    fg = np.flatnonzero(cls == g)
    if not len(fg):
        return out
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nv = len(depth)
    ff = f[fg]
    e = np.concatenate([ff[:, [0, 1]], ff[:, [1, 2]]])
    _n, lab = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(nv, nv)), directed=False)
    deep = np.full(_n, -np.inf)
    np.maximum.at(deep, lab[ff.ravel()], depth[ff.ravel()])
    out[fg] = deep[lab[ff[:, 0]]] < kappa
    return out


def _exact(v, f, cls, orc_fill, orc_cut, r, steps, info, rounds=REFINE_ROUNDS, guides=None, kappa=0.0):
    """Rundungsflaechen (cls +1 abgetragen / -1 gefuellt, 0 = bleibende Flaeche) auf die echte Flaeche setzen und verfeinern."""
    tol = r * (1.0 - math.cos(math.pi / (4.0 * max(1, steps)))) * 1.05        # Pfeilhoehe eines Bogenstuecks
    lmin = 0.05 * r
    groups = [(g, o) for g, o in ((-1, orc_fill), (1, orc_cut)) if o is not None]
    guides = guides or {}
    moved_max, kept, back = 0.0, 0, 0
    rnd, cleaned, probed = 0, False, False
    cls0_ = cls.copy()
    vn = np.zeros((len(v), 3))                              # Richtung der echten Flaeche je Punkt der Rundungen
    nofoot = np.zeros(len(v), dtype=bool)                   # Randpunkte, die nicht auf die Beruehrlinie duerfen (s. u.)
    stuck = np.zeros(len(v), dtype=bool)                    # Punkte, die an ihrer groben Stelle bleiben muessen: dort wird
    #                                                         nicht weiter versetzt und nicht weiter verfeinert
    extra = np.zeros(len(v), dtype=bool)                    # Punkte zurueckgestufter Scheinflaechen (Splitter dort wegraeumen)
    # Scheinflaechen: das grobe Werkzeug streift stellenweise Flaechen, die bleiben sollen (ebene Flaechen, die Facetten einer
    # Woelbung, die Fuellung) - hauchduenne Flecken, in denen die 'Rundung' nirgends tiefer als kappa unter der bleibenden
    # Flaeche liegt (kappa: siehe round_manifold). Sie werden gleich nach dem ersten Setzen wieder der bleibenden Flaeche
    # zugeschlagen, ihre Punkte kommen auf diese Flaeche.
    # Bezugsrichtung je Punkt (nach aussen) aus dem groben Netz - dort liegt noch kein Dreieck verkehrt herum
    p = v[f]
    vref = np.zeros((len(v), 3))
    np.add.at(vref, f.ravel(), np.repeat(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), 3, axis=0))
    vref = _unit(vref)
    while True:
        nv = len(v)
        p = v[f]
        fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        acc = {}
        for cl in (0, -1):                                 # flaechengewichtete Normalen der bleibenden / gefuellten Flaechen je Punkt
            a = np.zeros((nv, 3))
            sel = np.flatnonzero(cls == cl)
            if len(sel):
                np.add.at(a, f[sel].ravel(), np.repeat(fn[sel], 3, axis=0))
            acc[cl] = a
        plus = np.zeros(nv, dtype=bool)
        plus[f[cls == 1].ravel()] = True
        minus = np.zeros(nv, dtype=bool)
        minus[f[cls == -1].ravel()] = True
        minus &= ~plus
        v_old = v.copy()
        moved = np.zeros(nv, dtype=bool)
        alt = v.copy()
        alt_ok = np.zeros(nv, dtype=bool)
        cen = np.zeros((nv, 3))
        sg = np.zeros(nv)
        kept_now = 0
        for g, orc in groups:
            vm = (plus if g == 1 else minus) & ~stuck
            idx = np.flatnonzero(vm)
            if not len(idx):
                continue
            nbv = acc[0] + acc[-1] if g == 1 else acc[0]
            ln = np.sqrt((nbv * nbv).sum(1))
            border = (ln > 1e-14) & ~nofoot
            xn, good, c, onb = _project(orc, v[idx], np.full(len(idx), float(g)), r, border[idx], _unit(nbv[idx]), guides.get(g))
            kept_now += int((~good).sum())
            if DEBUG is not None and rnd == 0 and cleaned:
                DEBUG.setdefault('lost', []).append((g, v[idx][~good].copy(), c[~good].copy()))
            v[idx] = xn
            alt[idx] = onb
            alt_ok[idx] = good & border[idx]
            cen[idx] = c
            sg[idx] = np.where(good, float(g), 0.0)
            moved[idx] = good
        if rnd == 0:
            kept = kept_now
        if not probed:                                     # einmal: Scheinflaechen an den ZIEL-Lagen erkennen und zurueckstufen
            probed = True
            dep = {}
            for g, orc in groups:                           # je Art mit IHREM Mass: wie tief liegt die grobe Flaeche unter
                on = np.zeros(nv, dtype=bool)               # (Rundung) bzw. ueber (Fuellung) der Flaeche, die bleiben soll
                on[f[cls == g].ravel()] = True
                dd = np.full(nv, np.inf)
                ii = np.flatnonzero(on)
                if len(ii):
                    d_ = np.asarray(orc.rt.query(np.ascontiguousarray(v_old[ii]), 1e18)[0])
                    dd[ii] = -d_ if g == 1 else d_
                dep[g] = dd
            none = np.full(nv, np.inf)
            # nur INSELN, die insgesamt flach bleiben: der flache Anfang einer echten Rundung haengt an ihrem tiefen Teil
            sp1 = _islands(f, cls, 1, dep.get(1, none), kappa)
            spm = _islands(f, cls, -1, dep.get(-1, none), kappa)
            if sp1.any() or spm.any():
                extra[np.unique(f[sp1 | spm])] = True
                cls[spm] = 0
                if sp1.any():
                    if orc_fill is not None and orc_fill is not orc_cut:    # auf dem Koerper selbst oder auf einer Fuellung?
                        on_m = np.zeros(nv, dtype=bool)
                        ii = np.unique(f[sp1])
                        on_m[ii] = np.abs(np.asarray(orc_fill.rt.query(np.ascontiguousarray(v[ii]), 1e18)[0])) < kappa
                        cls[sp1] = np.where(on_m[f[sp1]].all(1), 0, -1)
                    else:
                        cls[sp1] = 0
                info['sham'] = info.get('sham', 0) + int(sp1.sum() + spm.sum())
                v = v_old                                   # mit der neuen Einteilung von vorn
                if SHAM_SNAP:
                    for g, orc, sp in ((1, orc_cut, sp1), (-1, orc_fill, spm)):
                        if orc is not None and sp.any():
                            ii = np.unique(f[sp])
                            v[ii] = orc.nearest(v[ii])
                continue
        # Randpunkte, deren Verschieben in ihrer Flaeche ein ordentliches Dreieck umklappen wuerde (fein unterteilte Waende),
        # kommen stattdessen geradewegs auf die Kugel - und bleiben dabei
        was = alt_ok.copy()
        tried = moved.copy()
        xtry = v.copy()
        xfoot = xtry
        w = np.flatnonzero(sg != 0)
        vref[w] = _unit(v[w] - cen[w]) * sg[w][:, None]
        na_, nb_ = _guard(v_old, v, f, moved, CLEAN_H * r, vref, alt, alt_ok, GUARD_SMALL * r, cls)
        nofoot |= was & ~alt_ok
        if DEBUG is not None:
            DEBUG.setdefault('stuck', []).append((rnd, v_old[tried & ~moved].copy()))
            st_ = np.flatnonzero(tried & ~moved)
            DEBUG.setdefault('stuck2', []).append((rnd, v_old[st_].copy(), xfoot[st_].copy(), alt[st_].copy(), plus[st_], was[st_], cen[st_].copy()))
            if len(st_):
                # die Dreiecke um den ersten festgehaltenen Punkt: Klassen, Lage vorher / Ziel, Richtungen
                q_ = int(st_[0])
                ts_ = np.flatnonzero((f == q_).any(1))
                rows_ = []
                for t_ in ts_:
                    a_, b_, c_ = v_old[f[t_]]
                    a2, b2, c2 = xfoot[f[t_]]
                    n0_ = np.cross(b_ - a_, c_ - a_)
                    n1_ = np.cross(b2 - a2, c2 - a2)
                    rs_ = vref[f[t_]].sum(0)
                    rows_.append((int(cls[t_]) * 10 + (int(cls0_[t_]) if len(cls0_) == len(cls) else 9), f[t_].tolist(), [bool(x_) for x_ in tried[f[t_]]], float(np.linalg.norm(n0_)), float(np.linalg.norm(n1_)),
                                  float(n1_ @ rs_ / max(np.linalg.norm(n1_) * np.linalg.norm(rs_), 1e-30)), float(n0_ @ rs_ / max(np.linalg.norm(n0_) * np.linalg.norm(rs_), 1e-30))))
                DEBUG.setdefault('stuck3', []).append((len(groups), rnd, v_old[q_].copy(), rows_))
        stuck |= tried & ~moved & (((xtry - v) ** 2).sum(1) > 1e-18)
        back += nb_
        # bleibende Dreiecke an einem Randpunkt, der auf der Kugel statt auf der Beruehrlinie liegt, reichen in die Rundung
        # hinein: sie gehoeren ab jetzt zur Rundung (und werden mit ihr verfeinert - jenseits der Beruehrlinie bleiben
        # ihre Punkte ohnehin in der Flaeche)
        j1 = (cls != 1) & (nofoot & plus)[f].any(1)
        j2 = (cls == 0) & ~j1 & (nofoot & minus)[f].any(1)
        if j1.any() or j2.any():
            cls[j1] = 1
            cls[j2] = -1
            info['joined'] = info.get('joined', 0) + int(j1.sum() + j2.sum())
        info['off_line'] = info.get('off_line', 0) + na_
        w = np.flatnonzero(sg != 0)
        vn[w] = _unit(v[w] - cen[w]) * sg[w][:, None]
        moved_max = max(moved_max, float(np.sqrt(((v - v_old) ** 2).sum(1)).max()))
        if not cleaned:                                    # einmal, gleich nach dem ersten Setzen: Splitter weg, dann neu einordnen
            cleaned = True
            out = _clean(v, f, cls, CLEAN_LEN * r, CLEAN_H * r, vref, extra)
            if out is not None:
                f, cls = out[0], out[1]
                info['merged'] = info.get('merged', 0) + out[2]
                info['flipped'] = info.get('flipped', 0) + out[3]
                continue
        if rnd == rounds:
            break
        rnd += 1
        # Kanten der Rundungsflaechen: weicht die Mitte von der echten Flaeche ab, wird geteilt
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        e.sort(axis=1)
        key = e[:, 0] * nv + e[:, 1]
        uk, _erst, inv = bigmesh.uniq(key)
        cl3 = np.tile(cls, 3)
        hp = np.bincount(inv, weights=(cl3 == 1), minlength=len(uk)) > 0
        hm = np.bincount(inv, weights=(cl3 == -1), minlength=len(uk)) > 0
        hz = np.bincount(inv, weights=(cl3 == 0), minlength=len(uk)) > 0
        fu3 = np.tile(_unit(fn), (3, 1))
        n0 = np.zeros((len(uk), 3))
        nm = np.zeros((len(uk), 3))
        s0 = np.flatnonzero(cl3 == 0)
        np.add.at(n0, inv[s0], fu3[s0])
        s1 = np.flatnonzero(cl3 == -1)
        np.add.at(nm, inv[s1], fu3[s1])
        ea, eb = uk // nv, uk % nv
        mid = (v[ea] + v[eb]) / 2.0
        length = np.sqrt(((v[ea] - v[eb]) ** 2).sum(1))
        need = np.zeros(len(uk), dtype=bool)
        pm = mid.copy()
        pn = np.zeros((len(uk), 3))
        pf = np.zeros(len(uk), dtype=bool)
        pa = mid.copy()
        pb = np.zeros(len(uk), dtype=bool)
        for g, orc in groups:
            sel = np.flatnonzero((hp if g == 1 else (hm & ~hp)) & (length > lmin) & ~stuck[ea] & ~stuck[eb])
            if not len(sel):
                continue
            nbe = (n0 + nm)[sel] if g == 1 else n0[sel]
            eborder = (hm[sel] | hz[sel]) if g == 1 else hz[sel]
            off = eborder & nofoot[ea[sel]] & nofoot[eb[sel]]
            xm, good, c, onb = _project(orc, mid[sel], np.full(len(sel), float(g)), r, eborder & ~off, _unit(nbe), guides.get(g))
            dev = np.sqrt(((xm - mid[sel]) ** 2).sum(1))
            nd = good & (dev > tol)
            pm[sel[nd]] = xm[nd]
            pn[sel[nd]] = _unit(xm[nd] - c[nd]) * float(g)
            pf[sel[nd]] = off[nd]
            pa[sel[nd]] = onb[nd]
            pb[sel[nd]] = (eborder & ~off)[nd]
            need[sel[nd]] = True
        k = int(need.sum())
        if not k:
            break
        new_id = np.arange(nv, nv + k)
        v = np.vstack([v, pm[need]])
        vn = np.vstack([vn, pn[need]])
        nofoot = np.r_[nofoot, pf[need]]
        stuck = np.r_[stuck, np.zeros(k, dtype=bool)]
        extra = np.r_[extra, np.zeros(k, dtype=bool)]
        vref = np.vstack([vref, pn[need]])
        f, cls = _split(f, cls, uk[need], new_id, nv)
        info['refined'] = info.get('refined', 0) + k
        # die neuen Punkte absichern: von der Kantenmitte aus gesehen darf kein Dreieck umklappen
        v_mid = v.copy()
        v_mid[new_id] = mid[need]
        mv = np.zeros(len(v), dtype=bool)
        mv[new_id] = True
        alt2 = v.copy()
        alt2[new_id] = pa[need]
        ok2 = np.zeros(len(v), dtype=bool)
        ok2[new_id] = pb[need]
        was = ok2.copy()
        na_, nb_ = _guard(v_mid, v, f, mv, CLEAN_H * r, vref, alt2, ok2, GUARD_SMALL * r, cls)
        nofoot |= was & ~ok2
        stuck[new_id] = ~mv[new_id]
        back += nb_
        info['off_line'] = info.get('off_line', 0) + na_
    out = _clean(v, f, cls, CLEAN_LEN * r, CLEAN_H * r, vref, extra)   # was das Verfeinern an flachen Dreiecken hinterlassen hat
    if out is not None:
        f, cls = out[0], out[1]
        info['merged'] = info.get('merged', 0) + out[2]
        info['flipped'] = info.get('flipped', 0) + out[3]
    # Punkte ohne gefundene Richtung: Mittel der anliegenden Rundungsdreiecke
    fl_ = np.flatnonzero(cls != 0)
    if len(fl_):
        p = v[f[fl_]]
        fnr = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        avg = np.zeros((len(v), 3))
        np.add.at(avg, f[fl_].ravel(), np.repeat(fnr, 3, axis=0))
        miss = (vn * vn).sum(1) < 0.25
        vn[miss] = _unit(avg[miss])
        f2, nfl = _fair(v, f, cls, vn)
        if nfl and _closed(f2, len(v)):
            f = f2
            info['aligned'] = info.get('aligned', 0) + nfl
        fd = _fidelity(v, vn, f[fl_, 0], f[fl_, 1], f[fl_, 2])
        dev = np.degrees(np.arccos(np.clip(fd, -1.0, 1.0)))
        info['fid_max'] = max(info.get('fid_max', 0.0), float(dev.max()))
        info['fid_99'] = max(info.get('fid_99', 0.0), float(np.percentile(dev, 99)))
    p = v[f]
    nn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    lm = np.sqrt(np.maximum.reduce([((p[:, 1] - p[:, 0]) ** 2).sum(1), ((p[:, 2] - p[:, 1]) ** 2).sum(1), ((p[:, 0] - p[:, 2]) ** 2).sum(1)]))
    hh = np.sqrt((nn * nn).sum(1)) / np.maximum(lm, 1e-30)
    info['inverted'] = info.get('inverted', 0) + int((((nn * vref[f].sum(1)).sum(1) < 0.0) & (hh > 0.25 * CLEAN_H * r)).sum())
    info['flat'] = info.get('flat', 0) + int((hh < 0.25 * CLEAN_H * r).sum())
    info['moved'] = max(info.get('moved', 0.0), moved_max)
    info['kept_coarse'] = info.get('kept_coarse', 0) + kept
    info['taken_back'] = info.get('taken_back', 0) + back
    return v, f, cls


def _snap(v, f, cls, tiny):
    """Zum Schluss: Punkte, die praktisch an derselben Stelle liegen (Kante kuerzer als tiny), zu EINEM Punkt machen und die
    dabei entarteten Dreiecke weglassen - auch dort, wo das Zusammenziehen in _clean die Flaeche haette verkneifen koennen.
    -> (f, cls, Anzahl) oder None, wenn das Netz danach nicht geschlossen waere."""
    nv = len(v)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    d = np.sqrt(((v[e[:, 0]] - v[e[:, 1]]) ** 2).sum(1))
    e = e[d < tiny]
    if not len(e):
        return None
    par = np.arange(nv)
    for a, b in e.tolist():                                 # kleine Mengen: einfache Vereinigung
        while par[a] != a:
            a = par[a]
        while par[b] != b:
            b = par[b]
        if a != b:
            par[max(a, b)] = min(a, b)
    for _ in range(64):
        nxt = par[par]
        if np.array_equal(nxt, par):
            break
        par = nxt
    f2 = par[f]
    keep = (f2[:, 0] != f2[:, 1]) & (f2[:, 1] != f2[:, 2]) & (f2[:, 2] != f2[:, 0])
    f2, c2 = f2[keep], cls[keep]
    srt = np.sort(f2, axis=1)                               # deckungsgleiche Dreiecke (Hin- und Rueckseite) fallen beide weg
    inv = bigmesh.uniq3(srt)[1]
    one = np.bincount(inv)[inv] == 1
    f2, c2 = f2[one], c2[one]
    if not len(f2) or not _closed(f2, nv):
        return None
    return f2, c2, int((par != np.arange(nv)).sum())


# ------------------------------------------------------------------ Aufruf
def _match_edges(ed, want, tol):
    """Welche scharfen Kanten ed liegen auf einer der gewuenschten Strecken want (k,2,3)? -> bool je Kante."""
    out = np.zeros(len(ed['length']), dtype=bool)
    if not len(want) or not len(out):
        return out
    a, b = want[:, 0], want[:, 1]
    ab = b - a
    l2 = np.maximum((ab * ab).sum(1), 1e-30)

    def dist(p):                                            # Abstand jedes Punktes zur naechsten Strecke
        t = np.clip(((p[:, None, :] - a[None]) * ab[None]).sum(2) / l2[None], 0.0, 1.0)
        q = a[None] + t[..., None] * ab[None]
        return np.sqrt(((p[:, None, :] - q) ** 2).sum(2)).min(1)

    step = 4096                                             # in Teilen (Speicher)
    mid = (ed['p0'] + ed['p1']) / 2.0
    for i in range(0, len(out), step):
        s = slice(i, i + step)
        out[s] = (dist(ed['p0'][s]) < tol) & (dist(ed['p1'][s]) < tol) & (dist(mid[s]) < tol)
    return out


def round_manifold(man, r, steps=8, min_deg=MIN_DEG, convex=True, concave=True, seg=None, exact=True, vary=1.0, want=None,
                   form=None):
    """Alle scharfen Kanten des Koerpers runden. -> (v (n,3), f (k,3), cls (k,), info) oder (None, None, None, info).
    cls je Dreieck: 0 = bleibende Flaeche, +1 = abgetragene Rundung, -1 = Fuellung einer konkaven Kante."""
    m = _mf()
    t0 = time.perf_counter()
    info = dict(r=r, steps=[], seg=0)
    v0, f0, _me = _mesh(man)
    if len(f0) > MAX_TRIS:
        info['fail'] = 'zu viele Dreiecke (%d)' % len(f0)
        return None, None, None, info
    ed = edges_of(v0, f0, min_deg)
    only = None
    if want is not None:                                    # nur diese Kanten (Strecken (k,2,3)): Selektives Glaetten
        only = _match_edges(ed, np.asarray(want, dtype=np.float64).reshape(-1, 2, 3), 2e-3 * max(1.0, r))
        info['wanted'] = int(only.sum())
        if not only.any():
            info['fail'] = 'gewaehlte Kanten nicht gefunden'
            return None, None, None, info
    info['soft'] = ed['soft']
    info['convex'] = float(ed['length'][ed['convex'] & only].sum() if only is not None else ed['length'][ed['convex']].sum())
    info['concave'] = float(ed['length'][~ed['convex'] & only].sum() if only is not None else ed['length'][~ed['convex']].sum())
    convex = convex and info['convex'] > 1e-6
    concave = concave and info['concave'] > 1e-6
    if not convex and not concave:
        info['fail'] = 'keine scharfen Kanten'
        return None, None, None, info
    # Zugabe: die innen rollende Kugel taucht an einem weichen Knick (Facetten einer Woelbung) um r (1/cos(Knick/2) - 1) unter
    # die Kante - das Werkzeug muss dort mit Abstand darueber bleiben (auch nach dem Vereinfachen der Zwischenkoerper)
    delta = r * min(SOFT_CAP, max(SOFT_MIN, 1.25 * (1.0 / math.cos(math.radians(ed['soft']) / 2.0) - 1.0) + 3.0 * SIMPLIFY)) * vary
    info['delta'] = delta
    seg = int(seg or (COARSE_SEG if len(f0) <= BIG_TRIS else BIG_SEG))
    info['seg'] = seg
    # Die Minkowski-Rechnung der Bibliothek liefert bei einzelnen Zahlenwerten fehlerhafte Stuecke (Dellen mitten in ebenen
    # Flaechen). Darum pruefen: kein Punkt einer groben Rundungsflaeche darf seiner Mitte naeher sein, als die grobe Kugel
    # duenn ist. Sonst mit leicht veraenderter Zugabe neu rechnen und das beste Ergebnis nehmen.
    bm = m.Manifold.sphere(1.0, seg).to_mesh()
    bt = np.asarray(bm.vert_properties, dtype=np.float64)[:, :3][np.asarray(bm.tri_verts)]
    bn = _unit(np.cross(bt[:, 1] - bt[:, 0], bt[:, 2] - bt[:, 0]))
    thin = float((bn * bt[:, 0]).sum(1).min())              # kleinster Abstand einer Kugelflaeche von der Mitte (x r)
    best = None
    for attempt in range(3):
        st = dict(steps=[])
        dl = delta * (1.0 + 0.137 * attempt)
        try:
            out = _coarse(man, r, seg, dl, convex, concave, st, ed, only)
        except Exception as ex:  # noqa
            info['fail'] = 'Rechnung: %r' % (ex,)
            continue
        res = out[0]
        if res.status() != m.Error.NoError or res.is_empty():
            info['fail'] = 'Ergebnis ungueltig'
            continue
        v, f, me = _mesh(res)
        ids = _face_ids(me, len(f))
        cls = np.where(ids == out[3], -1, np.where(ids == out[4], 1, 0)).astype(np.int64)        # sonst: bleibende Flaeche
        faults = 0
        for g, key in ((1, 'cut'), (-1, 'fill')):
            if key in out[5] and (cls == g).any():
                on = np.zeros(len(v), dtype=bool)
                on[f[cls == g].ravel()] = True
                x = v[on]
                d0 = np.sqrt(((x - _Oracle(out[5][key]).nearest(x)) ** 2).sum(1))
                faults += int((d0 < (thin - 0.03) * r).sum())
        if best is None or faults < best[0]:
            best = (faults, out, v, f, cls, st, dl)
        if not faults:
            break
    if best is None:
        return None, None, None, info
    info.pop('fail', None)
    faults, (res, closed, id0, idc, idv, gd), v, f, cls, st, delta = best
    info['form'] = 'minkowski'
    info['steps'] = st['steps']
    info['delta'] = delta
    info['coarse_faults'] = faults
    info['coarse_tries'] = attempt + 1
    info['t_coarse'] = time.perf_counter() - t0
    info['vol0'], info['vol_coarse'] = man.volume(), res.volume()
    # Scheinflaechen (siehe _exact): eine FLAECHE der groben Kugel (halbe Breite sin(rho) r) taucht an einem weichen Knick bis
    # sin(rho) tan(Knick/2) r unter die Kante - viel tiefer als eine echte Kugel. Was nirgends tiefer liegt, ist keine Rundung;
    # die Grenze bleibt aber unter der halben Tiefe der flachsten echten Rundung dieses Koerpers.
    sin_rho = math.sqrt(max(0.0, 1.0 - thin * thin))
    dip = sin_rho * math.tan(math.radians(ed['soft']) / 2.0) * r
    ang_min = float(ed['ang'].min()) if len(ed['ang']) else 90.0
    kappa = min(1.3 * dip + 1.5 * delta + 0.002 * r, 0.5 * r * (1.0 / math.cos(math.radians(min(ang_min, 170.0)) / 2.0) - 1.0))
    info['kappa'] = kappa
    if exact:
        t = time.perf_counter()
        orc = _Oracle(v0[f0])
        if orc.ok:
            orc_cut = orc
            guides = {}
            ball = (1.3 * (1.0 - math.cos(math.pi / seg)) + 0.005) * r      # so weit weicht der grobe Mittenkoerper ab
            if 'fill' in gd:
                guides[-1] = (_Oracle(gd['fill']), ball)
            if 'cut' in gd:
                guides[1] = (_Oracle(gd['cut']), ball)
            if closed is not None and (cls == 1).any():     # die Kugel innen rollt am GESCHLOSSENEN Koerper: dessen Fuellungen zuerst
                vc, fc, mec = _mesh(closed)
                clc = np.where(_face_ids(mec, len(fc)) == idc, -1, 0).astype(np.int64)
                vc, fc, clc = _exact(vc, fc, clc, orc, None, r, steps, {}, guides=guides, kappa=kappa)
                orc_cut = _Oracle(vc[fc])
                if DEBUG is not None:
                    DEBUG['closed'] = (vc, fc, clc)
            v, f, cls = _exact(v, f, cls, orc if (cls == -1).any() else None, orc_cut if (cls == 1).any() else None, r, steps, info,
                               guides=guides, kappa=kappa)
        else:
            info['note'] = 'ohne Rust-Kern: grobe Rundung'
        info['t_exact'] = time.perf_counter() - t
    out = _snap(v, f, cls, 0.004 * r)
    if out is not None:
        f, cls = out[0], out[1]
        info['snapped'] = out[2]
    p = v[f]
    info['vol1'] = float(np.einsum('ij,ij->i', p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6.0)
    info['fil_pts'] = int(len(np.unique(f[cls != 0])))
    info['fold_mm'], info['kink_mm'] = round_faults(v, f, cls, r, steps)
    try:
        info['thin_area'] = _lost_area(v0[f0], v, f, r, ed)
    except Exception:  # noqa
        info['thin_area'] = 0.0
    info['time'] = time.perf_counter() - t0
    info['tris'] = len(f)
    LAST.clear()
    LAST.update({k: val for k, val in info.items() if k != 'steps'})
    return v, f, cls, info


def round_tris(tris, r, steps=8, min_deg=MIN_DEG, convex=True, concave=True, exact=True, seg=None, want=None, form=None, nur=None):
    """Dreiecksfeld runden. steps = Stuecke je Viertelbogen. nur: nur diesen der drei Versuche rechnen (die anderen laufen dann daneben).
    -> (Dreiecke (k,3,3), cls (k,), info) oder (None, None, info)."""
    man = from_tris(tris)
    if man is None:
        return None, None, dict(fail='Netz ist kein geschlossener Koerper')
    # Einzelne Koerper stolpern bei bestimmten Zahlenwerten ueber Feinheiten der groben Rechnung (wenige umgeklappte oder
    # festgehaltene Dreiecke). Eine leicht andere Zugabe ergibt ein anderes grobes Netz - darum bis zu drei Versuche, der
    # erste saubere gilt, sonst der beste.
    best = None
    t_all = time.perf_counter()
    grid_note = ''
    if FORM == 'sdf' and form in (None, 'gitter') and want is None and exact:
        # ganzer Koerper: zuerst ueber das Abstandsfeld (ein durchgehendes Netz). Nur wenn das nicht geht oder nicht sauber
        # wird, der bisherige Weg (Minkowski + Schneiden/Fuegen) - und davon das bessere.
        try:
            v, f, cls, info = _round_grid(man, float(r), steps=steps, min_deg=min_deg, convex=convex, concave=concave)
        except Exception as ex:  # noqa
            v, info = None, dict(fail='Raster: %s' % (str(ex)[:80],))
        if v is not None:
            info['tries'] = 0
            score = (100.0 * info.get('inverted', 0) + info.get('kept_coarse', 0)
                     + 100.0 * info.get('fold_mm', 0.0) / r + 10.0 * info.get('kink_mm', 0.0) / r)
            best = (score, v, f, cls, info)
            LAST.clear()
            LAST.update({k_: val for k_, val in info.items() if k_ != 'steps'})
            clean = (info.get('inverted', 0) == 0 and info.get('kept_coarse', 0) == 0 and info.get('fold_mm', 0.0) == 0.0
                     and info.get('kink_mm', 0.0) <= max(GRID_KINK * r, GRID_KINK_REL * (info.get('convex', 0.0) + info.get('concave', 0.0))))
            if clean or form == 'gitter':                   # makellos: fertig. Sonst rechnet auch der bisherige Weg, das Bessere gilt
                return v[f], cls, info
        elif info.get('fail') == 'keine scharfen Kanten' or form == 'gitter':
            return None, None, info
        grid_note = str(info.get('fail', 'nicht sauber'))
        if THIN_WALL > 0:
            # Der Raster-Weg war nicht makellos. Bei viel zu duennen Waenden ist auch der bisherige Weg aussichtslos (Korpus:
            # 3 von 75 sauber, im Mittel 20 s): dann gilt das Raster-Ergebnis - oder es gibt keines, mit der Wandstaerke als Grund.
            try:
                wall, share = thin_walls(tris, float(r))
            except Exception:  # noqa
                wall, share = 2.0 * float(r), 0.0
            if wall < THIN_WALL * float(r) and share >= THIN_SHARE:
                if best is not None:
                    best[4]['grid_note'] = grid_note
                    best[4]['thin_wall'] = wall
                    return best[1][best[2]], best[3], best[4]
                why = 'Radius zu gross fuer duenne Stellen des Koerpers'
                return None, None, dict(fail=why, msg=why, thin_wall=wall, thin_share=share, early=True)
    for k, vary in enumerate((1.0, 1.31, 0.79)):
        if nur is not None and k != nur:
            continue
        v, f, cls, info = round_manifold(man, float(r), steps=steps, min_deg=min_deg, convex=convex, concave=concave, exact=exact,
                                         seg=seg, vary=vary, want=want, form=form)
        if v is None:
            if best is None:
                best = (1e9, None, None, None, info)
            if info.get('fail') in ('keine scharfen Kanten', 'gewaehlte Kanten nicht gefunden') or 'zu viele' in str(info.get('fail', '')):
                break
            continue
        info['tries'] = k + 1
        score = (100.0 * info.get('inverted', 0) + info.get('taken_back', 0) + info.get('kept_coarse', 0)
                 + 100.0 * info.get('fold_mm', 0.0) / r + 10.0 * info.get('kink_mm', 0.0) / r)
        if best is None or score < best[0]:
            best = (score, v, f, cls, info)
        if not exact or (info.get('inverted', 0) <= (SEL_INVERTED if want is not None else 0) and not _faulty(info)):
            break                                           # (festgehaltene Punkte allein: ein neuer Versuch hilft selten)
        if time.perf_counter() - t_all > RETRY_TIME:
            break                                           # nicht noch einmal so lange warten lassen
        if info.get('kept_coarse', 0) > max(25, KEPT_MAX * max(1, info.get('fil_pts', 1))):
            break                                           # der Radius passt nicht zum Koerper - das aendert kein zweiter Versuch
    _s, v, f, cls, info = best
    if grid_note:
        info['grid_note'] = grid_note
    if v is None:
        return None, None, info
    return v[f], cls, info


# ------------------------------------------------------------------ Pruefung, Farben, Hilfsprozess
TIMEOUT = 90              # Sekunden fuer die Rechnung im Hilfsprozess
IN_PROCESS = False        # True: ohne Hilfsprozess rechnen (Tests)
SEL_INVERTED = 0          # Auswahl: verkehrt liegende Dreiecke werden nicht mehr hingenommen (bis 0.105.0: 4 - das ergab die
#                           vom Nutzer gemeldeten Zacken an den Eckboegen einer umlaufenden Kehle)
KEPT_MAX = 0.03           # so viele Punkte duerfen ihre Kugellage nicht finden (Anteil), sonst passt der Radius nicht zum Koerper


def _lost_area(tris0, v, f, r, ed):
    """Flaeche des Ausgangskoerpers, die weit weg von jeder scharfen Kante liegt und trotzdem nicht mehr zur Oberflaeche des
    Ergebnisses gehoert: dort hat die Kugel nicht hineingepasst (duenne Wand, schmaler Steg, enges Loch) - das Stueck wurde
    abgetragen oder zugefuellt."""
    if not len(ed['length']):
        return 0.0
    from scipy.spatial import cKDTree
    orc = _Oracle(v[f])
    if not orc.ok:
        return 0.0
    cen = tris0.mean(1)
    area = 0.5 * np.sqrt((np.cross(tris0[:, 1] - tris0[:, 0], tris0[:, 2] - tris0[:, 0]) ** 2).sum(1))
    d, _g, _v = orc.rt.query(np.ascontiguousarray(cen), 1e18)
    off = np.abs(np.asarray(d)) > 0.05 * r
    if not off.any():
        return 0.0
    n = np.maximum(2, np.ceil(ed['length'] / (0.5 * r)).astype(np.int64))
    pts = np.concatenate([ed['p0'][i] + (ed['p1'][i] - ed['p0'][i]) * np.linspace(0.0, 1.0, int(n[i]))[:, None] for i in range(len(n))])
    reach = r * max(1.5, 1.15 * math.tan(math.radians(min(float(ed['ang'].max()), 170.0)) / 2.0))
    dd, _ii = cKDTree(pts).query(cen[off])
    return float(area[off][dd > reach].sum())


def colors_for(tris1, tris0, ci0):
    """Farbe je Dreieck des Ergebnisses: die des naechstgelegenen Dreiecks des Ausgangskoerpers."""
    ci0 = np.asarray(ci0, dtype=np.int64)
    if len(ci0) == 0:
        return np.zeros(len(tris1), dtype=np.int64)
    if (ci0 == ci0[0]).all():
        return np.full(len(tris1), int(ci0[0]), dtype=np.int64)
    from . import deform as df
    T = np.asarray(tris0, dtype=np.float64).reshape(-1, 3, 3)
    ln = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    ci = ci0[ln > 1e-12]                                     # dieselbe Auswahl trifft deform.Field
    fld = df.Field(T, exact=False)
    cen = np.asarray(tris1, dtype=np.float64).mean(1)
    k = min(6, len(fld.pts))
    # 0.143.0: Suchbaum und Abstände auf allen Kernen (vorher 1 Kern: Korb Fein 8,8 s) - je Zeile dieselbe Rechnung, bitgleich
    dd, ii = fld.tree.query(cen, k=k, workers=-1)
    if k == 1:
        ii = ii[:, None]
    best = np.full(len(cen), np.inf)
    out = np.zeros(len(cen), dtype=np.int64)

    def part(a, b):
        c, bs, os_ = cen[a:b], best[a:b], out[a:b]
        for j in range(k):
            t = fld.tid[ii[a:b, j]]
            cp = df.closest_on_tri(c, fld.A[t], fld.B[t], fld.C[t])
            d = np.sqrt(((c - cp) ** 2).sum(1))
            better = d < bs - 1e-9
            bs[better] = d[better]
            os_[better] = ci[t[better]]
    from . import kerne
    kerne.rows(part, len(cen), 20000)
    return out


def _faulty(info):
    """Falten oder Knicke in den Rundungsflaechen ueber dem, was hingenommen wird? -> Grund oder ''."""
    r = float(info.get('r', 1.0)) or 1.0
    if info.get('fold_mm', 0.0) > FOLD_MAX * r:
        return 'Ergebnis nicht sauber (Falten in der Rundung)'
    if info.get('kink_mm', 0.0) > max(KINK_MAX * r, KINK_REL * (info.get('convex', 0.0) + info.get('concave', 0.0))):
        return 'Ergebnis nicht sauber (Knicke in der Rundung)'
    return ''


def judge(info, n_tris):
    """Ist das Ergebnis brauchbar? -> (ja/nein, Grund fuer die Anzeige)."""
    if info.get('fail'):
        return False, str(info['fail'])
    if info.get('inverted', 0) > (SEL_INVERTED if info.get('wanted') else 0):
        return False, 'Ergebnis nicht sauber (umgeklappte Flaechen)'
    why = _faulty(info)
    if why:
        return False, why
    pts = max(1, info.get('fil_pts', n_tris))
    if info.get('kept_coarse', 0) > max(25, KEPT_MAX * pts):
        return False, 'Radius zu gross fuer duenne Stellen des Koerpers'
    v0, v1 = info.get('vol0', 0.0), info.get('vol1', 0.0)
    if v0 > 0 and not (0.55 * v0 <= v1 <= 1.15 * v0):
        return False, 'Ergebnis nicht plausibel (Volumen)'
    return True, ''


def _plain(info):
    """info fuer die Uebergabe zwischen den Prozessen (nur einfache Werte)."""
    out = {}
    for k, val in info.items():
        if isinstance(val, (bool, int, float, str)):
            out[k] = val
        elif isinstance(val, (np.integer,)):
            out[k] = int(val)
        elif isinstance(val, (np.floating,)):
            out[k] = float(val)
        elif k == 'steps':
            out[k] = [[str(a), float(b), int(c)] for a, b, c in val]
    return out


def _npz(path, **kw):
    """npz-Datei lesen und SOFORT schließen (0.143.0): np.load hält sie sonst offen, unter Windows scheitert dann das Löschen
    still und die Temp-Ordner der Hilfsprozesse bleiben liegen (beim Nutzer über 17 000 Ordner, 3,8 GB)."""
    with np.load(path, **kw) as z:
        return {k: z[k] for k in z.files}


def _kill_wait(proc):
    """Hilfsprozess beenden und kurz auf sein Ende warten (0.143.0): erst dann gibt Windows seine Dateien frei und der
    Temp-Ordner lässt sich löschen."""
    try:
        proc.kill()
        proc.wait(5)
    except Exception:  # noqa
        pass


def _cli(fin, fout):
    """Hilfsprozess: Eingabe lesen, runden, Ergebnis schreiben."""
    import json
    d = _npz(fin)
    want = d['want'] if 'want' in d and len(d['want']) else None
    grob = int(d['grob']) if 'grob' in d else 0
    nur = int(d['nur']) if 'nur' in d and int(d['nur']) >= 0 else None
    T, cls, info = round_tris(d['tris'], float(d['r']), int(d['steps']), want=want, nur=nur, **(dict(exact=False, seg=grob) if grob else {}))
    if T is None:
        np.savez(fout, ok=False, info=json.dumps(_plain(info)))
    else:
        np.savez(fout, ok=True, tris=np.asarray(T, dtype=np.float64), cls=np.asarray(cls, dtype=np.int8), info=json.dumps(_plain(info)))


class Rough:
    """Zweiter Weg fuer gewaehlte Kanten (seit 0.168.0): dieselbe rollende Kugel, aber mit einer Kugel aus flachen Stuecken und ohne das
    genaue Nachsetzen der Punkte - das stolpert an fein geteilten Woelbungen (Kugelloch einer STL-Datei) und hinterlaesst dort Falten.
    Rechnet in einem eigenen Hilfsprozess NEBEN dem genauen Weg: start() - result() oder stop().
    nur: statt dessen der genaue Weg, aber nur dieser seiner drei Versuche (0.174.0: alle drei gleichzeitig statt nacheinander)."""

    def __init__(self, tris, r, steps, want, nur=None):
        import os
        import subprocess
        import sys
        from . import tmpdir
        self.proc = None
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.tmp = tmpdir.neu('hc_ball_')
        self.fin, self.fout = os.path.join(self.tmp, 'in.npz'), os.path.join(self.tmp, 'out.npz')
        self.t0 = time.perf_counter()
        try:
            np.savez(self.fin, tris=np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3), r=float(r), steps=int(steps),
                     grob=4 * max(4, min(6, int(steps))) if nur is None else 0, nur=-1 if nur is None else int(nur), want=np.asarray(want, dtype=np.float64).reshape(-1, 2, 3))
            cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(root, 'honeycad.py')])
            kw = {'creationflags': 0x08000000} if os.name == 'nt' else {}
            self.proc = subprocess.Popen(cmd + ['--hc-worker', 'ballround', self.fin, self.fout], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
            from . import worker
            worker.binde(self.proc)
        except Exception:  # noqa
            pass

    def result(self, timeout=40.0):
        """-> (Dreiecke, info) oder (None, info); wartet hoechstens timeout Sekunden seit dem Start"""
        import json
        import os
        from . import busy
        try:
            while self.proc is not None and self.proc.poll() is None:
                el = time.perf_counter() - self.t0
                if el > timeout:
                    return None, dict(fail='Zeitueberschreitung (%d s)' % timeout, timeout=True)
                if busy.tick(0.15 + 0.8 * el / (el + 20.0), 'Kanten werden über das Netz gerundet'):
                    raise busy.Cancelled()
                time.sleep(0.02)
            if self.proc is None or not os.path.exists(self.fout):
                return None, dict(fail='Hilfsprozess ohne Ergebnis', worker=True)
            d = _npz(self.fout)
            info = json.loads(str(d['info']))
            return (np.asarray(d['tris'], dtype=np.float64), info) if bool(d['ok']) else (None, info)
        finally:
            self.stop()

    def stop(self):
        from . import tmpdir
        if self.proc is not None and self.proc.poll() is None:
            _kill_wait(self.proc)
        self.proc = None
        tmpdir.weg(self.tmp)


def round_job(tris, r, steps=8, timeout=None, want=None, nur=None):
    """Wie round_tris, aber in einem Hilfsprozess mit Zeitgrenze (die Rechnung der Bibliothek laesst sich sonst nicht
    abbrechen). -> (Dreiecke, cls, info) oder (None, None, info)."""
    import json
    import os
    import subprocess
    import sys
    from . import tmpdir
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if IN_PROCESS:
        return round_tris(tris, r, steps, want=want, nur=nur)
    timeout = float(timeout or TIMEOUT)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp = tmpdir.neu('hc_ball_')
    fin, fout = os.path.join(tmp, 'in.npz'), os.path.join(tmp, 'out.npz')
    try:
        np.savez(fin, tris=tris, r=float(r), steps=int(steps), nur=-1 if nur is None else int(nur),
                 want=np.asarray(want if want is not None else np.zeros((0, 2, 3)), dtype=np.float64).reshape(-1, 2, 3))
        if getattr(sys, 'frozen', False):
            cmd = [sys.executable, '--hc-worker', 'ballround', fin, fout]
        else:
            cmd = [sys.executable, os.path.join(root, 'honeycad.py'), '--hc-worker', 'ballround', fin, fout]
        kw = {}
        if os.name == 'nt':
            kw['creationflags'] = 0x08000000                # kein Konsolenfenster
        import time
        from . import busy
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        except Exception as ex:     # noqa
            return None, None, dict(fail='Hilfsprozess: %r' % (ex,), worker=True)
        from . import worker
        worker.binde(proc)
        t0 = time.perf_counter()
        while proc.poll() is None:                          # warten - mit Anzeige und "Abbrechen" (hc.busy, seit 0.119.0)
            el = time.perf_counter() - t0
            if el > timeout:
                _kill_wait(proc)
                return None, None, dict(fail='Zeitueberschreitung (%d s)' % timeout, timeout=True)
            if busy.tick(0.15 + 0.8 * el / (el + 20.0), 'Kanten werden über das Netz gerundet'):
                _kill_wait(proc)
                raise busy.Cancelled()
            time.sleep(0.02)
        if proc.returncode != 0:
            return None, None, dict(fail='Hilfsprozess: Rueckgabe %s' % proc.returncode, worker=True)
        if not os.path.exists(fout):
            return None, None, dict(fail='Hilfsprozess ohne Ergebnis', worker=True)
        d = _npz(fout)
        info = json.loads(str(d['info']))
        if not bool(d['ok']):
            return None, None, info
        return np.asarray(d['tris'], dtype=np.float64), np.asarray(d['cls'], dtype=np.int64), info
    finally:
        tmpdir.weg(tmp)


def round_colored(tris, r, steps=8, ci=None, timeout=None, want=None, nur=None):
    """Zusammengefuegten Koerper runden (alle Kanten, auch Schnittkanten) - fuer die Kantenabrundung von Gruppen.
    ci: Farbindex je Dreieck. -> (Dreiecke, Farbindex je Dreieck, info) oder (None, None, info); info['msg'] = Grund / Hinweis."""
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if want is None and THIN_WALL > 0 and FORM != 'sdf':    # Aussichtsloses VOR der teuren Rechnung erkennen (seit 0.105.1;
        try:                                                # mit dem Raster-Weg erst in round_tris, vor dem bisherigen Weg)
            wall, share = thin_walls(tris, float(r))
        except Exception:  # noqa
            wall, share = 2.0 * float(r), 0.0
        if wall < THIN_WALL * float(r) and share >= THIN_SHARE:
            why = 'Radius zu gross fuer duenne Stellen des Koerpers'
            return None, None, dict(fail=why, msg=why, thin_wall=wall, thin_share=share, early=True)
    T, cls, info = round_job(tris, r, steps, timeout, want, nur)
    if T is None and info.get('worker') and len(tris) <= 4000:      # Hilfsprozess nicht startbar: kleine Koerper hier rechnen
        T, cls, info = round_tris(tris, r, steps, want=want)
    if T is None:
        info['msg'] = str(info.get('fail', 'Rundung nicht moeglich'))
        return None, None, info
    ok, why = judge(info, len(T))
    if not ok:
        info['msg'] = why
        return None, None, info
    info['msg'] = ''
    info['thin'] = bool(info.get('thin_area', 0.0) > 2.0 * r * r)
    c1 = colors_for(T, tris, ci) if ci is not None else np.zeros(len(T), dtype=np.int64)
    return T, c1, info
