# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zahnriemen und Zahnriemenscheiben rechnen (ohne Tk; manifold3d + numpy).

Der Riemenzahn kommt aus den Normmassen des Profils. Die Luecke der Scheibe entsteht durch ABWAELZEN dieses Zahns (um die
Toleranz vergroessert) auf dem Wirkkreis - wie bei den Zahnraedern (hc.gearcalc.generate). So passt jede Scheibe zu ihrem Riemen.

Masse je Profil: Teilung p, Zahnhoehe h, Riemendicke H, u = Abstand der Wirklinie (Zugstraenge) vom Zahngrund des Riemens.
  Wirkdurchmesser der Scheibe  dw = z * p / pi        Kopfkreis (Aussendurchmesser)  da = dw - 2 u
Quellen der Zahlen: Claude-Context/WISSEN/Mechanik_Generatoren.md
"""
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from .gearcalc import MechError, PI, _num
from .i18n import T

RND = mf.JoinType.Round
# kind 'gt': Kreisbogen-Zahn (r1 Fussrundung, r2 Flanke, r3 Kopf, b Versatz der Flankenmitten); 'htd': Halbkreis-Zahn (R, Breite w am
# Fuss, r Fussrundung); 'trap': Trapez (Kopfbreite tip ODER Fussbreite root, Flankenwinkel ang, Rundung r)
PROFILES = {
    'GT2': dict(name='GT2 (2 mm)', p=2.0, h=0.75, H=1.38, u=0.254, kind='gt', r1=0.15, r2=1.00, r3=0.555, b=0.40),
    'GT3': dict(name='GT2 / GT3 (3 mm)', p=3.0, h=1.14, H=2.40, u=0.381, kind='gt', r1=0.25, r2=1.52, r3=0.85, b=0.61),
    'GT5': dict(name='GT2 / GT3 (5 mm)', p=5.0, h=1.93, H=3.81, u=0.5715, kind='gt', r1=0.41, r2=2.54, r3=1.44, b=1.03),
    'HTD3M': dict(name='HTD 3M', p=3.0, h=1.17, H=2.4, u=0.381, kind='htd', R=0.87, w=1.78, r=0.28),
    'HTD5M': dict(name='HTD 5M', p=5.0, h=2.06, H=3.8, u=0.5715, kind='htd', R=1.49, w=3.05, r=0.43),
    'HTD8M': dict(name='HTD 8M', p=8.0, h=3.36, H=6.0, u=0.6858, kind='htd', R=2.50, w=5.15, r=0.75),
    'T2.5': dict(name='T2,5', p=2.5, h=0.7, H=1.3, u=0.30, kind='trap', tip=1.0, ang=40.0, r=0.2),
    'T5': dict(name='T5', p=5.0, h=1.2, H=2.2, u=0.415, kind='trap', tip=1.8, ang=40.0, r=0.4),
    'T10': dict(name='T10', p=10.0, h=2.5, H=4.5, u=0.93, kind='trap', tip=3.5, ang=40.0, r=0.6),
    'AT5': dict(name='AT5', p=5.0, h=1.2, H=2.7, u=0.615, kind='trap', tip=2.5, ang=50.0, r=0.4),
    'MXL': dict(name='MXL (2,032 mm)', p=2.032, h=0.51, H=1.2, u=0.254, kind='trap', root=1.14, ang=40.0, r=0.13),
    'XL': dict(name='XL (5,08 mm)', p=5.08, h=1.27, H=2.3, u=0.254, kind='trap', root=2.57, ang=50.0, r=0.38),
    'L': dict(name='L (9,525 mm)', p=9.525, h=1.91, H=3.5, u=0.381, kind='trap', root=4.65, ang=40.0, r=0.51),
}
ORDER = ['GT2', 'GT3', 'GT5', 'HTD3M', 'HTD5M', 'HTD8M', 'T2.5', 'T5', 'T10', 'AT5', 'MXL', 'XL', 'L']


def root_width(pr):
    """Breite des Riemenzahns am Zahngrund (ohne Fussrundung)"""
    if pr['kind'] == 'gt':
        return 2.0 * (pr['r2'] - pr['b'])
    if pr['kind'] == 'htd':
        return pr['w']
    if 'root' in pr:
        return pr['root']
    return pr['tip'] + 2.0 * pr['h'] * math.tan(math.radians(pr['ang'] / 2.0))


def belt_tooth(pr, seg=10):
    """Ein Riemenzahn: Zahngrund des Riemens y = 0, Zahn nach unten bis y = -h, mittig bei x = 0 (ohne Fussrundung)"""
    h = pr['h']
    if pr['kind'] == 'gt':
        r2, r3, b = pr['r2'], pr['r3'], pr['b']
        yc = -(h - r3)
        lens = mf.CrossSection.circle(r2, 8 * seg).translate((-b, 0.0)) ^ mf.CrossSection.circle(r2, 8 * seg).translate((b, 0.0))
        yt = yc * r2 / (r2 - r3)                                 # Hoehe des Uebergangs Flanke -> Kopfkreis
        cs = (lens ^ mf.CrossSection.square((4.0 * r2, -yt)).translate((-2.0 * r2, yt))) + mf.CrossSection.circle(r3, 4 * seg).translate((0.0, yc))
    elif pr['kind'] == 'htd':
        R, w = pr['R'], pr['w']
        cs = mf.CrossSection.batch_hull([mf.CrossSection.circle(R, 4 * seg).translate((0.0, -(h - R))),
                                         mf.CrossSection.square((w, 0.02)).translate((-w / 2.0, -0.02))])
    else:
        root = root_width(pr)
        tip = root - 2.0 * h * math.tan(math.radians(pr['ang'] / 2.0))
        cs = mf.CrossSection([[(-tip / 2.0, -h), (tip / 2.0, -h), (root / 2.0, 0.0), (-root / 2.0, 0.0)]])
        cs = gc.opening(cs, min(pr['r'], tip * 0.45), 4 * seg)
    return cs ^ mf.CrossSection.square((4.0 * pr['p'], h + 0.001)).translate((-2.0 * pr['p'], -h - 0.001))


def fillet(pr):
    return pr.get('r1', pr.get('r', 0.2))


SEG = {0: 6, 1: 10, 2: 16, 3: 28}       # Kreisteilung der Zahnrundungen je Feinheit
LIFT = 0.02                         # so viel sitzt der Riemen ueber dem Kopfkreis (keine deckungsgleichen Flaechen)


def pulley2d(pr, z, tol, fine):
    """Stirnschnitt der Scheibe: eine LUECKE mittig bei 0 Grad. Die Luecke ist der Riemenzahn, rundum um die Toleranz groesser
    (so sind auch gekaufte Scheiben gebaut: der Riemen ist nachgiebig und laeuft ohne abgewaelzte Luecke ein).
    -> (Umriss, Kopfkreisradius, Wirkkreisradius)"""
    q = gc.QUALITY[fine]
    rp = z * pr['p'] / (2.0 * PI)
    ra = rp - pr['u']
    if ra - pr['h'] - tol < 0.2 * rp:
        raise MechError(T('Zu wenige Zähne für dieses Riemenprofil.'))
    rw = root_width(pr)
    sg_ = SEG[fine]
    tooth = (belt_tooth(pr, sg_) + mf.CrossSection.square((rw, 0.6)).translate((-rw / 2.0, -0.01))).offset(tol, RND, 2.0, 4 * sg_)
    G = [np.asarray(p_, dtype=np.float64) for p_ in tooth.to_polygons()]
    polys = []
    for k in range(z):
        a_ = 2.0 * PI * k / z
        c, s_ = math.cos(a_), math.sin(a_)
        for p_ in G:
            rad, tan = ra + p_[:, 1], p_[:, 0]
            polys.append(np.stack([rad * c - tan * s_, rad * s_ + tan * c], axis=1)[::-1])
    cs = mf.CrossSection.circle(ra, max(q['seg'], 8 * z)) - gc.union2(polys)
    land = 2.0 * PI * ra / z - rw - 2.0 * tol
    if land < 0.25:
        raise MechError(T('Bei dieser Toleranz bleibt zwischen den Lücken der Scheibe kein Steg - Toleranz kleiner oder mehr Zähne wählen.'))
    return gc.opening(cs, min(fillet(pr), 0.35 * land), 4 * sg_).simplify(2e-4), ra, rp


def pulley3d(pr, z, d, fine, flanges=None):
    """Scheibe: Zahnbereich so breit wie der Riemen + 1 mm, Bordscheiben mit 45-Grad-Schraege (ohne Stuetzen druckbar), Nabe,
    Bohrung. -> (Manifold, Hoehe der Riemenmitte, Kopfkreisradius, Wirkkreisradius)"""
    q = gc.QUALITY[fine]
    cs, ra, rp = pulley2d(pr, z, d['tol'], fine)
    w = d['width'] + 1.0
    nf = int(d.get('flanges', 2) if flanges is None else flanges)
    fh, ft = d.get('flange_h', 1.5), d.get('flange_t', 1.0)
    seg = max(q['ring'], 4 * z)
    parts = []
    z0 = 0.0
    if nf >= 1:                                                  # untere Bordscheibe: Scheibe, dann Schraege nach innen
        parts.append(mf.Manifold.revolve(mf.CrossSection([[(0.0, 0.0), (ra + fh, 0.0), (ra + fh, ft), (ra - 0.01, ft + fh + 0.01), (0.0, ft + fh + 0.01)]]), seg))
        z0 = ft + fh
    parts.append(cs.extrude(w).translate((0.0, 0.0, z0)))
    top = z0 + w
    if nf >= 2:
        parts.append(mf.Manifold.revolve(mf.CrossSection([[(0.0, top - 0.01), (ra - 0.01, top - 0.01), (ra + fh, top + fh), (ra + fh, top + fh + ft),
                                                          (0.0, top + fh + ft)]]), seg))
        top += fh + ft
    hd, hh = d.get('hub_d', 0.0), d.get('hub_h', 0.0)
    if hd > 0.01 and hh > 0.01:
        parts.append(mf.Manifold.cylinder(hh + 0.01, hd / 2.0, hd / 2.0, q['seg']).translate((0.0, 0.0, top - 0.01)))
    M = gc.bore_of(gc.union3(parts), d, 'bore', 'flat')
    return M, z0 + w / 2.0, ra, rp


# ---------------------------------------------------------------- Lauf des Riemens
class Path:
    """Wirklinie des Riemens, gegen den Uhrzeigersinn: Stuecke ('arc', Mitte, Radius, Winkel von, Winkel bis) / ('line', p0, p1)"""

    def __init__(self, segs):
        self.segs = segs
        self.len = [abs(s[4] - s[3]) * s[2] if s[0] == 'arc' else float(np.hypot(*(np.subtract(s[2], s[1])))) for s in segs]
        self.total = float(sum(self.len))

    def at(self, s):
        """-> (Punkt, Laufrichtung) bei der Bogenlaenge s"""
        s = s % self.total
        for seg, ln in zip(self.segs, self.len):
            if s <= ln + 1e-12:
                if seg[0] == 'arc':
                    a = seg[3] + s / seg[2]
                    return np.array([seg[1][0] + seg[2] * math.cos(a), seg[1][1] + seg[2] * math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
                t = np.subtract(seg[2], seg[1]) / ln
                return np.asarray(seg[1], dtype=np.float64) + t * s, t
            s -= ln
        return self.at(0.0)

    def outline(self, off, step):
        """Punkte der um 'off' nach aussen versetzten Linie"""
        pts = []
        for seg, ln in zip(self.segs, self.len):
            n = max(2, int(math.ceil(abs(seg[4] - seg[3]) / math.radians(2.5))) + 1) if seg[0] == 'arc' else 2
            base = sum(self.len[:self.segs.index(seg)])
            for s in np.linspace(0.0, ln, n)[:-1]:
                p, t = self.at(base + s + 1e-12 if s == 0.0 else base + s)
                pts.append((p[0] + t[1] * off, p[1] - t[0] * off))
        return pts


def center_distance(length, r1, r2):
    """Achsabstand zweier Scheiben (Wirkradien r1, r2) fuer die Riemenlaenge - oder None, wenn der Riemen zu kurz ist"""
    def lng(c):
        g = math.asin((r2 - r1) / c)
        return 2.0 * c * math.cos(g) + r1 * (PI - 2.0 * g) + r2 * (PI + 2.0 * g)
    lo = abs(r2 - r1) + 1e-6
    if lng(lo) >= length:
        return None
    hi = length
    for _i in range(80):
        mid = (lo + hi) / 2.0
        if lng(mid) < length:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def path_two(r1, r2, c):
    g = math.asin((r2 - r1) / c)
    tu = PI / 2.0 + g
    c1, c2 = (0.0, 0.0), (c, 0.0)
    pa = (r1 * math.cos(-tu), r1 * math.sin(-tu))
    pb = (c + r2 * math.cos(-tu), r2 * math.sin(-tu))
    pc = (c + r2 * math.cos(tu), r2 * math.sin(tu))
    pd = (r1 * math.cos(tu), r1 * math.sin(tu))
    return Path([('arc', c1, r1, tu, 2.0 * PI - tu), ('line', pa, pb), ('arc', c2, r2, -tu, tu), ('line', pc, pd)]), tu


def belt2d(pr, path, n, step, seg=10):
    """Riemen im Schnitt: Ruecken laengs der Wirklinie, n Zaehne im Abstand der Teilung nach innen"""
    back = pr['H'] - pr['h'] - pr['u']
    band = mf.CrossSection([path.outline(back, step)]) - mf.CrossSection([path.outline(-pr['u'] + LIFT, step)])
    tooth = [np.asarray(p, dtype=np.float64) for p in belt_tooth(pr, seg).to_polygons()]
    polys = []
    for k in range(n):
        p, t = path.at(k * pr['p'])
        nrm = np.array([-t[1], t[0]])                            # nach innen
        o = p + nrm * (pr['u'] - LIFT)
        for q_ in tooth:
            polys.append((o[None, :] + q_[:, :1] * t[None, :] - q_[:, 1:] * nrm[None, :])[::-1])
    return gc.closing(band + gc.union2(polys), fillet(pr), 4 * seg).simplify(2e-4)


# ---------------------------------------------------------------- Riemen / Scheibe / Trieb
def drive(d):
    """d['style'] 'belt' oder 'pulley'. -> dict(parts, notes, facts)"""
    pr = PROFILES[d['profile']]
    fine, p = d['fine'], PROFILES[d['profile']]['p']
    q = gc.QUALITY[fine]
    step = {0: 1.2, 1: 0.8, 2: 0.5, 3: 0.3}[fine] * max(1.0, p / 3.0)
    w = d['width']
    parts, notes, facts = [], [], []
    is_belt = d['style'] == 'belt'
    form = d.get('form', 'round') if is_belt else 'two'
    want_belt = is_belt or bool(d.get('mate'))
    want_pul = (not is_belt) or (form == 'two' and bool(d.get('mate')))
    z1, z2 = int(d['z1']), int(d.get('z2', d['z1']))
    two = form == 'two' and (is_belt or d.get('mate'))
    zb = int(d.get('zb', 0))
    r1, r2 = z1 * p / (2.0 * PI), z2 * p / (2.0 * PI)
    facts.append((T('Teilung'), _num(p, 3) + ' mm'))
    if not two:
        if not is_belt:                                          # eine Scheibe allein
            M, _zm, ra, rp = pulley3d(pr, z1, d, fine)
            parts.append(dict(key='pulley', name=T('Zahnriemenscheibe'), mesh=M, color='#9aa0ab'))
            facts += [(T('Wirk-Ø'), _num(2 * rp) + ' mm'), (T('Außen-Ø'), _num(2 * ra) + ' mm')]
            return dict(parts=parts, notes=notes, facts=facts, ra=ra, rp=rp)
        if form == 'open':
            back = pr['H'] - pr['h']
            polys = [[(-p / 2.0, 0.0), ((zb - 0.5) * p, 0.0), ((zb - 0.5) * p, back), (-p / 2.0, back)]]
            for k in range(zb):
                polys += [np.asarray(q_) + np.array([k * p, 0.0]) for q_ in belt_tooth(pr, SEG[fine]).to_polygons()]
            cs = gc.closing(gc.union2(polys), fillet(pr), 4 * SEG[fine]).translate((-(zb - 1) * p / 2.0, pr['h']))
            parts.append(dict(key='belt', name=T('Zahnriemen'), mesh=cs.extrude(w), color='#2b2f38'))
            facts += [(T('Länge'), _num(zb * p, 1) + ' mm'), (T('Dicke'), _num(pr['H']) + ' mm')]
            return dict(parts=parts, notes=notes, facts=facts)
        rb = zb * p / (2.0 * PI)
        if rb - pr['u'] - pr['h'] < 1.0:
            raise MechError(T('Zu wenige Zähne für einen runden Riemen.'))
        path = Path([('arc', (0.0, 0.0), rb, 0.0, 2.0 * PI)])
        parts.append(dict(key='belt', name=T('Zahnriemen'), mesh=belt2d(pr, path, zb, step, SEG[fine]).extrude(w), color='#2b2f38'))
        facts += [(T('Länge'), _num(zb * p, 1) + ' mm'), (T('Dicke'), _num(pr['H']) + ' mm'), (T('Ø rund gelegt'), _num(2 * (rb + pr['H'] - pr['h'] - pr['u']), 1) + ' mm')]
        return dict(parts=parts, notes=notes, facts=facts)
    # ---- zwei Scheiben mit Riemen
    nf = int(d.get('flanges', 2)) if want_pul else 0
    fh = d.get('flange_h', 1.5) if nf else 0.0
    need = (r1 - pr['u']) + (r2 - pr['u']) + 2.0 * fh + 1.0
    zmin = int(math.ceil((2.0 * need + PI * (r1 + r2)) / p)) + 1
    if zb < zmin:
        notes.append(T('Riemen auf %d Zähne verlängert (kürzer passt er nicht um beide Scheiben).') % zmin)
        zb = zmin
    c = center_distance(zb * p, r1, r2)
    if c is None or c < need:
        raise MechError(T('Der Riemen ist für diese Scheiben zu kurz.'))
    path, tu = path_two(r1, r2, c)
    zmid = 0.0
    if want_pul:
        P1, zmid, ra1, _rp = pulley3d(pr, z1, d, fine)
        P2, _zm, ra2, _rp = pulley3d(pr, z2, dict(d, bore=d.get('bore2', d.get('bore', 0.0)), bore_f=d.get('bore2_f', 'round'), bore_l=d.get('bore2_l', 0.0), bore_r=d.get('bore2_r', 0.0), flat=0.0, hub_d=0.0, hub_h=0.0), fine)
        s2 = path.len[0] + path.len[1]
        dl = math.ceil(s2 / p - 1e-9) * p - s2
        parts.append(dict(key='pulley', name=T('Zahnriemenscheibe'), mesh=P1.rotate((0.0, 0.0, math.degrees(tu))), color='#9aa0ab', flat=P1))
        parts.append(dict(key='pulley2', name=T('Gegenscheibe'), mesh=P2.rotate((0.0, 0.0, math.degrees(-tu + dl / r2))).translate((c, 0.0, 0.0)),
                          color='#c0c4cc', flat=P2))
    if want_belt:
        B = belt2d(pr, path, zb, step, SEG[fine]).extrude(w)
        flatb = B
        parts.insert(0 if is_belt else len(parts), dict(key='belt', name=T('Zahnriemen'), mesh=B.translate((0.0, 0.0, zmid - w / 2.0 if want_pul else 0.0)),
                                                         color='#2b2f38', flat=flatb))
    facts += [(T('Achsabstand'), _num(c) + ' mm'), (T('Riemen'), T('%d Zähne, %s mm lang') % (zb, _num(zb * p, 1))),
              (T('Übersetzung'), '%s : 1' % _num(z2 / float(z1))),
              (T('Außen-Ø der Scheiben'), '%s / %s mm' % (_num(2 * (r1 - pr['u'])), _num(2 * (r2 - pr['u']))))]
    wrap = (PI - 2.0 * math.asin((r2 - r1) / c)) * z1 / (2.0 * PI) if r1 <= r2 else (PI + 2.0 * math.asin((r2 - r1) / c)) * z2 / (2.0 * PI)
    if wrap < 6.0:
        notes.append(T('Nur %s Zähne der kleinen Scheibe greifen - mindestens 6 sollten es sein (größere Scheibe oder größerer Achsabstand).') % _num(wrap, 1))
    return dict(parts=parts, notes=notes, facts=facts, c=c, zb=zb, theta=tu)
