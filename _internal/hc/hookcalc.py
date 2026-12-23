# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Haken (seit 0.99.0, ohne Tk): Wandhaken, Deckenhaken, Tuerhaken, Regalhaken, Lochwandhaken, S-Haken.

Jeder Haken ist ein SEITENPROFIL (x = von der Wand weg, y = nach oben), das in die Breite gezogen wird. So liegt er beim Drucken
auf der Seite: die Bahnen laufen durch Platte, Arm und Spitze durch, die Last reisst keine Schichten auseinander (Recherche: alle
gefundenen Anleitungen drucken Haken liegend; Wandlinien zaehlen mehr als Fuellung). Alles, was das Profil ausmacht, ist deshalb
eben: Arm, Spitze, Stuetze (Strebe, Fachwerk, volles Dreieck), Ausrundungen. Quer dazu kommen nur die Befestigungen: Schraubenloecher
mit Senkung, Schluesselloch, Magnet-Taschen, Zapfen fuer die Lochwand.

Tragkraft: das Profil wird als Scheibe gerechnet (hc.hookfem), gelagert wie befestigt, belastet an der unguenstigsten Stelle der
Hakenmulde. Aus der groessten Vergleichsspannung und der Festigkeit des Werkstoffs (hc.springcalc.MAT) geteilt durch SAFETY ergibt
sich ein RICHTWERT fuer die Dauerlast. Nichts davon ist an gedruckten Haken gemessen (Stand 0.99.0).

