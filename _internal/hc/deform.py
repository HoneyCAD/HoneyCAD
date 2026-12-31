# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Deformer: Ein Objekt (der "Former") drueckt seine Form in ein anderes Objekt - wie eine Hand in ein gespanntes Tuch.

Prinzip (zustandslos, in Echtzeit): Um den Former liegt ein unsichtbares Feld. Jeder Punkt des anderen Objekts wird entlang der
kuerzesten Richtung vom Former weg verschoben - um so weiter, je naeher (oder tiefer im Former) er liegt:

    d  = Abstand des Punktes zur Former-Oberflaeche (innen negativ)
    m  = k * ln(1 + exp((S - d) / k))        weicher Uebergang ("Softplus"); S = Staerke (mm), k = Weichheit (aus der Schaerfe)
    P' = P + m * Richtung_weg_vom_Former

Tief im Feld ist m = S - d: der Punkt landet genau im Abstand S vor dem Former (bei S = 0 exakt auf seiner Oberflaeche = Abdruck);
weit weg ist m = 0. Weil d + m(d) streng waechst, bleibt die Reihenfolge der Schichten erhalten (duenne Waende werden duenner, klappen
aber nicht um). Wird der Former wegbewegt, kehrt alles in die Ausgangsform zurueck.

Bausteine (numpy/scipy):
* weld / refine: Dreiecksnetz mit gemeinsamen Ecken; es wird nur dort fein unterteilt, wo das Feld gerade hinreicht (konform: jede
  geteilte Kante wird in beiden Nachbardreiecken geteilt, es entstehen keine Risse).
* Field: Abstandsfeld des Formers in seinem eigenen (mitbewegten) System: dichte Punktwolke auf der Oberflaeche + k-d-Baum; je Abfrage
  die naechsten Punkte, exakter Abstand zum zugehoerigen Dreieck, Vorzeichen ueber die Flaechennormalen.
