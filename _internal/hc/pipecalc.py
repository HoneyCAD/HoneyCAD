# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rohradapter (seit 0.182.0) - Rechnung ohne Tk fuer den Generator-Baukasten (hc.mechgen, Fenster hc.mechmode).

Zwei Enden, dazwischen die Verjuengung und auf Wunsch ein Bogen. Eingegeben wird je Ende das Mass des ROHRS:
  'over'  Aussenmass des Rohrs: der Adapter sitzt aussen darueber (innen = Mass + Toleranz rundum)
  'in'    Innenmass des Rohrs:  der Adapter steckt darin          (aussen = Mass - Toleranz rundum)
Die Wanddicke je Ende bestimmt das andere Mass.

Laenge = Ende 1 + Verjuengung + Ende 2, gemessen an der Rohrmitte. Ein Bogen kommt dazu, statt davon etwas wegzunehmen - die geraden
Stuecke, auf denen die Rohre sitzen, bleiben also gleich lang, egal welcher Winkel gewaehlt ist. Der Radius wird an der Innenseite des
Bogens gemessen; so ist jeder Wert baubar (Rohrmitte = Aussenradius + Innenradius der Biegung).

Koerper: der Umriss der Wand (Strecke laengs der Rohrmitte, Radius) laeuft als geschlossener Zug einmal innen hinauf und aussen
zurueck; jeder Punkt wird ein Kreis senkrecht zur Rohrmitte. Das gibt ein geschlossenes Netz ohne Bool'sche Rechnung.
Die Verjuengung ist innen und aussen gegeneinander versetzt, damit die Wand auch auf der Schraege ihre volle Dicke hat.
Anschlag: kommt das Rohr nicht von selbst an der Verjuengung zum Stehen, haelt es ein Ring mit 45-Grad-Flanken. Sitzt der Bogen direkt am
Ende, steht das Rohr vor ihm an einem Absatz und der Bogen laeuft mit dem engeren Mass weiter wie bei einer Muffe. (Der Bogen allein haelt
nicht: ein Rohr mit 0,15 mm Luft rutscht rund 5 mm hinein und klemmt dann schief - gemessen.)
Der Bogen hat ueberall denselben Durchmesser; sitzt er "in der Verjuengung", teilt er sie in der Mitte. (Liefe die Verjuengung durch den
Bogen hindurch, wuerde sie an seiner Innenseite gestaucht und die Wand dort bis auf ein Fuenftel duenn - gemessen.)
"""
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from .gearcalc import MechError
from .i18n import T

FITS = [('over', 'Außenmaß'), ('in', 'Innenmaß')]
BENDS = [('none', 'Keine'), ('30', '30°'), ('45', '45°'), ('90', '90°'), ('own', 'Eigener Winkel')]
PLACES = [('a', 'An Ende 1'), ('cone', 'In der Verjüngung'), ('b', 'An Ende 2')]
SAG = {0: 0.06, 1: 0.02, 2: 0.008, 3: 0.003}     # so weit weichen die geraden Stuecke eines Kreises hoechstens ab (mm)
FLAT = 1.0                                       # Breite des Anschlags auf seinem Grat
STEEP = 1.2                                      # Laenge der Verjuengung je mm Radius, wenn sie von selbst gewaehlt wird (40 Grad)
OVER_MAX = 46.0                                  # bis hier druckt eine Schraege ohne Stuetzen (45 Grad und etwas Rechenrand)
_num = gc._num


def angle_of(d):
    """Winkel des Bogens in Grad, 0 = gerade"""
    return 0.0 if d['bend'] == 'none' else float(d['angle']) if d['bend'] == 'own' else float(d['bend'])


def end_radii(d, e):
    """-> (innen, aussen) Radius des Adapters am Ende e ('a' oder 'b')"""
    r, w, tol = float(d[e + '_d']) / 2.0, float(d[e + '_w']), float(d['tol'])
    if d[e + '_fit'] == 'over':
        return r + tol, r + tol + w
    return r - tol - w, r - tol


def _zone(s0, s1, r1, r2, lip1, lip2, h):
    """Eine Seite der Verjuengung von (s0, r1) nach (s1, r2); lip1/lip2 = Anschlag am Anfang/Ende (h mit Vorzeichen: innen nach innen)"""
    p = [(s0, r1)]
    if lip1:
        p.append((s0 + abs(h), r1 + h))
        p.append((s0 + abs(h) + 0.5 * FLAT, r1 + h))
    if lip2:
        p.append((s1 - abs(h) - 0.5 * FLAT, r2 + h))
        p.append((s1 - abs(h), r2 + h))
    p.append((s1, r2))
    return p


def _lip_len(lip1, lip2, h):
    n = int(lip1) + int(lip2)
    return n * (abs(h) + 0.5 * FLAT) + (0.5 * FLAT if n == 1 else 0.0)


def _at(pts, s):
    """Radius des Zugs (s, r) an der Stelle s"""
    return float(np.interp(s, [p[0] for p in pts], [p[1] for p in pts]))


def _insert(pts, s, run):
    """An der Stelle s ein Stueck der Laenge run mit gleichbleibendem Radius einfuegen"""
    r = _at(pts, s)
    return [p for p in pts if p[0] < s - 1e-9] + [(s, r), (s + run, r)] + [(q + run, x) for q, x in pts if q > s + 1e-9]


def layout(d):
    """Alle Masse laengs der Rohrmitte. -> dict (siehe unten), Hinweise"""
    notes = []
    (i1, o1), (i2, o2) = end_radii(d, 'a'), end_radii(d, 'b')
    for k, r in ((1, i1), (2, i2)):
        if r < 1.0:
            raise MechError(T('Ende %d: Die Wand ist zu dick, innen bleibt kein Durchgang. Wand dünner oder Rohr größer machen.') % k)
    L, th, place = float(d['length']), math.radians(angle_of(d)), d['bend_at']
    # ---- Anschlag: noetig, wo weder Verjuengung noch Bogen das Rohr aufhalten
    h = min(2.0, max(0.8, 0.08 * min(d['a_d'], d['b_d'])), 0.35 * min(i1, i2))
    step = {e: h if d['stop'] and th > 0.0 and place == e else 0.0 for e in 'ab'}        # Absatz vor dem Bogen
    j1, j2 = i1 - step['a'] * (d['a_fit'] == 'over'), i2 - step['b'] * (d['b_fit'] == 'over')      # Masse hinter dem Absatz
    p1, p2 = o1 + step['a'] * (d['a_fit'] == 'in'), o2 + step['b'] * (d['b_fit'] == 'in')
    stops, lips = {}, {}
    for e in 'ab':
        over = d[e + '_fit'] == 'over'
        mine, far = ((i1, j2) if over else (o1, p2)) if e == 'a' else ((i2, j1) if over else (o2, p1))
        if th > 0.0 and place == e:
            stops[e] = 'step' if d['stop'] else 'bend'
        elif (mine - far if over else far - mine) >= h - 1e-9:
            stops[e] = 'cone'
        else:
            stops[e] = 'ring' if d['stop'] else 'none'
        lips[e] = stops[e] == 'ring'
    li = (lips['a'] and d['a_fit'] == 'over', lips['b'] and d['b_fit'] == 'over')        # Ring innen
    lo = (lips['a'] and d['a_fit'] == 'in', lips['b'] and d['b_fit'] == 'in')            # Ring aussen
    # ---- Laenge der Verjuengung
    def want(r1, r2, l1, l2, hs):
        return _lip_len(l1, l2, h) + STEEP * abs((r2 + hs * l2) - (r1 + hs * l1))
    least = max(_lip_len(li[0], li[1], h), _lip_len(lo[0], lo[1], h))
    dr = max(abs(j2 - j1), abs(p2 - p1))
    C = float(d['cone'])
    if C <= 0.0:
        C = max(want(j1, j2, li[0], li[1], -h), want(p1, p2, lo[0], lo[1], h))
    least = max(least + (0.3 * dr if least > 0.0 else 0.0), 0.2 * dr)                    # flacher als rund 80 Grad wird sie nie
    if C < least - 1e-9:
        if d['cone'] > 0.0:
            notes.append(T('Die Verjüngung braucht hier mindestens %s mm.') % _num(math.ceil(least * 10.0 - 1e-6) / 10.0, 1))
        C = least
    m = min(5.0, 0.2 * L)                                        # so viel bleibt an jedem Ende mindestens gerade

    def shift(c):
        """Versatz zwischen innen und aussen (je Ende): so bleibt die Wand senkrecht zur Schraege gemessen gleich dick"""
        a = math.atan2(j2 - j1, c) if c > 1e-9 else 0.0
        t = math.tan(a / 2.0)
        return float(d['a_w']) * t, float(d['b_w']) * t

    def room(c):
        v1, v2 = shift(c)
        return L - 2.0 * m - step['a'] - step['b'] - max(abs(v1), abs(v2)) - c
    if room(C) < 0.0:                                            # passt nicht: so lang wie moeglich
        if room(least) < 0.0:
            need = least + step['a'] + step['b'] + max(abs(v) for v in shift(least))
            need = need + 10.0 if need >= 15.0 else need / 0.6
            raise MechError(T('Der Adapter ist zu kurz für diese Verjüngung: mindestens %s mm.') % _num(math.ceil(need), 0))
        a, b = least, C
        for _ in range(50):
            q = 0.5 * (a + b)
            a, b = (q, b) if room(q) >= 0.0 else (a, q)
        C = a
        notes.append(T('Die Verjüngung ist auf %s mm begrenzt - mehr passt bei dieser Länge nicht.') % _num(math.floor(C * 10.0) / 10.0, 1))
    v1, v2 = shift(C)
    v = max(abs(v1), abs(v2))
    z0 = m + step['a'] + v / 2.0 + room(C) * float(d['pos']) / 100.0
    z1 = z0 + C
    zi, zo = (z0 + v1 / 2.0, z1 + v2 / 2.0), (z0 - v1 / 2.0, z1 - v2 / 2.0)
    lo_z, hi_z = min(zi[0], zo[0]), max(zi[1], zo[1])
    ci, co = [], []
    c1, c2 = min(1.0, 0.4 * float(d['a_w']), 0.3 * m), min(1.0, 0.4 * float(d['b_w']), 0.3 * m)      # Einfuehrschraegen
    ci += [(0.0, i1 + c1), (c1, i1)] if d['a_fit'] == 'over' else [(0.0, i1)]
    co += [(0.0, o1 - c1), (c1, o1)] if d['a_fit'] == 'in' else [(0.0, o1)]
    if step['a']:
        ci += [(lo_z - h, i1), (lo_z, j1)] if j1 != i1 else []
        co += [(lo_z - h, o1), (lo_z, p1)] if p1 != o1 else []
    ci += _zone(zi[0], zi[1], j1, j2, li[0], li[1], -h)
    co += _zone(zo[0], zo[1], p1, p2, lo[0], lo[1], h)
    if step['b']:
        ci += [(hi_z, j2), (hi_z + h, i2)] if j2 != i2 else []
        co += [(hi_z, p2), (hi_z + h, o2)] if p2 != o2 else []
    ci += [(L - c2, i2), (L, i2 + c2)] if d['b_fit'] == 'over' else [(L, i2)]
    co += [(L - c2, o2), (L, o2 - c2)] if d['b_fit'] == 'in' else [(L, o2)]
    # ---- Bogen: ein Stueck mit gleichbleibendem Durchmesser an der gewaehlten Stelle einfuegen
    s_arc, arc, Rc = 0.0, 0.0, 0.0
    if th > 0.0:
        s_arc = {'a': lo_z, 'b': hi_z, 'cone': 0.5 * (z0 + z1)}[place]
        Rc = _at(co, s_arc) + float(d['bend_r'])
        arc = Rc * th
        ci, co = _insert(ci, s_arc, arc), _insert(co, s_arc, arc)
    depth = {'a': lo_z - step['a'] if place == 'a' and th > 0.0 else zi[0] if d['a_fit'] == 'over' else zo[0],
             'b': L - (hi_z + step['b'] if place == 'b' and th > 0.0 else zi[1] if d['b_fit'] == 'over' else zo[1])}
    return dict(inner=ci, outer=co, total=L + arc, th=th, arc=arc, s_arc=s_arc, Rc=Rc, cone=C, h=h, stops=stops, depth=depth, radii=((i1, o1), (i2, o2)),
                bore=2.0 * min(r for _s, r in ci)), notes


def frame(P, s):
    """Punkt der Rohrmitte und Richtung nach aussen (in der Biegeebene x-z) an der Strecke s. -> (x, z, nx, nz)"""
    s = np.asarray(s, dtype=np.float64)
    if P['arc'] <= 0.0:
        return np.zeros_like(s), s, np.ones_like(s), np.zeros_like(s)
    a = np.clip((s - P['s_arc']) / P['Rc'], 0.0, P['th'])
    rest = np.maximum(0.0, s - P['s_arc'] - P['arc'])
    x = P['Rc'] * (1.0 - np.cos(a)) + rest * math.sin(P['th'])
    z = np.minimum(s, P['s_arc']) + P['Rc'] * np.sin(a) + rest * math.cos(P['th'])
    return x, z, np.cos(a), -np.sin(a)


def _cut(pts, stations):
    """Zug (s, r) an den Stationen des Bogens teilen; doppelte Punkte fallen weg"""
    out = [pts[0]]
    for (s0, r0), (s1, r1) in zip(pts[:-1], pts[1:]):
        if s1 > s0 + 1e-9:
            for s in stations:
                if s0 + 1e-6 < s < s1 - 1e-6:
                    out.append((float(s), r0 + (r1 - r0) * (s - s0) / (s1 - s0)))
        if abs(s1 - out[-1][0]) > 1e-7 or abs(r1 - out[-1][1]) > 1e-7:
            out.append((s1, r1))
    return out


def _side(P, pts, s0, s1):
    """Umriss des Stuecks von s0 bis s1 in der Biegeebene (CrossSection), fuer die Pruefung, ob sich die Enden beruehren"""
    q = [p for p in _cut(pts, [s0, s1]) if s0 - 1e-6 <= p[0] <= s1 + 1e-6]
    s, r = np.array([p[0] for p in q]), np.array([p[1] for p in q])
    x, z, nx, nz = frame(P, s)
    A = np.stack([x + r * nx, z + r * nz], axis=1)
    B = np.stack([x - r * nx, z - r * nz], axis=1)
    return mf.CrossSection([np.concatenate([A, B[::-1]]).tolist()], mf.FillRule.NonZero)


def _body(P, fine):
    """Netz: Kreise laengs des geschlossenen Wandumrisses"""
    sag = SAG[fine]
    ro = max(r for _s, r in P['outer'])
    N = max(gc.QUALITY[fine]['ring'], int(math.ceil(math.pi / math.acos(1.0 - min(0.5, sag / ro)) / 4.0)) * 4)
    st = []
    if P['arc'] > 0.0:
        da = min(math.radians(6.0 - fine), 2.0 * math.acos(1.0 - min(0.5, sag / (P['Rc'] + ro))))
        k = max(3, int(math.ceil(P['th'] / da)))
        st = [P['s_arc'] + P['arc'] * i / k for i in range(k + 1)]
    loop = _cut(P['inner'], st) + _cut(P['outer'], st)[::-1]
    s, r = np.array([p[0] for p in loop]), np.array([p[1] for p in loop])
    x, z, nx, nz = frame(P, s)
    a = 2.0 * np.pi * np.arange(N) / N
    c, y = np.cos(a), np.sin(a)
    V = np.stack([x[:, None] + r[:, None] * nx[:, None] * c, r[:, None] * y, z[:, None] + r[:, None] * nz[:, None] * c], axis=2).reshape(-1, 3)
    K = len(loop)
    i, j = np.meshgrid(np.arange(K), np.arange(N), indexing='ij')
    i2, j2 = (i + 1) % K, (j + 1) % N
    p, q, u, w = (i * N + j).ravel(), (i * N + j2).ravel(), (i2 * N + j2).ravel(), (i2 * N + j).ravel()
    F = np.concatenate([np.stack([p, u, q], axis=1), np.stack([p, w, u], axis=1)])
    M = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(V), tri_verts=np.ascontiguousarray(F, dtype=np.uint64)))
    if M.volume() < 0.0:
        M = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(V), tri_verts=np.ascontiguousarray(F[:, ::-1], dtype=np.uint64)))
    return M


def overhang(M):
    """Groesster Ueberhang des stehenden Koerpers in Grad gegen die Senkrechte (0 = senkrecht, 90 = flache Decke); Aufstandsflaeche zaehlt nicht"""
    m = M.to_mesh64()
    V, F = np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts).astype(np.int64)
    Q = V[F]
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = (ln > 1e-6) & (Q[:, :, 2].max(axis=1) > float(V[:, 2].min()) + 1e-4)
    down = np.degrees(np.arcsin(np.clip(-n[ok, 2] / ln[ok], -1.0, 1.0)))
    return max(0.0, float(down.max())) if len(down) else 0.0


def pipe(d):
    """-> dict(parts, facts, notes, plan, over) - steht auf Ende 1, der Bogen neigt sich nach +x"""
    P, notes = layout(d)
    if P['th'] > math.pi / 2.0 + 1e-6:                           # bis 90 Grad koennen sich die Enden nicht beruehren
        A, B = _side(P, P['outer'], 0.0, P['s_arc']), _side(P, P['outer'], P['s_arc'] + P['arc'], P['total'])
        if (A ^ B.offset(0.5, mf.JoinType.Round, 2.0, 32)).area() > 0.01:
            raise MechError(T('Bei diesem Winkel stoßen die beiden Enden aneinander: Radius der Biegung größer oder Winkel kleiner machen.'))
    M = _body(P, int(d.get('fine', 1)))
    if M.is_empty() or M.status() != mf.Error.NoError:
        raise MechError(T('Der Rohradapter ließ sich mit diesen Maßen nicht aufbauen.'))
    over = overhang(M)
    facts = []
    how = {'cone': T('Anschlag: Verjüngung'), 'bend': T('bis zum Bogen'), 'step': T('Anschlag: Absatz'), 'ring': T('Anschlag: Ring'), 'none': T('ohne Anschlag')}
    for k, e in ((1, 'a'), (2, 'b')):
        i, o = P['radii'][k - 1]
        facts.append((T('Ende %d') % k, T('Adapter innen Ø %s, außen Ø %s mm, %s mm tief (%s)')
                      % (_num(2.0 * i, 2), _num(2.0 * o, 2), _num(P['depth'][e], 1), how[P['stops'][e]])))
    facts.append((T('Engste Stelle'), 'Ø %s mm' % _num(P['bore'], 2)))
    if P['arc'] > 0.0:
        facts.append((T('Biegung'), T('%s°, Radius in der Rohrmitte %s mm, Länge an der Rohrmitte mit Bogen %s mm')
                      % (_num(math.degrees(P['th']), 0), _num(P['Rc'], 1), _num(P['total'], 1))))
    facts.append((T('Drucklage'), T('steht auf Ende 1, ohne Stützen') if over <= OVER_MAX else
                  T('steht auf Ende 1, Stützen nötig (Überhang %s°)') % _num(over, 0)))
    return dict(parts=[dict(mesh=M, color=d['color'], name=T('Rohradapter'))], facts=facts, notes=notes, plan=P, over=over)