Oeffentlich: STYLES, LABEL, hook(d) -> dict(parts, facts, notes) wie die anderen Generatoren; profile(d) fuer Tests.
"""
import math

import manifold3d as mf
import numpy as np

from . import hookfem as hf
from . import springcalc as sp
from .gearcalc import MechError, _num, closing
from .i18n import T

STYLES = ('hk_wall', 'hk_ceil', 'hk_door', 'hk_shelf', 'hk_peg', 'hk_s')
LABEL = {'hk_wall': 'Wandhaken', 'hk_ceil': 'Deckenhaken', 'hk_door': 'Türhaken', 'hk_shelf': 'Regalhaken', 'hk_peg': 'Lochwandhaken',
         'hk_s': 'S-Haken'}
MAT_ORDER = ['pla', 'petg', 'abs', 'pa', 'pc']                 # (kein TPU: ein weicher Haken haelt nichts)
DENSITY = {'pla': 1.24, 'petg': 1.27, 'abs': 1.05, 'pa': 1.14, 'pc': 1.20}      # g/cm3, uebliche Datenblattwerte
SAFETY = 4.0               # Festigkeit / SAFETY = zugelassene Spannung fuer die Dauerlast. Eigene vorsichtige Annahme: die Recherche
#                            nennt 2- bis 3-fache Reserve (Herstellerblog), Kunststoff kriecht aber und gedruckte Teile streuen.
SEG = {0: 6, 1: 10, 2: 16, 3: 24}                              # Stuecke je Viertelkreis nach Feinheit
OV = 0.4                   # so weit greifen Teile des Profils ineinander, damit die Vereinigung sicher ein Stueck wird
# Lochwand-Systeme: Lochabstand, Lochgroesse, Lochform, Plattendicke (Recherche 2026-11-19; vor dem Druck nachmessen)
PEG_SYSTEMS = {'euro': (38.0, 10.0, 'square', 1.5), 'inch': (25.4, 7.1, 'round', 4.8)}


def _rad(a):
    return math.radians(float(a))


def _fil(d):
    """Wirksame Ausrundung. Sie entsteht durch "Schliessen" des Profils - das fuellt auch jede Luecke, die schmaler ist als der
    doppelte Radius. Deshalb nie so gross, dass sie das Hakenmaul zuschmiert oder den Innenradius der Biegung aendert."""
    f = min(float(d['fillet']), 0.4 * float(d['reach']))
    if d.get('tip', 'up') == 'up' and 'bend_r' in d:
        f = min(f, float(d['bend_r']))
    return f


def _clean(cs, eps=2e-3):
    """Profil vor dem Ziehen in die Breite saeubern. Das Ausrunden (Geometrie-Bibliothek) hinterlaesst Punkte, die fast aufeinander
    liegen - nebeneinander im Umriss oder dort, wo sich der Umriss selbst beruehrt (ein Fenster, das auf eine Spitze zulaeuft).
    Gezogen gaebe das haarfeine Flaechen, die beim Ablegen in einfacher Genauigkeit zusammenfallen: das Netz waere dort offen.
    Nachbarn fallen weg; Beruehrstellen werden mit einem winzigen Radius zugezogen, bis keine zwei Ecken mehr zusammenfallen."""
    from scipy.spatial import cKDTree
    c3 = cs
    for grow in (0.0, 0.02, 0.05, 0.12):
        c2 = closing(cs, grow, 16) if grow else cs
        out = []
        for Q in c2.to_polygons():
            Q = np.asarray(Q, float)
            keep = [0]
            for i in range(1, len(Q)):
                if float(np.hypot(*(Q[i] - Q[keep[-1]]))) >= eps:
                    keep.append(i)
            while len(keep) > 3 and float(np.hypot(*(Q[keep[-1]] - Q[0]))) < eps:
                keep.pop()
            if len(keep) >= 3:
                out.append(Q[keep].tolist())
        c3 = mf.CrossSection(out, mf.FillRule.Positive)
        pts = np.vstack([np.asarray(q, float) for q in c3.to_polygons()])
        if len(pts) < 2 or float(cKDTree(pts).query(pts, k=2)[0][:, 1].min()) >= 0.5 * eps:
            break
    return c3


def _rect(x0, y0, x1, y1):
    return sp._cs([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _poly(pts):
    return sp._cs(pts)


def _band(P, t):
    """Band der Dicke t laengs eines Linienzugs (eckig oder gebogen), Enden und Knicke rund. Jedes Stueck ist die Huelle zweier
    Kreise - so bleibt an der Aussenseite eines Knicks keine Kerbe (ein Band aus aneinandergesetzten Rechtecken haette dort
    haarfeine Keile; die geben beim Ablegen des Netzes offene Kanten und waeren Kerben in der Rechnung)."""
    P = np.asarray(P, float)
    circ = mf.CrossSection.circle(t / 2.0, 32)
    parts = []
    for a, b in zip(P[:-1], P[1:]):
        d = b - a
        if float(np.hypot(*d)) < 1e-9:
            continue
        c = circ.rotate(math.degrees(math.atan2(d[1], d[0])))     # eine Ecke des Kreises steht genau quer: das Band ist exakt t dick
        parts.append(mf.CrossSection.batch_hull([c.translate((float(a[0]), float(a[1]))), c.translate((float(b[0]), float(b[1])))]))
    return mf.CrossSection.batch_boolean(parts, mf.OpType.Add)


def _arc(c, r, a0, a1, n):
    """Punkte eines Bogens um c von Winkel a0 bis a1 (Grad, auch rueckwaerts), n Stuecke je Viertelkreis"""
    k = max(2, int(math.ceil(abs(a1 - a0) / 90.0 * n)) + 1)
    a = np.radians(np.linspace(a0, a1, k))
    return np.stack([c[0] + r * np.cos(a), c[1] + r * np.sin(a)], axis=1)


# ---------------------------------------------------------------- Arm mit Spitze und Stuetze (an einer senkrechten Flaeche)
def _arm(d, n):
    """Arm in eigenen Achsen: die Flaeche, an der er sitzt, ist x = 0, die Mitte seines Ansatzes (0, 0), er zeigt nach +x.
    -> dict(cs, load = Lastpunkt auf der Innenseite, top / bottom = hoechster / tiefster Punkt, foot = Unterkante der Stuetze an der
            Flaeche, anchors = [(Name, x, y)] fuer "schwaechste Stelle", root_top, root_bot)"""
    t, R, al = float(d['arm_t']), float(d['reach']), _rad(d['angle'])
    ca, sa = math.cos(al), math.sin(al)
    tip = d['tip']
    anchors = [('am Armansatz', 0.0, 0.0)]
    if tip == 'up':
        ri = float(d['bend_r'])
        rc = ri + t / 2.0
        xc = R + t / 2.0                                         # Mittellinie der Spitze
        L = (xc - rc + rc * sa) / ca
        if L < 0.5:
            raise MechError(T('Die Ausladung ist für diesen Innenradius zu klein.'))
        S = np.array([L * ca, L * sa])
        C = np.array([xc - rc, S[1] + rc * ca])
        th = max(float(d['tip_h']), ri + t / 2.0 + 0.5)          # die Spitze reicht mindestens bis ueber die Biegung
        ye = C[1] - ri + th - t / 2.0
        ang = np.linspace(al, math.pi / 2.0, max(3, int(n * (1.0 - al / (math.pi / 2.0))) + 1))
        arc = np.stack([C[0] + rc * np.sin(ang), C[1] - rc * np.cos(ang)], axis=1)
        line = np.vstack([[(-OV, 0.0)], [S], arc[1:], [(xc, ye)]])
        cs = _band(line, t)
        load = (C[0] + ri * sa, C[1] - ri * ca)                  # Anfang der Biegung: der laengste Hebel, an dem etwas haengen bleibt
        top = ye + t / 2.0
        xmax = xc + t / 2.0
        anchors.append(('in der Biegung der Spitze', C[0] + rc * 0.7, C[1] - rc * 0.7))
    else:
        E = np.array([R, R * sa / ca])
        cs = _band([(-OV, 0.0), E], t)
        top = E[1] + t / 2.0
        xmax = R + t / 2.0
        if tip == 'ball':
            kr = max(float(d['knob_d']), t + 1.0) / 2.0
            cs = cs + sp._disc(E, kr, 4 * n)
            top = E[1] + kr
            xmax = R + kr
            back = kr + 0.5
        else:
            back = t
        q = E - back * np.array([ca, sa])                        # Last kurz vor dem Ende
        load = (float(q[0] - sa * t / 2.0), float(q[1] + ca * t / 2.0))
        anchors.append(('am Ende des Arms', float(E[0]), float(E[1])))
    root_top, root_bot = (t / 2.0) / ca, -(t / 2.0) / ca
    foot = root_bot
    brace = d.get('brace', 'none')
    if brace != 'none':
        Lr = R / ca
        sb = max(0.2, min(0.95, float(d['brace_l']) / 100.0)) * Lr
        bh = float(d['brace_h'])
        bt = float(d['brace_t']) * (1.3 if brace == 'truss' else 1.0)
        foot = root_bot - bh
        Q = np.array([sb * ca, sb * sa])                         # Mitte des Arms, wo die Stuetze ankommt
        U = Q + (t / 2.0) * np.array([sa, -ca])                  # Unterseite des Arms dort
        if brace == 'web':
            cs = cs + _poly([(-OV, root_bot + OV), (-OV, foot), (0.0, foot), (float(U[0]), float(U[1])), (float(Q[0]), float(Q[1]))])
        else:
            F = np.array([0.0, foot + bt / 2.0])
            dirn = (Q - F) / max(float(np.hypot(*(Q - F))), 1e-9)
            cs = cs + _band([F - OV * dirn, Q], bt)
            # das untere Ende der Strebe sauber an der Flaeche abschliessen (kein runder Kopf, der ueber x = 0 hinausschaut)
            cs = cs - _rect(-10.0 * (bt + 1.0), foot - 5.0 * bt, -OV, root_bot)
            if brace == 'truss':                                 # verstaerkt: Pfosten von der Mitte der Strebe hinauf zum Arm
                M = 0.5 * (F + Q)
                cs = cs + _band([M, (float(M[0]), float(M[0] * sa / ca))], bt)
            anchors.append(('an der Stütze', float(0.5 * (F[0] + Q[0])), float(0.5 * (F[1] + Q[1]))))
        anchors.append(('am Fuß der Stütze', 0.0, foot))
    return dict(cs=cs, load=load, top=top, xmax=xmax, foot=foot, anchors=anchors, root_top=root_top, root_bot=root_bot)


def _arms(d, n, x0, y0):
    """Ein bis drei Arme uebereinander an der Flaeche x = x0, der oberste mit dem Ansatz bei y0
    -> (cs, [Lastpunkte], oben, unten (tiefster Fuss), groesstes x, Anker)"""
    cnt = int(d.get('count', 1))
    gap = float(d.get('arm_gap', 40.0))
    a = _arm(d, n)
    cs, loads, anchors = None, [], []
    for i in range(cnt):
        dy = y0 - i * gap
        piece = a['cs'].translate((x0, dy))
        cs = piece if cs is None else cs + piece
        loads.append((a['load'][0] + x0, a['load'][1] + dy))
        if i == 0:
            anchors = [(nm, x + x0, y + dy) for nm, x, y in a['anchors']]
    if cnt > 1 and gap < (a['top'] - a['foot']) + 4.0:
        raise MechError(T('Die Haken sitzen zu dicht übereinander - „Abstand der Haken“ vergrößern.'))
    return cs, loads, y0 + a['top'], y0 - (cnt - 1) * gap + a['foot'], x0 + a['xmax'], anchors, y0 + a['root_top'], y0 - (cnt - 1) * gap + a['root_bot']


def _plate_poly(x0, x1, y0, y1, r):
    """Platte mit gerundeten Ecken an der Seite x1 (die Seite x0 liegt an der Wand und bleibt eckig)"""
    r = max(0.0, min(r, 0.45 * (x1 - x0), 0.45 * (y1 - y0)))
    if r < 0.05:
        return _rect(x0, y0, x1, y1)
    a = _arc((x1 - r, y0 + r), r, -90.0, 0.0, 6)
    b = _arc((x1 - r, y1 - r), r, 0.0, 90.0, 6)
    return _poly([(x0, y0)] + a.tolist() + b.tolist() + [(x0, y1)])


# ---------------------------------------------------------------- Befestigung: Loecher quer zum Profil
def _bore_x(x0, x1, y, z, dia, sink, head_d, head_side, seg=32):
    """Schraubenloch laengs x von x0 bis x1 bei (y, z); Senkung auf der Seite head_side (+1: bei x1, -1: bei x0)"""
    r = dia / 2.0 + 0.15
    L = x1 - x0
    M = mf.Manifold.cylinder(L + 2.0, r, r, seg).translate((0.0, 0.0, -1.0))
    hr = max(head_d / 2.0 + 0.15, r)
    if sink == 'cone' and hr > r + 0.05:
        dep = min(hr - r, L - 0.8)                               # 90 Grad: so tief wie der Kopf ueber den Schaft hinausragt
        M = M + mf.Manifold.cylinder(dep + 0.02, r, r + dep, seg).translate((0.0, 0.0, L - dep))
        M = M + mf.Manifold.cylinder(1.0, r + dep, r + dep, seg).translate((0.0, 0.0, L))
    elif sink == 'flat' and hr > r + 0.05:
        dep = min(0.6 * dia, L - 1.2)
        M = M + mf.Manifold.cylinder(dep + 1.0, hr, hr, seg).translate((0.0, 0.0, L - dep))
    if head_side < 0:
        M = M.mirror((0.0, 0.0, 1.0)).translate((0.0, 0.0, L))
    return M.rotate((0.0, 90.0, 0.0)).translate((x0, y, z))      # z-Achse -> x-Achse


def _bore_y(y0, y1, x, z, dia, sink, head_d, head_side, seg=32):
    """wie _bore_x, aber laengs y (Loecher in waagerechten Platten)"""
    M = _bore_x(0.0, y1 - y0, 0.0, 0.0, dia, sink, head_d, head_side, seg)
    return M.rotate((0.0, 0.0, 90.0)).translate((x, y0, z))      # x-Achse -> y-Achse


def _keyhole(x0, x1, y, z, dia, head_d, seg=32):
    """Schluesselloch durch die Platte: grosses Loch fuer den Kopf bei y, darueber der Schlitz fuer den Schaft (Laenge = Kopf)"""
    rs, rh = dia / 2.0 + 0.25, head_d / 2.0 + 0.5
    L = x1 - x0
    slot = mf.CrossSection.square((2.0 * rs, head_d)).translate((-rs, 0.0)) + mf.CrossSection.circle(rs, seg).translate((0.0, head_d))
    cs = mf.CrossSection.circle(rh, seg) + slot
    M = cs.extrude(L + 2.0).translate((0.0, 0.0, -1.0))          # Form liegt in x-y, Achse z -> nach x drehen; der Schlitz zeigt weiter nach +y
    return M.rotate((0.0, 90.0, 0.0)).translate((x0, y, z)), head_d + rs


def _mat(d):
    name, E, nu, rm = sp.MAT[d['mat'] if d.get('mat') in MAT_ORDER else 'petg']
    return name, E, nu, rm


def _zone(anchors, at):
    return min(anchors, key=lambda a: (a[1] - at[0]) ** 2 + (a[2] - at[1]) ** 2)[0]


def _capacity(d, cs, width, fixed, loads, anchors, facts, notes, tmin, extra=None):
    """Tragkraft als Richtwert: Scheibenrechnung mit 1 N je Lastpunkt -> Kennwerte unter der Vorschau.
    extra: [(Name der Stelle, zugelassene Kraft in N)] aus Nebenrechnungen (z. B. Zapfen der Lochwand) - die kleinste zaehlt."""
    name, E, nu, rm = _mat(d)
    try:
        r = hf.solve(cs, width, E, nu, fixed, [(x, y, 0.0, -1.0, max(1.2, 0.35 * tmin)) for x, y in loads],
                     h=max(0.5, min(2.0, tmin / 3.2)), exclude=max(1.5, 0.7 * tmin))
    except Exception:   # noqa - die Rechnung ist ein Zusatz: der Haken wird auch ohne sie gebaut
        notes.append(T('Die Tragkraft ließ sich für diese Form nicht abschätzen.'))
        return None
    f_allow = rm / SAFETY / max(r['sig'], 1e-12)                 # N je Haken
    where = _zone(anchors, r['at'])
    for nm, f in (extra or []):
        if f < f_allow:
            f_allow, where = f, nm
    kg = f_allow / 9.81
    facts.append((T('Tragkraft (Richtwert, Dauerlast)'), (T('%s kg je Haken') if len(loads) > 1 else T('%s kg')) % sp._sig(kg)))
    facts.append((T('Schwächste Stelle'), T(where)))
    facts.append((T('Durchbiegung bei dieser Last'), '%s mm' % sp._sig(max(0.0, r['defl'] * f_allow))))
    return dict(res=r, f_allow=f_allow, where=where)


def _finish(d, M, facts, notes, vol_note=True):
    """Gewicht, Lage (liegend / stehend), Ergebnis im Format der Generatoren"""
    if vol_note and d.get('mat') in DENSITY:
        facts.append((T('Gewicht (voll gedruckt)'), T('etwa %s g') % sp._sig(M.volume() / 1000.0 * DENSITY[d['mat']])))
    if d.get('pose') == 'stand':
        M = M.rotate((90.0, 0.0, -90.0))                         # Profil-y -> oben, Profil-x -> nach vorn (-y), Breite -> x
    return dict(parts=[dict(mesh=M, color=d['color'], name=T(LABEL[d['style']]))], facts=facts, notes=notes)


def _thin_notes(d, notes, t):
    if t < 3.0:
        notes.append(T('Unter 3 mm Dicke ist ein Haken eher ein Clip - für leichte Dinge.'))


# ---------------------------------------------------------------- Wandhaken
def _wall_layout(d):
    """Profil und alle Masse des Wandhakens (Wand = x 0, Platte von 0 bis Plattendicke)"""
    n = SEG[int(d.get('fine', 1))]
    pt = float(d['plate_t'])
    notes = []
    cs, loads, top, bottom, xmax, anchors, rtop, rbot = _arms(d, n, pt, 0.0)
    mount = d['mount']
    sd, hd = float(d['screw_d']), max(float(d['head_d']), float(d['screw_d']))
    up, dn = float(d['plate_up']), float(d['plate_dn'])
    need_up = need_dn = 0.0
    y_screw = None
    if mount == 'screw':
        # Die obere Schraube muss GERADE von vorn erreichbar sein (Nutzer 2026-11-19: "wie man da eine schraube reindrehen soll,
        # wenn der haken selbst im weg ist?"): ihr Kopf sitzt ganz ueber dem hoechsten Punkt von Arm, Spitze oder Knauf.
        y_screw = max(rtop + hd / 2.0 + 3.0, top + hd / 2.0 + 1.0)
        need_up = y_screw + hd / 2.0 + 3.0 - rtop
        if int(d['screws']) >= 2:
            need_dn = hd + 6.0
    elif mount == 'keyhole':
        need_up = 2.0 * hd + sd + 7.0
    if up < need_up - 1e-9:
        up = need_up
        notes.append(T('Die Platte wurde oben verlängert, damit die Schraube über der Hakenspitze sitzt und der Schraubendreher gerade ansetzen kann.') if mount == 'screw'
                     else T('Die Platte wurde oben verlängert, damit die Befestigung Platz hat.'))
    if dn < need_dn:
        dn = need_dn
        notes.append(T('Die Platte wurde unten verlängert, damit die zweite Schraube Platz hat.'))
    y1 = rtop + up
    y0 = min(rbot, bottom) - dn
    plate = _plate_poly(0.0, pt, y0, y1, 1.5)
    prof = closing(plate + cs, _fil(d), 4 * n)
    prof = _clean(prof - _rect(-50.0, y0 - 50.0, 0.0, y1 + 50.0))        # die Wandseite bleibt eine ebene Flaeche
    return dict(cs=prof, pt=pt, y0=y0, y1=y1, loads=loads, anchors=anchors + [('in der Platte', pt / 2.0, 0.5 * (y0 + y1))], notes=notes,
                rtop=rtop, low=min(rbot, bottom), top=top, xmax=xmax, sd=sd, hd=hd, n=n, y_screw=y_screw)


def wall(d):
    w = float(d['width'])
    L = _wall_layout(d)
    pt, y0, y1, sd, hd = L['pt'], L['y0'], L['y1'], L['sd'], L['hd']
    facts, notes = [], list(L['notes'])
    M = L['cs'].extrude(w)
    mount = d['mount']
    fixed = []
    zc = w / 2.0
    seg = 4 * L['n']
    if mount == 'screw':
        ys = [max(L['y_screw'], 0.5 * (L['top'] + y1))]             # ueber der Spitze, sonst mittig im freien Stueck der Platte
        if int(d['screws']) >= 2:
            ys.append(0.5 * (y0 + L['low']))
        if w < hd + 4.0:
            notes.append(T('Für die Schraube ist der Haken schmal - Breite mindestens Kopfdurchmesser + 4 mm.'))
        for y in ys:
            M = M - _bore_x(0.0, pt, y, zc, sd, d['sink'], hd, +1, seg)
            fixed.append((0.0, y, hd / 2.0 + 1.0, 'xy'))
        if len(ys) == 1:
            fixed.append(('line', 0.0, y0, 0.0, y0 + 0.15 * (y1 - y0), 0.05, 'x'))          # unten stuetzt sich die Platte an der Wand ab
            facts.append((T('Bohrbild'), T('ein Loch, %s mm unter der Oberkante') % _num(y1 - ys[0], 1)))
        else:
            facts.append((T('Bohrbild'), T('zwei Löcher im Abstand %s mm') % _num(ys[0] - ys[1], 1)))
    elif mount == 'keyhole':
        yk = L['rtop'] + 3.0 + hd / 2.0 + 0.5
        K, span = _keyhole(0.0, pt, yk, zc, sd, hd, seg)
        M = M - K
        fixed.append((0.0, yk + hd, hd / 2.0 + 1.0, 'xy'))
        fixed.append(('line', 0.0, y0, 0.0, y0 + 0.15 * (y1 - y0), 0.05, 'x'))
        facts.append((T('Schraube'), T('steht %s mm aus der Wand vor; der Haken wird von oben eingehängt') % _num(pt + 1.5, 1)))
        if w < hd + 5.0:
            notes.append(T('Für die Schraube ist der Haken schmal - Breite mindestens Kopfdurchmesser + 4 mm.'))
    elif mount == 'magnet':
        md, mh, mn = float(d['mag_d']), float(d['mag_h']), int(d['mags'])
        if pt < mh + 1.0:
            raise MechError(T('Die Platte ist für den Magneten zu dünn - mindestens Magnethöhe + 1 mm.'))
        if w < md + 3.0 or (y1 - y0) < mn * (md + 2.0) + 2.0:
            raise MechError(T('Die Magnete passen nicht auf die Platte - Platte größer oder weniger Magnete wählen.'))
        for i in range(mn):
            y = y0 + (y1 - y0) * (i + 0.5) / mn
            M = M - mf.Manifold.cylinder(mh + 0.2 + 1.0, md / 2.0 + 0.1, md / 2.0 + 0.1, seg).translate((0.0, 0.0, -1.0)).rotate((0.0, 90.0, 0.0)).translate((0.0, y, zc))
        fixed.append(('line', 0.0, y0, 0.0, y1, 0.05, 'xy'))
        facts.append((T('Magnete'), T('%d Taschen Ø %s × %s mm in der Rückseite') % (mn, _num(md + 0.2, 1), _num(mh + 0.2, 1))))
        notes.append(T('Magnete halten an der Wand gegen Abrutschen nur etwa 15 % ihrer angegebenen Haftkraft - meist geben sie eher nach als der Haken.'))
    else:
        fixed.append(('line', 0.0, y0, 0.0, y1, 0.05, 'xy'))
        facts.append((T('Klebefläche'), T('%s × %s mm (%s cm²)') % (_num(w, 1), _num(y1 - y0, 1), _num(w * (y1 - y0) / 100.0, 1))))
        notes.append(T('Geklebt hält meist der Klebestreifen weniger als der Haken (ein Streifen 20 × 50 mm laut Hersteller bis 2 kg auf glatten Flächen).'))
    _capacity(d, L['cs'], w, fixed, L['loads'], L['anchors'], facts, notes, min(float(d['arm_t']), pt))
    _thin_notes(d, notes, float(d['arm_t']))
    return _finish(d, M, facts, notes)


# ---------------------------------------------------------------- Haengender Haken (Stiel nach unten, U-Bogen, Spitze) unter einer Platte
SPINE = 1.5                # "Verstaerkt" bei haengenden Haken: Stiel und Ruecken des Bogens um diesen Faktor dicker


def _band_var(C, Tk):
    """Band mit veraenderlicher Dicke Tk laengs der glatten Mittellinie C, Enden rund"""
    C = np.asarray(C, float)
    Tk = np.asarray(Tk, float)
    _t, nrm = sp._normals(C)
    cs = sp._cs(np.vstack([C + nrm * Tk[:, None] / 2.0, (C - nrm * Tk[:, None] / 2.0)[::-1]]))
    return cs + sp._disc(C[0], Tk[0] / 2.0, 24) + sp._disc(C[-1], Tk[-1] / 2.0, 24)


def _drop(d, n, xc, ytop, side):
    """Stiel ab der Unterkante ytop nach unten, Bogen um (xc, ...), Spitze wieder hinauf. side = +1: Spitze rechts vom Stiel.
    Die Last haengt im Scheitel des Bogens; am Stiel ist ihr Hebel am groessten (halbe Oeffnung) - dort bricht ein solcher Haken.
    "Verstaerkt" macht deshalb Stiel und Ruecken dicker, zur Spitze laeuft die Dicke wieder aus.
    -> (cs, Lastpunkt, Anker, x des Stiels, x der Spitze, Oberkante der Spitze, Dicke des Stiels)"""
    t, R = float(d['arm_t']), float(d['reach'])
    k = SPINE if d.get('brace') == 'truss' else 1.0
    ri = R / 2.0
    rc = ri + t / 2.0
    drop = float(d['drop'])
    yc = ytop - drop
    xs, xt = xc - side * rc, xc + side * rc
    th = max(float(d['tip_h']), ri + t / 2.0 + 0.5)
    ye = min(yc - ri + th - t / 2.0, ytop - t / 2.0 - max(5.0, 2.0 * _fil(d) + 1.5))        # mindestens 5 mm Oeffnung bleiben (und mehr als die Ausrundung schliesst)
    if ye < yc:
        raise MechError(T('Der Stiel ist zu kurz - die Öffnung über der Spitze braucht mindestens 5 mm.'))
    arc = _arc((xc, yc), rc, 180.0 if side > 0 else 0.0, 360.0 if side > 0 else -180.0, n)
    stem = np.stack([np.full(6, xs), np.linspace(ytop + OV, yc, 6, endpoint=False)], axis=1)
    tipl = np.stack([np.full(4, xt), np.linspace(yc, ye, 5)[1:]], axis=1)
    C = np.vstack([stem, arc, tipl])
    ia, ib = len(stem) + len(arc) // 2, len(stem) + len(arc) - 1          # ab dem Scheitel laeuft die Verstaerkung bis zum Ende des Bogens aus
    Tk = np.full(len(C), t)
    Tk[:ia] = t * k
    Tk[ia:ib + 1] = np.linspace(t * k, t, ib + 1 - ia)
    anchors = [('am Stiel', xs, 0.5 * (ytop + yc)), ('im Bogen', xs + side * 0.3 * rc, yc - 0.7 * rc), ('in der Biegung der Spitze', xt - side * 0.3 * rc, yc - 0.7 * rc)]
    return _band_var(C, Tk), (xc, yc - ri), anchors, xs, xt, ye + t / 2.0, t * k


def _gusset(d, xs, ytop, side, lmax):
    """Stuetze zwischen Stiel (bei xs, nach unten) und der Unterseite einer Platte (y = ytop) auf der Seite side (-1 links, +1 rechts)"""
    brace = d.get('brace', 'none')
    if brace == 'none':
        return None, []
    t = float(d['arm_t']) * (SPINE if brace == 'truss' else 1.0)
    bl = min(lmax, max(4.0, float(d['brace_l']) / 100.0 * lmax))
    bh = min(float(d['brace_h']), float(d['drop']) - 2.0)
    if bh < 3.0 or lmax < 4.0:
        return None, []
    bt = float(d['brace_t'])
    x0 = xs + side * t / 2.0
    if brace == 'truss':                                         # verstaerkt: volles Dreieck (der dicke Ruecken kommt aus _drop)
        brace = 'web'
    A, B = np.array([x0 + side * bl, ytop]), np.array([x0, ytop - bh])
    if brace == 'web':
        cs = _poly([(x0 - side * OV, ytop + OV), (float(A[0]), ytop + OV), (float(A[0]), ytop), (float(B[0]), float(B[1])), (x0 - side * OV, float(B[1]))])
    else:
        dirn = (A - B) / float(np.hypot(*(A - B)))
        cs = _band([B - OV * dirn, A + OV * dirn], bt)
        cs = cs - _rect(x0 - 500.0, ytop + OV, x0 + 500.0, ytop + 500.0)
    return cs, [('an der Stütze', float(0.5 * (A[0] + B[0])), float(0.5 * (A[1] + B[1])))]


def ceil(d):
    n = SEG[int(d.get('fine', 1))]
    w, t, pt = float(d['width']), float(d['arm_t']), float(d['plate_t'])
    braced = d.get('brace', 'none') != 'none'
    ts = t * (SPINE if d.get('brace') == 'truss' else 1.0)       # Dicke des Stiels
    rc = float(d['reach']) / 2.0 + t / 2.0
    facts, notes = [], []
    mount = d['mount']
    sd, hd = float(d['screw_d']), max(float(d['head_d']), float(d['screw_d']))
    pw = float(d['plate_w'])
    room = 12.0 if braced else 0.0                               # Platz fuer die Stuetze zwischen Stiel und Schraube
    edge = (1.5 + hd + 3.0) if mount == 'screw' else 2.0
    need = 2.0 * (rc + ts / 2.0 + room + edge)
    if pw < need:
        pw = need
        notes.append(T('Die Platte wurde verlängert, damit Haken, Stütze und Befestigung Platz haben.'))
    hook, load, anchors, xs, xt, tip_top, _ts = _drop(d, n, 0.0, -pt, +1)
    plate = _poly([(-pw / 2.0, 0.0), (-pw / 2.0, -pt + 1.2), (-pw / 2.0 + 1.2, -pt), (pw / 2.0 - 1.2, -pt), (pw / 2.0, -pt + 1.2), (pw / 2.0, 0.0)])
    prof = plate + hook
    free = pw / 2.0 - edge - (rc + ts / 2.0)                     # so weit darf die Stuetze an der Platte entlang reichen
    gl, ga = _gusset(d, xs, -pt, -1, free)
    if gl is not None:
        prof = prof + gl
        anchors += ga
        if d['brace'] == 'truss':                                # verstaerkt: auch auf der Innenseite, so weit die Oeffnung es zulaesst
            g2, _a = _gusset(dict(d, brace_h=min(float(d['brace_h']), -pt - tip_top - 6.0)), xs, -pt, +1, min(2.0 * rc - ts - 2.0, float(d['brace_h'])))
            if g2 is not None:
                prof = prof + g2
    prof = closing(prof, _fil(d), 4 * n)
    prof = _clean(prof - _rect(-pw, 0.0, pw, 50.0))              # die Deckenseite bleibt eben
    M = prof.extrude(w)
    zc = w / 2.0
    fixed = []
    if mount == 'screw':
        xh = pw / 2.0 - hd / 2.0 - 3.0
        for x in (-xh, xh):
            M = M - _bore_y(-pt, 0.0, x, zc, sd, d['sink'], hd, -1, 4 * n)
            fixed.append((x, 0.0, hd / 2.0 + 1.0, 'xy'))
        facts.append((T('Bohrbild'), T('zwei Löcher im Abstand %s mm') % _num(2.0 * xh, 1)))
        if w < hd + 4.0:
            notes.append(T('Für die Schraube ist der Haken schmal - Breite mindestens Kopfdurchmesser + 4 mm.'))
        notes.append(T('An der Decke zieht die Last die Schrauben gerade heraus - Dübel und Schrauben passend zur Decke wählen.'))
    elif mount == 'magnet':
        md, mh, mn = float(d['mag_d']), float(d['mag_h']), int(d['mags'])
        if pt < mh + 1.0:
            raise MechError(T('Die Platte ist für den Magneten zu dünn - mindestens Magnethöhe + 1 mm.'))
        if w < md + 3.0 or pw < mn * (md + 2.0) + 2.0:
            raise MechError(T('Die Magnete passen nicht auf die Platte - Platte größer oder weniger Magnete wählen.'))
        for i in range(mn):
            x = -pw / 2.0 + pw * (i + 0.5) / mn
            M = M - mf.Manifold.cylinder(mh + 0.2 + 1.0, md / 2.0 + 0.1, md / 2.0 + 0.1, 4 * n).translate((0.0, 0.0, -mh - 0.2)).rotate((-90.0, 0.0, 0.0)).translate((x, 0.0, zc))
        fixed.append(('line', -pw / 2.0, 0.0, pw / 2.0, 0.0, 0.05, 'xy'))
        facts.append((T('Magnete'), T('%d Taschen Ø %s × %s mm in der Rückseite') % (mn, _num(md + 0.2, 1), _num(mh + 0.2, 1))))
        notes.append(T('Unter Stahl trägt ein Magnet seine volle Haftkraft - sie ist die Grenze, nicht der Haken.'))
    else:
        fixed.append(('line', -pw / 2.0, 0.0, pw / 2.0, 0.0, 0.05, 'xy'))
        facts.append((T('Klebefläche'), T('%s × %s mm (%s cm²)') % (_num(w, 1), _num(pw, 1), _num(w * pw / 100.0, 1))))
        notes.append(T('An der Decke zieht die Last den Klebestreifen gerade ab - nur für sehr leichte Dinge.'))
    _capacity(d, prof, w, fixed, [load], anchors + [('in der Platte', 0.0, -pt / 2.0)], facts, notes, min(t, pt))
    if braced and d['brace'] != 'truss':
        notes.append(T('Bei einem hängenden Haken bricht zuerst der Stiel - die Stütze versteift nur den Ansatz an der Platte. Mehr Tragkraft bringt „Verstärkt“ (dickerer Rücken) oder ein dickerer Haken.'))
    _thin_notes(d, notes, t)
    return _finish(d, M, facts, notes)


# ---------------------------------------------------------------- Tuerhaken
def door(d):
    n = SEG[int(d.get('fine', 1))]
    w = float(d['width'])
    Dt = float(d['door_t']) + float(d['play'])
    bt, lt = float(d['band_t']), float(d['leg_t'])
    fl, bl = float(d['front_len']), float(d['back_len'])
    ay = float(d['arm_y'])
    facts, notes = [], []
    cs, loads, top, bottom, xmax, anchors, rtop, rbot = _arms(d, n, lt, -ay)
    if rtop > -1.0:
        raise MechError(T('Der Haken sitzt zu hoch - „Haken unter der Türkante“ vergrößern.'))
    low = min(rbot, bottom) - 4.0
    if -fl > low:
        fl = -low
        notes.append(T('Der vordere Schenkel wurde verlängert, damit Haken und Stütze Platz haben.'))
    front = _plate_poly(0.0, lt, -fl, bt, 1.2)
    prof = closing(front + cs, _fil(d), 4 * n)
    prof = prof - _rect(-50.0, -fl - 50.0, 0.0, 0.0)             # die Seite zur Tuer bleibt eben
    band = _rect(-Dt - lt, 0.0, lt, bt)
    back = _rect(-Dt - lt, -bl, -Dt, bt)
    prof = prof + band + back
    mount = d['mount']
    if mount == 'clamp':                                         # Klemmnase am Ende des hinteren Schenkels: drueckt gegen das Tuerblatt
        g = float(d['grip'])
        prof = prof + _poly([(-Dt - OV, -bl), (-Dt + g, -bl + 1.0), (-Dt + g, -bl + 3.5), (-Dt - OV, -bl + 6.0)])
        if bl < 12.0:
            notes.append(T('Für die Klemmnase ist der hintere Schenkel kurz - sie federt kaum.'))
    prof = _clean(closing(prof, min(0.8, 0.4 * bt), 4 * n))      # kleine Ausrundung in den Ecken ueber der Tuer (Tuerkanten sind gebrochen)
    M = prof.extrude(w)
    if mount == 'screw':
        sd = float(d['screw_d'])
        M = M - _bore_y(0.0, bt, -Dt / 2.0, w / 2.0, sd, 'none', sd, +1, 4 * n)
        facts.append((T('Schraube'), T('von oben in die Türkante, Loch Ø %s mm in der Mitte') % _num(sd + 0.3, 1)))
    facts.append((T('Passt auf Türen bis'), T('%s mm Dicke; über der Tür trägt er %s mm auf') % (_num(Dt, 1), _num(bt, 1))))
    fixed = [('line', -0.35 * Dt, 0.0, 0.0, 0.0, 0.08, 'y'),                         # liegt vorn auf der Tuerkante auf
             ('line', 0.0, -fl, 0.0, -fl + 0.15 * fl, 0.08, 'x'),                    # vorderer Schenkel drueckt unten gegen die Tuer
             ('line', -Dt, -0.3 * bl, -Dt, 0.0, 0.08, 'x')]                          # hinterer Schenkel haelt oben hinter der Tuer
    anchors += [('im Band über der Tür', -Dt / 2.0, bt / 2.0), ('am hinteren Schenkel', -Dt - lt / 2.0, -bl / 3.0), ('im vorderen Schenkel', lt / 2.0, -fl / 2.0)]
    _capacity(d, prof, w, fixed, loads, anchors, facts, notes, min(float(d['arm_t']), bt, lt))
    notes.append(T('Der Spalt über der Tür ist oft nur 2 bis 4 mm - vor dem Druck nachmessen, sonst schließt die Tür nicht.'))
    _thin_notes(d, notes, float(d['arm_t']))
    return _finish(d, M, facts, notes)


# ---------------------------------------------------------------- Regalhaken (Klammer auf ein Brett, Haken darunter)
def shelf(d):
    n = SEG[int(d.get('fine', 1))]
    w, t, lt = float(d['width']), float(d['arm_t']), float(d['leg_t'])
    mount = d['mount']
    grip = float(d['grip']) if mount == 'clamp' else -0.4        # lose aufgeschoben: 0,4 mm Luft
    Bt = float(d['board_t']) - grip
    dep = float(d['depth'])
    ts = t * (SPINE if d.get('brace') == 'truss' else 1.0)
    rc = float(d['reach']) / 2.0 + t / 2.0
    facts, notes = [], []
    xc = rc + t / 2.0 + 1.0                                      # der Haken haengt gleich hinter der Brettkante: kurzer Hebel zur Klammer
    if dep < xc + rc + ts / 2.0 + 3.0:
        dep = xc + rc + ts / 2.0 + 3.0
        notes.append(T('Die Klammer wurde vertieft, damit der Haken darunter Platz hat.'))
    lb = lt * (1.4 if d.get('brace') == 'truss' else 1.0)        # Steg und unterer Schenkel tragen die Last: "Verstaerkt" macht sie dicker
    yb = -Bt - lb                                                # Unterkante des unteren Schenkels
    web = _rect(-lb, yb, 0.0, lt)
    legs = _plate_poly(0.0, dep, 0.0, lt, 1.2) + _plate_poly(0.0, dep, yb, -Bt, 1.2)
    hook, load, anchors, xs, xt, tip_top, _ts = _drop(d, n, xc, yb, -1)      # Stiel hinten, Spitze vorn an der Kante
    prof = closing(web + legs + hook, _fil(d), 4 * n)
    prof = prof - _rect(0.0, -Bt, dep + 50.0, 0.0)               # der Platz fuer das Brett bleibt frei
    rin = min(2.0, 0.5 * lt)                                     # Innenecken der Klammer ausgerundet (eine scharfe Ecke waere die Bruchstelle);
    prof = _clean(closing(prof, rin, 4 * n))                     # ein scharfkantiges Brett sitzt dadurch um diesen Radius weniger tief
    M = prof.extrude(w)
    if mount == 'screw':
        sd, hd = float(d['screw_d']), max(float(d['head_d']), float(d['screw_d']))
        xh = dep - hd / 2.0 - 2.5
        if xh - hd / 2.0 < xs + ts / 2.0 + 1.5:
            notes.append(T('Für die Schraube ist die Klammer kurz - „Tiefe der Klammer“ vergrößern.'))
        else:
            M = M - _bore_y(yb, -Bt, xh, w / 2.0, sd, d['sink'], hd, -1, 4 * n)
            facts.append((T('Schraube'), T('von unten ins Brett, %s mm von der Kante') % _num(xh, 1)))
    facts.append((T('Passt auf Bretter von'), T('%s mm Dicke (Öffnung %s mm)') % (_num(float(d['board_t']), 1), _num(Bt, 1))))
    fixed = [('line', rin + 0.1 * dep, 0.0, dep, 0.0, 0.08, 'y'), ('line', 0.0, -0.6 * Bt, 0.0, -0.4 * Bt, 0.08, 'x')]
    anchors += [('im unteren Schenkel der Klammer', xc / 2.0, yb + lb / 2.0), ('im Steg der Klammer', -lb / 2.0, -Bt / 2.0), ('im oberen Schenkel der Klammer', dep / 3.0, lt / 2.0),
                ('in der Ecke der Klammer', -lb / 2.0, yb + lb / 2.0), ('in der Ecke der Klammer', -lb / 2.0, lt / 2.0)]
    _capacity(d, prof, w, fixed, [load], anchors, facts, notes, min(t, lt))
    if mount == 'clamp' and lt > 5.0:
        notes.append(T('Eine dicke Klammer federt kaum - zum Klemmen lieber 3 bis 4 mm.'))
    _thin_notes(d, notes, t)
    return _finish(d, M, facts, notes)


# ---------------------------------------------------------------- Lochwandhaken
def peg_sizes(d):
    """Zapfen fuer die Lochwand -> (Dicke in der Hoehe, Breite, Luft): so, dass der abgewinkelte obere Zapfen durch das Loch
    geschwenkt werden kann (Schenkel hoechstens 0,7 x Loch) und ein rechteckiger Zapfen in ein rundes Loch passt."""
    D = float(d['hole'])
    play = 0.5
    tp = min(0.7 * D, D - play - 0.4)
    wp = math.sqrt(max((D - play) ** 2 - tp ** 2, 1.0)) if d['hole_form'] == 'round' else D - play
    return tp, min(wp, float(d['width'])), play


def peg(d):
    n = SEG[int(d.get('fine', 1))]
    w, pt = float(d['width']), float(d['plate_t'])
    D, pitch, Tb = float(d['hole']), float(d['pitch']), float(d['board_t'])
    tp, wp, play = peg_sizes(d)
    lock = float(d['lock'])
    ay = float(d['arm_y'])
    facts, notes = [], []
    cs, loads, top, bottom, xmax, anchors, rtop, rbot = _arms(dict(d, count=1), n, pt, -ay)
    y1 = tp / 2.0 + 2.0                                          # oberer Zapfen: Mitte bei y = 0
    y0 = min(-pitch - tp / 2.0 - 2.0, min(rbot, bottom) - 3.0)
    if rtop > y1 - 1.0:
        raise MechError(T('Der Haken sitzt zu hoch - „Haken unter oberem Loch“ vergrößern.'))
    plate = _plate_poly(0.0, pt, y0, y1, 1.2)
    body = closing(plate + cs, _fil(d), 4 * n)
    body = _clean(body - _rect(-50.0, y0 - 50.0, 0.0, y1 + 50.0))
    gap = Tb + 0.5
    up = _rect(-gap, -tp / 2.0, OV, tp / 2.0) + _rect(-gap - tp, -tp / 2.0, -gap, tp / 2.0 + lock)
    lowl = max(Tb + 1.5, 4.0)
    low = _rect(-lowl, -pitch - tp / 2.0, OV, -pitch + tp / 2.0)
    M = body.extrude(w) + (up + low).extrude(wp)                 # Zapfen schmaler als der Haken, unten buendig: liegt beim Drucken auf
    facts.append((T('Zapfen'), T('%s × %s mm für Löcher %s mm im Abstand %s mm; Platte bis %s mm dick') % (_num(tp, 1), _num(wp, 1), _num(D, 1), _num(pitch, 1), _num(Tb, 1))))
    fixed = [(0.0, 0.0, tp / 2.0 + 0.5, 'xy'), ('line', 0.0, y0, 0.0, y0 + 0.2 * (y1 - y0), 0.05, 'x')]
    # Nebenrechnung Zapfen: die Last will den Haken nach vorn kippen - der hochgebogene Schenkel haelt hinter der Platte dagegen
    _nm, _E, _nu, rm = _mat(d)
    s_zul = rm / SAFETY
    lever = max(1.0, -y0 * 0.9)                                  # Abstand oberer Zapfen - Abstuetzung unten
    xl = max(x for x, _y in loads)
    h_per_f = xl / lever                                         # Zug am oberen Zapfen je N Last
    f_bend = s_zul * wp * tp ** 2 / 6.0 / max(h_per_f * (lock / 2.0 + tp / 2.0), 1e-9)
    f_shear = s_zul / math.sqrt(3.0) * wp * tp / math.hypot(1.0, h_per_f)
    _capacity(d, body, w, fixed, loads, anchors + [('in der Platte', pt / 2.0, -pitch / 2.0)], facts, notes, min(float(d['arm_t']), pt),
              extra=[('am oberen Zapfen', min(f_bend, f_shear))])
    if wp < w - 0.01:
        notes.append(T('Die Zapfen sind schmaler als der Haken und sitzen an einer Seite - so liegt beim Drucken alles auf.'))
    notes.append(T('Lochwände unterscheiden sich - Lochgröße, Abstand und Plattendicke vor dem Druck nachmessen.'))
    _thin_notes(d, notes, float(d['arm_t']))
    return _finish(d, M, facts, notes)


# ---------------------------------------------------------------- S-Haken
def _s_layout(d):
    t = float(d['arm_t'])
    r1, r2 = float(d['d_top']) / 2.0 + t / 2.0, float(d['d_bot']) / 2.0 + t / 2.0
    Dc = max(float(d['length']), r1 + r2 + 1.0)
    ny = -(r1 + r2) / Dc
    nx = -math.sqrt(max(0.0, 1.0 - ny * ny))
    T1 = np.array([r1 * nx, Dc + r1 * ny])                        # Tangentenpunkt am oberen Kreis (links unten)
    T2 = np.array([-r2 * nx, -r2 * ny])                           # am unteren Kreis (rechts oben)
    a1 = math.degrees(math.atan2(T1[1] - Dc, T1[0])) % 360.0      # 180 ... 270
    a2 = math.degrees(math.atan2(T2[1], T2[0])) % 360.0           # 0 ... 90
    return t, r1, r2, Dc, T1, T2, a1, a2


def s_hook(d):
    n = SEG[int(d.get('fine', 1))]
    w = float(d['width'])
    t, r1, r2, Dc, T1, T2, a1, a2 = _s_layout(d)
    facts, notes = [], []
    if float(d['length']) < r1 + r2 + 1.0:
        notes.append(T('Der Abstand der Mitten wurde vergrößert - die beiden Bögen brauchen Platz.'))
    top = d['top']
    wb = float(d['wrap_bot'])
    bot = _arc((0.0, 0.0), r2, a2, a2 - (a2 + 180.0 + wb), n)     # im Uhrzeigersinn: rechts oben -> unten -> links, Umgriff darueber hinaus
    if top == 'ring':
        ring = mf.CrossSection.circle(r1 + t / 2.0, 8 * n) - mf.CrossSection.circle(r1 - t / 2.0, 8 * n)
        cs = ring.translate((0.0, Dc)) + _band(np.vstack([[T1], bot]), t)
        gap_top = 0.0
    else:
        if top == 'clip':
            want = max(0.5, min(0.98, float(d['clip']) / 100.0)) * float(d['d_top'])
        else:
            want = None
        a_end, gap_top = -float(d['wrap_top']), None
        stem = np.array([T1 + (T2 - T1) * s for s in np.linspace(0.0, 1.0, 40)])
        cand = np.arange(-1.0, a1 - 360.0 + 20.0, -1.0) if want is not None else [a_end]
        for a in cand:                                            # Oeffnung = Luft zwischen dem runden Ende des Bogens und dem Mittelstueck
            tipc = np.array([r1 * math.cos(math.radians(a)), Dc + r1 * math.sin(math.radians(a))])
            g = float(np.min(np.hypot(*(stem - tipc).T))) - t
            a_end, gap_top = float(a), g
            if want is not None and g <= want:
                break
        arc_top = _arc((0.0, Dc), r1, a_end, a1, n)               # vom Ende ueber oben nach links unten zum Tangentenpunkt
        cs = _band(np.vstack([arc_top, bot]), t)
    rf = min(float(d['fillet']), 0.45 * min(float(d['d_top']), float(d['d_bot'])))
    if top != 'ring':
        rf = min(rf, max(0.0, (gap_top - 0.6) / 2.0))            # die Oeffnung der Klemme darf beim Ausrunden nicht zugehen
    cs = _clean(closing(cs, rf, 4 * n))
    M = cs.extrude(w)
    ri1, ri2 = r1 - t / 2.0, r2 - t / 2.0
    fixed = [(0.0, Dc + ri1, max(1.5, 0.35 * t), 'xy')]
    anchors = [('im oberen Bogen', -r1, Dc), ('am Mittelstück', 0.0, Dc / 2.0), ('im unteren Bogen', r2, 0.0), ('oben am Scheitel', 0.0, Dc + r1),
               ('unten am Scheitel', 0.0, -r2)]
    _capacity(d, cs, w, fixed, [(0.0, -ri2)], anchors, facts, notes, t)
    if top == 'clip':
        facts.append((T('Klemmt auf Stangen'), T('Ø %s mm (Öffnung %s mm)') % (_num(float(d['d_top']), 1), _num(max(gap_top, 0.0), 1))))
        if gap_top > float(d['clip']) / 100.0 * float(d['d_top']) + 0.6:
            notes.append(T('So eng lässt sich die Klemme bei diesen Maßen nicht schließen - der Abstand der Mitten ist zu groß oder die Stange zu dick.'))
    elif top == 'ring':
        facts.append((T('Öse'), T('Innen Ø %s mm') % _num(float(d['d_top']), 1)))
    else:
        facts.append((T('Hängt über Stangen bis'), 'Ø %s mm' % _num(float(d['d_top']), 1)))
    _thin_notes(d, notes, t)
    return _finish(d, M, facts, notes)


def hook(d):
    """-> dict(parts, facts, notes) wie die anderen Mechanik-Generatoren"""
    st = d['style']
    if st == 'hk_wall':
        return wall(d)
    if st == 'hk_ceil':
        return ceil(d)
    if st == 'hk_door':
        return door(d)
    if st == 'hk_shelf':
        return shelf(d)
    if st == 'hk_peg':
        return peg(d)
    return s_hook(d)
