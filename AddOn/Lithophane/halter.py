# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ständer, Deckel, Platz für die Lichtquelle und Weg für das Kabel (ohne Tk). Alle Maße in mm, vorn ist -y, die Unterseite liegt auf z = 0.

Der Deckel einer Lampe: Fußplatte, darauf ein Steckrand, der innen in den Schirm passt. Das Kabel liegt in einer Rinne, die nach oben offen ist: einlegen,
Schirm darauf, fertig. Kein Stecker muss durch ein Loch.

Maße der Lichtquellen (Händlerangaben, Stand 2027-01): LED-Teelichter Ø 37 bis 39 mm; Bambu LED-Lampen-Kit 001 und Nachbauten Ø 59.5 x 8.3 mm; Fassungen mit
Klemmringen brauchen je nach Modell Löcher von 39 bis 43 mm (E27) und rund 28 bis 30 mm (E14). Darum ist jedes Maß frei einstellbar."""
import math

import manifold3d as mf
import numpy as np

SOURCES = [('none', 'Ohne'), ('tea', 'LED-Teelicht'), ('puck', 'LED-Scheibe'), ('strip', 'LED-Streifen'), ('e14', 'Fassung E14'), ('e27', 'Fassung E27')]
SRC_SIZE = {'tea': (39.0, 5.0), 'puck': (59.5, 8.3), 'e14': (29.0, 45.0), 'e27': (40.0, 55.0)}      # (Durchmesser, Tiefe bzw. Höhe des Sockels)
CABLES = [('side', 'Zur Seite'), ('down', 'Nach unten'), ('none', 'Kein Kabel')]
JOINTS = [('plug', 'Stecken'), ('twist', 'Eindrehen')]
FLOOR = 1.6                                      # Boden unter Licht und Kabel
CHAMFER = 0.8
SEG = 96


def kreis(r, n=SEG):
    return mf.CrossSection.circle(float(r), n)


def prisma(C, z0, z1):
    return C.extrude(float(z1 - z0)).translate((0.0, 0.0, float(z0)))


def quader(x0, x1, y0, y1, z0, z1):
    return mf.Manifold.cube((float(x1 - x0), float(y1 - y0), float(z1 - z0))).translate((float(x0), float(y0), float(z0)))


def gross(C, d):
    """Umriss um d nach außen (negativ: nach innen), runde Ecken"""
    return C.offset(float(d), mf.JoinType.Round, 2.0, SEG) if abs(d) > 1e-6 else C


def block(C, z0, z1, oben=CHAMFER, unten=0.0):
    """Gewölbter Umriss C als Körper mit Fasen"""
    T = []
    for dz, z in ((unten, z0), (0.0, z0 + unten), (0.0, z1 - oben), (oben, z1)):
        T.append(prisma(gross(C, -dz), z if z < z1 else z1 - 0.01, z + 0.01 if z < z1 else z1))
    return mf.Manifold.batch_hull(T)


def huelle(C):
    return C.hull()


def drehe(M, grad):
    return M.rotate((0.0, 0.0, float(grad)))


class Licht:
    """Platz für die Lichtquelle, gerechnet um (x, y)"""

    def __init__(self, d, x=0.0, y=0.0):
        self.art, self.x, self.y = d['src'], float(x), float(y)
        self.tol = float(d['tol'])
        self.d, self.h = float(d['src_d']), float(d['src_h'])
        self.sockel = self.art in ('e14', 'e27')
        self.tief = self.h if self.art in ('tea', 'puck') else 0.0           # Mulde von oben
        self.r = {'none': 0.0, 'strip': float(d['col_d']) / 2.0}.get(self.art, self.d / 2.0 + self.tol)
        self.saeule = float(d['col_h']) if self.art == 'strip' else 0.0

    def hoehe(self, d):
        """So hoch muss der Sockel mindestens sein"""
        unten = float(d['cab_h']) if d['cab'] == 'down' and not self.sockel else 0.0
        quer = float(d['cab_h']) if d['cab'] == 'side' else 0.0
        return max(self.h if self.sockel else 0.0, max(self.tief, quer) + FLOOR + unten)

    def mitte(self, H):
        """Punkt, von dem das Licht kommt (für die Vorschau), über der Oberseite H"""
        return np.array([self.x, self.y, H + {'strip': self.saeule * 0.5, 'tea': 22.0, 'puck': 3.0, 'e14': 45.0, 'e27': 60.0}.get(self.art, 10.0)])

    def einbau(self, B, H, umriss, d, rand):
        """Mulde, Säule, Loch und Kabelweg in den Sockel B (Oberseite z = H) arbeiten. umriss = Außenkante, rand = so weit von außen nach innen ist die
        Kabelrinne flach (dort steht der Schirm darüber)"""
        hoch = 400.0
        P = lambda M: M.translate((self.x, self.y, 0.0))         # noqa: E731
        cw, ch, win = float(d['cab_w']), float(d['cab_h']), float(d['cab_a'])
        weit = 2.0 * max(abs(v) for v in umriss.bounds()) + 50.0
        if self.sockel:                                          # hohler Sockel: die Fassung hängt im Loch der Deckplatte
            innen = gross(umriss, -2.4)
            B = B - prisma(innen, -1.0, H - 3.0) - P(mf.Manifold.cylinder(hoch, self.r, self.r, SEG).translate((0, 0, H - 10.0)))
            if d['cab'] != 'none':
                B = B - P(drehe(quader(0.0, weit, -cw / 2, cw / 2, -1.0, ch), win + 90.0))
            return B
        if self.art == 'strip':
            r = self.r
            B = B + P(mf.Manifold.cylinder(self.saeule + 0.5, r, r, SEG).translate((0, 0, H - 0.5)))
            B = B - P(mf.Manifold.cylinder(hoch, r - 1.6, r - 1.6, SEG).translate((0, 0, H)))
            if d['cab'] != 'none':                               # unten ein Fenster: das Kabel kommt aus der Säule
                B = B - P(drehe(quader(0.0, r + 2.0, -cw / 2 - 1.0, cw / 2 + 1.0, H, H + max(8.0, ch + 2.0)), win + 90.0))
                B = B - P(mf.Manifold.cylinder(hoch, 2.5, 2.5, 24).rotate((90.0, 0.0, win)).translate((0, 0, H + self.saeule - 7.0)))
        elif self.tief > 0.0:
            B = B - P(mf.Manifold.cylinder(hoch, self.r, self.r, SEG).translate((0, 0, H - self.tief)))
        if d['cab'] == 'side':
            tief = max(self.tief, ch)
            lang = P(drehe(quader(0.0, weit, -cw / 2, cw / 2, H - ch, hoch), win + 90.0))
            nah = P(drehe(quader(0.0, weit, -cw / 2, cw / 2, H - tief, hoch), win + 90.0)) ^ prisma(gross(umriss, -rand), -1.0, hoch)
            if self.art == 'strip':                              # die Säule darüber bleibt stehen
                deck = P(mf.Manifold.cylinder(hoch, self.r, self.r, SEG).translate((0, 0, H + max(8.0, ch + 2.0))))
                lang, nah = lang - deck, nah - deck
            B = B - lang - nah
        elif d['cab'] == 'down':
            B = B - P(mf.Manifold.cylinder(hoch, max(cw, ch) / 2.0 + 0.3, max(cw, ch) / 2.0 + 0.3, 32).translate((0, 0, -1.0)) ^
                      mf.Manifold.cylinder(H + 1.5, hoch, hoch, 32).translate((0, 0, -1.0)))
            B = B - P(drehe(quader(0.0, weit, -cw / 2, cw / 2, -1.0, ch), win + 90.0))
        return B


def sockel(aussen, innen, d, licht, spann=None):
    """Deckel unter einer Lampe. aussen = Unterkante des Schirms außen, innen = innen (beide CrossSection, gewölbt) -> (Körper, Höhe der Oberseite)"""
    H = max(float(d['base_h']), licht.hoehe(d))
    U = huelle(gross(aussen, float(d['base_w'])))
    if licht.r > 0.0:                                            # Platz für die Lichtquelle, auch wenn der Schirm schmal ist
        U = huelle(U + kreis(licht.r + 2.4).translate((licht.x, licht.y)))
    B = block(U, 0.0, H)
    s, tol, dick = float(d['stk']), float(d['tol']), 2.0
    a = gross(innen, -tol)
    zapfen = mf.Manifold.batch_hull([prisma(a, H - 0.5, H + s - 0.8), prisma(gross(a, -0.6), H + s - 0.05, H + s)])
    zapfen = zapfen - prisma(gross(a, -dick), H - 1.0, H + s + 1.0)
    if d.get('joint') == 'twist' and spann is not None:
        zapfen = zapfen + nasen(spann, d, H)
    B = B + zapfen
    rand = float(d['base_w']) + max(4.0, (aussen.bounds()[2] - innen.bounds()[2]) + tol + dick + 1.0)
    return licht.einbau(B, H, U, d, rand), H


# ------------------------------------------------------------------ Drehverschluss (Bajonett) für runde Schirme
LUG_N, LUG_W, LUG_R, LUG_H = 3, 14.0, 1.3, 2.4          # Zahl, Breite (Grad), Überstand, Höhe der Nasen


def _bogen(r0, r1, a0, a1, z0, z1, n=10):
    a = np.radians(np.linspace(a0, a1, n))
    P = np.concatenate([np.stack([np.cos(a), np.sin(a)], 1) * r1, np.stack([np.cos(a[::-1]), np.sin(a[::-1])], 1) * r0])
    return prisma(mf.CrossSection([P], mf.FillRule.Positive), z0, z1)


def nasen(r, d, H):
    """Nasen am Steckrand (r = Innenradius des Schirms unten), die Oberkante sitzt 1.2 mm unter dem Rand des Zapfens"""
    tol, s = float(d['tol']), float(d['stk'])
    z1 = H + s - 1.0
    return mf.Manifold.batch_boolean([_bogen(r - tol - 1.0, r - tol + LUG_R, 90.0 + 120.0 * i - LUG_W / 2, 90.0 + 120.0 * i + LUG_W / 2, z1 - LUG_H, z1)
                                      for i in range(LUG_N)], mf.OpType.Add)


def nuten(r, d):
    """Was innen aus dem Schirm (Unterkante z = 0) weggeht: gerade hinein, dann 30 Grad zur Seite, am Ende ein kleiner Buckel zum Einrasten"""
    tol, s = float(d['tol']), float(d['stk'])
    z1 = s - 1.0
    R = r + LUG_R + 0.15
    T = []
    dw = math.degrees(tol / r) + 0.6
    for i in range(LUG_N):
        a = 90.0 + 120.0 * i
        T.append(_bogen(r - 2.0, R, a - LUG_W / 2 - dw, a + LUG_W / 2 + dw, -1.0, z1 + tol))
        q = _bogen(r - 2.0, R, a - LUG_W / 2 - dw, a + LUG_W / 2 + 30.0 + dw, z1 - LUG_H - tol, z1 + tol, 24)
        raste = a + LUG_W / 2 + 30.0 - LUG_W - 2.0 * dw - 1.6
        q = q - _bogen(R - 0.35, R + 1.0, raste, raste + 1.6, 0.0, s + 2.0, 4)
        T.append(q)
    return mf.Manifold.batch_boolean(T, mf.OpType.Add)


# ------------------------------------------------------------------ Fuß für Platten und Bögen
def nutfuss(C, nut, d, H, slot):
    """Fuß mit Umriss C (gewölbt) und Nut (CrossSection, schon mit Luft), slot = Tiefe"""
    return block(C, 0.0, H, unten=0.0) - prisma(nut, H - slot, H + 50.0)


def fuss_platte(P, breite, dicke, d, licht=None):
    """Fuß für eine Platte mit dem Umriss P (Unterkante y = 0) und dieser Dicke, geneigt um lean Grad nach hinten. -> (Körper, Höhe)"""
    tol, slot, tiefe = float(d['tol']), float(d['slot_d']), float(d['foot_d'])
    H = max(float(d['foot_h']), slot + 2.0, licht.hoehe(d) if licht is not None else 0.0)
    L = max(20.0, breite * float(d['foot_l']) / 100.0)
    if licht is None:
        y0, y1 = -tiefe / 2.0, tiefe / 2.0
    else:                                                        # hinter der Platte liegt das Licht
        y0 = -max(10.0, dicke + 5.0)
        y1 = max(tiefe + y0, 2.0 * licht.r + dicke + 8.0)
        licht.y = max(dicke + licht.r + 4.0, (y1 + dicke) * 0.5)
        y1 = max(y1, licht.y + licht.r + 3.0)
        L = max(L, 2.0 * licht.r + 6.0)
    r = min(6.0, 0.3 * (y1 - y0))
    C = gross(mf.CrossSection([[(-L / 2 + r, y0 + r), (L / 2 - r, y0 + r), (L / 2 - r, y1 - r), (-L / 2 + r, y1 - r)]], mf.FillRule.Positive), r)
    B = block(C, 0.0, H, oben=1.2)
    if licht is not None and licht.art != 'none':
        if licht.art == 'strip':                                 # Rinne für den Streifen hinter der ganzen Platte
            w = max(6.0, float(d['strip_w']) + 1.0)
            licht.y = dicke + 6.0 + w / 2.0
            B = B - quader(-min(L, breite) / 2 + 4.0, min(L, breite) / 2 - 4.0, licht.y - w / 2, licht.y + w / 2, H - 5.0, H + 50.0)
            if d['cab'] == 'side':
                cw, ch = float(d['cab_w']), float(d['cab_h'])
                B = B - drehe(quader(0.0, 2000.0, -cw / 2, cw / 2, H - max(5.0, ch), H + 50.0), float(d['cab_a']) + 90.0).translate((0.0, licht.y, 0.0))
            elif d['cab'] == 'down':
                cw, ch = float(d['cab_w']), float(d['cab_h'])
                B = B - mf.Manifold.cylinder(H + 2.0, cw / 2 + 0.3, cw / 2 + 0.3, 32).translate((0.0, licht.y, -1.0))
                B = B - drehe(quader(0.0, 2000.0, -cw / 2, cw / 2, -1.0, ch), float(d['cab_a']) + 90.0).translate((0.0, licht.y, 0.0))
        else:
            B = licht.einbau(B, H, C, d, 6.0)
    w = dicke + 2.0 * tol
    # Nut in der Form der Platte, geneigt um die Mitte oben
    N = prisma(gross(P, tol), -w / 2, w / 2).rotate((90.0, 0.0, 0.0)).translate((0.0, 0.0, -slot)).rotate((-float(d['lean']), 0.0, 0.0)).translate((0.0, 0.0, H))
    return B - N, H


# ------------------------------------------------------------------ Lichtkasten hinter einer Platte
def lichtkasten(P, dicke, d):
    """Kasten um den Umriss P (CrossSection der Platte), Platte von hinten eingelegt, ein Deckel mit hohem Rand drückt sie nach vorn. Liegt mit der Front auf der
    Platte des Druckers. -> (Kasten, Deckel, Maße)"""
    tol, tief = float(d['tol']), float(d['box_d'])
    wand, lippe, lz = 2.0, 2.0, 1.2
    innen = gross(P, tol)
    aussen = gross(P, tol + wand)
    K = prisma(aussen, 0.0, tief) - prisma(gross(P, -lippe), -1.0, lz + 1.0) - prisma(innen, lz, tief + 1.0)
    frei = lz + dicke + 0.3
    a = gross(innen, -tol)
    rand = prisma(a, 0.0, tief - frei) - prisma(gross(a, -1.6), -1.0, tief)
    D = prisma(gross(aussen, 0.0), 0.0, 1.6) + rand.translate((0.0, 0.0, 1.5))
    cw, ch = float(d['cab_w']), float(d['cab_h'])
    if d['cab'] != 'none':                                       # Kerbe am hinteren Rand, das Kabel wird eingelegt und der Deckel schliesst sie
        a_ = (float(d['cab_a']) if d['cab'] == 'side' else 0.0) + 180.0        # 0° = unten
        weit = 2.0 * max(abs(v) for v in aussen.bounds()) + 20.0
        k = lambda z0, z1, s: drehe(quader(0.0, weit, -cw / 2, cw / 2, z0, z1), s * (a_ + 90.0))      # noqa: E731
        K = K - k(tief - ch, tief + 1.0, 1.0)
        D = D - drehe(quader(0.0, weit, -cw / 2, cw / 2, 1.6, 1.6 + ch), 180.0 - (a_ + 90.0))           # (Deckel liegt umgedreht: links und rechts getauscht)
    if d['hang']:                                                # Schlüsselloch zum Aufhängen, mittig oben
        b = innen.bounds()
        y = b[3] - 14.0
        loch = mf.Manifold.cylinder(6.0, 4.2, 4.2, 32).translate((0.0, y - 6.0, -1.0)) + mf.Manifold.cylinder(6.0, 2.1, 2.1, 24).translate((0.0, y, -1.0)) \
            + quader(-2.1, 2.1, y - 6.0, y, -1.0, 5.0)
        D = D - loch
    return K, D, dict(lz=lz, tief=tief, wand=wand)


def nachtlicht(d, H):
    """Halter hinten an der Platte: Schlitz von unten, der auf die Scheibe eines Steckdosen-Nachtlichts gesteckt wird. Vorderfläche y = 0, Unterkante z = 0"""
    w, t, h, ab = float(d['night_w']), float(d['night_t']) + 2.0 * float(d['tol']), float(d['night_h']), float(d['night_g'])
    B = quader(-w / 2 - 2.0, w / 2 + 2.0, 0.0, ab + t + 2.0, 0.0, h + 2.0)
    B = B - quader(-w / 2, w / 2, ab, ab + t, -1.0, h)
    if ab > 4.0:                                                 # Zwischenraum offen lassen: Licht
        B = B - quader(-w / 2, w / 2, 1.0, ab - 1.6, -1.0, h + 3.0)
    return B


def oesen(breite, y, dicke, n, loch):
    """Ösen oben am Rand, in der Ebene der Platte (x, y), z = Dicke"""
    r = loch / 2.0 + 2.2
    xs = [0.0] if n == 1 else [-breite / 2 + r + 4.0, breite / 2 - r - 4.0]
    M = [prisma((kreis(r, 48) + mf.CrossSection.square((2 * r, r + 3.0)).translate((-r, -r - 3.0))).translate((x, y + r - 0.8)) - kreis(loch / 2.0, 32).translate((x, y + r - 0.8)),
                0.0, dicke) for x in xs]
    return mf.Manifold.batch_boolean(M, mf.OpType.Add)
