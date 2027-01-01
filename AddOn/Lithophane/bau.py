# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aus den Einstellungen werden Teile (ohne Tk): Platte, Bogen, Lampe, Kugel, Prüfstreifen.

Jede Rechnung liefert die Teile so, wie sie gedruckt werden (oder zusammengesetzt), und getrennt davon 'licht': das fertige Stück für die Licht-Vorschau,
mit dem Licht, das an jeder Ecke durchkommt (linear, 1 = hellste Stelle)."""
import math

import manifold3d as mf
import numpy as np

from hc.gearcalc import MechError
from hc.i18n import T

from . import bild, farbe, formen, halter, optik
from .formen import PI, Rundum
from .halter import gross, prisma

WEISS = '#f4f1e8'
FUSS = '#3d4148'
LUECKE = 6.0                                     # Abstand der Teile auf der Druckplatte
ANZEIGE = 90000                                  # so viele Felder hat die Licht-Vorschau höchstens


# ------------------------------------------------------------------ gemeinsames
def k_weiss(d):
    return optik.white_k(farbe.stapel(d).fils['W']['td'] if d['art'] == 'cmyk' else optik.TD.get(d['white'], d['td']))


def dicke(d, F, lo, AY=None, k=None):
    """Dicke des Weiß an jeder Stelle (mm): lo an der hellsten. AY = Lichtverlust der Farben dort"""
    sp = farbe.span(d)
    s = bild.dunkel(d, F)
    if AY is None:
        return lo + s * sp
    return lo + np.clip((farbe.stapel(d).dunkel(sp) * s - AY) / k, 0.0, sp)


def durch(S, lo, k, A=None):
    """Licht hinter der Dicke S gegen die hellste Stelle -> (.., 3)"""
    t = np.exp(-k * np.maximum(S - lo, -1.0))[..., None]
    return np.broadcast_to(t, t.shape[:-1] + (3,)).copy() if A is None else t * np.exp(-A)


def schein(P, quelle, gleich=0.5):
    """Wie hell die Lampe die Stelle P (.., 3) trifft, 0 .. 1. quelle = (x, y, z0, z1): eine senkrechte Strecke. gleich = Anteil, der durch Streuung überall
    gleich ist"""
    x, y, z0, z1 = quelle
    z = np.clip(P[..., 2], z0, z1)
    D = np.sqrt((P[..., 0] - x) ** 2 + (P[..., 1] - y) ** 2 + (P[..., 2] - z) ** 2)
    f = (float(np.percentile(D, 2)) / np.maximum(D, 1e-6)) ** 1.6
    return gleich + (1.0 - gleich) * np.clip(f, 0.0, 1.0)


def stufe(n, m, ziel=ANZEIGE):
    """Schrittweite, mit der ein Raster für die Anzeige ausgedünnt wird"""
    return max(1, int(math.ceil(math.sqrt(n * m / float(ziel)))))


def duenn(n, s, ring=False):
    """Nummern der Reihen / Spalten, die die Anzeige behält (die letzte immer)"""
    i = np.arange(0, n, s)
    return i if ring or i[-1] == n - 1 else np.append(i, n - 1)


def glatt(S, iz, z):
    """Reihen der glatten Seite: nur etwa alle GLATT mm eine"""
    return duenn(len(iz), max(1, int(formen.GLATT / max(1e-6, (z[iz[-1]] - z[iz[0]]) / max(1, len(iz) - 1)))))


def auslegen(teile):
    """Teile nebeneinander auf die Druckplatte"""
    x, out = 0.0, []
    for gruppe in teile:
        b = [p['mesh'].bounding_box() for p in gruppe]
        x0, z0 = min(q[0] for q in b), min(q[2] for q in b)
        y = (min(q[1] for q in b) + max(q[4] for q in b)) / 2.0
        out += [dict(p, mesh=p['mesh'].translate((x - x0, -y, -z0))) for p in gruppe]
        x += max(q[3] for q in b) - x0 + LUECKE
    return out


def hinweis_dicken(d, lo, notes):
    k = k_weiss(d)
    c = math.exp(k * farbe.span(d))
    if d['art'] != 'cmyk' and c < 3.0:
        notes.append(T('Wenig Kontrast: Die dunkelste Stelle wird nur %s-mal dunkler als die hellste. Mehr Dicke an dunklen Stellen hilft.') % ('%.1f' % c))
    return [(T('Hell zu dunkel'), '1 : %s' % ('%.0f' % c if c >= 10 else '%.1f' % c))]


def quelle_bild(d, paare):
    if not d.get('img'):
        paare.append((T('Bild'), T('Beispielbild, wähle oben dein eigenes')))
    return paare


def weiss_filament(d):
    return farbe.stapel(d).fils['W']['hex'] if d['art'] == 'cmyk' else d['color']


def ergebnis(parts, facts, notes, licht):
    seen = []
    for n in notes:
        if n and n not in seen:
            seen.append(n)
    return dict(parts=parts, facts=facts, notes=seen, licht=licht)


# ------------------------------------------------------------------ Platte
def _hoehenfeld(x, y, S):
    """Platte mit ebener Unterseite (z = 0) und der Dicke S (Reihen y von unten, Spalten x) -> (Ecken, Dreiecke)"""
    m, n = S.shape
    X, Y = np.meshgrid(x, y)
    top = np.stack([X, Y, S], -1).reshape(-1, 3)
    F = [formen.flaeche(np.zeros((m, n, 1)), False, S)]
    i = np.arange(m * n).reshape(m, n)
    rand = np.concatenate([i[0, :-1], i[:-1, -1], i[-1, :0:-1], i[:0:-1, 0]])        # rundum gegen den Uhrzeiger
    nr = len(rand)
    unten = top[rand] * (1.0, 1.0, 0.0)
    a, b = np.arange(nr), (np.arange(nr) + 1) % nr
    o = m * n
    F.append(np.stack([o + a, o + b, rand[b]], 1))
    F.append(np.stack([o + a, rand[b], rand[a]], 1))
    F.append(np.stack([o + b, o + a, np.full(nr, o + nr)], 1))
    mitte = np.array([[(x[0] + x[-1]) / 2.0, (y[0] + y[-1]) / 2.0, 0.0]])
    return np.concatenate([top, unten, mitte]), np.concatenate(F)


def _abstand(P, x, y, recht):
    """Abstand zum Rand (innen positiv) auf dem Raster; weiche Umrisse werden gröber gerechnet und dazwischen gemittelt"""
    if recht:
        X, Y = np.meshgrid(x, y)
        return np.minimum(np.minimum(X - x[0], x[-1] - X), np.minimum(Y - y[0], y[-1] - Y))
    from scipy.ndimage import map_coordinates
    gx, gy = np.linspace(x[0], x[-1], 181), np.linspace(y[0], y[-1], 181)
    D = formen.rand_abstand(P, gx, gy)
    q = np.meshgrid((y - y[0]) / (y[-1] - y[0]) * 180.0, (x - x[0]) / (x[-1] - x[0]) * 180.0, indexing='ij')
    return map_coordinates(D, q, order=1, mode='nearest')


def steht(V, d, et, H, slot, y0, hinten):
    """Ecken der liegenden Platte -> so, wie sie im Fuß steht"""
    V = np.asarray(V, dtype=float)
    Q = np.stack([-V[:, 0], V[:, 2] - et / 2.0, V[:, 1] - y0], 1) if hinten else np.stack([V[:, 0], et / 2.0 - V[:, 2], V[:, 1] - y0], 1)
    a = math.radians(float(d['lean']) if slot else 0.0)
    c, s = math.cos(a), math.sin(a)
    z = Q[:, 2] - slot
    return np.stack([Q[:, 0], Q[:, 1] * c + z * s, -Q[:, 1] * s + z * c + H], 1)


def bewege(M, f):
    return M.warp_batch(lambda V: f(V))


def platte(d):
    cm = d['art'] == 'cmyk'
    recht = d['outline'] == 'rect'
    hold = d['hold']
    W, notes = float(d['width']), []
    fw, ft = float(d['frame_w']), float(d['frame_t'])
    lo = float(d['dmin'])
    k = k_weiss(d)
    st = farbe.stapel(d) if cm else None
    if cm:
        lo = max(lo, farbe.hoehe(d) + 0.1)
    if hold == 'box':                                            # hinter der Blende des Kastens muss ein glatter Rand liegen
        fw = max(fw, 3.0)
    et = max(lo + farbe.span(d), ft if fw > 0 else 0.0)          # Dicke am Rand, der im Fuß steckt
    ft = et if hold == 'box' else max(ft, lo)
    fuss = hold in ('foot', 'led')
    slot = float(d['slot_d']) if fuss else 0.0
    unten = slot + 1.0 if fuss and (not recht or fw < slot + 1.0) else fw
    if d['ratio'] == 'img' and not recht:
        H = round(W * {'heart': 0.92, 'hex': 0.87, 'star': 0.95}.get(d['outline'], 1.0))
    elif d['ratio'] == 'img':
        H = (W - 2.0 * fw) * bild.verhaeltnis(d) + fw + unten
    else:
        H = float(d['height'])
    H = max(15.0, min(400.0, H))
    if min(W - 2 * fw, H - fw - unten) < 8.0:
        raise MechError(T('Rahmen und Nut lassen keinen Platz für das Bild.'))
    hinten = d['face'] == 'in' and not cm
    liegt = d['pose'] == 'lie' or cm or not recht or hold == 'box'
    P = formen.umriss(d['outline'], W, H, float(d['corner']))
    eckig = recht and float(d['corner']) < 0.05
    C = mf.CrossSection([P], mf.FillRule.Positive)
    nx, ny, zelle = formen.raster(W, H, d['fine'])
    x, y = np.linspace(-W / 2, W / 2, nx + 1), np.linspace(-H / 2, H / 2, ny + 1)
    bx, by = W - 2 * fw, H - fw - unten                          # Bildfläche
    my = (unten - fw) / 2.0
    weg = -1.0 if hinten else 1.0
    R = _abstand(P, x, y, eckig)

    def auf(X, Y, pt):
        return bild.felder(d, bx, by, weg * X, Y - my, float(d['im_bg']) / 100.0, punkte=pt)
    X, Y = np.meshgrid(x, y)
    F = auf(X, Y, zelle)
    notes += F['notes']
    karte = A = AY = None
    K, wechsel = [], 0
    if cm:
        def wo(a, b):                                            # nur ins Bild, der Rahmen bleibt weiß
            m = (np.abs(a) <= bx / 2) & (np.abs(b - my) <= by / 2)
            return m if eckig else m & (_abstand(P, a[0], b[:, 0], False) >= fw)
        K, wechsel, karte = farbe.folie(d, C, lambda a, b: auf(a, b, float(d['px']))['rgb'], st, weiss=mf.Manifold(), wo=wo)
        AY = farbe.nachschlagen(karte, st.AY, X, Y)
        A = farbe.nachschlagen(karte, st.A, X, Y)
    S = dicke(d, F, lo, AY, k)

    def raender(S):
        if fw > 0:
            if not liegt:                                        # stehend gedruckt: unter dem oberen Rahmen 45° schräg, sonst hinge er in der Luft
                S = np.maximum(S, np.minimum(ft, ft - (H / 2 - Y - fw)))
            g = np.clip((fw - R) / zelle + 0.5, 0.0, 1.0)        # Kante über ein Feld verteilt: schräge und runde Rahmen laufen glatt
            S = S * (1.0 - g) + ft * g
        if fuss:
            S = np.where(Y + H / 2 <= unten, et, S)
        return S
    S = raender(S)
    if not liegt:
        S = bild.ueberhang(S, y[1] - y[0], float(d['steep']))

    def koerper(ix, iy):
        M = formen.koerper(*_hoehenfeld(x[ix], y[iy], S[np.ix_(iy, ix)]), 'Lithophan')
        if not eckig:
            M = M ^ prisma(C, -1.0, 50.0)
        n = int(d['eyes'])
        if n and not fuss:
            M = M + _oesen(P, W, n, float(d['eye_d']), ft if fw > 0 else max(1.6, lo))
        if hold == 'night' and not liegt:
            N = halter.nachtlicht(d, H)                          # Rücken bei y = 0, Unterkante z = 0 -> liegend: Rücken z = 0
            M = M + bewege(N, lambda V: np.stack([V[:, 0], V[:, 2] - H / 2, -V[:, 1]], 1))
        return M
    M = koerper(np.arange(nx + 1), np.arange(ny + 1))
    if hold == 'night' and liegt:
        notes.append(T('Die Halterung für das Nachtlicht gibt es nur an einer stehend gedruckten, rechteckigen Platte.'))
    weiss = weiss_filament(d)
    name = T('Lithophan')
    if cm:
        V = [(M - farbe.farbkoerper(karte[0], karte[1], karte[2], gross(C, -0.8), st)[1] if len(K) > 1 else M, 'W')] + K[1:]
        gruppe = farbe.teile(d, V)
    else:
        gruppe = [dict(mesh=M, color=weiss, name=name)]
    # ---- Halterung
    fest, licht = [], None
    HF, B = 0.0, None
    if fuss:
        L = halter.Licht(dict(d, src=d['src'] if hold == 'led' else 'none'))
        B, HF = halter.fuss_platte(C.translate((0.0, H / 2)), W, et, d, L if hold == 'led' else None)
        licht = L if hold == 'led' else None
    oben = lambda V: steht(V, d, et, HF, slot, -H / 2, hinten)       # noqa: E731
    K2 = []                                                      # Teile des Lichtkastens
    if hold == 'box':
        K1, D1, mass = halter.lichtkasten(C, et, d)
        K2 = [[dict(mesh=K1, color=FUSS, name=T('Lichtkasten'))], [dict(mesh=D1, color=FUSS, name=T('Rückwand'))]]
        # so steht er da: die Front (z = 0 im Druck) zeigt nach -y, die Rückwand schließt von hinten
        fest.append((bewege(K1, lambda V: np.stack([-V[:, 0], V[:, 2] - mass['lz'] - et / 2, V[:, 1] + H / 2], 1)), FUSS))
        fest.append((bewege(D1, lambda V: np.stack([V[:, 0], mass['tief'] + 1.6 - V[:, 2] - mass['lz'] - et / 2, V[:, 1] + H / 2], 1)), FUSS))
    if B is not None:
        fest.append((B, FUSS))
    # ---- drucken
    if d['layout'] == 'mesh':
        parts = [dict(p, mesh=bewege(p['mesh'], oben)) for p in gruppe]
        parts += [dict(mesh=m, color=c, name=T('Fuß') if len(fest) == 1 else (T('Lichtkasten'), T('Rückwand'))[i]) for i, (m, c) in enumerate(fest)]
    else:
        g = gruppe if liegt else [dict(p, mesh=bewege(p['mesh'], lambda V: steht(V, d, et, 0.0, 0.0, -H / 2, hinten))) for p in gruppe]
        parts = auslegen([g] + K2 + ([[dict(mesh=B, color=FUSS, name=T('Fuß'))]] if B is not None else []))
    # ---- Licht-Vorschau
    s = stufe(nx, ny)
    M2 = koerper(duenn(nx + 1, s), duenn(ny + 1, s))
    m = M2.to_mesh()
    V2, F2 = np.asarray(m.vert_properties, dtype=float)[:, :3], np.asarray(m.tri_verts, dtype=np.int64)
    from scipy.ndimage import map_coordinates
    q = [(V2[:, 1] + H / 2) / H * ny, (V2[:, 0] + W / 2) / W * nx]
    TL = durch(S, lo, k, A)
    G = np.stack([map_coordinates(TL[..., i], q, order=1, mode='nearest') for i in range(3)], 1)
    extra = []
    if hinten:                                                   # glatte Seite vorn: dort hat das Netz keine Ecken fürs Bild, also ein Bogen davor
        iy, ix = duenn(ny + 1, s), duenn(nx + 1, s)
        X2, Y2 = np.meshgrid(x[ix], y[iy])
        q3 = formen.flaeche(np.zeros((len(iy), len(ix), 1)), False)
        q3 = q3[(R[np.ix_(iy, ix)].ravel()[q3] > 0.0).all(1)] if not eckig else q3
        V4 = oben(np.stack([X2, Y2, np.full(X2.shape, -0.05)], -1).reshape(-1, 3))
        extra = [[V4, q3, TL[np.ix_(iy, ix)].reshape(-1, 3)]]
    V3 = oben(V2)
    if licht is not None and licht.art != 'none':
        p = licht.mitte(HF)
        lq = (p[0], p[1], HF + 2.0, HF + 4.0) if licht.art == 'strip' else (p[0], p[1], p[2], p[2] + 1.0)
        gl = 0.55 if licht.art != 'strip' else 0.7
    else:
        lq, gl = (0.0, 90.0, HF + H / 2, HF + H / 2 + 1.0), 0.75
    G *= schein(V3, lq, gl)[:, None]
    extra = [(v, f, g * schein(v, lq, gl)[:, None]) for v, f, g in extra]
    facts = [(T('Bild'), '%s × %s mm' % ('%.1f' % bx, '%.1f' % by))] + hinweis_dicken(d, lo, notes)
    if cm:
        facts.append((T('Filamentwechsel'), T('etwa %d') % wechsel))
        if d['face'] == 'in':
            notes.append(T('Farbige Lithophane liegen beim Drucken, ihre glatte Seite zeigt zum Licht.'))
    if not liegt and H > 90.0 and et < 4.0:
        facts.append((T('Drucken'), T('stehend, mit Rand (Brim)')))
    return ergebnis(parts, quelle_bild(d, facts), notes, dict(haut=[(V3, F2, G)] + extra, fest=fest, weiss=weiss))


def _oesen(P, W, n, loch, t):
    """Ösen auf der Oberkante des Umrisses"""
    r = loch / 2.0 + 2.2
    xs = [0.0] if n == 1 else [-W / 2 * 0.72, W / 2 * 0.72]
    out = []
    for x in xs:
        Q = np.roll(P, -1, 0)
        m = (P[:, 0] > x) != (Q[:, 0] > x)
        y = float(np.max(P[m, 1] + (x - P[m, 0]) * (Q[m, 1] - P[m, 1]) / (Q[m, 0] - P[m, 0])))
        C = (halter.kreis(r, 48) + mf.CrossSection.square((2 * r, r + 3.5)).translate((-r, -r - 3.5))) - halter.kreis(loch / 2.0, 32)
        out.append(prisma(C.translate((x, y + r - 0.6)), 0.0, t))
    return mf.Manifold.batch_boolean(out, mf.OpType.Add)


# ------------------------------------------------------------------ Bogen
def bogen(d):
    cm = d['art'] == 'cmyk'
    L, arc = float(d['width']), math.radians(float(d['arc']))
    R = L / arc
    notes = []
    fw, ft = float(d['frame_w']), float(d['frame_t'])
    lo = float(d['dmin'])
    k = k_weiss(d)
    st = farbe.stapel(d) if cm else None
    et = max(lo + farbe.span(d), ft if fw > 0 else 0.0)
    ft = max(ft, lo)
    fuss = d['hold'] in ('foot', 'led')
    slot = float(d['slot_d']) if fuss else 0.0
    unten = slot + 1.0 if fuss and fw < slot + 1.0 else fw
    H = (L - 2 * fw) * bild.verhaeltnis(d) + fw + unten if d['ratio'] == 'img' else float(d['height'])
    H = max(15.0, min(400.0, H))
    bx, by = L - 2 * fw, H - fw - unten
    if min(bx, by) < 8.0:
        raise MechError(T('Rahmen und Nut lassen keinen Platz für das Bild.'))
    hinten = d['face'] == 'in'
    nx, ny, zelle = formen.raster(L, H, d['fine'])
    u, z = np.linspace(-L / 2, L / 2, nx + 1), np.linspace(0.0, H, ny + 1)
    U, Z = np.meshgrid(u, z)
    my = (unten - fw) / 2.0 + H / 2.0

    def auf(X, Y, pt):
        return bild.felder(d, bx, by, X, Y - my, float(d['im_bg']) / 100.0, punkte=pt)
    F = auf(U, Z, zelle)
    notes += F['notes']
    A = AY = None
    folien, wechsel = [], 0
    if cm:
        C = mf.CrossSection([[(-L / 2 + fw, unten), (L / 2 - fw, unten), (L / 2 - fw, H - fw), (-L / 2 + fw, H - fw)]], mf.FillRule.Positive)
        K, wechsel, karte = farbe.folie(d, gross(C, -0.2), lambda a, b: auf(a, b, float(d['px']))['rgb'], st)
        folien.append(K)
        m = (np.abs(U) <= L / 2 - fw) & (Z >= unten) & (Z <= H - fw)         # nur wo die Folie liegt
        AY, A = farbe.nachschlagen(karte, st.AY, U, Z) * m, farbe.nachschlagen(karte, st.A, U, Z) * m[..., None]
    S = dicke(d, F, lo, AY, k)
    Rd = np.minimum(np.minimum(U + L / 2, L / 2 - U), H - Z)
    if fw > 0:
        S = np.where(Rd < fw, ft, np.maximum(S, np.minimum(ft, ft - (H - Z - fw))))
    S = np.where(Z <= unten, et if fuss else max(ft, lo), S) if unten > 0 else S
    S = bild.ueberhang(S, z[1], float(d['steep']))
    Ra = R + et if hinten else R                                 # glatte Seite innen (Bild außen) oder umgekehrt

    def netz(iu, iz):
        th = u[iu] / R - PI / 2.0
        N = np.stack([np.cos(th), np.sin(th)], 1)
        s = S[np.ix_(iz, iu)]
        zz = np.broadcast_to(z[iz][:, None], s.shape)
        r1 = np.full(s.shape, Ra) if hinten else R + s
        r0 = Ra - s if hinten else np.full(s.shape, R)
        pk = lambda r: np.concatenate([r[..., None] * N[None], zz[..., None]], 2)        # noqa: E731
        a_, i_, g = pk(r1), pk(r0), glatt(s, iz, z)
        return (a_[g], i_, s) if hinten else (a_, i_[g], s)
    A1, I1, s1 = netz(np.arange(nx + 1), np.arange(ny + 1))
    M = formen.koerper(*formen.schale(A1, I1, False, s1, innen=hinten), 'Schirm')
    weiss = weiss_filament(d)
    fest, HF, quelle = [], 0.0, (0.0, -R + min(90.0, 0.9 * R), H * 0.5, H * 0.5 + 1.0)
    fussteil = None
    if fuss:
        tol = float(d['tol'])
        LQ = halter.Licht(dict(d, src=d['src'] if d['hold'] == 'led' else 'none'))
        LQ.y = -R + max(LQ.r + 4.0 + tol, min(0.62 * R, 45.0)) if LQ.art != 'none' else 0.0
        HF = max(float(d['foot_h']), slot + 2.0, LQ.hoehe(d))
        a = np.linspace(-arc / 2 - tol / R, arc / 2 + tol / R, 97) - PI / 2
        rand = np.stack([np.cos(a), np.sin(a)], 1)
        ri = (R - tol) if not hinten else Ra - et - tol
        nut = mf.CrossSection([np.concatenate([rand * (ri + et + 2 * tol), rand[::-1] * ri])], mf.FillRule.Positive)
        C = gross(nut, 3.5 + float(d['base_w']))
        if LQ.art != 'none':
            C = C + halter.kreis(LQ.r + 3.0).translate((LQ.x, LQ.y))
        C = halter.huelle(C)
        B = halter.block(C, 0.0, HF, oben=1.2)
        if LQ.art != 'none':
            B = LQ.einbau(B, HF, C, d, 6.0)
            m = LQ.mitte(HF)
            quelle = (m[0], m[1], HF + 4.0, HF + LQ.saeule) if LQ.art == 'strip' else (m[0], m[1], m[2], m[2] + 1.0)
        B = B - prisma(nut, HF - slot, HF + 50.0)
        fussteil = dict(mesh=B, color=FUSS, name=T('Fuß'))
        fest.append((B, FUSS))
    heb = (0.0, 0.0, HF - slot)
    teil = dict(mesh=M, color=weiss, name=T('Schirm') if cm else T('Lithophan'))
    fol = farbe.teile(d, farbe.zusammen(folien), T('Folie')) if cm else []
    if d['layout'] == 'mesh':
        parts = [dict(teil, mesh=M.translate(heb))] + ([fussteil] if fussteil else [])
        if fol:
            b = mf.Manifold.compose([p['mesh'] for p in parts]).bounding_box()
            parts += [dict(p, mesh=p['mesh'].translate((0.0, b[1] - LUECKE - H, 0.0))) for p in fol]
    else:
        parts = auslegen([[teil]] + ([[fussteil]] if fussteil else []) + ([fol] if fol else []))
    s = stufe(nx, ny)
    iu, iz = duenn(nx + 1, s), duenn(ny + 1, s)
    A2, I2, s2 = netz(iu, iz)
    V2, F2 = formen.schale(A2, I2, False, s2, innen=hinten)
    V2 = V2 + np.array(heb)
    G = durch(S, lo, k, A)[np.ix_(iz, iu)]
    g = G[glatt(s2, iz, z)]
    G = np.concatenate([(g if hinten else G).reshape(-1, 3), (G if hinten else g).reshape(-1, 3)]) * schein(V2, quelle, 0.55)[:, None]
    facts = [(T('Bild'), '%.1f × %.1f mm' % (bx, by)), (T('Radius innen'), '%.1f mm' % R)] + hinweis_dicken(d, lo, notes)
    if cm:
        facts.append((T('Filamentwechsel'), T('etwa %d') % wechsel))
        notes += folienhinweis(d, R)
    return ergebnis(parts, quelle_bild(d, facts), notes, dict(haut=[(V2, F2, G)], fest=fest, weiss=weiss))


def folienhinweis(d, R):
    t = farbe.hoehe(d)
    out = [T('Die Farbfolie liegt flach auf der Druckplatte. Danach innen in den Schirm legen, die bunte Seite nach außen, und mit wenigen Tropfen Kleber am Rand halten.')]
    if t / (2.0 * R) > 0.02:
        out.append(T('Der Bogen ist eng für die Folie: vor dem Einlegen mit dem Föhn leicht anwärmen oder weniger Farbschichten nehmen.'))
    return out


# ------------------------------------------------------------------ Lampe
def _kuppel(a, h, grad=55.0, n=14):
    """Spitzkuppel über dem Radius a ab der Höhe h -> [(Radius, z)], ohne die Spitze, und die Höhe der Spitze"""
    rho = 0.6 * a
    t = np.radians(np.linspace(0.0, grad, n))[1:]
    P = [(a - rho + rho * math.cos(q), h + rho * math.sin(q)) for q in t]
    r, z = P[-1]
    hoch = r / math.tan(math.radians(grad))
    P += [(r * (1 - q), z + hoch * q) for q in np.linspace(0, 1, n)[1:-1]]
    return P, z + hoch


def lampe(d):
    cm = d['art'] == 'cmyk'
    notes = []
    a1, a2, H = float(d['d1']) / 2.0, float(d['d2']) / 2.0, float(d['lamp_h'])
    ecken = int(d['sides'])
    ecken = 0 if ecken < 3 else ecken
    bauch = 0.0 if cm else float(d['belly']) / 100.0
    lo, k = float(d['dmin']), k_weiss(d)
    st = farbe.stapel(d) if cm else None
    hinten = d['face'] == 'in'
    top = d['top']
    deckel = d['lid'] != 'none'
    dreh = d['lid'] == 'twist' and not ecken
    if d['lid'] == 'twist' and ecken:
        notes.append(T('Der Drehverschluss geht nur bei runden Lampen, hier wird der Deckel gesteckt.'))
    smax = lo + farbe.span(d)
    et = max(smax, 1.6, 2.8 if dreh else 0.0)
    stk = float(d['stk'])
    unten = max(float(d['rim']), stk + 1.5 if deckel else 0.0)
    zu = top != 'open'
    dk = max(1.2, min(2.0, lo + 0.4))                            # Wand des Dachs
    oben = 0.0 if zu else min(3.0, max(1.0, float(d['rim_t'])))
    by = H - unten - oben
    if by < 8.0:
        raise MechError(T('Die Lampe ist zu niedrig: Rand und Steckrand lassen keinen Platz für das Bild.'))

    def a_von(z):
        t = np.clip((z - unten) / (H - unten), 0.0, 1.0)
        return a1 + (a2 - a1) * t + bauch * (a1 + a2) * 0.5 * 4.0 * t * (1.0 - t)
    am = (a1 + a2) / 2.0
    rund = float(d['corner'])
    if hinten and ecken:
        rund = max(rund, et + 0.6)
    lang = Rundum(ecken, rund, 8, am + lo).umfang
    nu, nz, zelle = formen.raster(lang, H, d['fine'])
    nu = nu // 4 * 4 + 4
    Q = Rundum(ecken, rund, nu, am)
    z = np.linspace(0.0, H, nz + 1)
    a = a_von(z)
    if a.min() < 6.0:
        raise MechError(T('Die Lampe wird an einer Stelle zu eng.'))
    neig = np.gradient(a, z)
    steil = math.degrees(math.atan(float(neig.max())))
    if zu and top == 'flat':
        steil = math.degrees(math.atan(float(-neig.min())))      # steht beim Drucken auf dem Kopf
    if steil > 50.0:
        notes.append(T('Die Wand hängt beim Drucken bis zu %d° über: weniger Bauch oder kleinere Unterschiede zwischen oben und unten.') % round(steil))
    f = np.minimum(np.sqrt(1.0 + neig ** 2), 2.0)[:, None]       # Dicke senkrecht zur Wand, nicht waagerecht
    U, Z = np.meshgrid(Q.u * lang / Q.umfang, z)
    my = (unten + H - oben) / 2.0

    def auf(X, Y, pt):
        return bild.felder(d, lang, by, X, Y - my, float(d['im_bg']) / 100.0, punkte=pt, ring=True)
    F = auf(U, Z, zelle)
    notes += F['notes']
    A = AY = None
    folien, wechsel = [], 0
    if cm:
        folien, wechsel, AY, A = _lampenfolien(d, st, Q, ecken, rund, a1, a2, unten, H - oben, lang, auf, U, Z, a)
        m = (Z >= unten) & (Z <= H - oben)                       # nur wo die Folie liegt
        AY, A = AY * m, A * m[..., None]
    S = dicke(d, F, lo, AY, k)
    S = np.where(Z <= unten, et, S)
    if oben > 0.0:
        rt = max(1.6, min(et, smax))
        S = np.where(Z >= H - oben, rt, np.maximum(S, np.minimum(rt, rt - (H - oben - Z))))
    else:
        S = np.maximum(S, np.minimum(dk, dk - (H - 0.6 - Z)))
        S[-1] = dk
    if top == 'flat':
        S = bild.ueberhang(S[::-1], z[1], float(d['steep']))[::-1].copy()
        S[-1] = dk
        S[z <= unten] = et
    else:
        S = bild.ueberhang(S, z[1], float(d['steep']))
        if zu:
            S[-1] = dk
    ga = a + et if hinten else a                                 # glatte Seite

    def netz(iu, iz):
        s = S[np.ix_(iz, iu)] * f[iz]
        g = Q.punkte(ga[iz])[:, iu]
        N = Q.N[iu][None]
        zz = np.broadcast_to(z[iz][:, None, None], s.shape + (1,))
        g1 = np.concatenate([g, zz], 2)
        g2 = np.concatenate([g - N * s[..., None] if hinten else g + N * s[..., None], zz], 2)
        g1 = g1[glatt(s, iz, z)]
        ao, ai = (g1, g2) if hinten else (g2, g1)
        spitze = None
        if zu:
            ae, ab = (ga[-1], ga[-1] - S[-1, 0]) if hinten else (a[-1] + S[-1, 0], a[-1])
            voll = lambda r, h: np.concatenate([(Q.punkte(np.array([r]))[:, iu]), np.full((1, len(iu), 1), h)], 2)       # noqa: E731
            if top == 'flat':
                ao = np.concatenate([ao, voll(ae, H + 1.6)])
                spitze = ((0.0, 0.0, H + 1.6), (0.0, 0.0, H))
            else:
                Po, zo = _kuppel(ae, H)
                Pi, zi = _kuppel(ab, H)
                ao = np.concatenate([ao] + [voll(*p) for p in Po])
                ai = np.concatenate([ai] + [voll(*p) for p in Pi])
                spitze = ((0.0, 0.0, zo), (0.0, 0.0, zi))
        return ao, ai, spitze

    def dicken(ao, ai, iz, iu):
        s = S[np.ix_(iz, iu)]
        rest = (ai if hinten else ao).shape[0] - len(iz)
        return np.concatenate([s, np.repeat(s[-1:], rest, 0)]) if rest else s
    alle_u, alle_z = np.arange(nu), np.arange(nz + 1)
    ao, ai, spitze = netz(alle_u, alle_z)
    M = formen.koerper(*formen.schale(ao, ai, True, dicken(ao, ai, alle_z, alle_u), spitze, innen=hinten), 'Schirm')
    innen = ga[0] - et if hinten else a1
    weiss = weiss_filament(d)
    LQ = halter.Licht(d)
    boden, HF = None, 0.0
    if deckel:
        if dreh:
            M = M - halter.nuten(innen, d)
        ring = lambda w: mf.CrossSection([(Q.punkte(np.array([ga[0]]))[0] + Q.N * w)], mf.FillRule.Positive)      # noqa: E731
        aussen, drin = (ring(0.0), ring(-et)) if hinten else (ring(et), ring(0.0))
        B, HF = halter.sockel(aussen, drin, dict(d, joint='twist' if dreh else 'plug'), LQ, innen if dreh else None)
        boden = dict(mesh=B, color=FUSS, name=T('Deckel'))
        frei = innen * (1.0 if not ecken else 1.0) - float(d['tol']) - 2.0
        if LQ.r > frei and not LQ.sockel and LQ.art != 'none':
            notes.append(T('Die Lichtquelle ist breiter als der Platz im Deckel (%s mm): größerer Durchmesser unten oder kleinere Lichtquelle.') % ('%.1f' % (2 * frei)))
        if LQ.art == 'strip' and LQ.saeule > H - 5.0:
            notes.append(T('Die Säule für den LED-Streifen ist höher als die Lampe.'))
    heb = (0.0, 0.0, HF)
    teil = dict(mesh=M, color=weiss, name=T('Schirm'))
    fol = farbe.teile(d, farbe.zusammen(folien), T('Folie')) if cm else []
    if d['layout'] == 'mesh':
        parts = [dict(teil, mesh=M.translate(heb))] + ([boden] if boden else [])
        if fol:
            b = mf.Manifold.compose([p['mesh'] for p in parts]).bounding_box()
            fy = max(p['mesh'].bounding_box()[4] for p in fol)
            parts += [dict(p, mesh=p['mesh'].translate((0.0, b[1] - LUECKE - fy, 0.0))) for p in fol]
    else:
        g = dict(teil, mesh=M.rotate((180.0, 0.0, 0.0))) if top == 'flat' else teil
        parts = auslegen([[g]] + ([[boden]] if boden else []) + ([fol] if fol else []))
    # ---- Licht-Vorschau
    s = stufe(nu, nz)
    iu, iz = duenn(nu, s, True), duenn(nz + 1, s)
    ao, ai, spitze = netz(iu, iz)
    V2, F2 = formen.schale(ao, ai, True, dicken(ao, ai, iz, iu), spitze, innen=hinten)
    V2 = V2 + np.array(heb)
    TL = durch(S, lo, k, A)
    g = TL[np.ix_(iz, iu)]
    dach = float(np.exp(-k * max(0.0, dk - lo)))
    gi = g[glatt(S, iz, z)]
    teil_ = [np.concatenate([w, np.full((q.shape[0] - len(w), len(iu), 3), dach)]).reshape(-1, 3) for q, w in ((ao, gi if hinten else g), (ai, g if hinten else gi))]
    G = np.concatenate(teil_ + ([np.full((2, 3), dach)] if spitze is not None else []))
    if LQ.art == 'strip':
        quelle = (0.0, 0.0, HF + 4.0, HF + LQ.saeule)
    elif LQ.art == 'none':
        quelle = (0.0, 0.0, HF + H * 0.3, HF + H * 0.7)
    else:
        m = LQ.mitte(HF)
        quelle = (0.0, 0.0, m[2], m[2] + (0.0 if LQ.art != 'puck' else H * 0.35))
    G *= schein(V2, quelle, 0.6)[:, None]
    facts = [(T('Bildfläche rundum'), '%.0f × %.0f mm' % (lang, by))] + hinweis_dicken(d, lo, notes)
    if boden:
        facts.append((T('Platz für Licht'), T('Ø %s mm') % ('%.1f' % (2 * (innen - float(d['tol']) - 2.0)))))
    if cm:
        facts.append((T('Filamentwechsel'), T('etwa %d') % wechsel))
        notes += folienhinweis(d, 1e9 if ecken else min(a1, a2))
    return ergebnis(parts, quelle_bild(d, facts), notes, dict(haut=[(V2, F2, G)], fest=[(boden['mesh'], FUSS)] if boden else [], weiss=weiss))


def _lampenfolien(d, st, Q, ecken, rund, a1, a2, z0, z1, lang, auf, U, Z, a):
    """Abgewickelte Farbfolien im Schirm: rund eine (Zylinder: Rechteck, Kegel: Ringstück), eckig eine je Seite -> (Folien, Wechsel, AY, A auf dem Raster)"""
    px, luft = float(d['px']), 0.3
    ab, at = a1, float(a[-1])
    hz = z1 - z0
    AY, A = np.zeros(U.shape), np.zeros(U.shape + (3,))
    listen, wechsel = [], 0
    if ecken:
        seite = lang / ecken
        tan = math.tan(PI / ecken)
        schraeg = math.hypot(hz, at - ab)
        for i in range(ecken):
            b0, b1 = (ab - farbe.hoehe(d)) * tan - luft, (at - farbe.hoehe(d)) * tan - luft
            C = mf.CrossSection([[(-b0, 0.0), (b0, 0.0), (b1, schraeg), (-b1, schraeg)]], mf.FillRule.Positive)
            mitte = i * seite

            def f(X, Y, mitte=mitte):
                t = Y / schraeg
                h = (b0 + (b1 - b0) * t) + luft
                return auf(mitte + X / h * seite / 2.0, z0 + t * hz, px)['rgb']
            K, w, karte = farbe.folie(d, C, f, st)
            wechsel = max(wechsel, w)
            listen.append((K, C))
            V = np.mod(U - mitte + lang / 2.0, lang) - lang / 2.0
            m = np.abs(V) <= seite / 2.0 + 1e-6
            t = np.clip((Z - z0) / hz, 0.0, 1.0)
            h = (b0 + (b1 - b0) * t) + luft
            x, y = V / (seite / 2.0) * h, t * schraeg
            AY[m], A[m] = farbe.nachschlagen(karte, st.AY, x[m], y[m]), farbe.nachschlagen(karte, st.A, x[m], y[m])
        x, out = 0.0, []
        for K, C in listen:
            b = C.bounds()
            out.append([(M.translate((x - b[0], 0.0, 0.0)), r) for M, r in K])
            x += b[2] - b[0] + 4.0
        return out, wechsel, AY, A
    if abs(at - ab) < 0.02:                                      # Zylinder: Rechteck
        b = PI * ab - luft
        C = mf.CrossSection([[(-b, 0.0), (b, 0.0), (b, hz), (-b, hz)]], mf.FillRule.Positive)
        hin = lambda X, Y: (X / (2 * PI * ab) * lang, z0 + Y)         # noqa: E731
        her = lambda u, z: (u / lang * 2 * PI * ab, z - z0)           # noqa: E731
    else:                                                        # Kegel: Ringstück. Spitze im Ursprung
        sl = math.hypot(hz, at - ab)
        weite = abs(ab - at) / sl                                # Radius je Mantellänge
        r0, r1 = ab / weite, at / weite                          # Mantellängen unten und oben
        phi = PI * weite - luft / max(ab, at) * weite
        t = np.linspace(-phi, phi, 181)
        auf_ = 1.0 if at > ab else -1.0                          # weitet sich nach oben: die Spitze liegt unten
        P = lambda r, t: np.stack([r * np.sin(t), auf_ * r * np.cos(t)], -1)        # noqa: E731
        C = mf.CrossSection([np.concatenate([P(r0, t), P(r1, t[::-1])])], mf.FillRule.EvenOdd)

        def hin(X, Y):
            r, t = np.hypot(X, Y), np.arctan2(X, auf_ * Y)
            return t / (PI * weite) * lang / 2.0, z0 + np.clip((r - r0) / (r1 - r0), 0.0, 1.0) * hz

        def her(u, z):
            q = P(r0 + np.clip((z - z0) / hz, 0.0, 1.0) * (r1 - r0), u / (lang / 2.0) * PI * weite)
            return q[..., 0], q[..., 1]
    K, wechsel, karte = farbe.folie(d, C, lambda X, Y: auf(*hin(X, Y), px)['rgb'], st)
    x, y = her(U, Z)
    return [K], wechsel, farbe.nachschlagen(karte, st.AY, x, y), farbe.nachschlagen(karte, st.A, x, y)


# ------------------------------------------------------------------ Kugel
def kugel(d):
    cm = d['art'] == 'cmyk'
    notes = []
    R = float(d['ball_d']) / 2.0                                 # innen
    lo, k = float(d['dmin']), k_weiss(d)
    st = farbe.stapel(d) if cm else None
    ro = R * float(d['hole']) / 100.0
    lat0 = -math.acos(min(0.995, ro / R))
    deckel = d['lid'] != 'none'
    dreh = d['lid'] == 'twist'
    et = max(lo + farbe.span(d), 1.6, 2.8 if dreh else 0.0)
    stk = float(d['stk'])
    nz, nu, zelle = formen.raster(R * (PI / 2 - lat0), 2 * PI * R, d['fine'])
    nu = nu // 4 * 4 + 4
    lat_max = PI / 2 - min(0.06, max(0.02, 0.012 * nu / (2 * PI * R)))
    lat = np.linspace(lat0, lat_max, nz + 1)
    lon = np.arange(nu) / nu * 2 * PI
    LO, LA = np.meshgrid(np.mod(lon + PI, 2 * PI) - PI, lat)      # 0 = vorn

    def auf(lo_, la_, pt):
        if d['map'] == 'world':
            g = bild.felder(dict(d, im_mode='fill', im_n=1, im_dx=0.0, im_dy=0.0, im_zoom=100.0, im_fade=0.0), 360.0, 180.0, np.degrees(lo_), np.degrees(la_), 1.0, punkte=pt / R * 57.3)
            return g if abs(bild.verhaeltnis(d) - 0.5) < 0.02 else _welt(d, lo_, la_, pt / R)
        n = max(1, int(d['im_n']))                               # Fotos: eines vorn oder mehrere rundum, jedes von seiner Mitte aus gemessen (Winkel bleiben heil)
        w = 2 * PI / n
        q = np.mod(lo_ + w / 2, w) - w / 2
        c = np.cos(la_) * np.cos(q)
        th = np.arccos(np.clip(c, -1.0, 1.0))
        s = np.where(th > 1e-6, th / np.maximum(np.sin(th), 1e-6), 1.0) * R
        X, Y = s * np.cos(la_) * np.sin(q), s * np.sin(la_)
        b = R * min(w, 0.95 * PI)
        h = R * min(0.95 * PI, PI)
        g = bild.felder(dict(d, im_n=1, im_mode='fit' if d['im_mode'] != 'fill' else 'fill'), b, h if d['im_mode'] != 'fill' else b, X, Y, float(d['im_bg']) / 100.0, punkte=pt)
        weg = th > 0.97 * PI
        g['g'] = np.where(weg, float(d['im_bg']) / 100.0, g['g'])
        return g
    F = auf(LO, LA, zelle)
    notes += F['notes']
    A = AY = None
    folien, wechsel = [], 0
    if cm:
        n = int(d['gores'])
        AY, A = np.zeros(LO.shape), np.zeros(LO.shape + (3,))
        Rf = R - farbe.hoehe(d)
        oben, tief = R * (PI / 2) * 0.985, R * (lat0 + (stk + 1.0) / R if deckel else lat0 + 0.02)
        y = np.linspace(tief, oben, 90)
        x0 = 0.0
        for i in range(n):
            b = np.maximum(PI * Rf * np.cos(y / R) / n - 0.15, 0.25)
            C = mf.CrossSection([np.concatenate([np.stack([b, y], 1), np.stack([-b, y], 1)[::-1]])], mf.FillRule.Positive)
            mitte = i * 2 * PI / n

            def f(X, Y, mitte=mitte):
                la_ = np.clip(Y / R, -PI / 2, PI / 2)
                return auf(np.mod(mitte + np.clip(X / (Rf * np.maximum(np.cos(la_), 0.02)), -PI / n, PI / n) + PI, 2 * PI) - PI, la_, float(d['px']))['rgb']
            K, w, karte = farbe.folie(d, C, f, st)
            wechsel = max(wechsel, w)
            q = np.mod(LO - mitte + PI, 2 * PI) - PI
            m = np.abs(q) <= PI / n + 1e-9
            X, Y = q * Rf * np.cos(LA), LA * R
            AY[m], A[m] = farbe.nachschlagen(karte, st.AY, X[m], Y[m]), farbe.nachschlagen(karte, st.A, X[m], Y[m])
            bb = C.bounds()
            folien.append([(M.translate((x0 - bb[0], 0.0, 0.0)), r) for M, r in K])
            x0 += bb[2] - bb[0] + 3.0
        m = (LA * R >= tief) & (LA * R <= oben)
        AY, A = AY * m, A * m[..., None]
        notes.append(T('Die Farbe kommt als %d Folienstreifen, wie bei einem Globus: von innen einkleben, die bunte Seite nach außen. Die Streifen liegen in der Reihenfolge, der erste gehört nach vorn, die nächsten rechts daneben.') % n)
    S = dicke(d, F, lo, AY, k)
    S = np.maximum(S, np.minimum(et, et - R * (LA - lat0)))
    S = np.maximum(S, np.minimum(1.0, 1.0 - (lat_max - LA) * R + 2.0))      # ganz oben etwas Wand: dort schließt der Druck
    S[-1] = float(S[-1].mean())
    S = bild.ueberhang(S, R * (lat[1] - lat[0]), float(d['steep']))
    D = np.stack([np.cos(LA)[..., None] * np.stack([np.sin(LO), -np.cos(LO)], -1)], 0)[0]
    D = np.concatenate([D, np.sin(LA)[..., None]], 2)
    zu = R * math.sin(lat0)

    def netz(iu, iz):
        q = D[np.ix_(iz, iu)]
        s = S[np.ix_(iz, iu)][..., None]
        o = np.array([0.0, 0.0, -zu])
        return q * (R + s) + o, (q * R + o)[glatt(s, iz, lat * R)], s[..., 0], ((0.0, 0.0, R + float(S[-1, 0]) - zu), (0.0, 0.0, R - zu))
    alle_u, alle_z = np.arange(nu), np.arange(nz + 1)
    ao, ai, s, spitze = netz(alle_u, alle_z)
    V, Fk = formen.schale(ao, ai, True, s, spitze)
    M = formen.koerper(V, Fk, 'Kugel')
    weiss = weiss_filament(d)
    LQ = halter.Licht(d)
    boden, HF, hals = None, 0.0, 0.0
    if deckel:
        hals = stk + 0.5
        ring = prisma(halter.kreis(ro + et, 180) - halter.kreis(ro, 180), 0.0, hals + max(1.2, et * 0.8))
        M = M.translate((0.0, 0.0, hals))
        M = M + ring
        if dreh:
            M = M - halter.nuten(ro, d)
        B, HF = halter.sockel(halter.kreis(ro + et), halter.kreis(ro), dict(d, joint='twist' if dreh else 'plug'), LQ, ro if dreh else None)
        boden = dict(mesh=B, color=FUSS, name=T('Deckel'))
        if LQ.r > ro - float(d['tol']) - 2.0 and not LQ.sockel and LQ.art != 'none':
            notes.append(T('Die Lichtquelle ist breiter als der Platz im Deckel (%s mm): größerer Durchmesser unten oder kleinere Lichtquelle.') % ('%.1f' % (2 * (ro - float(d['tol']) - 2.0))))
    if math.degrees(-lat0) > 56.0:
        notes.append(T('Die Kugel hängt unten sehr flach über. Öffnung ab 56 % druckt ohne Stützen, sonst außen Stützen nehmen.'))
    teil = dict(mesh=M, color=weiss, name=T('Kugel'))
    fol = farbe.teile(d, farbe.zusammen(folien), T('Folie')) if cm else []
    if d['layout'] == 'mesh':
        parts = [dict(teil, mesh=M.translate((0.0, 0.0, HF)))] + ([boden] if boden else [])
        if fol:
            b = mf.Manifold.compose([p['mesh'] for p in parts]).bounding_box()
            fy = max(p['mesh'].bounding_box()[4] for p in fol)
            parts += [dict(p, mesh=p['mesh'].translate((0.0, b[1] - LUECKE - fy, 0.0))) for p in fol]
    else:
        parts = auslegen([[teil]] + ([[boden]] if boden else []) + ([fol] if fol else []))
    sch = stufe(nu, nz)
    iu, iz = duenn(nu, sch, True), duenn(nz + 1, sch)
    ao, ai, s, spitze = netz(iu, iz)
    V2, F2 = formen.schale(ao, ai, True, s, spitze)
    V2 = V2 + np.array([0.0, 0.0, HF + hals])
    g = durch(S, lo, k, A)[np.ix_(iz, iu)]
    G = np.concatenate([g.reshape(-1, 3), g[glatt(S, iz, lat * R)].reshape(-1, 3), g[-1, -1:], g[-1, -1:]])
    m = LQ.mitte(HF)
    mitte = HF + hals - zu
    quelle = (0.0, 0.0, mitte, mitte + 1.0) if LQ.art in ('none', 'e14', 'e27') else (0.0, 0.0, HF + 4.0, HF + LQ.saeule) if LQ.art == 'strip' else (0.0, 0.0, m[2], m[2] + 1.0)
    G *= schein(V2, quelle, 0.65)[:, None]
    fest, hals_ = [(boden['mesh'], FUSS)] if boden else [], None
    if deckel:
        m = prisma(halter.kreis(ro + et, 120) - halter.kreis(ro, 120), HF, HF + hals + 1.0).to_mesh()
        v = np.asarray(m.vert_properties, dtype=float)[:, :3]
        hals_ = (v, np.asarray(m.tri_verts, dtype=np.int64), np.full((len(v), 3), 0.8 * math.exp(-k * (et - lo))))
    haut = [(V2, F2, G)] + ([hals_] if hals_ else [])
    facts = [(T('Öffnung unten'), T('Ø %s mm') % ('%.1f' % (2 * ro)))] + hinweis_dicken(d, lo, notes)
    if cm:
        facts.append((T('Filamentwechsel'), T('etwa %d') % wechsel))
    return ergebnis(parts, quelle_bild(d, facts), notes, dict(haut=haut, fest=fest, weiss=weiss))


def _welt(d, lo_, la_, pt):
    """Karte rundum, auch wenn das Bild nicht genau 2 : 1 ist: gestreckt über die ganze Kugel"""
    b = bild.fertig(d)
    x, y = np.mod(lo_ / (2 * PI) + 0.5, 1.0), 0.5 - la_ / PI
    q = lambda A: bild.probe(bild.kleiner(A, 2 * PI / max(pt, 1e-4)), x, y)      # noqa: E731
    return dict(g=q(b['g']), rgb=q(b['rgb']) if d['art'] == 'cmyk' else None, z=None, notes=[])


# ------------------------------------------------------------------ Prüfstreifen
_SEG = {'0': 'abcdef', '1': 'bc', '2': 'abged', '3': 'abgcd', '4': 'fgbc', '5': 'afgcd', '6': 'afgedc', '7': 'abc', '8': 'abcdefg', '9': 'abcdfg'}


def ziffern(text, h, s=0.9):
    """Zahl aus geraden Strichen (wie auf einer Digitaluhr) -> CrossSection, linke untere Ecke bei 0"""
    w = h * 0.55
    R = dict(a=(0, h - s, w, h), g=(0, (h - s) / 2, w, (h + s) / 2), d=(0, 0, w, s), f=(0, h / 2, s, h), b=(w - s, h / 2, w, h), e=(0, 0, s, h / 2), c=(w - s, 0, w, h / 2))
    x, out = 0.0, []
    for c in text:
        if c == '.':
            out.append([(x, 0), (x + s, 0), (x + s, s), (x, s)])
            x += s + 0.8
            continue
        for q in _SEG.get(c, ''):
            x0, y0, x1, y1 = R[q]
            out.append([(x + x0, y0), (x + x1, y0), (x + x1, y1), (x + x0, y1)])
        x += w + 0.9
    return mf.CrossSection(out, mf.FillRule.NonZero), x - 0.9


def streifen(d):
    """Stufen von dünn nach dick, mit Zahlen: hinter eine Lampe halten und ablesen, was das eigene Filament braucht"""
    n, a, t0, t1 = int(d['steps']), float(d['tile']), float(d['dmin']), float(d['dmax'])
    k, notes = k_weiss(d), []
    rand, schrift = 2.0, 5.0
    if d['art'] == 'cmyk':
        return _farbstreifen(d, a)
    ts = np.linspace(t0, max(t1, t0 + 0.2), n)
    B, H = n * a + 2 * rand, a + rand + schrift + 4.0
    et = max(2.0, 0.6 * ts[-1])
    M = halter.quader(0.0, B, 0.0, H, 0.0, et) - halter.quader(rand, B - rand, schrift + 4.0, H - rand, -1.0, 50.0)
    K = [M]
    V, Fk, G = [], [], []
    for i, t in enumerate(ts):
        K.append(halter.quader(rand + i * a - 0.01, rand + (i + 1) * a + 0.01, schrift + 3.99, H - rand + 0.01, 0.0, t))
        C, w = ziffern('%.1f' % t, schrift)
        f = min(1.0, (a - 1.5) / w)
        K.append(prisma(C.scale((f, f)).translate((rand + (i + 0.5) * a - w * f / 2, 2.0)), et - 0.01, et + 0.6))
    M = mf.Manifold.batch_boolean(K, mf.OpType.Add)
    haut = []
    for i, t in enumerate(ts):
        q = halter.quader(rand + i * a, rand + (i + 1) * a, schrift + 4.0, H - rand, 0.0, t).to_mesh()
        v = np.asarray(q.vert_properties, dtype=float)[:, :3]
        V.append(v)
        Fk.append(np.asarray(q.tri_verts, dtype=np.int64) + sum(len(x) for x in V[:-1]))
        G.append(np.full((len(v), 3), math.exp(-k * (t - t0))))
    V = np.concatenate(V)
    haut.append((np.stack([V[:, 0] - B / 2, -V[:, 2], V[:, 1]], 1), np.concatenate(Fk), np.concatenate(G)))
    rahmen = bewege(M - halter.quader(rand + 0.01, B - rand - 0.01, schrift + 4.01, H - rand - 0.01, -1.0, 50.0), lambda V: np.stack([V[:, 0] - B / 2, -V[:, 2], V[:, 1]], 1))
    m = rahmen.to_mesh()
    v = np.asarray(m.vert_properties, dtype=float)[:, :3]
    haut.append((v, np.asarray(m.tri_verts, dtype=np.int64), np.exp(-k * np.maximum(np.where(-v[:, 1] > et + 0.1, 3.0 * et, et) - t0, 0.0))[:, None] * np.ones((1, 3))))
    facts = [(T('Stufen'), ', '.join('%.1f' % t for t in ts) + ' mm')]
    return ergebnis([dict(mesh=M, color=d['color'], name=T('Prüfstreifen'))], facts, notes, dict(haut=haut, fest=[], weiss=d['color']))


def _farbstreifen(d, a):
    """Farbtafel: jede Farbe und jede Mischung zweier Farben in 1 bis n Schichten"""
    st = farbe.stapel(d)
    n = st.n
    reihen = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1)]
    nr = {tuple(c): i for i, c in enumerate(st.combos.tolist())}
    spalten = n + 1
    karte = np.zeros((len(reihen), spalten), dtype=np.int64)
    for i, r in enumerate(reihen):
        for j in range(spalten):
            q = [j * v for v in r]
            while sum(q) > n:                                    # zwei Farben teilen sich die Schichten
                q[int(np.argmax(q))] -= 1
            karte[len(reihen) - 1 - i, j] = nr[tuple(q)]
    fein = 5
    idx = np.repeat(np.repeat(karte, fein, 0), fein, 1)
    B, H = spalten * a, len(reihen) * a
    ex, ey = np.linspace(-B / 2, B / 2, idx.shape[1] + 1), np.linspace(-H / 2, H / 2, idx.shape[0] + 1)
    C = mf.CrossSection.square((B + 4.0, H + 4.0), True)
    K, hohl, wechsel = farbe.farbkoerper(idx, ex, ey, None, st)
    lo = max(float(d['dmin']), farbe.hoehe(d) + 0.1)
    W = prisma(C, 0.0, lo) - hohl
    parts = farbe.teile(d, [(W, 'W')] + [(K[r], r) for r in farbe.ROLLEN if r in K])
    V, F, G = [], [], []
    for i in range(karte.shape[0]):
        for j in range(spalten):
            x0, z0 = -B / 2 + j * a, i * a + 2.0
            V.append([(x0, 0, z0), (x0 + a, 0, z0), (x0 + a, 0, z0 + a), (x0, 0, z0 + a)])
            m = 4 * (len(V) - 1)
            F += [(m, m + 1, m + 2), (m, m + 2, m + 3)]
            G.append(np.repeat(np.exp(-st.A[karte[i, j]])[None], 4, 0))
    R = bewege(prisma(C - mf.CrossSection.square((B, H), True), 0.0, lo), lambda V: np.stack([V[:, 0], -V[:, 2], V[:, 1] + H / 2 + 2.0], 1))
    facts = [(T('Schichten von links nach rechts'), '0 … %d' % n), (T('Reihen von oben'), T('Cyan, Magenta, Gelb, Cyan + Magenta, Cyan + Gelb, Magenta + Gelb')),
             (T('Filamentwechsel'), T('etwa %d') % wechsel)]
    return ergebnis(parts, facts, [], dict(haut=[(np.array(V, dtype=float).reshape(-1, 3), np.array(F, dtype=np.int64), np.concatenate(G))], fest=[(R, parts[0]['color'])], weiss=parts[0]['color']))
