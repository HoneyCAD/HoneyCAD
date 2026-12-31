# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zahnraeder rechnen (ohne Tk; manifold3d + numpy).

Alle Verzahnungen entstehen wie auf der Maschine durch ABWAELZEN: ein Zahn des Werkzeugs (Zahnstange, Riemenzahn, Schnecke,
Tellerrad) wird in vielen Stellungen der gemeinsamen Bewegung vom Rohling abgezogen. Das gibt die echte Evolvente samt
Fussrundung und Unterschnitt und fuer Schneckenrad und Hypoid-Ritzel die genau passende Gegenflanke.

  gear2d / ring2d      Stirnschnitt eines Aussen- / Hohlrads (Zahn bzw. Luecke mittig bei 0 Grad)
  gear3d               gerade, schraeg oder als Pfeilverzahnung (zwei gespiegelte Schraegverzahnungen)
  planetary            Sonne, Planeten, Hohlrad mit Aussenring
  rack                 Zahnstange (+ Ritzel)
  screwgears           Schraubenraeder: zwei Schraegzahnraeder mit gekreuzten Achsen
  worm                 Schnecke (ZA: gerade Flanken im Achsschnitt) + abgewaelztes Schneckenrad
  hypoid               Tellerrad mit Bogenzaehnen (formgeschnitten) + abgewaelztes Ritzel, mit Achsversatz (0 = Spiralkegelrad)