"""
import math

import numpy as np


def _rs():
    """Rust-Modul mit den Deformer-Kernen (rust/hc_rust/src/dfield.rs) oder None - dann rechnen die Python-Fassungen."""
    from . import rustcore
    R = rustcore.R
    return R if (R is not None and hasattr(R, 'TriField')) else None


def _c64(X):
    return np.ascontiguousarray(X, dtype=np.float64)


# ---------------------------------------------------------------- Netz
def weld(A, tol=1e-5):
    """Dreiecksfeld (T,3,3) -> (V (n,3), F (m,3), behalten (T,) bool) mit gemeinsamen Ecken; entartete Dreiecke fallen weg."""
    P = np.asarray(A, dtype=np.float64).reshape(-1, 3)
    R = _rs()
    if R is not None and len(P):
        idx, inv = R.weld_grid(_c64(P), float(tol))          # gleiche Reihenfolge wie numpy.unique, nur ohne Sortieren aller Punkte
    else:
        key = np.round(P / tol).astype(np.int64)
        _u, idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    V = P[idx]
    F = np.asarray(inv).reshape(-1, 3)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    return V, F[ok], ok


def simplify(V, F, C=None, tol=0.01, tilt_deg=25.0, qmin=0.03, max_valence=32):
    """Netz vereinfachen, ohne die Form zu aendern: wo die Oberflaeche eben oder nur sanft gekruemmt ist, werden Punkte entfernt,
    bis die urspruengliche Oberflaeche hoechstens `tol` (mm) vom neuen Netz entfernt waere - Abdruecke, Kanten und Farbgrenzen bleiben.
    Alle Punkte des Ergebnisses sind Punkte des Ausgangsnetzes; ein geschlossenes Netz bleibt geschlossen.
    Verfahren und Bedingungen: rust/hc_rust/src/simplify.rs.
    -> (V2, F2, C2, info) mit info = dict(tris0, tris, steps, bound, keep = alte Nummern der Punkte, neu = Flaechen, die es vorher nicht genau
    so gab) oder None (kein Rust-Modul / nichts zu vereinfachen)."""
    R = _rs()
    if R is None or not hasattr(R, 'simplify') or len(F) < 4:
        return None
    V = _c64(V)
    F = np.ascontiguousarray(F, dtype=np.int64)
    Cc = np.zeros(len(F), dtype=np.int64) if C is None else np.ascontiguousarray(C, dtype=np.int64)
    keep, fo, co, neu, bound, steps = R.simplify(V, F, Cc, float(tol), float(tilt_deg), float(qmin), int(max_valence), 1)
    if not steps:
        return None
    F2 = fo.reshape(-1, 3)
    return V[keep], F2, co, dict(tris0=len(F), tris=len(F2), steps=int(steps), bound=float(bound), keep=keep, neu=neu)


def deviation(V0, F0, V1, F1, keep=None, neu=None):
    """Wie weit liegen zwei Netze derselben Form auseinander? Gemessen an Stichpunkten: alle Punkte des ersten Netzes (mit keep
    nur die, die im zweiten fehlen) gegen die Oberflaeche des zweiten, und Flaechen- und Kantenmitten des zweiten (mit neu nur die der
    neuen Flaechen, siehe simplify) gegen das erste.
    -> (groesster Abstand 1 -> 2, groesster Abstand 2 -> 1) in mm; braucht das Rust-Modul (sonst None)."""
    R = _rs()
    if R is None or not len(F0) or not len(F1):
        return None
    weg = None
    if keep is not None:
        weg = np.ones(len(V0), dtype=bool)
        weg[np.asarray(keep)] = False
    return R.abweichung(_c64(V0), np.ascontiguousarray(F0, dtype=np.int64), _c64(V1), np.ascontiguousarray(F1, dtype=np.int64), weg, neu)


CREASE_DEG = 35.0         # Knick ab dem eine Kante als harte Kante gilt (wie Blender "Auto Smooth")
CORNER_DEG = 55.0         # Ecknormale: Flaechen um die Ecke, die hoechstens so weit von der eigenen abweichen (grobe Kugeln: Pol)


def _unit(X):
    ln = np.linalg.norm(X, axis=-1, keepdims=True)
    return X / np.where(ln > 1e-30, ln, 1.0)


def corner_normals(V, F, crease_deg=CORNER_DEG, exact=True):
    """Normale je Dreiecksecke (F,3,3): Mittel der Flaechen um die Ecke, die mit dieser Flaeche weniger als `crease_deg` abknicken
    (flaechengewichtet). Runde Bereiche bekommen so eine gemeinsame, glatte Normale, harte Kanten bleiben hart.
    Schnell: Punkte, an denen alle Flaechen nah an der Punktnormale liegen (runde Bereiche, der Normalfall), nehmen direkt die
    Punktnormale; nur Punkte an harten Kanten werden je Ecke einzeln gemittelt."""
    F = np.asarray(F, dtype=np.int64)
    nv = len(V)
    R = _rs()
    if R is not None and hasattr(R, 'corner_normals') and len(F):
        return R.corner_normals(_c64(V), np.ascontiguousarray(F), float(crease_deg), bool(exact)).reshape(-1, 3, 3)
    nf_raw = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    nf = _unit(nf_raw)
    vid = F.ravel()
    fid = np.repeat(np.arange(len(F)), 3)
    vn = np.stack([np.bincount(vid, weights=np.repeat(nf_raw[:, k], 3), minlength=nv) for k in range(3)], axis=1)
    vn = _unit(vn)
    dots = np.einsum('ij,ij->i', nf[fid], vn[vid])
    half = math.cos(math.radians(crease_deg) / 2.0)
    bad_v = np.zeros(nv, dtype=bool)
    bad_v[vid[dots < half]] = True                     # an diesem Punkt weicht eine Flaeche deutlich ab: harte Kante moeglich
    out = vn[vid].copy()
    corners = np.nonzero(bad_v[vid])[0]
    if len(corners) and not exact:
        out[corners] = nf[fid[corners]]               # schnell (beim Ziehen): an harten Kanten einfach die Flaechennormale
        corners = corners[:0]
    if len(corners):
        inc = np.nonzero(bad_v[vid])[0]                # alle Ecken an solchen Punkten (fuer die Faecher)
        vi, fi = vid[inc], fid[inc]
        order = np.argsort(vi, kind='stable')
        vs, fs = vi[order], fi[order]
        uv, starts, deg = np.unique(vs, return_index=True, return_counts=True)
        rank = np.arange(len(vs)) - np.repeat(starts, deg)
        row = np.searchsorted(uv, vs)
        md = int(deg.max())
        VF = np.full((len(uv), md), -1, dtype=np.int64)
        VF[row, rank] = fs
        cs = math.cos(math.radians(crease_deg))
        rows = np.searchsorted(uv, vid[corners])
        step = max(2000, int(3e6 // max(md, 1)))
        for i in range(0, len(corners), step):
            c = corners[i:i + step]
            cand = VF[rows[i:i + step]]
            ok = cand >= 0
            cc = np.where(ok, cand, 0)
            dd = np.einsum('kmj,kj->km', nf[cc], nf[fid[c]])
            w = (ok & (dd > cs)).astype(np.float64)
            out[c] = _unit(np.einsum('km,kmj->kj', w, nf_raw[cc]))
    bad = np.linalg.norm(out, axis=1) < 0.5
    out[bad] = nf[fid[bad]]
    return out.reshape(-1, 3, 3)


def refine(V, F, C, lo, hi, h, max_tris, passes=14, CN=None, target=None, curved_deg=0.0):
    """Dreiecke im Bereich [lo, hi] so lange teilen, bis dort keine Kante laenger als die Ziellaenge ist (hoechstens max_tris
    Dreiecke). C = Farbindex je Dreieck (wird vererbt).
    CN (F,3,3) = Ecknormalen (siehe corner_normals): neue Punkte liegen dann auf der gekruemmten Flaeche (Kantenmitte nach dem
    PN-Verfahren aus den beiden Endnormalen) statt auf der flachen Facette - runde Koerper werden runder statt nur feiner
    (keine Terrassen). Harte Kanten (Knick > CREASE_DEG) werden gerade geteilt. Die Ecknormalen werden mit vererbt.
    target(ia, ib, V, L) -> Ziel-Kantenlaenge je Kante (Endpunkt-Indizes in V, Laenge L; inf = nicht teilen); ohne target gilt h.
    curved_deg > 0 (nur mit CN): nur gekruemmte Kanten teilen (Endnormalen weichen mehr als so viel Grad ab) - ebene Flaechen bleiben grob.
    -> (V, F, C, geaendert) bzw. mit CN (V, F, C, CN, geaendert)"""
    from . import rustcore
    if rustcore.R is not None and C is not None and len(F) and len(C) == len(F):
        # Rust (hc_rust.refine): gleiches Verfahren und gleiche Reihenfolge; target wird weiter in Python ausgewertet
        lo_ = [float(x) for x in np.asarray(lo, dtype=np.float64).reshape(3)]
        hi_ = [float(x) for x in np.asarray(hi, dtype=np.float64).reshape(3)]
        Vr, Fr, Cr, CNr, ch = rustcore.R.refine(
            np.ascontiguousarray(V, dtype=np.float64), np.ascontiguousarray(F, dtype=np.int64), np.ascontiguousarray(C, dtype=np.int64),
            None if CN is None else np.ascontiguousarray(np.asarray(CN, dtype=np.float64).reshape(-1, 9)),
            lo_, hi_, float(h), int(max_tris), int(passes), target, float(curved_deg), float(CREASE_DEG))
        Vr, Fr, Cr = Vr.reshape(-1, 3), Fr.reshape(-1, 3), Cr.astype(np.asarray(C).dtype, copy=False)
        if not ch:                                      # unveraendert: die Eingaben zurueckgeben (wie Python)
            Vr, Fr, Cr = V, F, C
            CNr = CN
        elif CN is not None:
            CNr = CNr.reshape(-1, 3, 3)
        return (Vr, Fr, Cr, CNr, ch) if CN is not None else (Vr, Fr, Cr, ch)
    return _refine_py(V, F, C, lo, hi, h, max_tris, passes, CN, target, curved_deg)


def _refine_py(V, F, C, lo, hi, h, max_tris, passes=14, CN=None, target=None, curved_deg=0.0):
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    changed = False
    clo, chi = lo.copy(), hi.copy()          # Bereich, in dem geteilt werden DARF (waechst fuer die laengste Kante bei Bedarf mit)
    n_pass = grow = 0
    while n_pass < passes:
        if len(F) >= max_tris:
            break
        P = V[F]
        inb = np.all((P.min(1) <= chi) & (P.max(1) >= clo), axis=1)
        # nur Flaechen mit mindestens einer zu langen Kante (fertige bleiben unberuehrt; die Nachbarflaeche einer zu langen Kante hat
        # dieselbe Kante und ist damit auch dabei - keine Risse)
        long_ = np.maximum.reduce([np.einsum('ij,ij->i', P[:, 1] - P[:, 0], P[:, 1] - P[:, 0]),
                                   np.einsum('ij,ij->i', P[:, 2] - P[:, 1], P[:, 2] - P[:, 1]),
                                   np.einsum('ij,ij->i', P[:, 0] - P[:, 2], P[:, 0] - P[:, 2])]) > h * h
        cand = np.nonzero(inb & long_)[0]
        if not len(cand):
            break
        Fc = F[cand]
        e = np.stack([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]], axis=1)          # (k, 3, 2): Kanten ab, bc, ca
        es = np.sort(e, axis=2).reshape(-1, 2)
        nv = len(V)
        key = es[:, 0].astype(np.int64) * nv + es[:, 1]
        order = np.argsort(key, kind='stable')                                       # eine Sortierung fuer alles (statt unique)
        ks = key[order]
        new = np.empty(len(ks), dtype=bool)
        new[0] = True
        new[1:] = ks[1:] != ks[:-1]
        gid = np.cumsum(new) - 1
        inv = np.empty(len(key), dtype=np.int64)
        inv[order] = gid
        starts = np.nonzero(new)[0]
        first = order[starts]                                                        # erstes / letztes Vorkommen je Kante
        last = order[np.concatenate([starts[1:], [len(ks)]]) - 1]
        uk = ks[starts]
        a, b = uk // nv, uk % nv
        Pa, Pb = V[a], V[b]
        ln = np.linalg.norm(Pb - Pa, axis=1)
        inbox = np.all((np.minimum(Pa, Pb) <= hi) & (np.maximum(Pa, Pb) >= lo), axis=1)       # hier soll fein werden
        inbox_c = np.all((np.minimum(Pa, Pb) <= chi) & (np.maximum(Pa, Pb) >= clo), axis=1)  # hier darf geteilt werden
        mark = (ln > h) & inbox
        if target is not None and mark.any():
            im = np.nonzero(mark)[0]
            tl = np.asarray(target(a[im], b[im], V, ln[im]), dtype=np.float64)
            mark[im] = ln[im] > tl
        if not mark.any():
            break
        if CN is not None:
            CNc = CN[cand]
            ci = np.array([[0, 1], [1, 2], [2, 0]])
            EN = CNc[:, ci, :]                                                       # (k, 3, 2, 3) Normalen an den Kantenenden
            sw = (e[:, :, 0] > e[:, :, 1])[..., None]                               # Reihenfolge wie es (kleinerer Index zuerst)
            EN = np.where(sw[..., None], EN[:, :, ::-1, :], EN).reshape(-1, 2, 3)
            if curved_deg > 0:
                im = np.nonzero(mark)[0]
                cs = math.cos(math.radians(curved_deg))
                A1, A2 = EN[first[im]], EN[last[im]]
                bent = ((np.einsum('ij,ij->i', A1[:, 0], A1[:, 1]) < cs) | (np.einsum('ij,ij->i', A2[:, 0], A2[:, 1]) < cs))
                mark[im[~bent]] = False
                if not mark.any():
                    break
        # Laengste-Kante-Halbierung (Rivara): wird in einem Dreieck eine Kante geteilt, dann immer auch seine laengste - so entstehen
        # keine Splitter (die Winkel bleiben nach unten begrenzt). Laesst sich die laengste nicht teilen (ausserhalb des Bereichs),
        # bleibt das ganze Dreieck ungeteilt.
        Fe = inv.reshape(-1, 3)
        lr = np.argmax(ln[Fe], axis=1)
        lid = Fe[np.arange(len(Fe)), lr]
        regrow = False
        for _it in range(200):
            anym = mark[Fe].any(1)
            need = anym & ~mark[lid]
            if not need.any():
                break
            ok_ = inbox_c[lid[need]]
            mark[lid[need][ok_]] = True
            out_ = lid[need][~ok_]
            if len(out_):
                if grow < 40:
                    # laengste Kante ragt aus dem Bereich: Bereich erweitern (beide Nachbarflaechen muessen dabei sein) und neu
                    clo = np.minimum(clo, np.minimum(Pa[out_], Pb[out_]).min(0))
                    chi = np.maximum(chi, np.maximum(Pa[out_], Pb[out_]).max(0))
                    grow += 1
                    regrow = True
                    break
                mark[Fe[np.nonzero(need)[0][~ok_]].ravel()] = False
        if regrow:
            continue
        if not mark.any():
            break
        Pm = (Pa[mark] + Pb[mark]) / 2.0
        if CN is not None:
            N1, N2 = EN[first[mark]], EN[last[mark]]
            na, nb = _unit(N1[:, 0] + N2[:, 0]), _unit(N1[:, 1] + N2[:, 1])
            # glatte Kante = die beiden anliegenden Flaechen knicken hoechstens CREASE_DEG ab (wie Blender Auto Smooth)
            Pf = V[Fc]
            nfc = _unit(np.cross(Pf[:, 1] - Pf[:, 0], Pf[:, 2] - Pf[:, 0]))
            f1, f2 = first[mark] // 3, last[mark] // 3
            smooth_e = ((np.einsum('ij,ij->i', nfc[f1], nfc[f2]) > math.cos(math.radians(CREASE_DEG)))
                        & (np.einsum('ij,ij->i', na, nb) > 0.5))
            d = Pb[mark] - Pa[mark]

            def pn(na_, nb_):
                return (np.einsum('ij,ij->i', d, nb_)[:, None] * nb_ - np.einsum('ij,ij->i', d, na_)[:, None] * na_) / 8.0
            off = pn(na, nb)
            # harte Kante (z. B. Zylinderrand zwischen Mantel und Deckel): Bogen je Seite aus deren Ecknormalen, jeweils in die Ebene
            # der anderen Seite gelegt - der Rand wird rund, der Deckel bleibt eben, Quaderkanten bleiben gerade
            o1, o2 = pn(N1[:, 0], N1[:, 1]), pn(N2[:, 0], N2[:, 1])
            m1, m2 = _unit(N1[:, 0] + N1[:, 1]), _unit(N2[:, 0] + N2[:, 1])
            offc = (o1 - np.einsum('ij,ij->i', o1, m2)[:, None] * m2) + (o2 - np.einsum('ij,ij->i', o2, m1)[:, None] * m1)
            offc = np.where((np.einsum('ij,ij->i', N1[:, 0], N1[:, 1]) > 0.5)[:, None] & (np.einsum('ij,ij->i', N2[:, 0], N2[:, 1]) > 0.5)[:, None],
                            offc, 0.0)
            Pm = Pm + np.where(smooth_e[:, None], off, offc)
            MN = _unit(CNc + CNc[:, [1, 2, 0], :])                                    # Normale der Kantenmitte je Flaeche (ab, bc, ca)
        mid = np.full(len(uk), -1, dtype=np.int64)
        mid[mark] = nv + np.arange(int(mark.sum()))
        V = np.concatenate([V, Pm])
        m = mid[inv.reshape(-1, 3)]                                                  # Mittelpunkt-Index je Kante (ab, bc, ca) oder -1
        cnt = (m >= 0).sum(1)
        Cc = C[cand]
        keep = np.ones(len(F), dtype=bool)
        keep[cand[cnt > 0]] = False
        outF, outC = [F[keep]], [C[keep]]
        outN = [CN[keep]] if CN is not None else None

        def emit(sel, tris):
            # tris: Liste von 3 Ecken je neuem Dreieck; Ecke = ('v', r) Originalecke r oder ('m', r) Mitte der Kante r (r -> r+1)
            for tri in tris:
                outF.append(np.stack([Fc[sel, r] if t == 'v' else m[sel, r] for t, r in tri], 1))
                outC.append(Cc[sel])
                if CN is not None:
                    outN.append(np.stack([CNc[sel, r] if t == 'v' else MN[sel, r] for t, r in tri], 1))
        for r in range(3):                                                           # r = laengste Kante (immer geteilt)
            r1, r2 = (r + 1) % 3, (r + 2) % 3
            L_ = lr == r
            s1 = np.nonzero(L_ & (cnt == 1))[0]                                      # nur die laengste: halbieren
            if len(s1):
                emit(s1, [(('v', r), ('m', r), ('v', r2)), (('m', r), ('v', r1), ('v', r2))])
            s2a = np.nonzero(L_ & (cnt == 2) & (m[:, r1] >= 0))[0]                   # laengste + Kante r+1
            if len(s2a):
                emit(s2a, [(('v', r), ('m', r), ('v', r2)), (('m', r), ('v', r1), ('m', r1)), (('m', r), ('m', r1), ('v', r2))])
            s2b = np.nonzero(L_ & (cnt == 2) & (m[:, r2] >= 0))[0]                   # laengste + Kante r+2
            if len(s2b):
                emit(s2b, [(('m', r), ('v', r1), ('v', r2)), (('v', r), ('m', r), ('m', r2)), (('m', r), ('v', r2), ('m', r2))])
            s3 = np.nonzero(L_ & (cnt == 3))[0]                                      # alle drei: von der Mitte der laengsten aus
            if len(s3):
                emit(s3, [(('v', r), ('m', r), ('m', r2)), (('m', r), ('v', r2), ('m', r2)), (('m', r), ('v', r1), ('m', r1)),
                          (('m', r), ('m', r1), ('v', r2))])
        F = np.concatenate(outF)
        C = np.concatenate(outC)
        if CN is not None:
            CN = np.concatenate(outN)
        changed = True
        n_pass += 1
    if CN is not None:
        return V, F, C, CN, changed
    return V, F, C, changed


def refine_kinks(V, F, C, CN, disp, zone, h_min, eps, max_tris, rounds=4):
    """An Knicken der Verschiebung feiner unterteilen: eine Kante wird halbiert, wenn die Verschiebung ihrer Mitte um mehr als
    `eps` vom Mittel der beiden Enden abweicht (Umriss, Kante oder Spitze des Formers, Rand der Delle) - bis zur Kantenlaenge
    h_min. Ueberall sonst bleibt das Netz, wie es ist. Erst dadurch folgen schmale Formen (Schrift) und Spitzen dem Former genau.
    disp(P) -> Verschiebung (n,3) der Punkte P (ohne Glaetten); zone (bool je Punkt): nur Kanten an diesen Punkten werden geprueft.
    Aufwand: je Runde nur die Kanten, die neu sind; unterteilt wird nur im Kasten um die gefundenen Knicke.
    -> (V, F, C, CN, geaendert)"""
    changed = False
    Dv = np.full((len(V), 3), np.nan)
    n_old = 0                                           # Punkte unterhalb dieser Nummer sind schon geprueft
    zone = np.asarray(zone, dtype=bool)
    for _r in range(int(rounds)):
        if len(F) >= max_tris:
            break
        fsel = np.nonzero(zone[F].any(1))[0] if n_old == 0 else np.nonzero((F >= n_old).any(1))[0]
        if not len(fsel):
            break
        Fs = F[fsel]
        E = np.concatenate([Fs[:, [0, 1]], Fs[:, [1, 2]], Fs[:, [2, 0]]])
        a, b = E.min(1), E.max(1)
        if n_old:
            new = b >= n_old                            # nur Kanten mit einem neuen Punkt
            a, b = a[new], b[new]
        key = np.unique(a.astype(np.int64) * (len(V) + 1) + b)
        a, b = key // (len(V) + 1), key % (len(V) + 1)
        L = np.linalg.norm(V[b] - V[a], axis=1)
        s = L > h_min * 1.02
        a, b, L = a[s], b[s], L[s]
        if not len(a):
            break
        if len(Dv) < len(V):
            nd = np.full((len(V), 3), np.nan)
            nd[:len(Dv)] = Dv
            Dv = nd
        need = np.zeros(len(V), dtype=bool)
        need[a] = True
        need[b] = True
        need &= np.isnan(Dv[:, 0])
        idx = np.nonzero(need)[0]
        if len(idx):
            Dv[idx] = disp(V[idx])
        Dm = disp(0.5 * (V[a] + V[b]))
        # Abweichung der Kantenmitte von der geraden Linie - gezaehlt wird nur der Anteil in Richtung der Verschiebung (quer zur
        # neuen Oberflaeche). Der Anteil laengs der Flaeche verzerrt nur die Dreiecke, nicht die Form: ein Former, dessen Mitte
        # nah an der Flaeche liegt (Kugel halb eingedrueckt), schiebt die Punkte stark seitlich auseinander - das ist kein Knick.
        dvec = Dm - 0.5 * (Dv[a] + Dv[b])
        ln = np.linalg.norm(Dm, axis=1)
        along = np.abs(np.einsum('ij,ij->i', dvec, Dm)) / np.maximum(ln, 1e-12)
        bend = np.where(ln > 1e-9, along, np.linalg.norm(dvec, axis=1)) > eps
        n_old = len(V)
        if not bend.any():
            break
        a, b = a[bend], b[bend]
        nmul = n_old + 1
        bkey = np.sort(a.astype(np.int64) * nmul + b)
        lo = np.minimum(V[a], V[b]).min(0) - 1e-6
        hi = np.maximum(V[a], V[b]).max(0) + 1e-6

        def tgt(ia, ib, _Vc, Lw):
            i0, i1 = np.minimum(ia, ib), np.maximum(ia, ib)
            kk = i0.astype(np.int64) * nmul + i1
            p = np.searchsorted(bkey, kk)
            p[p >= len(bkey)] = 0
            hit = (bkey[p] == kk) & (i1 < n_old)       # nur die gefundenen Knick-Kanten (neue Punkte kommen in der naechsten Runde)
            return np.where(hit, np.maximum(h_min, 0.5 * Lw), np.inf)
        V, F, C, CN, ch = refine(V, F, C, lo, hi, h_min, max_tris, CN=CN, target=tgt)
        if not ch:
            break
        changed = True
    return V, F, C, CN, changed


def _edges_of(F):
    """Innere Kanten mit genau zwei Flaechen in entgegengesetzter Richtung: (f1, r1, f2, r2) - Flaeche und Kantennummer (r = Kante
    r -> r+1). Kanten mit mehr Flaechen (zwei Teile beruehren sich entlang der Kante) oder gleich herum liegenden Flaechen bleiben
    aussen vor (0.112.3 - frueher wurden die ersten beiden gepaart; das Drehen erzeugte dann verkehrt liegende Dreiecke)."""
    nv = int(F.max()) + 1 if len(F) else 0
    e = np.stack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], axis=1).reshape(-1, 2)
    key = np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * nv + np.maximum(e[:, 0], e[:, 1])
    order = np.argsort(key, kind='stable')
    ks = key[order]
    if not len(ks):
        z = np.zeros(0, dtype=np.int64)
        return z, z, z, z, key
    starts = np.nonzero(np.concatenate([[True], ks[1:] != ks[:-1]]))[0]
    lens = np.diff(np.concatenate([starts, [len(ks)]]))
    pair = starts[lens == 2]
    i1, i2 = order[pair], order[pair + 1]
    opp = e[i1, 0] != e[i2, 0]                          # Anfang der einen Halbkante = Ende der anderen
    i1, i2 = i1[opp], i2[opp]
    return i1 // 3, i1 % 3, i2 // 3, i2 % 3, key


def improve(V, F, C, CN=None, n_fixed=0, rounds=3, flip_deg=8.0, crease_deg=None, lam=0.5, active=None):
    """Netzqualitaet verbessern (isotropes Nachbessern nach Botsch/Kobbelt, ohne Punkte hinzuzufuegen): Kanten drehen
    (Delaunay-Flip: Winkelsumme gegenueber > 180 Grad) nur zwischen fast ebenen, gleichfarbigen Flaechen - aus Splittern werden gut
    geformte Dreiecke - und neue Punkte (Index >= n_fixed) tangential entspannen (zur Mitte ihrer Nachbarn, in ihrer Ebene). Original-
    punkte und Punkte an harten Kanten bleiben fest, die Form bleibt erhalten. Gleichmaessige Dreiecke sind die Voraussetzung fuer eine
    riffelfreie Glaettung der Verschiebung (sonst Streifen entlang langer, duenner Dreiecke).
    active (bool je Flaeche): nur diese Flaechen bearbeiten (z. B. um neu entstandene Punkte) - Aufwand nur im neuen Bereich.
    -> (V, F, C, CN)"""
    if crease_deg is None:
        crease_deg = CREASE_DEG
    if active is not None:
        ai = np.nonzero(active)[0]
        if not len(ai):
            return V, F, C, CN
        # Ring: Flaechen, die einen Punkt mit den aktiven teilen, kommen unveraenderlich mit (je eine eigene Farbe: nie gedreht, ihre
        # Punkte bleiben fest). So sieht das Kantendrehen auch die Kanten knapp ausserhalb und baut keine davon ein zweites Mal
        # (0.112.3 - vorher entstanden am Rand des Bereichs Kanten mit 4 Flaechen).
        on = np.zeros(len(V), dtype=bool)
        on[F[ai].ravel()] = True
        act = np.zeros(len(F), dtype=bool)
        act[ai] = True
        ri = np.nonzero(on[F].any(1) & ~act)[0]
        idx = np.concatenate([ai, ri])
        C2 = np.concatenate([np.asarray(C)[ai], -1 - np.arange(len(ri), dtype=np.int64)])
        V2, Fs, Cs, CNs = improve(V, F[idx], C2, None if CN is None else CN[idx], n_fixed, rounds, flip_deg, crease_deg, lam)
        na = len(ai)
        F, C = F.copy(), C.copy()
        F[ai] = Fs[:na]
        if CN is not None:
            CN = CN.copy()
            CN[ai] = CNs[:na]
        return V2, F, C, CN
    from . import rustcore
    if rustcore.R is not None and len(F) and C is not None and len(C) == len(F):
        # Rust (hc_rust.improve): gleiches Verfahren, gleiche Reihenfolge der Kanten
        Vr, Fr, CNr = rustcore.R.improve(np.ascontiguousarray(V, dtype=np.float64), np.ascontiguousarray(F, dtype=np.int64),
                                         np.ascontiguousarray(C, dtype=np.int64),
                                         None if CN is None else np.ascontiguousarray(np.asarray(CN, dtype=np.float64).reshape(-1, 9)),
                                         int(n_fixed), int(rounds), float(flip_deg), float(crease_deg), float(lam))
        return (Vr.reshape(-1, 3), Fr.reshape(-1, 3).astype(F.dtype, copy=False), C.copy(),
                None if CN is None else CNr.reshape(-1, 3, 3))
    return _improve_py(V, F, C, CN, n_fixed, rounds, flip_deg, crease_deg, lam)


def _improve_py(V, F, C, CN, n_fixed, rounds, flip_deg, crease_deg, lam):
    F = F.copy()
    V = V.copy()
    C = C.copy()
    CN = None if CN is None else CN.copy()
    cos_flip = math.cos(math.radians(flip_deg))
    cos_cr = math.cos(math.radians(crease_deg))
    nv = len(V)
    for _r in range(rounds):
        for _f in range(2):                                                     # Kanten drehen
            f1, r1, f2, r2, key = _edges_of(F)
            if not len(f1):
                break
            a, b = F[f1, r1], F[f1, (r1 + 1) % 3]
            c = F[f1, (r1 + 2) % 3]
            d = F[f2, (r2 + 2) % 3]
            Pa, Pb, Pc, Pd = V[a], V[b], V[c], V[d]
            n1 = _unit(np.cross(Pb - Pa, Pc - Pa))
            n2 = _unit(np.cross(Pa - Pb, Pd - Pb))

            def ang(P, Q, R):
                u, w = _unit(Q - P), _unit(R - P)
                return np.arccos(np.clip(np.einsum('ij,ij->i', u, w), -1.0, 1.0))
            exc = ang(Pc, Pa, Pb) + ang(Pd, Pa, Pb) - math.pi
            ok = (exc > 1e-3) & (np.einsum('ij,ij->i', n1, n2) > cos_flip) & (C[f1] == C[f2]) & (c != d)
            # neue Dreiecke (a, d, c) und (d, b, c) muessen gleich orientiert bleiben (konvexes Viereck)
            m1 = np.cross(Pd - Pa, Pc - Pa)
            m2 = np.cross(Pb - Pd, Pc - Pd)
            ok &= (np.einsum('ij,ij->i', m1, n1) > 0) & (np.einsum('ij,ij->i', m2, n1) > 0)
            if not ok.any():
                break
            nk = np.minimum(c, d).astype(np.int64) * (int(F.max()) + 1) + np.maximum(c, d)
            ok &= ~np.isin(nk, key)                                                # Kante c-d gibt es schon: nicht drehen
            idx = np.nonzero(ok)[0]
            if not len(idx):
                break
            # unabhaengige Auswahl: jede Flaeche hoechstens eine Drehung (die mit dem groessten Gewinn)
            best = np.full(len(F), -1.0)
            np.maximum.at(best, f1[idx], exc[idx])
            np.maximum.at(best, f2[idx], exc[idx])
            sel = idx[(best[f1[idx]] == exc[idx]) & (best[f2[idx]] == exc[idx])]
            # Gleichstaende (eine Flaeche bei zwei Kandidaten): beide auslassen, naechste Runde klaert das
            cntf = np.bincount(np.concatenate([f1[sel], f2[sel]]), minlength=len(F))
            sel = sel[(cntf[f1[sel]] == 1) & (cntf[f2[sel]] == 1)]
            if not len(sel):
                break
            # zwei Drehungen desselben Durchgangs duerfen nicht dieselbe neue Kante c-d bauen (sonst 4 Flaechen an einer Kante)
            _u, fst = np.unique(nk[sel], return_index=True)
            sel = sel[np.sort(fst)]
            A_, B_, C_, D_ = a[sel], b[sel], c[sel], d[sel]
            g1, g2 = f1[sel], f2[sel]
            if CN is not None:
                na = CN[g1, r1[sel]]
                nb = CN[g1, (r1[sel] + 1) % 3]
                ncn = CN[g1, (r1[sel] + 2) % 3]
                nd = CN[g2, (r2[sel] + 2) % 3]
                CN[g1] = np.stack([na, nd, ncn], 1)
                CN[g2] = np.stack([nd, nb, ncn], 1)
            F[g1] = np.stack([A_, D_, C_], 1)
            F[g2] = np.stack([D_, B_, C_], 1)
        if n_fixed >= nv:
            continue
        # tangentiale Entspannung der neuen Punkte (Originalpunkte und harte Kanten bleiben)
        f1, r1, f2, r2, _k = _edges_of(F)
        Pf = V[F]
        nf_raw = np.cross(Pf[:, 1] - Pf[:, 0], Pf[:, 2] - Pf[:, 0])
        nf = _unit(nf_raw)
        fixed = np.zeros(nv, dtype=bool)
        fixed[:n_fixed] = True
        hard = (np.einsum('ij,ij->i', nf[f1], nf[f2]) < cos_cr) | (C[f1] != C[f2])
        fixed[F[f1[hard], r1[hard]]] = True
        fixed[F[f1[hard], (r1[hard] + 1) % 3]] = True
        cnt_e = np.bincount(np.concatenate([F[f1, r1], F[f1, (r1 + 1) % 3]]), minlength=nv)
        deg_f = np.bincount(F.ravel(), minlength=nv)
        fixed |= cnt_e != deg_f                                                 # Randpunkte (offenes Netz) bleiben
        vid = F.ravel()
        vn = _unit(np.stack([np.bincount(vid, weights=np.repeat(nf_raw[:, k], 3), minlength=nv) for k in range(3)], 1))
        ea = np.concatenate([F[f1, r1], F[f1, (r1 + 1) % 3]])
        eb = np.concatenate([F[f1, (r1 + 1) % 3], F[f1, r1]])
        cen = np.stack([np.bincount(ea, weights=V[eb, k], minlength=nv) for k in range(3)], 1)
        cnt = np.bincount(ea, minlength=nv).astype(np.float64)
        mv = (~fixed) & (cnt > 0)
        if not mv.any():
            continue
        dlt = cen[mv] / cnt[mv, None] - V[mv]
        dlt -= np.einsum('ij,ij->i', dlt, vn[mv])[:, None] * vn[mv]             # nur in der Tangentialebene
        Vn = V.copy()
        Vn[mv] = V[mv] + lam * dlt
        # nichts umklappen lassen: Flaechen, deren Normale kippt, behalten ihre alten Punkte
        P2 = Vn[F]
        n_new = np.cross(P2[:, 1] - P2[:, 0], P2[:, 2] - P2[:, 0])
        bad = np.einsum('ij,ij->i', n_new, nf) <= 0.2 * np.linalg.norm(n_new, axis=1)
        if bad.any():
            back = np.zeros(nv, dtype=bool)
            back[F[bad].ravel()] = True
            Vn[back] = V[back]
        V = Vn
    return V, F, C, CN


# ---------------------------------------------------------------- Abstandsfeld des Formers
def closest_on_tri(P, A, B, C):
    """Naechster Punkt auf dem Dreieck ABC zu P (alles (n,3), zeilenweise) - nach Ericson, Real-Time Collision Detection."""
    AB, AC, AP = B - A, C - A, P - A
    d1 = np.einsum('ij,ij->i', AB, AP)
    d2 = np.einsum('ij,ij->i', AC, AP)
    BP = P - B
    d3 = np.einsum('ij,ij->i', AB, BP)
    d4 = np.einsum('ij,ij->i', AC, BP)
    CP = P - C
    d5 = np.einsum('ij,ij->i', AB, CP)
    d6 = np.einsum('ij,ij->i', AC, CP)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4
    with np.errstate(divide='ignore', invalid='ignore'):
        den = va + vb + vc
        v = np.where(np.abs(den) > 1e-300, vb / np.where(den == 0, 1.0, den), 0.0)
        w = np.where(np.abs(den) > 1e-300, vc / np.where(den == 0, 1.0, den), 0.0)
        out = A + AB * v[:, None] + AC * w[:, None]                                  # Inneres
        t = np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) / np.where((d4 - d3) + (d5 - d6) == 0, 1.0, (d4 - d3) + (d5 - d6)), 0.0)
        m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
        out[m] = (B + (C - B) * t[:, None])[m]                                       # Kante BC
        t = np.where(d2 - d6 != 0, d2 / np.where(d2 - d6 == 0, 1.0, d2 - d6), 0.0)
        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
        out[m] = (A + AC * t[:, None])[m]                                            # Kante AC
        m = (d6 >= 0) & (d5 <= d6)
        out[m] = C[m]
        t = np.where(d1 - d3 != 0, d1 / np.where(d1 - d3 == 0, 1.0, d1 - d3), 0.0)
        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
        out[m] = (A + AB * t[:, None])[m]                                            # Kante AB
        m = (d3 >= 0) & (d4 <= d3)
        out[m] = B[m]
        m = (d1 <= 0) & (d2 <= 0)
        out[m] = A[m]
    return out


class Field:
    """Abstandsfeld eines Formers aus seinen Dreiecken (T,3,3) im eigenen System.

    Mit dem Rust-Modul (Normalfall) EXAKT: je Abfrage der wirklich naechste Punkt auf den Dreiecken (Baum ueber die Dreiecke),
    Vorzeichen ueber die winkelgewichtete Normale an der naechsten Stelle - auch an Kanten und Ecken richtig. Kostet fast nichts
    im Aufbau und haengt nicht davon ab, wie weit der Punkt entfernt ist.
    Ohne Rust (oder exact=False): Stuetzpunkte auf der Oberflaeche + k-d-Baum, Abstand zu den Dreiecken der naechsten Stuetzpunkte
    (der fruehere Weg - bei weit entfernten Punkten und grossen ebenen Flaechen sehr langsam, an Kanten auf den Punktabstand genau)."""
    KNN = 6

    def __init__(self, tris, spacing=0.6, max_points=350000, exact=None):
        T = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-12
        T, n, ln = T[ok], n[ok], ln[ok]
        self.A, self.B, self.C = T[:, 0], T[:, 1], T[:, 2]
        self.n = n / ln[:, None]
        self.count = len(T)
        self.lo = T.reshape(-1, 3).min(0) if self.count else np.zeros(3)
        self.hi = T.reshape(-1, 3).max(0) if self.count else np.zeros(3)
        self._tree = None
        self.pts = self.tid = None
        self.rt = None
        self.spacing = spacing
        self.depth = 0.0
        self._kk = None
        if not self.count:
            return
        edge = np.maximum.reduce([np.linalg.norm(self.B - self.A, axis=1), np.linalg.norm(self.C - self.B, axis=1),
                                  np.linalg.norm(self.A - self.C, axis=1)])
        # Stuetzpunkte (nur fuer den Weg ohne Rust): hoechstens max_points - aber mindestens einer je Dreieck. Mehr Dreiecke als
        # max_points (vier Wichtel: 373 408) liessen die Schleife nie enden: das Programm hing (Nutzer 0.129.1, negative Gussform)
        for _it in range(400):
            kk = np.clip(np.ceil(edge / spacing).astype(np.int64), 1, 400)
            total = int((kk * kk).sum())
            if total <= max_points or int(kk.max()) <= 1:
                break
            spacing *= max(1.15, math.sqrt(total / float(max_points)))
        else:
            kk = np.ones(len(edge), dtype=np.int64)
        self.spacing = spacing
        self.depth = float((self.hi - self.lo).min()) / 2.0          # tiefer kann kein Punkt im Former stecken
        self._kk = kk
        R = _rs() if (exact is None or exact) else None
        if R is not None:
            self.rt = R.TriField(_c64(self.A), _c64(self.B), _c64(self.C), _c64(self.n))
        else:
            self._sample()

    @property
    def tree(self):
        """k-d-Baum ueber die Stuetzpunkte - nur der Weg ohne Rust braucht ihn (wird bei Bedarf gebaut)."""
        if self._tree is None and self.count:
            self._sample()
        return self._tree

    def _sample(self):
        from scipy.spatial import cKDTree
        kk = self._kk
        pts, tid = [], []
        for k in np.unique(kk):
            sel = np.nonzero(kk == k)[0]
            # Schwerpunkte der k*k Teildreiecke: gleichmaessig verteilt, kein Punkt liegt auf einer Kante (keine doppelten Punkte
            # benachbarter Dreiecke - sonst kennt die Suche an einer Ecke nur einen Teil der anliegenden Flaechen)
            i, j = np.meshgrid(np.arange(k), np.arange(k), indexing='ij')
            m1 = (i + j) <= k - 1
            m2 = (i + j) <= k - 2
            uu = np.concatenate([(i[m1] + 1 / 3.0), (i[m2] + 2 / 3.0)]) / float(k)
            vv = np.concatenate([(j[m1] + 1 / 3.0), (j[m2] + 2 / 3.0)]) / float(k)
            u = uu[None, :, None]
            v = vv[None, :, None]
            Pk = self.A[sel, None, :] + (self.B[sel] - self.A[sel])[:, None, :] * u + (self.C[sel] - self.A[sel])[:, None, :] * v
            pts.append(Pk.reshape(-1, 3))
            tid.append(np.repeat(sel, Pk.shape[1]))
        self.pts = np.concatenate(pts)
        self.tid = np.concatenate(tid)
        self._tree = cKDTree(self.pts)

    def front_height(self, pl):
        """Vordere Oberflaeche des Formers als Hoehenfeld in Richtung pl (System des Formers): (e1, e2, Interpolator) - der
        Interpolator liefert zu (u, v) = (q.e1, q.e2) die Hoehe q.pl der Flaeche (NaN ausserhalb des Umrisses). Je Richtung gecacht."""
        key = tuple(np.round(pl, 4))
        c = getattr(self, '_fh', None)
        if c is not None and c[0] == key:
            return c[1]
        res = None
        try:
            from scipy.interpolate import LinearNDInterpolator
            a = np.array([1.0, 0, 0]) if abs(pl[0]) < 0.9 else np.array([0, 1.0, 0])
            e1 = np.cross(pl, a)
            e1 /= np.linalg.norm(e1)
            e2 = np.cross(pl, e1)
            front = (self.n @ pl) > 0.02
            P = np.concatenate([self.A[front], self.B[front], self.C[front]])
            if len(P) >= 3:
                uv = np.round(np.stack([P @ e1, P @ e2], axis=1), 5)
                hgt = P @ pl
                o = np.lexsort((-hgt, uv[:, 1], uv[:, 0]))          # je (u, v) der vorderste Punkt
                uv, hgt = uv[o], hgt[o]
                first = np.ones(len(uv), dtype=bool)
                first[1:] = np.any(uv[1:] != uv[:-1], axis=1)
                res = (e1, e2, LinearNDInterpolator(uv[first], hgt[first]))
        except Exception:   # noqa
            res = None
        self._fh = (key, res)
        return res

    def distance_approx(self, Q, upper):
        """Ungefaehrer (vorzeichenloser) Abstand zur Former-Oberflaeche ueber den naechsten Stuetzpunkt (Fehler <= Punktabstand) -
        schnell, fuer die Wahl der Netzfeinheit. Weiter als `upper` -> inf."""
        if not self.count or not len(Q):
            return np.full(len(Q), np.inf)
        if self.rt is not None:
            dd = self.rt.dist(_c64(Q), float(upper + self.spacing))
        else:
            dd, _ii = self.tree.query(Q, k=1, distance_upper_bound=upper + self.spacing, workers=-1)
        dd = np.maximum(dd - self.spacing, 0.0)
        inside = np.all((Q >= self.lo) & (Q <= self.hi), axis=1)     # im Former (bzw. seiner Box): ganz nah behandeln
        dd[inside] = 0.0
        return dd

    def gitter(self, org, h, n, reach):
        """Vorzeichenbehafteter Abstand (innen negativ, hoechstens reach) an allen Punkten org + h (i, j, k), n = (nx, ny, nz) Stueck
        -> float32 (nx, ny, nz)"""
        if self.rt is not None:                          # bis zur groessten Tiefe suchen: innen soll es innen bleiben
            d = self.rt.gitter([float(x) for x in org], float(h), [int(x) for x in n], float(reach + self.depth + 2.0 * self.spacing)).reshape(n)
            return np.minimum(d, np.float32(reach), out=d)
        P = np.stack(np.meshgrid(*[org[i] + h * np.arange(n[i]) for i in range(2)], indexing='ij'), -1).reshape(-1, 2)
        out = np.empty(n, dtype=np.float32)
        for k in range(n[2]):
            d, _g, ok = self.query(np.column_stack([P, np.full(len(P), org[2] + h * k)]), reach)
            out[:, :, k] = np.minimum(np.where(ok, d, reach), reach).reshape(n[:2])
        return out

    def query(self, Q, reach, knn=None):
        """Punkte Q (n,3) im System des Formers. -> (d (n,) vorzeichenbehafteter Abstand, g (n,3) Einheitsrichtung weg vom Former,
        gueltig (n,) bool: innerhalb der Reichweite)."""
        nq = len(Q)
        d_out = np.full(nq, np.inf)
        g_out = np.zeros((nq, 3))
        if not self.count or nq == 0:
            return d_out, g_out, np.zeros(nq, dtype=bool)
        if self.rt is not None:                          # exakt (knn spielt keine Rolle)
            d_, g_, v_ = self.rt.query(_c64(Q), float(reach + self.depth + 2.0 * self.spacing))
            return d_, g_.reshape(-1, 3), v_
        knn = int(knn or self.KNN)
        dd, ii = self.tree.query(Q, k=knn, distance_upper_bound=reach + self.depth + 2.0 * self.spacing, workers=-1)
        valid = np.isfinite(dd[:, 0])
        if not valid.any():
            return d_out, g_out, valid
        Qv = Q[valid]
        best = np.full(len(Qv), np.inf)
        bcp = np.zeros((len(Qv), 3))
        sgn = np.zeros(len(Qv))
        for j in range(knn):
            fin = np.isfinite(dd[valid, j])
            if not fin.any():
                continue
            t = self.tid[ii[valid, j][fin]]
            q = Qv[fin]
            cp = closest_on_tri(q, self.A[t], self.B[t], self.C[t])
            vec = q - cp
            dist = np.linalg.norm(vec, axis=1)
            sgn[fin] += np.einsum('ij,ij->i', vec, self.n[t]) / np.maximum(dist, 1e-9) ** 2      # naehere Flaechen zaehlen mehr
            idx = np.nonzero(fin)[0]
            better = dist < best[idx]
            best[idx[better]] = dist[better]
            bcp[idx[better]] = cp[better]
        s = np.where(sgn >= 0, 1.0, -1.0)
        vec = Qv - bcp
        dist = np.maximum(best, 1e-12)
        g = vec / dist[:, None] * s[:, None]
        tiny = best < 1e-7                                                           # genau auf der Flaeche: Richtung = Normale
        if tiny.any():
            t0 = self.tid[ii[valid, 0][tiny]]
            g[tiny] = self.n[t0]
        d_out[valid] = best * s
        g_out[valid] = g
        return d_out, g_out, valid


PUSH_FULL = True
USE_HEIGHT = False


def softplus(x, k):
    """k * ln(1 + exp(x / k)) - weiches max(0, x)."""
    z = x / k
    return np.where(z > 30, x, k * np.log1p(np.exp(np.minimum(z, 30))))


def softness(sharp_pct, size):
    """Weichheit k (mm) aus der Schaerfe (0..100 %) und der Groesse des Formers."""
    f = max(0.0, min(1.0, 1.0 - float(sharp_pct) / 100.0))
    return 0.12 + (f ** 1.3) * 0.25 * max(1.0, float(size))


def reach_of(S, k):
    """Bis zu diesem Abstand von der Former-Oberflaeche wirkt das Feld spuerbar."""
    return float(S) + 5.0 * float(k)


def round_length(sharp_pct, size):
    """Laenge (mm), ueber die die Verschiebung geglaettet wird: rundet Abdruecke scharfer Kanten (z. B. Zylinderrand) ab und
    verhindert Spitzen; bei geringer Schaerfe deutlich mehr."""
    f = max(0.0, min(1.0, 1.0 - float(sharp_pct) / 100.0))
    return max(0.7, 0.04 * float(size)) + f * 0.10 * max(1.0, float(size))


def shade_normals(V0, W, F, CN, crease, exact=True):
    """Glatte Ecknormalen des verformten Netzes W (Ruhenetz V0, gleiche Flaechen F): nur die Flaechen um bewegte Punkte werden neu
    berechnet; der unbewegte Rest behaelt die mitgefuehrten Ecknormalen CN des Ruhenetzes (auf der runden Flaeche)."""
    moved = np.einsum('ij,ij->i', W - V0, W - V0) > 1e-6     # ab 0.001 mm (winzige Ausläufer der Glaettung aendern das Bild nicht)
    if not moved.any():
        return CN
    aff = np.nonzero(moved[F].any(1))[0]               # Flaechen mit bewegtem Punkt
    if len(aff) > 0.6 * len(F):
        return corner_normals(W, F, crease, exact)
    vs = np.zeros(len(V0), dtype=bool)
    vs[F[aff].ravel()] = True
    sub = np.nonzero(vs[F].any(1))[0]                  # alle Flaechen um diese Punkte (vollstaendige Faecher fuer die Mittelung)
    used, inv = np.unique(F[sub].ravel(), return_inverse=True)
    Ns = corner_normals(W[used], np.asarray(inv).reshape(-1, 3), crease, exact)
    N = CN.copy()
    N[sub] = Ns
    return N


def neighbors(nv, F, V=None):
    """Zeilennormierte Nachbarschaftsmatrix der Ecken fuer die Glaettung. Mit V: Kotangens-Gewichte (Laplace-Beltrami, wie in der
    Netzverarbeitung ueblich) - das Ergebnis haengt kaum von der Anordnung der Dreiecke ab (keine Riffel auf unregelmaessigen Netzen);
    ohne V: einfacher Mittelwert der Nachbarn."""
    import scipy.sparse as sp
    F = np.asarray(F, dtype=np.int64)
    R = _rs()
    if V is not None and R is not None and len(F) and int(F.max()) < nv <= len(V):
        # Rust: gleiche Zahlen und gleiche Reihenfolge der Eintraege wie der scipy-Weg unten
        ip, ix, dx = R.cot_neighbors(int(nv), np.ascontiguousarray(F), _c64(V))
        return sp.csr_matrix((dx, ix, ip), shape=(nv, nv))
    if V is None:
        i = np.concatenate([F[:, 0], F[:, 1], F[:, 1], F[:, 2], F[:, 2], F[:, 0]])
        j = np.concatenate([F[:, 1], F[:, 0], F[:, 2], F[:, 1], F[:, 0], F[:, 2]])
        A = sp.csr_matrix((np.ones(len(i)), (i, j)), shape=(nv, nv))
        A.data[:] = 1.0
    else:
        P = V[F]
        ii, jj, ww = [], [], []
        for r in range(3):                       # Winkel an Ecke r liegt der Kante (r+1, r+2) gegenueber
            a, b, c = P[:, r], P[:, (r + 1) % 3], P[:, (r + 2) % 3]
            u, w_ = b - a, c - a
            cr = np.linalg.norm(np.cross(u, w_), axis=1)
            cot = np.einsum('ij,ij->i', u, w_) / np.maximum(cr, 1e-12)
            cot = np.clip(cot, 0.0, 20.0) * 0.5            # stumpfe Winkel nicht negativ (stabil), Splitter begrenzt
            vb, vc = F[:, (r + 1) % 3], F[:, (r + 2) % 3]
            ii += [vb, vc]
            jj += [vc, vb]
            ww += [cot, cot]
        i, j, w = np.concatenate(ii), np.concatenate(jj), np.concatenate(ww) + 1e-6
        A = sp.csr_matrix((w, (i, j)), shape=(nv, nv))
    deg = np.asarray(A.sum(1)).ravel()
    return sp.diags(1.0 / np.maximum(deg, 1e-12)) @ A


def smooth_rounds(length, h, n_min=3):
    """Anzahl Glaettungsrunden fuer etwa `length` mm bei Kantenlaenge h."""
    return int(max(n_min, min(40, math.ceil((length / max(h, 1e-6)) ** 2 * 2.5))))


def _csr_ok(Wn, n):
    """Nachbarschaftsmatrix in der Form, die die Rust-Kerne direkt lesen (CSR, 32-Bit-Indizes, float64)?"""
    return (getattr(Wn, 'format', '') == 'csr' and Wn.shape == (n, n) and Wn.indices.dtype == np.int32 and Wn.indptr.dtype == np.int32
            and Wn.data.dtype == np.float64)


def smooth(D, Wn, length, h, lam=0.6, n_min=3):
    """Verschiebungsfeld D (n,3) ueber etwa `length` mm glaetten (h = typische Kantenlaenge des Netzes)."""
    n = smooth_rounds(length, h, n_min)
    R = _rs()
    if R is not None and D.ndim == 2 and D.shape[1] == 3 and _csr_ok(Wn, len(D)):
        # Rust: rechnet nur im betroffenen Bereich (Punkte mit Verschiebung und n Nachbarschaften darum) - der Rest bleibt exakt 0;
        # setzt voraus, dass die Matrix aus neighbors() stammt (i kennt j <=> j kennt i)
        return R.smooth_csr(_c64(D), Wn.indptr, Wn.indices, Wn.data, n, float(lam)).reshape(-1, 3)
    for _ in range(n):
        D = D + lam * (Wn @ D - D)
    return D


def inside_solid(T, P):
    """Punkte P (n,3) im geschlossenen Dreiecksnetz T (m,3,3)? Strahlentest (ungerade Trefferzahl), blockweise."""
    P = np.asarray(P, dtype=np.float64)
    out = np.zeros(len(P), dtype=bool)
    if not len(T) or not len(P):
        return out
    dr = np.array([0.5377, 0.2713, 0.7982])
    dr /= np.linalg.norm(dr)
    v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    hh = np.cross(dr, e2)
    a = (e1 * hh).sum(1)
    ok = np.abs(a) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
    step = max(1, int(4e6 // max(1, len(T))))
    for i0 in range(0, len(P), step):
        s_ = P[i0:i0 + step, None, :] - v0[None]
        u = inv[None] * (s_ * hh[None]).sum(2)
        q = np.cross(s_, e1[None])
        v = inv[None] * (q @ dr)
        t = inv[None] * (q * e2[None]).sum(2)
        hit = ok[None] & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)
        out[i0:i0 + step] = (hit.sum(1) % 2) == 1
    return out


def keep_inside(V, W, solid, margin=0.03, max_work=3e7, N=None):
    """Verformte Punkte W (Ruhelage V) duerfen den urspruenglichen Koerper (Dreiecke 'solid') nicht verlassen: eine Delle nahe
    einer Kante schob die Haut sonst durch die Nachbarflaeche nach aussen (duenne Wand unter/neben dem Objekt). Punkte, die
    draussen landen, werden auf ihrem Weg bis kurz vor die Oberflaeche zurueckgeholt. -> (W, Anzahl)"""
    D = W - V
    mv = np.nonzero(np.einsum('ij,ij->i', D, D) > 1e-6)[0]
    if N is not None and len(N) == len(V) and len(mv):
        # Ausbeulen entlang der eigenen Flaechennormale bleibt erlaubt (Former von innen durch die Wand gedrueckt)
        dn = np.einsum('ij,ij->i', D[mv], N[mv]) / np.maximum(np.linalg.norm(D[mv], axis=1), 1e-12)
        mv = mv[dn < 0.85]
    if not len(mv) or not len(solid) or len(mv) * len(solid) > max_work:
        return W, 0
    out = ~inside_solid(solid, W[mv])
    if not out.any():
        return W, 0
    ib = mv[out]
    lo, hi = np.zeros(len(ib)), np.ones(len(ib))
    for _it in range(16):
        mid = 0.5 * (lo + hi)
        ins = inside_solid(solid, V[ib] + D[ib] * mid[:, None])
        lo = np.where(ins, mid, lo)
        hi = np.where(ins, hi, mid)
    ln = np.maximum(np.linalg.norm(D[ib], axis=1), 1e-12)
    f = np.maximum(lo - margin / ln, 0.0)
    W = W.copy()
    W[ib] = V[ib] + D[ib] * f[:, None]
    return W, int(len(ib))


def vertex_normals(V, F):
    """Flaechengewichtete Punktnormalen (n,3) des Netzes (nach aussen)."""
    R = _rs()
    if R is not None and len(F):
        return R.vertex_normals(_c64(V), np.ascontiguousarray(F, dtype=np.int64)).reshape(-1, 3)
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.zeros_like(V)
    for c in range(3):
        for j in range(3):
            N[:, c] += np.bincount(F[:, j], weights=fn[:, c], minlength=len(V))
    return _unit(N)


def _trace_py(field, Qf, pl, S, reach, knn=None):
    """Schubverfolgung in numpy: je Punkt Qf (System des Formers) entlang pl bis zur Flaeche "Abstand = S". Gleiche Schritte wie
    hc_rust (TriField.trace): der Schritt richtet sich nach der gemessenen Steigung des Abstands entlang des Strahls (mindestens
    der sichere Schritt S - d), die Nullstelle im gefundenen Abschnitt sucht ein Sekantenverfahren mit Sicherung (Illinois).
    -> Weg je Punkt"""
    n = len(Qf)
    lo_t, t = np.zeros(n), np.zeros(n)
    hi_t, g_hi = np.full(n, np.nan), np.full(n, np.nan)
    dq, _g, vq = field.query(Qf, reach, knn)
    act = vq & (S - dq > 0.0)                            # nur was wirklich innerhalb liegt, wird geschoben
    hi_t[~act] = 0.0
    g_lo = np.where(act, dq - S, 0.0)
    step = np.maximum(S - np.where(act, dq, S), 0.02)
    for _it in range(24):
        ia = np.nonzero(act)[0]
        if not len(ia):
            break
        tn = t[ia] + step[ia]
        dq, _g, vq = field.query(Qf[ia] + tn[:, None] * pl[None], reach, knn)
        ins = vq & (S - dq > 0.0)
        ii, need = ia[ins], S - dq[ins]
        slope = (dq[ins] - (g_lo[ii] + S)) / (tn[ins] - lo_t[ii])
        st = np.where(slope > 0.05, np.minimum(need / np.where(slope > 0.05, slope, 1.0), 4.0 * need), need)
        step[ii] = np.maximum(np.maximum(st, need), 0.02)
        lo_t[ii], g_lo[ii], t[ii] = tn[ins], dq[ins] - S, tn[ins]
        io = ia[~ins]
        hi_t[io] = tn[~ins]
        g_hi[io] = np.where(vq[~ins], dq[~ins] - S, np.nan)
        act[io] = False
    hi_t = np.where(np.isnan(hi_t), t + step, hi_t)
    side = np.zeros(n, dtype=np.int64)
    live = np.ones(n, dtype=bool)
    for _it in range(40):
        live &= (hi_t - lo_t) >= 1e-7
        ia = np.nonzero(live)[0]
        if not len(ia):
            break
        lo, hi, gl, gh = lo_t[ia], hi_t[ia], g_lo[ia], g_hi[ia]
        with np.errstate(invalid='ignore', divide='ignore'):
            sec = np.isfinite(gh) & (gh - gl > 0.0)
            x = np.where(sec, (lo * gh - hi * gl) / np.where(sec, gh - gl, 1.0), 0.5 * (lo + hi))
        x = np.where((x > lo) & (x < hi), x, 0.5 * (lo + hi))
        dq, _g, vq = field.query(Qf[ia] + x[:, None] * pl[None], reach, knn)
        ins = vq & (dq < S)
        a_ = ia[ins]
        lo_t[a_], g_lo[a_] = x[ins], dq[ins] - S
        hv = (side[a_] == -1) & np.isfinite(g_hi[a_])
        g_hi[a_[hv]] *= 0.5
        side[a_] = -1
        o = vq & ~ins
        b_ = ia[o]
        hi_t[b_], g_hi[b_] = x[o], dq[o] - S
        fin = g_hi[b_] < 1e-9
        live[b_[fin]] = False
        b2 = b_[~fin]
        hv = side[b2] == 1
        g_lo[b2[hv]] *= 0.5
        side[b2] = 1
        c_ = ia[~vq]
        hi_t[c_], g_hi[c_], side[c_] = x[~vq], np.nan, 0
    return hi_t


def displace(V, field, pos, R, S, k, Wn=None, length=0.0, h=1.0, corr=0, knn=None, N=None, push=None, info=None):
    """Ruhepunkte V (Welt) vom Former (Feld im eigenen System, Lage pos/R) wegdruecken. Mit Wn (siehe neighbors) wird die
    Verschiebung geglaettet. -> (neue Punkte, groesste Verschiebung)
    info (dict, optional) bekommt 'dmin' = kleinster Abstand eines Punktes zum Former (inf, wenn keiner in Reichweite ist).
    Mit dem Rust-Modul laeuft alles in einem Zug auf allen Kernen (hc_rust.displace, gleiche Rechnung wie _displace_py)."""
    rs = _rs()
    if (rs is not None and hasattr(rs, 'displace') and getattr(field, 'rt', None) is not None and field.count and len(V)
            and not corr and PUSH_FULL and not USE_HEIGHT):
        csr, n_it, ok = None, 0, True
        if Wn is not None and length > 0:
            if _csr_ok(Wn, len(V)):
                csr, n_it = (Wn.indptr, Wn.indices, Wn.data), smooth_rounds(length, h)
            else:
                ok = False
        if ok:
            reach = reach_of(S, k)
            Rm = np.asarray(R, dtype=np.float64).reshape(3, 3)
            W, moved, dmin = rs.displace(_c64(V), field.rt, [float(x) for x in np.asarray(pos, dtype=np.float64)],
                                   [[float(x) for x in row] for row in Rm], float(S), float(k), float(reach),
                                   float(reach + field.depth + 2.0 * field.spacing),
                                   _c64(N) if (N is not None and len(N) == len(V)) else None,
                                   None if push is None else [float(x) for x in np.asarray(push, dtype=np.float64)], csr, n_it, 0.6)
            if info is not None:
                info['dmin'] = float(dmin)
            return W.reshape(-1, 3), float(moved)
    return _displace_py(V, field, pos, R, S, k, Wn, length, h, corr, knn, N, push, info)


def _displace_py(V, field, pos, R, S, k, Wn=None, length=0.0, h=1.0, corr=0, knn=None, N=None, push=None, info=None):
    """displace in numpy (Rueckfall ohne Rust, Vergleich in den Tests; auch fuer corr > 0)."""
    out = V.copy()
    if info is not None:
        info['dmin'] = float('inf')
    if not field.count or not len(V):
        return out, 0.0
    R = np.asarray(R, dtype=np.float64)
    pos = np.asarray(pos, dtype=np.float64)
    reach = reach_of(S, k)
    Q = (V - pos) @ R                                   # Welt -> System des Formers (R^T * (v - pos))
    near = np.all((Q >= field.lo - reach) & (Q <= field.hi + reach), axis=1)
    if not near.any():
        return out, 0.0
    Qn = Q[near]
    d, g, valid = field.query(Qn, reach, knn)
    if not valid.any():
        return out, 0.0
    valid &= d <= reach                                 # jenseits der Reichweite bleibt alles exakt, wie es ist
    if not valid.any():
        return out, 0.0
    if info is not None:
        info['dmin'] = float(d[valid].min())
    cut = float(softplus(np.asarray([S - reach]), k)[0])        # dort ist der Rest praktisch null: abziehen -> stetig bis 0
    m = np.maximum(softplus(S - d[valid], k) - cut, 0.0)
    idx = np.nonzero(near)[0][valid]
    gw = g[valid] @ R.T                                 # Richtung "weg vom Former" in Weltkoordinaten
    if N is not None and len(N) == len(V):
        # Flaechen, hinter denen der Former im Material steckt (Boden unter der Delle, Rueckwand vor dem Durchstossen): die
        # weiche Zone wuerde sie schon vorher nach AUSSEN beulen (duenne Haut neben dem Objekt). Dort wirkt nur noch die echte
        # Durchdringung (max(0, S - d)) - die Flaeche bewegt sich erst, wenn der Former sie wirklich erreicht.
        c = np.einsum('ij,ij->i', gw, N[idx])
        w = np.clip(c / 0.5, 0.0, 1.0)
        m = (1.0 - w) * m + w * np.maximum(S - d[valid], 0.0)
        if push is not None:
            # Former weiter hineingeschoben als sein halbes Mass: der naechste Weg aus dem Former fuehrt fuer die Flaeche, durch
            # die er eingedrungen ist, wieder nach HINTEN - sie spraenge als duenne Wand nach aussen. Punkte im Former, deren
            # Flaeche dem Schub entgegen zeigt, werden deshalb in SCHUBRICHTUNG bis zur vorderen Former-Flaeche geschoben; solange
            # der naechste Weg ohnehin nach vorn zeigt (flacher Abdruck), bleibt es beim bisherigen Weg (stetig ueberblendet).
            pw = np.asarray(push, dtype=np.float64)
            pl0 = pw @ R
            ext = float(np.abs(pl0) @ (field.hi - field.lo))            # Ausdehnung des Formers in Schubrichtung
            dl = max(0.15 * ext, 1e-6)
            # Eintauchtiefe je Punkt: > 0, wenn die Former-Mitte schon tiefer liegt als der Punkt (dann zeigte der naechste Weg
            # nach hinten). Glatt in Raum und Zeit - kein Rauschen wie bei der Richtung des naechsten Punkts.
            sdep = (pos[None] - V[idx]) @ pw
            u = np.clip((sdep + dl) / (2.0 * dl), 0.0, 1.0)
            wp = u * u * (3.0 - 2.0 * u)
            if PUSH_FULL:
                wp = np.ones_like(wp)                    # Stempel: Flaechen, die dem Schub entgegen zeigen, immer in Schubrichtung
            flip = (d[valid] < S) & (wp > 0) & (N[idx] @ pw < -0.2)
            if flip.any():
                pl = pw @ R                              # Schubrichtung im System des Formers
                Qf = Qn[valid][flip]
                nfl = len(Qf)
                fast_trace = field.rt is not None and not USE_HEIGHT
                if fast_trace:
                    # Rust: Kugelverfolgung und Halbierung je Punkt in einem Zug (gleiche Schritte wie unten)
                    hi_t = field.rt.trace(_c64(Qf), [float(x) for x in pl], float(S), float(reach + field.depth + 2.0 * field.spacing))
                elif not USE_HEIGHT:
                    hi_t = _trace_py(field, Qf, pl, S, reach, knn)
                    fast_trace = True                    # fertig - die frueheren Schleifen unten laufen nur noch mit USE_HEIGHT
                lo_t = np.zeros(nfl)                     # noch im Former
                if not fast_trace:
                    hi_t = np.full(nfl, np.nan)          # schon draussen
                t = np.zeros(nfl)
                act = np.ones(nfl, dtype=bool)
                for _it in range(0 if fast_trace else 24):   # Kugelverfolgung (|Gradient| = 1: Schritt S - d ist sicher)
                    if not act.any():
                        break
                    ia = np.nonzero(act)[0]
                    dq, _g, vq = field.query(Qf[ia] + t[ia, None] * pl[None], reach, knn)
                    need = np.where(vq, S - dq, -1.0)
                    out_ = need <= 0.0
                    hi_t[ia[out_]] = t[ia[out_]]
                    act[ia[out_]] = False
                    stay = ia[~out_]
                    lo_t[stay] = t[stay]
                    t[stay] += np.maximum(need[~out_], 0.02)
                if not fast_trace:
                    hi_t = np.where(np.isnan(hi_t), t, hi_t)
                # Tief im Former ist das Vorzeichen des Abstands unsicher (Mittelflaeche) -> Muster im Abdruck. Die vordere
                # Former-Flaeche als Hoehenfeld in Schubrichtung ist dort eindeutig und glatt.
                hf = field.front_height(pl) if USE_HEIGHT else None      # (Versuch: ergab eine Stufe am Rand - aus)
                if hf is not None:
                    e1, e2, itp = hf
                    hq = itp(np.stack([Qf @ e1, Qf @ e2], axis=1))
                    okh = np.isfinite(hq)
                    if okh.any():
                        th = hq - Qf @ pl + S
                        use = okh & (th > 0)
                        lo_t = np.where(use, th, lo_t)
                        hi_t = np.where(use, th, hi_t)
                for _it in range(0 if fast_trace else 14):   # Halbierung auf die Former-Flaeche
                    mid = 0.5 * (lo_t + hi_t)
                    dq, _g, vq = field.query(Qf + mid[:, None] * pl[None], reach, knn)
                    ins = vq & (dq < S)
                    lo_t = np.where(ins, mid, lo_t)
                    hi_t = np.where(ins, hi_t, mid)
                Dg = gw[flip] * m[flip][:, None]
                Dp = pw[None] * hi_t[:, None]
                wf = wp[flip][:, None]
                Dm = (1.0 - wf) * Dg + wf * Dp
                mm = np.linalg.norm(Dm, axis=1)
                gw[flip] = Dm / np.maximum(mm, 1e-12)[:, None]
                m[flip] = mm
    D = np.zeros_like(V)
    D[idx] = gw * m[:, None]                            # Verschiebung in Weltrichtung
    if Wn is not None and length > 0:
        D = smooth(D, Wn, length, h)
        # Das Glaetten laesst Punkte an scharfen Kanten des Formers etwas in ihn eintauchen: der Abdruck wird dort rund statt
        # zackig (gewollt, Standard corr = 0). Mit corr > 0 wird ein Teil zurueckgeholt (genauer, aber wieder unruhiger).
        for _c in range(int(corr)):
            act = np.nonzero(np.einsum('ij,ij->i', D, D) > 1e-12)[0]
            if not len(act):
                break
            Qa = (V[act] + D[act] - pos) @ R
            d2, g2, v2 = field.query(Qa, max(S, 0.0) + 1e-3)
            pen = v2 & (d2 < S - 1e-4)
            if not pen.any():
                break
            D2 = np.zeros_like(V)
            D2[act[pen]] = (g2[pen] * (S - d2[pen])[:, None]) @ R.T
            D = D + smooth(D2, Wn, length, h)
    return V + D, float(np.linalg.norm(D, axis=1).max())
