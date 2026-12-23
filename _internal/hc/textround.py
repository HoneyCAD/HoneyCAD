# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenrundung von Text (und anderen geraden Extrusionen) - exakte Rollkugel ueber den 2D-Umriss, in Millisekunden.

Ein Text ist ein senkrecht ausgezogener Umriss P. Die Rollkugel-Rundung ALLER Kanten (Radius r) ist die Vereinigung aller
Kugeln, die in den Koerper passen. Ihre Mittelpunkte liegen ueber dem um r verkleinerten Umriss E = P (-) r, zwischen r ueber
dem Boden und r unter dem Deckel. Daraus folgt die Form direkt:
  * Mantel (Mitte):   Umriss E (+) r  (= 2D-Rollkugel: konvexe Ecken der Buchstaben rund, Innenecken bleiben)
  * Deckel-/Bodenrand: in der Hoehe z_k = Deckel - r + r sin(t) der Umriss E (+) r cos(t)  (Viertelkreis)
  * Deckel/Boden:     E selbst (eben)
Alle Schichten sind Parallelkurven DESSELBEN Polygons E mit derselben Punktzahl - sie lassen sich ohne Boolesche Operationen
direkt zu einem geschlossenen Netz verbinden.

Duenne Stellen (schmaler als 2 r, z. B. Serifen) wuerden bei der Rollkugel verschwinden: der Radius wird deshalb so weit
verkleinert, bis (fast) der ganze Umriss erhalten bleibt, und der kleine Rest bleibt als scharfkantiges Stueck stehen - es
geht kein Material verloren.
"""
import math

import numpy as np

from . import csg

KEEP_AREA = 0.991          # so viel des Umrisses muss die 2D-Rollkugel erhalten, sonst kleinerer Radius
HAIR = 0.06                # mm: duennere Verbindungen im Umriss (Haarlinien) zaehlen nicht als Teil der Form
SIMPLIFY = 0.006           # mm
ARC_DEG = 15.0             # Bogenschritt an konvexen Ecken des Umrisses
LAST = {}


def _feet(X, segs):
    """Naechster Punkt je Punkt X (n,2) auf den Strecken segs = (A (m,2), B (m,2))."""
    A, B = segs
    D = B - A
    L2 = np.maximum((D * D).sum(1), 1e-30)
    out = np.zeros_like(X)
    for i0 in range(0, len(X), 256):
        W = X[i0:i0 + 256, None, :] - A[None]
        t = np.clip((W * D[None]).sum(2) / L2[None], 0.0, 1.0)
        Q = A[None] + t[..., None] * D[None]
        j = np.linalg.norm(X[i0:i0 + 256, None, :] - Q, axis=2).argmin(1)
        out[i0:i0 + 256] = Q[np.arange(len(j)), j]
    return out


def _contour_rings(c, rhos, arc_deg, r_arc=0.0, segs=None):
    """Parallelkurven eines geschlossenen Polygons c (n,2) fuer mehrere Abstaende rhos nach AUSSEN (links vom Umlauf liegt
    innen bei Gegenuhrzeigersinn; fuer Loecher im Uhrzeigersinn zeigt 'aussen' ins Loch). -> Feld (len(rhos), m, 2) mit
    gleicher Punktzahl m je Abstand: konvexe Ecken = Faecher, sonst Gehrungspunkt."""
    c = np.asarray(c, dtype=np.float64)
    n = len(c)
    d = np.roll(c, -1, axis=0) - c
    ln = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    nrm = np.stack([d[:, 1], -d[:, 0]], axis=1) / ln[:, None]         # nach rechts = aussen (Gegenuhrzeigersinn)
    feet = _feet(c, segs) if segs is not None and r_arc > 0 else None
    base, dirs = [], []
    for i in range(n):
        na, nb = nrm[i - 1], nrm[i]
        cr = na[0] * nb[1] - na[1] * nb[0]
        dot = float(np.clip(na @ nb, -1.0, 1.0))
        ang = math.atan2(cr, dot)
        if ang > math.radians(2.0):                                    # konvexe Ecke: Bogen von na nach nb
            m = max(1, int(math.ceil(math.degrees(ang) / arc_deg)))
            a0 = math.atan2(na[1], na[0])
            for k in range(m + 1):
                a = a0 + ang * k / m
                base.append(c[i])
                dirs.append((math.cos(a), math.sin(a)))
        else:                                                          # gerade / Innenecke: Gehrung (bleibt gueltig bis rho <= r)
            # Winkelhalbierende mit Laenge 1 (NICHT 1/cos wie bei einer Gehrung): die Innenboegen von E laufen bei rho = r in
            # einem Punkt zusammen - mit Gehrungslaenge schoessen die Punkte darueber hinaus (winzige umgeklappte Dreiecke)
            mv = na + nb
            mv = mv / max(float(np.linalg.norm(mv)), 1e-9)
            if feet is not None:
                # exakt: jeder Punkt von E liegt genau r vom Umriss P entfernt - seine Parallelkurve laeuft auf den naechsten
                # Punkt von P zu (Gerade: Lotfusspunkt, Innenbogen: die Innenecke von P). So treffen sich die Punkte eines
                # Innenbogens bei rho = r genau in der Ecke, ohne sich zu ueberschlagen.
                fv = feet[i] - c[i]
                fl = float(np.linalg.norm(fv))
                if 0.5 * r_arc < fl < 1.5 * r_arc and float(fv @ mv) > 0:
                    mv = fv / fl
            base.append(c[i])
            dirs.append((mv[0], mv[1]))
    base, dirs = np.asarray(base), np.asarray(dirs)
    return np.stack([base + rho * dirs for rho in rhos])


def round_extrusion(P, z0, z1, r, steps=8):
    """P: manifold CrossSection (Umriss), z0 < z1. -> (Dreiecke (n,3,3), verwendeter Radius) oder None."""
    mf = csg._mf
    JT = mf.JoinType.Round
    H = float(z1 - z0)
    a0 = float(P.area())
    if a0 <= 1e-9 or H <= 1e-6:
        return None
    r = min(float(r), 0.45 * H)
    # Vergleichsmass: der Umriss, hauchduenn verkleinert - Buchstaben, deren Teile sich nur in einem Punkt beruehren
    # (Schriften mit Haarlinien), zerfallen schon dabei; das zaehlt nicht als Formaenderung
    n_parts = len(P.decompose())
    b0 = P.offset(-HAIR, JT, 2.0, 8)
    n_parts_e, n_cont_e = len(b0.decompose()), len(b0.to_polygons())
    E = O = None
    for f in (1.0, 0.85, 0.7, 0.6, 0.5, 0.4, 0.3, 0.22, 0.15, 0.1, 0.07, 0.05):
        rr = r * f
        if rr < 0.02:
            break
        e_ = P.offset(-rr, JT, 2.0, 24)
        if e_.is_empty():
            continue
        # winzige Kanten des Umrisses (Schrift-Stuetzpunkte dicht an dicht) haben zufaellige Richtungen - die Parallelkurven
        # wuerden sich dort ueberschlagen
        e_ = e_.simplify(SIMPLIFY)
        if e_.is_empty():
            continue
        o_ = e_.offset(rr, JT, 2.0, 24)
        # die Form darf nicht zerfallen: gleich viele Teile und Loecher wie der Umriss (duenne Verbindungen wie der
        # Ansatz des Bogens am 'n' wuerden sonst durchtrennt)
        if (o_.area() >= KEEP_AREA * a0 and len(e_.decompose()) == n_parts_e and len(e_.to_polygons()) == n_cont_e
                and len(o_.decompose()) <= max(n_parts, n_parts_e)):
            E, O, r = e_, o_, rr
            break
    if E is None:
        return None
    k = max(2, int(steps))
    th = [math.pi / 2 * i / k for i in range(k + 1)]
    rhos = [r * math.cos(t) for t in th]                                # r ... 0
    dz = [r * math.sin(t) for t in th]                                  # 0 ... r
    conts = [np.asarray(c, dtype=np.float64) for c in E.to_polygons() if len(c) >= 3]
    pc = [np.asarray(q, dtype=np.float64) for q in P.to_polygons() if len(q) >= 2]
    psegs = (np.concatenate(pc), np.concatenate([np.roll(q, -1, axis=0) for q in pc]))
    tris = []
    for c in conts:
        R = _contour_rings(c, rhos, ARC_DEG, r, psegs)                            # (k+1, m, 2)
        m = R.shape[1]
        # Schichten von unten nach oben: Boden (rho 0) ... Mantel unten (rho r) | Mantel oben (rho r) ... Deckel (rho 0)
        layers = [(R[k - i], z0 + r - dz[k - i]) for i in range(k + 1)] + [(R[i], z1 - r + dz[i]) for i in range(k + 1)]
        L3 = [np.concatenate([xy, np.full((m, 1), z)], axis=1) for xy, z in layers]
        for a, b in zip(L3[:-1], L3[1:]):
            a2, b2 = np.roll(a, -1, axis=0), np.roll(b, -1, axis=0)
            tris.append(np.stack([a, a2, b2], axis=1))
            tris.append(np.stack([a, b2, b], axis=1))
    # Deckel und Boden: E trianguliert
    idx = np.asarray(mf.triangulate([c for c in conts]), dtype=np.int64)
    Vc = np.concatenate(conts)
    top = np.concatenate([Vc, np.full((len(Vc), 1), z1)], axis=1)[idx]
    bot = np.concatenate([Vc, np.full((len(Vc), 1), z0)], axis=1)[idx][:, ::-1]
    T = np.concatenate(tris + [top, bot])
    ar = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    T = T[ar > 1e-10]                                                   # zusammengefallene Faecher (rho = 0)
    M = csg.manifold_from_arrays(T, np.zeros(len(T), dtype=np.int64))
    if M is None:
        return None
    if n_parts_e > n_parts:
        # Teile, die sich im Umriss nur beruehrten, ueberlappen als gerundete Koerper: echt vereinigen
        try:
            ps = M.decompose()
            if len(ps) > 1:
                M = mf.Manifold.batch_boolean(ps, mf.OpType.Add)
        except Exception:   # noqa
            pass
    # Duenne Stellen (schmaler als 2 r, z. B. Serifenspitzen) wuerde die Rollkugel ganz entfernen - sie bleiben scharfkantig
    # stehen. Die Eckzwickel, die die Rundung zu Recht abtraegt, liegen naeher als 0,6 r an der gerundeten Form und zaehlen
    # nicht dazu; haarfeine Streifen (Unterschied der Bogenteilung) ebenfalls nicht.
    MI = mf.JoinType.Miter
    d = 1.6 * r                                     # spitze Ecken (bis 45 Grad) liegen so weit vor der gerundeten Form
    rest = P - O.offset(d, JT, 2.0, 12)
    kept = float(O.area()) / a0
    rest_area = 0.0
    if not rest.is_empty():
        rest = rest.offset(-0.03, MI).offset(0.03, MI)
        if not rest.is_empty() and rest.area() > 0.02:
            rest = (rest.offset(d + 0.02, JT, 2.0, 12) ^ P) - O.offset(-0.02, MI)
            rest = rest.offset(-0.02, MI).offset(0.02, MI)
            if not rest.is_empty() and rest.area() > 0.02:
                rest_area = float(rest.area())
                M = M + mf.Manifold.extrude(rest, H).translate([0, 0, z0])
    LAST.update(r=r, kept=kept, rest=rest_area, tris=int(M.num_tri()))
    return csg.manifold_to_arrays(M)[0], r


def round_local(L, r, steps=8):
    """L: Dreiecke des geraden Textes in lokalen mm (Auszug entlang z). -> (Dreiecke lokal, Radius) oder None."""
    L = np.asarray(L, dtype=np.float64).reshape(-1, 3, 3)
    A = csg.manifold_from_arrays(L, np.zeros(len(L), dtype=np.int64))
    if A is None:
        return None
    z0, z1 = float(L[:, :, 2].min()), float(L[:, :, 2].max())
    P = A.slice(0.5 * (z0 + z1))
    if P.is_empty():
        return None
    # nur echte gerade Auszuege: Volumen = Umrissflaeche x Hoehe
    if abs(float(A.volume()) - float(P.area()) * (z1 - z0)) > 0.01 * float(A.volume()) + 1e-6:
        return None
    return round_extrusion(P, z0, z1, r, steps)