Toleranz: jede Flanke wird um die halbe Toleranz zurueckgesetzt - im Eingriff bleibt je Flanke die Toleranz als Luft.
"""
import math

import manifold3d as mf
import numpy as np

from .i18n import T

PI = math.pi
# seg: Kreisteilung; ds: Waelzschritt je Modul; tw: Grad Verdrehung je Schicht; hob: Waelzstellungen je Zahn (3D);
# eps: Vereinfachung je Modul; ring: Teilung von Drehkoerpern; helix: Grad je Schicht bei Schnecke und Gewinde
QUALITY = {0: dict(seg=32, ds=0.24, tw=9.0, hob=8, eps=0.012, ring=48, helix=20.0),
           1: dict(seg=48, ds=0.15, tw=6.0, hob=12, eps=0.008, ring=72, helix=15.0),
           2: dict(seg=72, ds=0.09, tw=3.5, hob=16, eps=0.004, ring=96, helix=10.0),
           3: dict(seg=120, ds=0.06, tw=2.0, hob=24, eps=0.002, ring=144, helix=6.0)}
RND = mf.JoinType.Round


class MechError(ValueError):
    pass


def _num(v, nd=2):
    return (('%.' + str(nd) + 'f') % v)


# ---------------------------------------------------------------- Hilfen
def union2(polys):
    """Vereinigung vieler (auch ueberlappender) Umrisse -> CrossSection. Erst je acht Nachbarn, dann deren Ergebnisse: Aufeinander folgende
    Stellungen eines Werkzeugs decken sich fast ganz, alle zugleich haetten ein Vielfaches an Schnittpunkten (Schneckenrad 370 -> 90 ms)"""
    P = [[np.asarray(p, dtype=np.float64).tolist()] for p in polys]
    while len(P) > 8:
        P = [[q.tolist() for q in mf.CrossSection([q for x in P[i:i + 8] for q in x], mf.FillRule.Positive).to_polygons()] for i in range(0, len(P), 8)]
    return mf.CrossSection([q for x in P for q in x], mf.FillRule.Positive)


def union3(parts):
    parts = [p for p in parts if p is not None and not p.is_empty()]
    if not parts:
        return mf.Manifold()
    return parts[0] if len(parts) == 1 else mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def rot2(P, ang):
    c, s = math.cos(ang), math.sin(ang)
    P = np.asarray(P, dtype=np.float64)
    return np.stack([c * P[:, 0] - s * P[:, 1], s * P[:, 0] + c * P[:, 1]], axis=1)


def closing(cs, rho, seg=32):
    """einspringende Ecken mit rho ausrunden"""
    return cs.offset(rho, RND, 2.0, seg).offset(-rho, RND, 2.0, seg) if rho > 1e-4 else cs


def opening(cs, rho, seg=32):
    """vorspringende Ecken mit rho abrunden"""
    return cs.offset(-rho, RND, 2.0, seg).offset(rho, RND, 2.0, seg) if rho > 1e-4 else cs


def twist(M, fn):
    """jeden Punkt um den Winkel fn(z) (Bogenmass) um die z-Achse drehen"""
    def f(P):
        P = np.asarray(P, dtype=np.float64)
        a = fn(P[:, 2])
        c, s = np.cos(a), np.sin(a)
        return np.stack([c * P[:, 0] - s * P[:, 1], s * P[:, 0] + c * P[:, 1], P[:, 2]], axis=1)
    return M.warp_batch(f)


# Formen von Bohrungen und Loechern. Die Groesse bedeutet: rund = Durchmesser; Sechskant und Quadrat = Schluesselweite (Abstand
# zweier gegenueberliegender Flaechen); Dreieck = Kantenlaenge; Schlitz = Breite (dazu die Schlitzlaenge ueber alles).
HOLE_FORMS = [('round', 'Rund'), ('hex', 'Sechskant'), ('square', 'Quadrat'), ('tri', 'Dreieck'), ('slot', 'Schlitz')]


def hole2d(size, form='round', length=0.0, rot=0.0, flat=0.0, seg=48):
    """Umriss eines Lochs um den Ursprung (CrossSection) oder None. rot dreht die Form in Grad; flat nur bei rund (D-Welle)."""
    if size <= 0.01:
        return None
    if form == 'hex':
        R = size / math.sqrt(3.0)
        c = mf.CrossSection([[(R * math.cos(PI / 6.0 + k * PI / 3.0), R * math.sin(PI / 6.0 + k * PI / 3.0)) for k in range(6)]])
    elif form == 'square':
        c = mf.CrossSection.square((size, size), True)
    elif form == 'tri':
        R = size / math.sqrt(3.0)
        c = mf.CrossSection([[(R * math.cos(PI / 2.0 + k * 2.0 * PI / 3.0), R * math.sin(PI / 2.0 + k * 2.0 * PI / 3.0)) for k in range(3)]])
    elif form == 'slot':
        e = max(0.0, max(length, size) - size) / 2.0
        c = mf.CrossSection.circle(size / 2.0, seg)
        if e > 1e-6:
            c = mf.CrossSection.batch_hull([c.translate((-e, 0.0)), c.translate((e, 0.0))])
    else:
        c = mf.CrossSection.circle(size / 2.0, seg)
        if flat > 0.01:
            c = c ^ mf.CrossSection.square((size + 1.0, size + 1.0)).translate((size / 2.0 - flat - size - 1.0, -(size + 1.0) / 2.0))
    return c.rotate(rot) if abs(rot) > 1e-9 else c


def hole_extent(size, form='round', length=0.0):
    """Durchmesser des Kreises, der das Loch gerade umschliesst (fuer Wandstaerken ringsum)"""
    if size <= 0.01:
        return 0.0
    if form in ('hex', 'tri'):
        return 2.0 * size / math.sqrt(3.0)
    if form == 'square':
        return size * math.sqrt(2.0)
    if form == 'slot':
        return max(length, size)
    return size


def hole_args(d, key, flat_key=None):
    """Einstellungen eines Lochs: key = Groesse, key_f = Form, key_l = Schlitzlaenge, key_r = Drehung -> (Groesse, Form, Laenge, Drehung, Abflachung)"""
    form = d.get(key + '_f', 'round')
    return (float(d.get(key, 0.0) or 0.0), form, float(d.get(key + '_l', 0.0) or 0.0), float(d.get(key + '_r', 0.0) or 0.0),
            float(d.get(flat_key, 0.0) or 0.0) if (flat_key and form == 'round') else 0.0)


def bore(M, dia, flat=0.0, seg=48, form='round', length=0.0, rot=0.0):
    """Bohrung durch die z-Achse in der gewaehlten Form; flat > 0 (nur rund): Abflachung (D-Welle), so tief wird der Kreis gekappt"""
    if dia <= 0.01 or M.is_empty():
        return M
    c = hole2d(dia, form, length, rot, flat, seg)
    bb = M.bounding_box()
    return M - c.extrude(bb[5] - bb[2] + 2.0).translate((0.0, 0.0, bb[2] - 1.0))


def bore_of(M, d, key, flat_key=None):
    """Bohrung nach den Einstellungen d[key], d[key + '_f'] ..."""
    size, form, length, rot, flat = hole_args(d, key, flat_key)
    return bore(M, size, flat, 48, form, length, rot)


def frame(ex, ey, ez, o):
    """3x4-Matrix: lokale Achsen ex, ey, ez und Ursprung o"""
    return [[ex[0], ey[0], ez[0], o[0]], [ex[1], ey[1], ez[1], o[1]], [ex[2], ey[2], ez[2], o[2]]]


# ---------------------------------------------------------------- Abwaelzen in der Ebene
def rack_tooth(w0, tan_a, y_bot, y_top, rho, seg=40):
    """Ein Zahn des Werkzeugs (schneidet eine Luecke): Waelzgerade y = 0, Radmitte bei y = -r; w0 = Breite auf der Waelzgeraden."""
    hb, ht = w0 / 2.0 + y_bot * tan_a, w0 / 2.0 + y_top * tan_a
    if hb <= 0.02:
        raise MechError(T('Der Eingriffswinkel ist für diese Zahnhöhe zu groß (die Zahnlücke läuft unten spitz zu).'))
    cs = mf.CrossSection([[(-hb, y_bot), (hb, y_bot), (ht, y_top), (-ht, y_top)]])
    return opening(cs, min(rho, hb * 0.92), seg)


def envelope(tooth, r, x_max, n):
    """Luecke, die der Werkzeugzahn beim Abwaelzen auf dem Waelzkreis r schneidet (Radmitte im Ursprung, Luecke bei +y)."""
    polys = [np.asarray(p, dtype=np.float64) for p in tooth.to_polygons()]
    out = []
    for phi in np.linspace(-x_max / r, x_max / r, n):
        c, s = math.cos(phi), math.sin(phi)
        for p in polys:
            x, y = p[:, 0] - r * phi, p[:, 1] + r
            out.append(np.stack([c * x + s * y, -s * x + c * y], axis=1))
    return union2(out)


def generate(tooth, r, z, blank_r, depth, step, eps, seg, at=0.0):
    """Rad mit z Luecken aus dem Werkzeugzahn: Rohling (Kreis blank_r) minus alle Luecken; 'at' = Winkel (Grad), bei dem eine
    LUECKE mittig liegt. depth = wie tief der Zahn unter den Rohlingsrand reicht."""
    rf = max(blank_r - depth, 0.0)
    b = tooth.bounds()
    xm = math.sqrt(max(blank_r * blank_r - rf * rf, 0.0)) + (b[2] - b[0])
    n = max(9, int(math.ceil(2.0 * xm / step))) | 1
    gap = envelope(tooth, r, xm, n)
    if eps > 0:
        gap = gap.simplify(eps)
    G = [np.asarray(p, dtype=np.float64) for p in gap.to_polygons()]
    polys = []
    for k in range(z):
        a = math.radians(at - 90.0 + 360.0 * k / z)
        polys += [rot2(p, a) for p in G]
    return mf.CrossSection.circle(blank_r, max(seg, 4 * z)) - union2(polys)


def gear2d(z, m_t, m_n, tan_at, w0, ha, hf, fine, rho=None):
    """Aussenrad im Stirnschnitt, ein ZAHN mittig bei 0 Grad. w0 = Lueckenweite am Teilkreis; ha / hf = Kopf- / Fusshoehe (mm)."""
    q = QUALITY[fine]
    r = m_t * z / 2.0
    if r - hf <= 0.15 * r:
        raise MechError(T('Zu wenige Zähne für diesen Modul - der Zahnfuß reicht bis zur Mitte.'))
    tooth = rack_tooth(w0, tan_at, -hf, ha + 0.6 * m_n, 0.38 * m_n if rho is None else rho)
    return generate(tooth, r, z, r + ha, ha + hf, q['ds'] * m_n, q['eps'] * m_n, q['seg'], at=180.0 / z)


def ring2d(z, m_t, m_n, tan_at, w_gap, r_out, fine):
    """Hohlrad im Stirnschnitt, eine LUECKE mittig bei 0 Grad. w_gap = Lueckenweite am Teilkreis. -> (Umriss, Kopfhoehe)"""
    q = QUALITY[fine]
    r = m_t * z / 2.0
    rb = r / math.sqrt(1.0 + tan_at * tan_at)
    ha = min(m_n, 0.95 * (r - rb))                               # Zahnkopf des Hohlrads nie unter den Grundkreis
    cut = gear2d(z, m_t, m_n, tan_at, PI * m_t - w_gap, 1.25 * m_n, ha, fine, rho=0.2 * m_n)     # sein Zahn bei 0 = unsere Luecke
    cs = mf.CrossSection.circle(r_out, max(q['seg'], 4 * z)) - (cut + mf.CrossSection.circle(r - ha, max(q['seg'], 4 * z)))
    return closing(cs, 0.2 * m_n), ha


def gear3d(cs, b, r_t, beta, hand, herring, fine):
    """Stirnschnitt -> Rad der Breite b. beta = Schraegungswinkel (Grad), hand = +1 / -1; herring = Pfeilverzahnung.
    Die Bezugslage (Stirnschnitt unverdreht) liegt in halber Hoehe."""
    if abs(beta) < 1e-6 or not hand:
        return cs.extrude(b)
    q = QUALITY[fine]
    k = math.tan(math.radians(beta)) / r_t * hand                # Drehwinkel je mm Hoehe
    half = b / 2.0
    nh = max(1, int(math.ceil(math.degrees(abs(k) * half) / q['tw'])))
    M = cs.extrude(b, 2 * nh - 1)
    if herring:
        return twist(M, lambda zz: -k * np.abs(zz - half))
    return twist(M, lambda zz: k * (zz - half))


def _helical(m_n, beta, alpha, tol):
    """-> (Stirnmodul, tan Stirneingriffswinkel, Aenderung der Zahndicke im Stirnschnitt durch die Toleranz)"""
    cb = math.cos(math.radians(beta))
    return m_n / cb, math.tan(math.radians(alpha)) / cb, tol / (math.cos(math.radians(alpha)) * cb)


def _undercut(z, tan_at):
    zmin = 2.0 * (1.0 + tan_at * tan_at) / (tan_at * tan_at)     # 2 / sin^2
    return z < zmin - 0.5, int(math.ceil(zmin))


# ---------------------------------------------------------------- Planetengetriebe
def planetary(d):
    zs, zp, N = int(d['z_sun']), int(d['z_planet']), int(d['planets'])
    mn, beta, b, tol, fine = d['module'], d['helix'], d['width'], d['tol'], d['fine']
    mt, tan_at, tol_t = _helical(mn, beta, d['alpha'], tol)
    zr = zs + 2 * zp
    a = mt * (zs + zp) / 2.0
    w0 = PI * mt / 2.0 + tol_t
    notes = []
    sun2 = gear2d(zs, mt, mn, tan_at, w0, mn, 1.25 * mn, fine)
    pl2 = gear2d(zp, mt, mn, tan_at, w0, mn, 1.25 * mn, fine)
    rr = mt * zr / 2.0
    r_out = rr + 1.25 * mn + d['wall']
    ring2, ha_r = ring2d(zr, mt, mn, tan_at, w0, r_out, fine)
    if ha_r < mn - 1e-6:
        notes.append(T('Zahnkopf des Hohlrads auf %s mm gekürzt (sonst läge er unter dem Grundkreis).') % _num(ha_r))
    for z_ in (zs, zp):
        uc, zmin = _undercut(z_, tan_at)
        if uc:
            notes.append(T('Bei %d Zähnen ist der Zahnfuß unterschnitten (schwächer) - ab %d Zähnen oder mit größerem Eingriffswinkel nicht mehr.') % (z_, zmin))
            break
    # Planeten: nur an Vielfachen von 360 / (Sonne + Hohlrad) Grad greifen sie in beide Raeder
    tot = zs + zr
    idx = sorted({int(round(k * tot / float(N))) % tot for k in range(N)})
    if len(idx) < N:
        raise MechError(T('So viele Planeten haben bei diesen Zähnezahlen keinen Platz.'))
    if tot % N:
        notes.append(T('Die Planeten sitzen nicht ganz gleichmäßig: gleichmäßig wird es, wenn (Sonne + Hohlrad = %d Zähne) durch die Zahl der Planeten teilbar ist.') % tot)
    th = [2.0 * PI * i / tot for i in idx]
    gaps = [(th[(i + 1) % N] - th[i]) % (2.0 * PI) for i in range(N)] if N > 1 else [2 * PI]
    if N > 1 and 2.0 * a * math.sin(min(gaps) / 2.0) < 2.0 * (mt * zp / 2.0 + mn) + max(tol, 0.2):
        raise MechError(T('Die Planeten stoßen aneinander - weniger Planeten, kleinere Planeten oder eine größere Sonne wählen.'))
    hs = 1 if d.get('hand', 'r') == 'r' else -1
    her = bool(d.get('herring', True))
    sun = bore_of(gear3d(sun2, b, mt * zs / 2.0, beta, hs, her, fine), d, 'bore_sun', 'flat')
    pl = bore_of(gear3d(pl2, b, mt * zp / 2.0, beta, -hs, her, fine), d, 'bore_planet')
    ring = gear3d(ring2, b, rr, beta, -hs, her, fine).rotate((0.0, 0.0, 180.0 / zr if zp % 2 == 0 else 0.0))
    which = d.get('parts', 'all')
    parts = []
    if which in ('all', 'sun'):
        parts.append(dict(key='sun', name=T('Sonnenrad'), mesh=sun, color='#f2b632'))
    if which in ('all', 'planet'):
        for i, t in enumerate(th if which == 'all' else th[:1]):
            psi = t + PI + PI / zp + t * zs / float(zp)
            P = pl.rotate((0.0, 0.0, math.degrees(psi)))
            if which == 'all':
                P = P.translate((a * math.cos(t), a * math.sin(t), 0.0))
            parts.append(dict(key='planet', name=T('Planetenrad'), mesh=P, color='#3b6fd6'))
    if which in ('all', 'ring'):
        parts.append(dict(key='ring', name=T('Hohlrad'), mesh=ring, color='#9aa0ab'))
    facts = [(T('Hohlrad'), T('%d Zähne') % zr), (T('Achsabstand'), _num(a) + ' mm'), (T('Außen-Ø'), _num(2 * r_out, 1) + ' mm'),
             (T('Übersetzung'), T('%s : 1 (Sonne treibt, Hohlrad fest)') % _num(1.0 + zr / float(zs)))]
    return dict(parts=parts, notes=notes, facts=facts, a=a, zr=zr, r_out=r_out, angles=th)


# ---------------------------------------------------------------- Zahnstange
def rack(d):
    mn, beta, b, tol, fine, n = d['module'], d['helix'], d['width'], d['tol'], d['fine'], int(d['teeth'])
    mt, tan_at, tol_t = _helical(mn, beta, d['alpha'], tol)
    pt = PI * mt
    s = pt / 2.0 - tol_t
    ha, hf, base = mn, 1.25 * mn, d['base']
    polys = [[(-pt / 2.0, -hf - base), ((n - 0.5) * pt, -hf - base), ((n - 0.5) * pt, -hf + 0.01), (-pt / 2.0, -hf + 0.01)]]
    for k in range(n):
        x, hb, ht = k * pt, s / 2.0 + hf * tan_at, s / 2.0 - ha * tan_at
        if ht <= 0.02:
            raise MechError(T('Der Eingriffswinkel ist für diese Zahnhöhe zu groß (die Zähne laufen spitz zu).'))
        polys.append([(x - hb, -hf), (x + hb, -hf), (x + ht, ha), (x - ht, ha)])
    cs = closing(union2(polys), 0.3 * mn)
    cs = (opening(cs, 0.12 * mn) ^ mf.CrossSection.square(((n + 1) * pt, 2 * (hf + base + ha))).translate((-pt / 2.0, -hf - base)))
    hand = (1 if d.get('hand', 'r') == 'r' else -1) if abs(beta) > 1e-6 else 0
    her = bool(d.get('herring', False)) and hand
    kx = math.tan(math.radians(beta)) * hand
    nl = 1 if not her else 2
    R = cs.extrude(b, nl - 1)
    if hand:
        half = b / 2.0

        def sh(P):
            P = np.asarray(P, dtype=np.float64)
            dz = (-np.abs(P[:, 2] - half)) if her else (P[:, 2] - half)
            return np.stack([P[:, 0] + kx * dz, P[:, 1], P[:, 2]], axis=1)
        R = R.warp_batch(sh)
    xc = (n - 1) * pt / 2.0
    R = R.translate((-xc, 0.0, 0.0))
    parts = [dict(key='rack', name=T('Zahnstange'), mesh=R, color='#9aa0ab')]
    facts = [(T('Länge'), _num(n * pt, 1) + ' mm'), (T('Teilung'), _num(pt, 3) + ' mm'), (T('Höhe'), _num(ha + hf + base, 1) + ' mm')]
    notes = []
    if d.get('mate'):
        z = int(d['z_pinion'])
        r = mt * z / 2.0
        g2 = gear2d(z, mt, mn, tan_at, pt / 2.0 + tol_t, mn, 1.25 * mn, fine)
        G = bore_of(gear3d(g2, b, r, beta, hand, her, fine), d, 'bore', 'flat')
        k0 = (n - 1) // 2
        G = G.rotate((0.0, 0.0, -90.0 - 180.0 / z)).translate((k0 * pt - xc, r, 0.0))
        parts.append(dict(key='pinion', name=T('Ritzel'), mesh=G, color='#f2b632'))
        facts.append((T('Achse des Ritzels über der Wälzlinie'), _num(r) + ' mm'))
        facts.append((T('Weg je Umdrehung'), _num(z * pt, 1) + ' mm'))
        uc, zmin = _undercut(z, tan_at)
        if uc:
            notes.append(T('Bei %d Zähnen ist der Zahnfuß unterschnitten (schwächer) - ab %d Zähnen oder mit größerem Eingriffswinkel nicht mehr.') % (z, zmin))
    return dict(parts=parts, notes=notes, facts=facts)


# ---------------------------------------------------------------- Schraubenraeder (gekreuzte Achsen)
def screwgears(d):
    z1, z2, mn, tol, fine = int(d['z1']), int(d['z2']), d['module'], d['tol'], d['fine']
    sig, b1 = d['shaft'], d['helix']
    b2 = sig - b1
    if b1 <= 1.0 or b2 <= 1.0:
        raise MechError(T('Der Schrägungswinkel des ersten Rads muss kleiner sein als der Achswinkel (beide Räder brauchen eine Schräge).'))
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    res = []
    for z, be, w in ((z1, b1, d['width']), (z2, b2, d.get('width2') or d['width'])):
        mt, tan_at, tol_t = _helical(mn, be, d['alpha'], tol)
        g2 = gear2d(z, mt, mn, tan_at, PI * mt / 2.0 + tol_t, mn, 1.25 * mn, fine)
        res.append((gear3d(g2, w, mt * z / 2.0, be, hand, False, fine), mt * z / 2.0, w))
    (G1, r1, w1), (G2, r2, w2) = res
    a = r1 + r2
    G1 = bore_of(G1, d, 'bore', 'flat')
    G2 = bore_of(G2, d, 'bore2')
    parts = [dict(key='gear1', name=T('Rad 1'), mesh=G1, color='#f2b632', flat=G1)]
    if d.get('mate', True):
        P = G2.translate((0.0, 0.0, -w2 / 2.0)).rotate((0.0, 0.0, 180.0 + 180.0 / z2))
        P = P.rotate((-hand * sig, 0.0, 0.0)).translate((a, 0.0, w1 / 2.0))
        parts.append(dict(key='gear2', name=T('Rad 2'), mesh=P, color='#3b6fd6', flat=G2))
    facts = [(T('Achsabstand'), _num(a) + ' mm'), (T('Schrägungswinkel'), '%s° / %s°' % (_num(b1, 1), _num(b2, 1))),
             (T('Übersetzung'), '%s : 1' % _num(z2 / float(z1))), (T('Teilkreis-Ø'), '%s / %s mm' % (_num(2 * r1, 1), _num(2 * r2, 1)))]
    return dict(parts=parts, notes=[T('Schraubenräder berühren sich nur in einem Punkt: für leichte Lasten und Bewegung, nicht für große Kräfte.')],
                facts=facts, a=a)


# ---------------------------------------------------------------- Abwaelzen im Raum: Schnitt fuer Schnitt, dann verbinden
def radial(cs, th):
    """Aussenradius des groessten Umrisses von cs laengs der Strahlen th (Bogenmass, vom Ursprung) -> Feld"""
    polys = cs.to_polygons()
    out = np.zeros(len(th))
    if not polys:
        return out

    def area(p):
        return abs(float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1))))
    A = np.asarray(max(polys, key=area), dtype=np.float64)
    E = np.roll(A, -1, axis=0) - A
    h = (th[-1] - th[0]) / 2.0 + 1e-6
    if h < 3.0:                                                  # nur die Kanten, die in diesem Winkel liegen
        w = np.arctan2(A[:, 1], A[:, 0]) - (th[0] + th[-1]) / 2.0
        w -= 2.0 * PI * np.round(w / (2.0 * PI))
        dw = np.roll(w, -1) - w
        dw -= 2.0 * PI * np.round(dw / (2.0 * PI))
        lo, hi = w + np.minimum(dw, 0.0), w + np.maximum(dw, 0.0)
        near = ((lo <= h) & (hi >= -h)) | (lo + 2.0 * PI <= h) | (hi - 2.0 * PI >= -h)
        A, E = A[near], E[near]
        if not len(A):
            return out
    cae = A[:, 0] * E[:, 1] - A[:, 1] * E[:, 0]
    U = np.stack([np.cos(th), np.sin(th)], axis=1)
    for i0 in range(0, len(th), 512):
        u = U[i0:i0 + 512]
        den = u[:, :1] * E[None, :, 1] - u[:, 1:] * E[None, :, 0]
        cau = A[None, :, 0] * u[:, 1:] - A[None, :, 1] * u[:, :1]
        with np.errstate(divide='ignore', invalid='ignore'):
            sv = cae[None, :] / den
            tv = cau / den
        ok = (np.abs(den) > 1e-12) & (tv >= -1e-9) & (tv <= 1.0 + 1e-9) & (sv > 0.0)
        out[i0:i0 + 512] = np.where(ok, sv, 0.0).max(axis=1)
    return out


def _outline(cs):
    polys = cs.to_polygons()
    if not polys:
        return None

    def area(p):
        return abs(float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1))))
    return np.asarray(max(polys, key=area), dtype=np.float64)


def _ray_hit(P, th):
    """innerster Schnitt des Strahls (Winkel th) mit dem Umriss P - in der Lueckenmitte ist das der Zahngrund, auch wenn ein
    schraeg geschnittener Zahn darueber haengt -> (Kantenindex, Punkt)"""
    E = np.roll(P, -1, axis=0) - P
    u = (math.cos(th), math.sin(th))
    den = u[0] * E[:, 1] - u[1] * E[:, 0]
    with np.errstate(divide='ignore', invalid='ignore'):
        sv = (P[:, 0] * E[:, 1] - P[:, 1] * E[:, 0]) / den
        tv = (P[:, 0] * u[1] - P[:, 1] * u[0]) / den
    ok = (np.abs(den) > 1e-12) & (tv >= -1e-9) & (tv <= 1.0 + 1e-9) & (sv > 0.0)
    sv = np.where(ok, sv, np.inf)
    i = int(np.argmin(sv))
    if not np.isfinite(sv[i]):
        return None, None
    return i, np.array([sv[i] * u[0], sv[i] * u[1]])


def _pitch_curve(P, th_s, z, m, lam=1.0):
    """Der Umriss P (gegen den Uhrzeigersinn) zwischen den Strahlen th_s und th_s + 360/z Grad, auf m Punkte verteilt:
    gleichmaessig nach Bogenlaenge, an Kruemmungen und Ecken dichter. -> (m, 2), der Endpunkt gehoert zur naechsten Teilung"""
    n = len(P)
    i_s, xs = _ray_hit(P, th_s)
    i_e, xe = _ray_hit(P, th_s + 2.0 * PI / z)
    if i_s is None or i_e is None:
        return None
    cnt = (i_e - i_s) % n
    seq = [(i_s + 1 + k) % n for k in range(cnt)]
    Q = np.vstack([xs[None, :], P[seq], xe[None, :]])
    seg = np.diff(Q, axis=0)
    ln = np.linalg.norm(seg, axis=1)
    keep = np.concatenate([[True], ln > 1e-9])
    Q = Q[keep]
    seg = np.diff(Q, axis=0)
    ln = np.linalg.norm(seg, axis=1)
    if len(ln) < 1 or ln.sum() <= 1e-9:
        return None
    d = seg / ln[:, None]
    turn = np.abs(np.arctan2(d[:-1, 0] * d[1:, 1] - d[:-1, 1] * d[1:, 0], (d[:-1] * d[1:]).sum(axis=1))) if len(d) > 1 else np.zeros(0)
    tw = np.zeros(len(ln))
    if len(turn):
        tw[:-1] += turn / 2.0
        tw[1:] += turn / 2.0
    w = ln / ln.sum() + (lam * tw / tw.sum() if tw.sum() > 1e-9 else 0.0)
    cw = np.concatenate([[0.0], np.cumsum(w)])
    cw /= cw[-1]
    t = np.arange(m) / float(m)
    k = np.clip(np.searchsorted(cw, t, side='right') - 1, 0, len(ln) - 1)
    f = (t - cw[k]) / np.maximum(cw[k + 1] - cw[k], 1e-15)
    return Q[k] + seg[k] * f[:, None]


def polar_loft(secs, z, per_pitch):
    """Koerper aus Querschnitten (Hoehe, CrossSection), aufsteigend; jeder Umriss ist ein Zahnrad mit z Zaehnen. Je Schnitt wird
    EINE Zahnteilung (von Lueckenmitte zu Lueckenmitte) laengs ihrer Kontur auf gleich viele Punkte verteilt und z-mal gedreht;
    gleiche Punkte benachbarter Schnitte werden verbunden. Die Lueckenmitte wandert mit der Schraegung der Zaehne mit (aus der
    Verschiebung des Zahnmusters von Schnitt zu Schnitt). So bleiben Flanken Flanken und Kanten laufen glatt durch. -> Manifold"""
    S = len(secs)
    mf_ = 240
    thf = np.arange(z * mf_) * (2.0 * PI / (z * mf_))
    outs, prof = [], []
    for _h, cs in secs:
        P = _outline(cs)
        if P is None:
            raise MechError(T('Die Verzahnung ließ sich nicht aufbauen (ein Querschnitt ist leer).'))
        outs.append(P)
        r = radial(cs, thf[:mf_ * max(1, min(z, 3))]).reshape(-1, mf_).mean(axis=0)
        prof.append(r)
    delta = np.zeros(S)
    mid = S // 2
    for order in (range(mid + 1, S), range(mid - 1, -1, -1)):
        for i in order:
            j = i - 1 if i > mid else i + 1
            c = np.fft.irfft(np.fft.rfft(prof[i] - prof[i].mean()) * np.conj(np.fft.rfft(prof[j] - prof[j].mean())), mf_)
            k = int(np.argmax(c))
            y0, y1, y2 = c[(k - 1) % mf_], c[k], c[(k + 1) % mf_]
            den = y0 - 2.0 * y1 + y2
            kk = k + (0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0)
            if kk > mf_ / 2.0:
                kk -= mf_
            delta[i] = delta[j] + kk * (2.0 * PI / (z * mf_))
    th_ref = float(np.argmin(prof[mid])) * (2.0 * PI / (z * mf_))        # Lueckenmitte im mittleren Schnitt
    N = z * per_pitch
    V = np.zeros((S * N, 3))
    rots = [(math.cos(2.0 * PI * k / z), math.sin(2.0 * PI * k / z)) for k in range(z)]
    for i, (h, _cs) in enumerate(secs):
        C = _pitch_curve(outs[i], th_ref + delta[i], z, per_pitch)
        if C is None:
            raise MechError(T('Die Verzahnung ließ sich nicht aufbauen (ein Querschnitt ist leer).'))
        ring = np.vstack([np.stack([c * C[:, 0] - s * C[:, 1], s * C[:, 0] + c * C[:, 1]], axis=1) for c, s in rots])
        V[i * N:(i + 1) * N, :2] = ring
        V[i * N:(i + 1) * N, 2] = h
    j = np.arange(N)
    j1 = (j + 1) % N
    F = []
    for i in range(S - 1):
        a0, a1 = i * N, (i + 1) * N
        F.append(np.stack([a0 + j, a0 + j1, a1 + j1], axis=1))
        F.append(np.stack([a0 + j, a1 + j1, a1 + j], axis=1))
    top = (S - 1) * N                                            # Stirnflaechen: echte Zerlegung (schraeg geschnittene Zaehne haengen ueber)
    F.append(np.asarray(mf.triangulate([V[:N, :2]]), dtype=np.int64)[:, ::-1])
    F.append(np.asarray(mf.triangulate([V[top:top + N, :2]]), dtype=np.int64) + top)
    M = mf.Manifold(mf.Mesh(vert_properties=V.astype(np.float32), tri_verts=np.concatenate(F).astype(np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise MechError(T('Die Verzahnung ließ sich nicht aufbauen (%s).') % M.status().name)
    return M


def _levels(z0, z1, step):
    n = max(4, int(math.ceil((z1 - z0) / step)))
    n += n % 2                                                   # gerade Zahl von Schritten: ein Schnitt liegt genau in der Mitte
    return np.linspace(z0, z1, n + 1)


# ---------------------------------------------------------------- Schnecke und Schneckenrad
def worm_section(z1, r1, tan_a, s, ra, rf, pz, nf=10, na=6):
    """Stirnschnitt einer ZA-Schnecke (im Achsschnitt gerade Flanken): Gang 0 mittig bei 0 Grad"""
    def om(r):
        return PI * (s - 2.0 * (r - r1) * tan_a) / pz
    if om(ra) <= 0.02 or om(rf) >= PI / z1 - 0.02:
        raise MechError(T('Diese Schnecke geht nicht auf: Gänge zu dicht oder Zahnkopf spitz - Teilkreis größer oder weniger Gänge wählen.'))
    rs = np.linspace(rf, ra, nf)
    pts = []
    for j in range(z1):
        t0 = 2.0 * PI * j / z1
        pts += [(r * math.cos(t0 - om(r)), r * math.sin(t0 - om(r))) for r in rs]
        pts += [(ra * math.cos(t), ra * math.sin(t)) for t in np.linspace(t0 - om(ra), t0 + om(ra), na + 2)[1:-1]]
        pts += [(r * math.cos(t0 + om(r)), r * math.sin(t0 + om(r))) for r in rs[::-1]]
        nr = max(3, int((2.0 * PI / z1 - 2.0 * om(rf)) / math.radians(12.0)) + 2)
        pts += [(rf * math.cos(t), rf * math.sin(t)) for t in np.linspace(t0 + om(rf), t0 + 2.0 * PI / z1 - om(rf), nr)[1:-1]]
    return mf.CrossSection([pts])


def helix_body(cs, length, lead, hand, fine, step=None):
    """Stirnschnitt schraubenfoermig hochziehen: Bezugslage in halber Laenge, Mitte bei z = 0 (step = Grad je Schicht)"""
    turns = length / lead
    nd = max(2, int(math.ceil(turns * 360.0 / (step or QUALITY[fine]['helix']))))
    tw = 360.0 * turns                                           # immer rechtsgaengig hochziehen; links = gespiegelt (der Stirnschnitt
    M = cs.rotate(-tw / 2.0).extrude(length, nd, tw).translate((0.0, 0.0, -length / 2.0))     # ist spiegelgleich): gleiche Netzguete
    return M if hand >= 0 else M.mirror((0.0, 1.0, 0.0))


def worm_cut(h, r1, tan_a, s, ra, rf, pz, hand, rho, n=28):
    """Schnitt EINES Gangs des Werkzeugs (Schnecke) mit der Ebene im Abstand h von ihrer Achse, als Zahn einer Zahnstange:
    x laengs der Schneckenachse, y = r1 - (Abstand von der Achse zum Rad hin). In jeder solchen Ebene ist das Schneckengetriebe
    ein Zahnstangentrieb - genau das nutzt worm(). -> (CrossSection, Mitte x)"""
    e_hi = math.sqrt(ra * ra - h * h)
    e_lo = math.sqrt(max(rf * rf - h * h, 0.0))
    et = np.linspace(e_lo, e_hi, n)
    rho_ = np.sqrt(et * et + h * h)
    t = s - 2.0 * (rho_ - r1) * tan_a
    sh = hand * pz * np.arctan2(h, et) / (2.0 * PI)
    y = r1 - et
    top = y[0] + 0.6 * (ra - r1)
    pts = [(sh[-1] - t[-1] / 2.0, y[-1]), (sh[-1] + t[-1] / 2.0, y[-1])]
    pts += [(sh[i] + t[i] / 2.0, y[i]) for i in range(n - 2, -1, -1)]
    pts += [(sh[0] + t[0] / 2.0, top), (sh[0] - t[0] / 2.0, top)]
    pts += [(sh[i] - t[i] / 2.0, y[i]) for i in range(0, n - 1)]
    return opening(mf.CrossSection([pts]), min(rho, t[-1] * 0.45)), float(sh[-1])


def worm(d):
    m, z1, z2, tol, fine = d['module'], int(d['starts']), int(d['z_wheel']), d['tol'], d['fine']
    d1 = d['d_worm']
    r1, r2 = d1 / 2.0, m * z2 / 2.0
    a = r1 + r2
    pz = PI * m * z1
    gam = math.atan(m * z1 / d1)
    tan_a = math.tan(math.radians(d['alpha']))
    dt = tol / (math.cos(math.radians(d['alpha'])) * math.cos(gam))      # Zahndicke im Achsschnitt je Bauteil
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    ra1, rf1 = r1 + m, r1 - 1.25 * m
    if rf1 < max(1.0, d.get('bore', 0.0) / 2.0 + 1.0):
        raise MechError(T('Der Teilkreis der Schnecke ist für diesen Modul (und die Bohrung) zu klein.'))
    L = d['length']
    which = d.get('parts', 'both')
    q = QUALITY[fine]
    parts, notes = [], []
    place = [[-1.0, 0.0, 0.0, a], [0.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 0.0]]     # Schnecke: Achse laengs y, bei x = a
    throat = bool(d.get('throat', True))
    ra_h, rf_h = r1 + 1.25 * m, r1 - m                           # Werkzeug: laenger im Kopf (Fussspiel), sein Kern formt die Kehle
    b2 = d['width']
    if b2 / 2.0 > 0.96 * ra_h:
        b2 = 2.0 * 0.96 * ra_h
        notes.append(T('Radbreite auf %s mm begrenzt (breiter als die Schnecke dick ist, greift nichts mehr).') % _num(b2, 1))
    if which in ('both', 'worm'):
        cs = worm_section(z1, r1, tan_a, PI * m / 2.0 - dt, ra1, rf1, pz)
        Wm = helix_body(cs, L, pz, hand, fine)
        ch = ra1 - rf1
        barrel = mf.Manifold.revolve(mf.CrossSection([[(0.0, -L / 2.0), (rf1, -L / 2.0), (ra1, -L / 2.0 + ch), (ra1, L / 2.0 - ch),
                                                       (rf1, L / 2.0), (0.0, L / 2.0)]]), q['ring'])
        Wm = bore_of(Wm ^ barrel, d, 'bore', 'flat')
        parts.append(dict(key='worm', name=T('Schnecke'), mesh=Wm.transform(place).translate((0.0, 0.0, b2 / 2.0)), color='#f2b632',
                          flat=Wm.translate((0.0, 0.0, L / 2.0))))
    rb = r2 + m * (1.5 if throat else 1.0)
    if which in ('both', 'wheel'):
        xm = math.sqrt(max(rb * rb - (a - ra_h) ** 2, 0.0)) + PI * m
        n = max(9, int(math.ceil(2.0 * xm / (q['ds'] * m)))) | 1
        secs = []
        for h in _levels(-b2 / 2.0, b2 / 2.0, {0: 1.2, 1: 0.8, 2: 0.5, 3: 0.3}[fine] * max(1.0, m / 1.5)):
            tooth, x0 = worm_cut(float(h), r1, tan_a, PI * m / 2.0 + dt, ra_h, rf_h, pz, hand, 0.2 * m)
            polys = [np.asarray(p_, dtype=np.float64) for p_ in tooth.to_polygons()]
            sweep = []
            for phi in np.linspace((x0 - xm) / r2, (x0 + xm) / r2, n):
                c, s_ = math.cos(phi), math.sin(phi)
                for p_ in polys:
                    x, y = p_[:, 0] - r2 * phi, p_[:, 1] + r2
                    sweep.append(np.stack([-s_ * x + c * y, c * x + s_ * y], axis=1)[::-1])      # Achsen getauscht: x zeigt zur Schnecke
            gap = union2(sweep).simplify(q['eps'] * m)
            G = [np.asarray(p_, dtype=np.float64) for p_ in gap.to_polygons()]
            allg = []
            for k in range(z2):
                allg += [rot2(p_, 2.0 * PI * k / z2) for p_ in G]
            rbl = min(rb, a - math.sqrt(rf_h * rf_h - h * h)) if abs(h) < rf_h else rb
            secs.append((float(h) + b2 / 2.0, mf.CrossSection.circle(rbl, 8 * z2) - union2(allg)))
        Wh = polar_loft(secs, z2, {0: 20, 1: 32, 2: 48, 3: 72}[fine])
        Wh = bore_of(Wh, d, 'bore_wheel')
        parts.append(dict(key='wheel', name=T('Schneckenrad'), mesh=Wh, color='#3b6fd6'))
    if math.degrees(gam) < 6.0:
        notes.append(T('Steigungswinkel %s°: selbsthemmend - das Rad kann die Schnecke nicht antreiben.') % _num(math.degrees(gam), 1))
    facts = [(T('Achsabstand'), _num(a) + ' mm'), (T('Übersetzung'), '%s : 1' % _num(z2 / float(z1))),
             (T('Steigungswinkel'), _num(math.degrees(gam), 1) + '°'), (T('Steigung'), _num(pz) + ' mm'),
             (T('Rad-Ø'), _num(2 * rb, 1) + ' mm')]
    return dict(parts=parts, notes=notes, facts=facts, a=a, gamma=math.degrees(gam), width=b2)


# ---------------------------------------------------------------- Hypoid / Spiralkegelrad
def _hypoid_place(R, zM, cg, sg, psi, hand, E, u):
    """Wo sitzt das Ritzel? Am Waelzpunkt M (Winkel theta auf dem mittleren Teilkreis des Tellerrads) darf die Gleitbewegung nur
    laengs der Zahnlinie laufen. -> (theta, z0 der Ritzelachse, Waelzradius des Ritzels) oder None"""
    sp, cp = math.sin(psi), math.cos(psi)

    def fun(th):
        st, ct = math.sin(th), math.cos(th)
        n = np.array([cg * ct, cg * st, sg])
        g = np.array([sg * ct, sg * st, -cg])
        c = np.array([-st, ct, 0.0])
        tp = -sp * g + hand * cp * c
        va = np.array([-R * st, R * ct + u * zM, -u * (R * st - E)])
        vb = np.array([0.0, -u, 0.0])
        den = float(vb @ tp)
        if abs(den) < 1e-9:
            return None, None
        z0 = -float(va @ tp) / den
        return float((va + z0 * vb) @ n), z0
    best, prev = None, None
    for th in np.linspace(-1.3, 1.3, 521):
        f, z0 = fun(th)
        if f is not None and prev is not None and prev[1] is not None and prev[1] != f and (prev[1] <= 0.0 <= f or f <= 0.0 <= prev[1]):
            lo, hi, flo = prev[0], th, prev[1]
            for _i in range(60):
                mid = (lo + hi) / 2.0
                fm, _z = fun(mid)
                if fm is None:
                    break
                if (flo <= 0.0) == (fm <= 0.0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            th0 = (lo + hi) / 2.0
            _f, z0 = fun(th0)
            if z0 is not None and z0 > zM and (best is None or abs(th0) < abs(best[0])):
                best = (th0, z0)
        prev = (th, f)
    if best is None:
        return None
    th0, z0 = best
    return th0, z0, math.hypot(R * math.sin(th0) - E, zM - z0)


def hypoid(d):
    zp, zg = int(d['z_pinion']), int(d['z_gear'])
    m, b, tol, fine = d['module'], d['width'], d['tol'], d['fine']
    psi = math.radians(d['spiral'])
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    q = QUALITY[fine]
    u = zg / float(zp)
    Gam = math.atan(u)
    sg, cg = math.sin(Gam), math.cos(Gam)
    Ro = m * zg / 2.0
    Ao = Ro / sg
    notes = []
    if b > 0.36 * Ao:
        b = 0.36 * Ao
        notes.append(T('Zahnbreite auf %s mm begrenzt (höchstens gut ein Drittel der Kegellänge).') % _num(b, 1))
    Am, Ai = Ao - b / 2.0, Ao - b
    Rm = Am * sg
    mmn = m * Am / Ao * math.cos(psi)
    ha_g = (0.54 + 0.46 / (u * u)) * mmn                          # kurzer Kopf am Tellerrad, langer am Ritzel (gegen Unterschnitt)
    hf_g = 2.25 * mmn - ha_g
    cl = 0.25 * mmn
    tan_a = math.tan(math.radians(d['alpha']))
    dw = tol / math.cos(math.radians(d['alpha']))
    rc = Am * d.get('cutter', 1.0)                               # Radius der Zahnbogen
    zM = -Am * cg
    Eabs = abs(d.get('offset', 0.0))
    if Eabs > 0.45 * Rm:
        raise MechError(T('Der Achsversatz ist zu groß (höchstens knapp die Hälfte des mittleren Radius).'))
    sol = None
    for E in ((Eabs, -Eabs) if Eabs > 1e-6 else (0.0,)):          # Versatz auf die Seite, auf der das Ritzel groesser wird
        s_ = _hypoid_place(Rm, zM, cg, sg, psi, hand, E, u)
        if s_ is not None and (sol is None or s_[2] > sol[1][2]):
            sol = (E, s_)
    if sol is None:
        raise MechError(T('Für diesen Achsversatz gibt es keine Lage des Ritzels - Versatz kleiner wählen.'))
    E, (th, z0, rp) = sol
    g0, c0, n0 = np.array([sg, 0.0, -cg]), np.array([0.0, 1.0, 0.0]), np.array([cg, 0.0, sg])
    M0 = np.array([Rm, 0.0, zM])
    C = M0 + rc * (-math.sin(psi) * g0 + hand * math.cos(psi) * c0)
    body = d.get('body', 3.0)
    z_bot = (-Ao * cg - hf_g * sg) - body

    def make_gear(ha, hf, w0, e_in, e_out, bore_d, reach=PI):
        """reach: nur die Luecken schneiden, die in diesem Winkel um die x-Achse liegen, auch noch um eine Teilung weitergedreht"""
        def pt(A, h):
            return (A * sg + h * cg, -A * cg + h * sg)
        A1, A2 = Ai - e_in, Ao + e_out
        Fi, Fo, Ri, Ro_ = pt(A1, ha), pt(A2, ha), pt(A1, -hf), pt(A2, -hf)
        rb = max(0.0, bore_d / 2.0)
        zb = min(z_bot, Ro_[1] - 0.5)
        poly = [(rb, zb), (Ro_[0], zb), Ro_, Fo, Fi, Ri, (rb, Ri[1])]
        blank = mf.Manifold.revolve(mf.CrossSection([poly]), max(q['ring'], 3 * zg))
        top = ha + 1.5 * mmn
        prof = rack_tooth(w0, tan_a, -hf, top, 0.25 * mmn).translate((rc, 0.0))
        ringc = mf.Manifold.revolve(prof, 2 * q['ring']).transform(frame(g0, c0, n0, C))
        dg = b / 2.0 + max(e_in, e_out) + 2.0 * mmn
        lc = min(dg * math.tan(psi) * 1.4 + 3.0 * w0 + 2.0, 0.9 * rc * math.cos(psi))
        box = mf.Manifold.cube((2.0 * dg, 2.0 * lc, hf + top + 2.0), True).translate((0.0, 0.0, (top - hf) / 2.0)).transform(frame(g0, c0, n0, M0))
        slot = ringc ^ box
        V = np.asarray(slot.to_mesh64().vert_properties)
        w = np.arctan2(V[:, 1], V[:, 0]) * zg / (2.0 * PI)       # Luecke 0 von - bis, in Teilungen
        j0, j1 = math.ceil(-reach * zg / (2.0 * PI) - w.max() - 1.0), math.floor(reach * zg / (2.0 * PI) - w.min())
        return blank - union3([slot.rotate((0.0, 0.0, 360.0 * j / zg)) for j in (range(zg) if j1 - j0 >= zg else range(j0, j1 + 1))])

    w0 = PI * mmn / 2.0
    which = d.get('parts', 'both')
    parts = []
    lift = -z_bot
    if which in ('both', 'gear'):
        if d.get('bore_gear_f', 'round') == 'round':
            G = make_gear(ha_g, hf_g, w0 + dw, 0.0, 0.0, d.get('bore_gear', 0.0))
        else:                                                    # andere Lochform: voll bauen, dann ausschneiden
            G = bore_of(make_gear(ha_g, hf_g, w0 + dw, 0.0, 0.0, 0.0), d, 'bore_gear')
        parts.append(dict(key='gear', name=T('Tellerrad'), mesh=G.translate((0.0, 0.0, lift)), color='#9aa0ab'))
    x_i, x_o = Ai * sg * math.cos(th) - 0.6 * mmn, Ao * sg * math.cos(th) + 0.6 * mmn
    L2W = [[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, E], [0.0, 1.0, 0.0, z0 + lift]]
    if which in ('both', 'pinion'):
        hf_c = hf_g - cl

        def rb_at(x):                                            # so weit reicht der Zahngrund des Tellerrads hoechstens
            return z0 + math.hypot(x, E) / math.tan(Gam) + hf_c / sg + 0.5 * mmn
        rmax = max(rb_at(x_i), rb_at(x_o))
        e_in = min(Ai * (1.0 - math.cos(th)) + 2.5 * mmn + 0.5, Ai - 1.0)
        e_out = (math.hypot(x_o, abs(E) + rmax) - Ao * sg) / sg + 2.0 * mmn
        Gc = make_gear(ha_g + cl, hf_c, w0 - dw, e_in, e_out, 0.0, math.atan2(rmax + 1.0 + abs(E), x_i))
        near = mf.CrossSection.square((2.0 * rmax + 2.0, 2.0 * rmax + 2.0), True)
        W2L = [[0.0, 1.0, 0.0, -E], [0.0, 0.0, 1.0, -z0], [1.0, 0.0, 0.0, 0.0]]
        K = q['hob']
        tools = []
        for k in range(K):                                       # das Tellerrad in K Stellungen ueber eine Zahnteilung des Ritzels
            php = 2.0 * PI / zp * k / K
            tools.append((Gc.rotate((0.0, 0.0, math.degrees(php / u))).transform(W2L), -math.degrees(php)))
        disc = mf.CrossSection.circle(rmax, 16 * zp)
        secs = []
        for h in _levels(x_i, x_o, {0: 1.4, 1: 1.0, 2: 0.7, 3: 0.45}[fine] * max(1.0, mmn / 1.5)):
            cut = [(t_.slice(float(h)) ^ near).rotate(a_) for t_, a_ in tools]      # (erst im Schnitt begrenzt: im Raum kostete das 200 ms)
            cut = [c_ for c_ in cut if not c_.is_empty()]
            if not cut:
                raise MechError(T('Das Ritzel ließ sich nicht aufbauen (das Tellerrad erreicht es nicht).'))
            one = mf.CrossSection.batch_boolean(cut, mf.OpType.Add) if len(cut) > 1 else cut[0]
            allc = mf.CrossSection.batch_boolean([one.rotate(360.0 * j / zp) for j in range(zp)], mf.OpType.Add)
            secs.append((float(h), (disc - allc).simplify(q['eps'] * mmn)))
        P = polar_loft(secs, zp, {0: 32, 1: 48, 2: 72, 3: 108}[fine])
        ls = d.get('shaft_len', 0.0)
        bb = P.bounding_box()
        r_heel = max(abs(bb[0]), abs(bb[3]), abs(bb[1]), abs(bb[4]))
        if r_heel > rmax - 0.02:
            notes.append(T('Das Ritzel wird vom Tellerrad nicht ganz erfasst - Versatz oder Zahnbreite kleiner wählen.'))
        if ls > 0.01:
            rs = min(d.get('shaft_d', 0.0) / 2.0 or 0.45 * r_heel, 0.8 * r_heel)
            P = P + mf.Manifold.cylinder(ls + 0.5, rs, rs, q['seg']).translate((0.0, 0.0, x_o - 0.5))
        P = bore_of(P, d, 'bore', 'flat')
        flat = P.rotate((180.0, 0.0, 0.0))
        fb = flat.bounding_box()
        parts.append(dict(key='pinion', name=T('Ritzel'), mesh=P.transform(L2W), color='#f2b632', flat=flat.translate((0.0, 0.0, -fb[2]))))
    facts = [(T('Übersetzung'), '%s : 1' % _num(u)), (T('Achsversatz'), _num(abs(E)) + ' mm'),
             (T('Tellerrad-Ø'), _num(2 * (Ro + ha_g * cg), 1) + ' mm'), (T('Ritzelachse über der Unterseite des Tellerrads'), _num(z0 + lift) + ' mm'),
             (T('Wälzradius des Ritzels in Zahnmitte'), _num(rp) + ' mm')]
    if Eabs < 1e-6:
        notes.append(T('Achsversatz 0: das ist ein Spiralkegelrad-Paar (die Achsen schneiden sich).'))
    return dict(parts=parts, notes=notes, facts=facts, E=E, z0=z0 + lift, theta=math.degrees(th), rp=rp, u=u)
