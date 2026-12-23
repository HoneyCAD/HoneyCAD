# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Federn fuer den 3D-Druck (ohne Tk), seit 0.94.0: Druckfeder, Kegelfeder, Zugfeder, Schenkelfeder, Spiralfeder, Blattfeder,
Wellenfeder, Maeanderfeder, Planarfeder.

Aufbau:
  * Gewundene Federn (Druck, Kegel, Zug, Schenkel): der Drahtquerschnitt laeuft laengs der Mittellinie (_sweep). Er steht in der
    Ebene durch die Federachse (radial x axial) - so ist die Luft zwischen den Windungen genau Steigung minus Drahthoehe.
    Flache Endringe sind eigene Ringe mit derselben Teilung; die Wendel steigt aus ihrer Mitte heraus.
  * Flache Federn (Spirale, Blatt, Maeander, Planar): ein ebener Umriss (Band laengs einer Mittellinie, _strip) wird hochgezogen -
    sie liegen so, wie sie gedruckt werden; die Schichten laufen laengs des Bands.
  * Wellenfeder: gewellte Ringe, an den Scheiteln miteinander verschmolzen.

Kennwerte (Federrate, belastbarer Federweg) sind RICHTWERTE fuer massives Material: Formeln der Festigkeitslehre
(Schraubenfeder: Verdrehung des Drahts; Schenkel-, Spiral-, Blattfeder: Biegung; Wellenfeder: Biegebalken je halber Welle wie
bei Smalley) bzw. ein Stabmodell (frame_solve) fuer Maeander- und Planarfeder. Gedruckte Teile sind weicher und kriechen.
"""
import math

import manifold3d as mf
import numpy as np

from .gearcalc import MechError, _num, bore_of, closing, hole2d, hole_args, hole_extent, union3
from .i18n import T

PI = math.pi
# seg: Punkte je Windung / Kreis; sec: Ecken des runden Drahts; ds: Schrittweite ebener Kurven in mm
QUALITY = {0: dict(seg=28, sec=10, ds=1.0), 1: dict(seg=44, sec=14, ds=0.7), 2: dict(seg=72, sec=20, ds=0.45),
           3: dict(seg=120, sec=28, ds=0.3)}
GAP_MIN = 0.2                 # weniger Luft zwischen zwei Windungen verschmilzt beim Drucken sicher
GAP_WARN = 0.4

# Werkstoffe: Name, E-Modul (MPa), Querdehnzahl, Zugfestigkeit (MPa). Richtwerte aus Datenblaettern gedruckter Proben, liegend
# (Quellen und Streubreiten: Claude-Context/WISSEN/Federn.md). TPU: keine Festigkeitsgrenze (dehnt sich weit, nicht linear).
MAT = {'pla': ('PLA', 3000.0, 0.36, 50.0), 'petg': ('PETG', 2000.0, 0.38, 50.0), 'abs': ('ABS / ASA', 2000.0, 0.36, 35.0),
       'pa': ('Nylon', 1700.0, 0.39, 50.0), 'pc': ('PC', 2300.0, 0.37, 62.0), 'tpu': ('TPU 95A', 26.0, 0.48, None),
       'own': ('Eigener Wert', None, 0.36, None)}
MAT_ORDER = ['pla', 'petg', 'abs', 'pa', 'pc', 'tpu', 'own']
STYLES = ('spr_comp', 'spr_cone', 'spr_ext', 'spr_tors', 'spr_spiral', 'spr_leaf', 'spr_wave', 'spr_meander', 'spr_planar')


# ---------------------------------------------------------------- Werkstoff, Querschnitt
def material(d):
    """-> (E, G, Zugfestigkeit oder None) in MPa"""
    _name, _e, nu, rm = MAT.get(d.get('mat'), MAT['own'])
    E = float(d['emod'])
    return E, E / (2.0 * (1.0 + nu)), rm


def rect_J(a, b):
    """Drillwiderstand eines Rechtecks (Naeherung nach Saint-Venant / Roark)"""
    a, b = max(a, b), min(a, b)
    return a * b ** 3 * (1.0 / 3.0 - 0.21 * b / a * (1.0 - b ** 4 / (12.0 * a ** 4)))


def rect_Wt(a, b):
    """Widerstandsmoment gegen Verdrehen: groesste Schubspannung = Moment / Wt (in der Mitte der langen Seite)"""
    a, b = max(a, b), min(a, b)
    return a * b * b / (3.0 + 1.8 * b / a)


class Wire:
    """Drahtquerschnitt: w quer (radial bzw. Banddicke), h hoch (in Achsrichtung bzw. Bandbreite). Iu = Biegung, bei der sich die
    Hoehe h biegt (um die Querachse), Iv = Biegung, bei der sich die Breite w biegt (um die Achse laengs h)."""

    def __init__(self, w, h, round_=False, n=16):
        self.round = bool(round_)
        self.w, self.h = float(w), float(h)
        if self.round:
            dd = self.w
            a = np.arange(n) * (2.0 * PI / n) + PI / n
            self.prof = np.stack([np.cos(a), np.sin(a)], axis=1) * (dd / 2.0)
            self.A = PI * dd * dd / 4.0
            self.Iu = self.Iv = PI * dd ** 4 / 64.0
            self.J = PI * dd ** 4 / 32.0
            self.Wu = self.Wv = PI * dd ** 3 / 32.0
            self.Wt = PI * dd ** 3 / 16.0
        else:
            w, h = self.w, self.h
            self.prof = np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
            self.A = w * h
            self.Iu, self.Iv = w * h ** 3 / 12.0, h * w ** 3 / 12.0
            self.J = rect_J(w, h)
            self.Wu, self.Wv = w * h * h / 6.0, h * w * w / 6.0
            self.Wt = rect_Wt(w, h)

    def sec(self):
        """Fuer frame_solve: lokale y-Achse = quer (w), z = hoch (h)"""
        return dict(A=self.A, Iy=self.Iu, Iz=self.Iv, J=self.J, Wy=self.Wu, Wz=self.Wv, Wt=self.Wt, round=self.round)


def _wire_of(d, q):
    if d.get('section') == 'round':
        return Wire(d['wire_d'], d['wire_d'], True, 2 * q['sec'])
    return Wire(d['wire_w'], d['wire_h'])


# ---------------------------------------------------------------- Koerper laengs einer Mittellinie
def _sweep(P, U, V, prof, closed=False):
    """Der Querschnitt prof (k, 2; konvex, um seine Mitte) laeuft laengs der Punkte P; an jedem Punkt spannen U und V seine Ebene
    auf. closed: Anfang und Ende sind verbunden (Ring). -> Manifold"""
    P, U, V = np.asarray(P, float), np.asarray(U, float), np.asarray(V, float)
    prof = np.asarray(prof, float)
    m, k = len(P), len(prof)
    X = (P[:, None, :] + prof[None, :, 0, None] * U[:, None, :] + prof[None, :, 1, None] * V[:, None, :]).reshape(-1, 3)
    j = np.arange(k)
    j1 = (j + 1) % k
    F = []
    for i in range(m if closed else m - 1):
        a0, a1 = i * k, ((i + 1) % m) * k
        F.append(np.stack([a0 + j, a0 + j1, a1 + j1], axis=1))
        F.append(np.stack([a0 + j, a1 + j1, a1 + j], axis=1))
    if not closed:
        c0 = len(X)
        X = np.vstack([X, P[0], P[-1]])
        top = (m - 1) * k
        F.append(np.stack([np.full(k, c0), j1, j], axis=1))
        F.append(np.stack([np.full(k, c0 + 1), top + j, top + j1], axis=1))
    F = np.concatenate(F)
    a, b, c = X[F[:, 0]], X[F[:, 1]], X[F[:, 2]]
    if float(np.einsum('ij,ij->i', a, np.cross(b, c)).sum()) < 0.0:      # Umlaufsinn so, dass das Volumen positiv ist
        F = F[:, ::-1]
    M = mf.Manifold(mf.Mesh(vert_properties=X.astype(np.float32), tri_verts=F.astype(np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise MechError(T('Die Feder ließ sich mit diesen Maßen nicht aufbauen.'))
    return M


def _angles(turns, seg, phi0=0.0):
    """Winkel einer Wendel: feste Teilung 2 pi / seg ab phi0 (damit die Flaechen von Ring und Wendel genau aufeinander liegen),
    das letzte Stueck kuerzer."""
    end = 2.0 * PI * turns
    st = 2.0 * PI / seg
    n = int(math.floor(end / st + 1e-9))
    a = [i * st for i in range(n + 1)]
    if end - a[-1] > 1e-7:
        a.append(end)
    return np.asarray(a) + phi0


def _helix(r1, r2, turns, z1, z2, seg):
    """Mittellinie einer (kegeligen) Wendel -> (P, U radial, V axial, Winkel)"""
    a = _angles(turns, seg)
    u = a / a[-1]
    r = r1 + (r2 - r1) * u
    c, s = np.cos(a), np.sin(a)
    P = np.stack([r * c, r * s, z1 + (z2 - z1) * u], axis=1)
    U = np.stack([c, s, np.zeros_like(a)], axis=1)
    V = np.zeros_like(P)
    V[:, 2] = 1.0
    return P, U, V, a


def _ring(r, z, seg, prof, extra=None):
    """Flacher geschlossener Ring mit dem Drahtquerschnitt; extra: ein weiterer Winkel, an dem eine Ecke liegen soll"""
    a = np.arange(seg) * (2.0 * PI / seg)
    if extra is not None:
        e = extra % (2.0 * PI)
        if np.min(np.abs((a - e + PI) % (2.0 * PI) - PI)) > 1e-7:
            a = np.sort(np.append(a, e))
    c, s = np.cos(a), np.sin(a)
    P = np.stack([r * c, r * s, np.full_like(a, z)], axis=1)
    U = np.stack([c, s, np.zeros_like(a)], axis=1)
    V = np.zeros_like(P)
    V[:, 2] = 1.0
    return _sweep(P, U, V, prof, closed=True)


def _slab(M, z0, z1):
    """Nur der Teil zwischen den Ebenen z0 und z1"""
    return M.trim_by_plane((0.0, 0.0, 1.0), z0).trim_by_plane((0.0, 0.0, -1.0), -z1)


# ---------------------------------------------------------------- Stabmodell
def frame_solve(P, yref, sec, E, G, bc, local=None):
    """Raeumliches Stabmodell (Biegung in zwei Ebenen, Verdrehung, Laengskraft) laengs der Punktkette P (n, 3).
    yref: Richtung der Querschnitts-Achse y je Stab ((3,) oder (n-1, 3)); sec: dict(A, Iy, Iz, J) - Iy gehoert zur Biegung in der
    Ebene x-z (um y), Iz zur Biegung in x-y. bc: {(Knoten, Freiheitsgrad 0..5): vorgegebener Wert} (0-2 Verschiebung, 3-5 Drehung).
    local: {Knoten: 3x3-Matrix}, deren Zeilen die Achsen sind, in denen die Freiheitsgrade dieses Knotens gezaehlt werden.
    -> (u (n, 6), Lagerkraefte (n, 6) - beides in den Achsen des Knotens, Schnittgroessen (n-1, 12) in Stabachsen)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
    P = np.asarray(P, float)
    n = len(P)
    m = n - 1
    dv = P[1:] - P[:-1]
    L = np.linalg.norm(dv, axis=1)
    ex = dv / L[:, None]
    yr = np.broadcast_to(np.asarray(yref, float), (m, 3))
    ey = yr - np.einsum('ij,ij->i', yr, ex)[:, None] * ex
    ey = ey / np.linalg.norm(ey, axis=1)[:, None]
    ez = np.cross(ex, ey)
    R = np.stack([ex, ey, ez], axis=1)
    ea, gj = E * sec['A'] / L, G * sec['J'] / L
    eiy, eiz = E * sec['Iy'] * np.ones(m), E * sec['Iz'] * np.ones(m)
    k = np.zeros((m, 12, 12))

    def put(i, j, v):
        k[:, i, j] = v
        k[:, j, i] = v
    put(0, 0, ea), put(6, 6, ea), put(0, 6, -ea)
    put(3, 3, gj), put(9, 9, gj), put(3, 9, -gj)
    a, b, c, e = 12.0 * eiz / L ** 3, 6.0 * eiz / L ** 2, 4.0 * eiz / L, 2.0 * eiz / L       # Biegung in x-y: v, Drehung um z
    put(1, 1, a), put(1, 5, b), put(1, 7, -a), put(1, 11, b), put(5, 5, c), put(5, 7, -b), put(5, 11, e)
    put(7, 7, a), put(7, 11, -b), put(11, 11, c)
    a, b, c, e = 12.0 * eiy / L ** 3, 6.0 * eiy / L ** 2, 4.0 * eiy / L, 2.0 * eiy / L       # Biegung in x-z: w, Drehung um y
    put(2, 2, a), put(2, 4, -b), put(2, 8, -a), put(2, 10, -b), put(4, 4, c), put(4, 8, b), put(4, 10, e)
    put(8, 8, a), put(8, 10, b), put(10, 10, c)
    Tm = np.zeros((m, 12, 12))
    for q in range(4):
        Tm[:, 3 * q:3 * q + 3, 3 * q:3 * q + 3] = R
    Q = np.tile(np.eye(3), (n, 1, 1))                                    # Achsen der Knoten-Freiheitsgrade
    for node, mat in (local or {}).items():
        Q[node] = np.asarray(mat, float)
    Gm = np.zeros((m, 12, 12))                                           # Knotenachsen -> Weltachsen
    for q in range(4):
        Gm[:, 3 * q:3 * q + 3, 3 * q:3 * q + 3] = np.transpose(Q[:-1] if q < 2 else Q[1:], (0, 2, 1))
    TG = Tm @ Gm
    Kg = np.transpose(TG, (0, 2, 1)) @ k @ TG
    idx = (6 * np.arange(m)[:, None] + np.arange(12)[None, :])
    rows = np.repeat(idx, 12, axis=1).ravel()
    cols = np.tile(idx, (1, 12)).ravel()
    K = coo_matrix((Kg.ravel(), (rows, cols)), shape=(6 * n, 6 * n)).tocsr()
    u = np.zeros(6 * n)
    fixed = np.zeros(6 * n, bool)
    for (node, dof), val in bc.items():
        u[6 * node + dof] = val
        fixed[6 * node + dof] = True
    free = ~fixed
    rhs = -(K[free][:, fixed] @ u[fixed])
    u[free] = spsolve(K[free][:, free].tocsc(), rhs)
    react = K @ u
    ue = u[idx]
    f = np.einsum('mij,mj->mi', k @ TG, ue)
    return u.reshape(n, 6), react.reshape(n, 6), f


def frame_stress(f, sec):
    """Groesste Vergleichsspannung (von Mises) aus den Schnittgroessen von frame_solve"""
    out = 0.0
    for o in (0, 6):
        N, Mx, My, Mz = np.abs(f[:, o]), np.abs(f[:, o + 3]), np.abs(f[:, o + 4]), np.abs(f[:, o + 5])
        if sec.get('round'):
            sig = N / sec['A'] + np.hypot(My, Mz) / sec['Wy']
        else:
            sig = N / sec['A'] + My / sec['Wy'] + Mz / sec['Wz']
        tau = Mx / sec['Wt']
        out = max(out, float(np.max(np.sqrt(sig ** 2 + 3.0 * tau ** 2))))
    return out


# ---------------------------------------------------------------- Texte
def _n(v, nd=1):
    return _num(v, nd)


def _sig(v):
    """Zahl mit etwa drei zaehlenden Stellen"""
    a = abs(v)
    return _num(v, 0 if a >= 100 else 1 if a >= 10 else 2 if a >= 1 else 3)


def _limit_note(notes, rm, s_lim, s_full, what):
    """Hinweis, wenn die Festigkeit vor dem vollen Federweg erreicht ist"""
    if rm is not None and s_full is not None and s_lim < s_full:
        notes.append(T('Die Festigkeit des Werkstoffs ist vor %s erreicht - die Feder verformt sich dann bleibend.') % T(what))


def _result(d, M, facts, notes):
    if d.get('hand') == 'l':
        M = M.mirror((0.0, 1.0, 0.0))
    return dict(parts=[dict(mesh=M, color=d['color'], name=T(LABEL[d['style']]))], facts=facts, notes=notes)


LABEL = {'spr_comp': 'Druckfeder', 'spr_cone': 'Kegelfeder', 'spr_ext': 'Zugfeder', 'spr_tors': 'Schenkelfeder',
         'spr_spiral': 'Spiralfeder', 'spr_leaf': 'Blattfeder', 'spr_wave': 'Wellenfeder', 'spr_meander': 'Mäanderfeder',
         'spr_planar': 'Planarfeder'}


# ---------------------------------------------------------------- Druckfeder, Kegelfeder, Zugfeder
def coil_layout(d):
    """Masse der Wendel einer Druck-, Kegel- oder Zugfeder -> dict (siehe unten)"""
    q = QUALITY[d['fine']]
    wire = _wire_of(d, q)
    st = d['style']
    r1 = d['dm'] / 2.0
    r2 = d['dm2'] / 2.0 if st == 'spr_cone' else r1
    n = float(d['turns'])
    h, w = wire.h, wire.w
    ring = st == 'spr_ext' or d.get('ends', 'ring') == 'ring'
    e = 0.2 * h if (wire.round and ring) else 0.0                # runder Draht: die Endringe werden plan geschnitten
    if min(r1, r2) - w / 2.0 < 0.5:
        raise MechError(T('Der Draht ist für diesen Durchmesser zu breit - innen bleibt kein Loch.'))
    ends_h = (3.0 * h - 2.0 * e) if ring else h                  # Laenge = Windungen x Steigung + ends_h
    if st == 'spr_ext':
        p = h + float(d['gap'])
        L0 = n * p + ends_h
    else:
        L0 = float(d['length'])
        p = (L0 - ends_h) / n
    nh = n + (2.0 * h / p if ring and p > 1e-9 else 0.0)         # Windungen der Wendel (mit den im Ring steckenden Stuecken)
    nested = abs(r2 - r1) / max(nh, 1e-9) >= w + GAP_MIN         # Kegel: die Windungen passen ineinander
    gap = p - h
    if p <= 0.02 or (not nested and gap < GAP_MIN - 1e-9):
        raise MechError(T('Die Windungen berühren sich. Länge mindestens %s mm - oder weniger Windungen, dünnerer Draht.')
                        % _n(n * (h + GAP_MIN) + ends_h))
    return dict(q=q, wire=wire, r1=r1, r2=r2, n=n, h=h, w=w, ring=ring, e=e, p=p, L0=L0, nh=nh, nested=nested, gap=gap,
                zc=h / 2.0 - e)


def coil_body(c):
    """Wendel mit (oder ohne) flache Endringe, Unterseite auf z = 0, Hoehe L0"""
    q, wire = c['q'], c['wire']
    P, U, V, a = _helix(c['r1'], c['r2'], c['nh'], c['zc'], c['L0'] - c['zc'], q['seg'])
    parts = [_sweep(P, U, V, wire.prof)]
    if c['ring']:
        parts.append(_ring(c['r1'], c['zc'], q['seg'], wire.prof))
        parts.append(_ring(c['r2'], c['L0'] - c['zc'], q['seg'], wire.prof, extra=a[-1]))
    M = union3(parts)
    if c['e'] > 0.0:
        M = _slab(M, 0.0, c['L0'])
    return M


def coil_formula(c, G):
    """Federrate (N/mm) nach der Lehrbuchformel: nur Verdrehung des Drahts, R = G J / Integral(r^3 dphi). Stimmt bei flacher
    Steigung auf etwa 2 %; bei steilen Windungen ist die Feder haerter (dort biegt sich der Draht mit). Dient als Gegenprobe."""
    r1, r2, n = c['r1'], c['r2'], c['n']
    return G * c['wire'].J / (n * PI * (r1 + r2) * (r1 * r1 + r2 * r2) / 2.0)


FEM_SEG = 72                  # Staebe je Windung im Stabmodell (unabhaengig von der Feinheit der Darstellung)


def coil_rate(c, E, G):
    """Stabmodell der federnden Windungen zwischen zwei gefuehrten Enden (Auflagen, die nicht kippen und sich nicht drehen):
    -> (Federrate N/mm, groesste Vergleichsspannung in MPa je mm Federweg)"""
    P, U, _V, _a = _helix(c['r1'], c['r2'], c['n'], 0.0, c['n'] * c['p'], FEM_SEG)
    n = len(P)
    bc = {(0, k): 0.0 for k in range(6)}
    bc.update({(n - 1, k): (-1.0 if k == 2 else 0.0) for k in range(6)})
    sec = c['wire'].sec()
    _u, r, f = frame_solve(P, (U[:-1] + U[1:]) / 2.0, sec, E, G, bc)
    return float(-r[n - 1, 2]), frame_stress(f, sec)


def compression(d):
    c = coil_layout(d)
    M = coil_body(c)
    E, G, rm = material(d)
    n = c['n']
    rate, sig_mm = coil_rate(c, E, G)
    s_block = (c['L0'] - 2.0 * c['h']) if c['nested'] else n * c['gap']
    facts, notes = [], []
    if d['style'] == 'spr_cone':
        facts.append((T('Außen-Ø unten / oben'), '%s / %s mm' % (_n(2 * c['r1'] + c['w']), _n(2 * c['r2'] + c['w']))))
    else:
        facts.append((T('Ø innen / außen'), '%s / %s mm' % (_n(2 * c['r1'] - c['w']), _n(2 * c['r1'] + c['w']))))
    facts.append((T('Steigung / Luft dazwischen'), '%s / %s mm' % (_n(c['p'], 2), _n(c['gap'], 2))))
    facts.append((T('Federrate (Richtwert)'), '%s N/mm' % _sig(rate)))
    facts.append((T('Federweg bis Block'), '%s mm (%s N)' % (_n(s_block), _sig(rate * s_block))))
    if rm is not None:
        s_lim = rm / sig_mm
        facts.append((T('Belastbar bis etwa'), '%s mm (%s N)' % (_n(min(s_lim, s_block)), _sig(rate * min(s_lim, s_block)))))
        _limit_note(notes, rm, s_lim, s_block, 'dem Block')
    if not c['nested'] and c['gap'] < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Windungen beim Drucken leicht.'))
    if c['L0'] > 4.0 * 2.0 * min(c['r1'], c['r2']):
        notes.append(T('Schlanke Feder: sie knickt beim Zusammendrücken seitlich aus - auf einem Dorn oder in einer Hülse führen.'))
    return _result(d, M, facts, notes)


def extension(d):
    c = coil_layout(d)
    q, wire = c['q'], c['wire']
    M = coil_body(c)
    r, h, w, L = c['r1'], c['h'], c['w'], c['L0']
    hb = h - c['e']
    over = L
    kind = d['eye']
    if kind != 'none':
        De = float(d['eye_d'])
        te = h
        if De + 2.0 * te > 2.0 * r + w + 1e-9:
            raise MechError(T('Die Öse ist größer als die Feder. Höchstens %s mm Innendurchmesser.') % _n(2.0 * r + w - 2.0 * te))
        re = De / 2.0 + te / 2.0
        if wire.round:
            eye = mf.CrossSection.circle(te / 2.0, 2 * q['sec']).translate((re, 0.0)).revolve(q['seg']).rotate((90.0, 0.0, 0.0))
        else:
            eye = (mf.CrossSection.circle(re + te / 2.0, q['seg']) - mf.CrossSection.circle(De / 2.0, q['seg'])).extrude(w)
            eye = eye.rotate((90.0, 0.0, 0.0)).translate((0.0, w / 2.0, 0.0))
        if kind == 'hook':                                               # Haken: seitlich offen
            a0, a1, far = math.radians(20.0), math.radians(80.0), 2.0 * (re + te)
            wedge = mf.CrossSection([[(0.0, 0.0), (far * math.sin(a0), far * math.cos(a0)), (far * math.sin((a0 + a1) / 2), far * math.cos((a0 + a1) / 2)),
                                      (far * math.sin(a1), far * math.cos(a1))][::-1]], mf.FillRule.NonZero).extrude(w + 2.0)
            eye = eye - wedge.rotate((90.0, 0.0, 0.0)).translate((0.0, w / 2.0 + 1.0, 0.0))
        eye = eye.translate((0.0, 0.0, -De / 2.0))                       # Loch endet an der Unterseite der Feder
        bar = mf.Manifold.cube((2.0 * r, w, hb)).translate((-r, -w / 2.0, 0.0))
        low = union3([eye, bar])
        M = union3([M, low, low.mirror((0.0, 0.0, 1.0)).translate((0.0, 0.0, L))])
        over = L + 2.0 * (De + te)
        M = M.translate((0.0, 0.0, De + te))
    E, G, rm = material(d)
    rate, sig_mm = coil_rate(c, E, G)
    facts = [(T('Länge über alles / Körper'), '%s / %s mm' % (_n(over), _n(L))),
             (T('Ø innen / außen'), '%s / %s mm' % (_n(2 * r - w), _n(2 * r + w))),
             (T('Federrate (Richtwert)'), '%s N/mm' % _sig(rate))]
    notes = []
    if rm is not None:
        s_lim = rm / sig_mm
        facts.append((T('Belastbar bis etwa'), '%s mm (%s N)' % (_n(s_lim), _sig(rate * s_lim))))
    if c['gap'] < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Windungen beim Drucken leicht.'))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Schenkelfeder
def torsion_layout(d):
    q = QUALITY[d['fine']]
    wire = _wire_of(d, q)
    r = d['dm'] / 2.0
    if r - wire.w / 2.0 < 0.5:
        raise MechError(T('Der Draht ist für diesen Durchmesser zu breit - innen bleibt kein Loch.'))
    frac = ((float(d['angle']) - 180.0) % 360.0) / 360.0                 # Winkel zwischen den Schenkeln -> Bruchteil einer Windung
    N = int(d['turns']) + frac
    p = wire.h + max(GAP_MIN, float(d['gap']))
    return dict(q=q, wire=wire, r=r, N=N, p=p, l1=float(d['leg1']), l2=float(d['leg2']))


def torsion_line(c):
    """Mittellinie: Schenkel 1, Wendel, Schenkel 2 -> (P, U, V)"""
    r, h = c['r'], c['wire'].h
    P, U, V, a = _helix(r, r, c['N'], h / 2.0, h / 2.0 + c['N'] * c['p'], c['q']['seg'])
    t0 = np.array([0.0, 1.0, 0.0])
    t1 = np.array([-math.sin(a[-1]), math.cos(a[-1]), 0.0])
    if c['l1'] > 0.01:
        P, U, V = np.vstack([P[0] - c['l1'] * t0, P]), np.vstack([U[0], U]), np.vstack([V[0], V])
    if c['l2'] > 0.01:
        P, U, V = np.vstack([P, P[-1] + c['l2'] * t1]), np.vstack([U, U[-1]]), np.vstack([V, V[-1]])
    return P, U, V


def torsion(d):
    c = torsion_layout(d)
    wire, r, N = c['wire'], c['r'], c['N']
    P, U, V = torsion_line(c)
    M = _sweep(P, U, V, wire.prof)
    bb = M.bounding_box()
    M = M.translate((0.0, 0.0, -bb[2]))
    E, _G, rm = material(d)
    Lw = math.hypot(2.0 * PI * r, c['p']) * N + (c['l1'] + c['l2']) / 3.0     # freie Schenkel biegen sich mit (zu einem Drittel)
    k_deg = E * wire.Iv / Lw * PI / 180.0                                # N mm je Grad
    facts = [(T('Ø innen / außen'), '%s / %s mm' % (_n(2 * r - wire.w), _n(2 * r + wire.w))),
             (T('Körperlänge / Windungen'), '%s mm / %s' % (_n(N * c['p'] + wire.h), _n(N, 2))),
             (T('Federrate (Richtwert)'), '%s N·mm/°' % _sig(k_deg))]
    notes = []
    if rm is not None:
        a_lim = rm * wire.Wv / k_deg
        facts.append((T('Belastbar bis etwa'), '%s° (%s N·mm)' % (_n(a_lim, 0), _sig(k_deg * a_lim))))
        facts.append((T('Dorn höchstens'), 'Ø %s mm' % _n((2 * r - wire.w) * N / (N + a_lim / 360.0) - 0.3)))
    if c['p'] - wire.h < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Windungen beim Drucken leicht.'))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- flache Federn: Baender in der Ebene
def _ccw(P):
    P = np.asarray(P, float)
    x, y = P[:, 0], P[:, 1]
    return P if float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) > 0.0 else P[::-1]


def _cs(P):
    return mf.CrossSection([_ccw(P).tolist()], mf.FillRule.Positive)


def _normals(C):
    C = np.asarray(C, float)
    t = np.gradient(C, axis=0)
    t = t / np.linalg.norm(t, axis=1)[:, None]
    return t, np.stack([-t[:, 1], t[:, 0]], axis=1)


def _strip(C, t):
    """Band der Dicke t laengs der ebenen Mittellinie C (m, 2) -> CrossSection. Der Kruemmungsradius muss groesser als t/2 sein."""
    C = np.asarray(C, float)
    _t, nrm = _normals(C)
    return _cs(np.vstack([C + nrm * t / 2.0, (C - nrm * t / 2.0)[::-1]]))


def _disc(c, r, seg=40):
    return mf.CrossSection.circle(r, seg).translate((float(c[0]), float(c[1])))


def _hole(d, key, c, turn=0.0):
    """Loch an der Stelle c in der eingestellten Form (d[key] Groesse, key_f Form, key_l Schlitzlaenge, key_r Drehung);
    turn dreht es zusaetzlich (Grad) - z. B. in die Richtung des Bands. -> CrossSection"""
    size, form, length, rot, _flat = hole_args(d, key)
    return hole2d(size, form, length, rot + turn, 0.0, 32).translate((float(c[0]), float(c[1])))


def _hole_span(d, key):
    """Ausdehnung des Lochs quer zu seiner eigenen Laengsrichtung (bei einem Schlitz laengs des Rings: seine Breite)"""
    size, form, length, rot, _flat = hole_args(d, key)
    b = hole2d(size, form, length, rot, 0.0, 32).bounds()
    return b[3] - b[1]


def _hole_r(d, key):
    """Halbmesser des Kreises, der das Loch umschliesst (fuer die Wand ringsum)"""
    size, form, length, _rot, _flat = hole_args(d, key)
    return hole_extent(size, form, length) / 2.0


def _arc(c, r, a0, a1, ds):
    """Punkte eines Kreisbogens um c von Winkel a0 nach a1 (Bogenmass), ohne den Anfangspunkt"""
    n = max(3, int(math.ceil(abs(a1 - a0) * r / ds)))
    a = a0 + (a1 - a0) * np.arange(1, n + 1) / n
    return np.stack([c[0] + r * np.cos(a), c[1] + r * np.sin(a)], axis=1)


def _length(C):
    C = np.asarray(C, float)
    return float(np.linalg.norm(C[1:] - C[:-1], axis=1).sum())


def _line3(C):
    C = np.asarray(C, float)
    return np.hstack([C, np.zeros((len(C), 1))])


def _yref(C):
    """Quer-Richtung (in der Ebene, senkrecht zum Band) je Stab fuer frame_solve"""
    C = np.asarray(C, float)
    dv = C[1:] - C[:-1]
    dv = dv / np.linalg.norm(dv, axis=1)[:, None]
    return np.stack([-dv[:, 1], dv[:, 0], np.zeros(len(dv))], axis=1)


# ---------------------------------------------------------------- Spiralfeder
def spiral_line(d):
    """Mittellinie der Spirale (von der Nabe nach aussen) -> (C, Schritt je Windung, Winkel)"""
    q = QUALITY[d['fine']]
    t, s = float(d['thick']), float(d['thick']) + float(d['gap'])
    ra = d['hub_d'] / 2.0 - t / 2.0
    a = _angles(float(d['turns']), max(q['seg'], 36))
    r = ra + s * a / (2.0 * PI)
    return np.stack([r * np.cos(a), r * np.sin(a)], axis=1), s, a


def spiral_rate(d):
    """Stabmodell des freien Bands: die Nabe dreht sich um 1 rad, das aeussere Ende ist gelenkig (Auge, Haken) oder fest (glatt).
    -> (Moment N mm je rad, Vergleichsspannung MPa je rad, freie Bandlaenge mm, freie Windungen)
    Ein gelenkiges Ende macht die Feder um etwa ein Viertel weicher als die Lehrbuchformel M = E I phi / L (gilt fuer ein festes)."""
    t, s = float(d['thick']), float(d['thick']) + float(d['gap'])
    turns = float(d['turns'])
    a0 = 2.0 * PI * t / s                                                # ab hier ist das Band frei von der Nabe
    if turns * 2.0 * PI <= a0 + 0.2:
        raise MechError(T('Die Spirale ist zu kurz - mehr Windungen wählen.'))
    a = np.linspace(a0, 2.0 * PI * turns, max(24, int(FEM_SEG * (turns - a0 / (2.0 * PI)))) + 1)
    r = (d['hub_d'] / 2.0 - t / 2.0) + s * a / (2.0 * PI)
    C = np.stack([r * np.cos(a), r * np.sin(a)], axis=1)
    E, G, _rm = material(d)
    W = Wire(t, float(d['width']))
    n = len(C)
    bc = {(0, 0): -C[0, 1], (0, 1): C[0, 0], (0, 2): 0.0, (0, 3): 0.0, (0, 4): 0.0, (0, 5): 1.0}
    bc.update({(n - 1, k): 0.0 for k in ((0, 1, 2, 3, 4) if d['end'] in ('eye', 'hook') else range(6))})
    _u, rr, f = frame_solve(_line3(C), _yref(C), W.sec(), E, G, bc)
    M = float(rr[0, 5] + C[0, 0] * rr[0, 1] - C[0, 1] * rr[0, 0])
    return M, frame_stress(f, W.sec()), _length(C), turns - a0 / (2.0 * PI)


def spiral(d):
    q = QUALITY[d['fine']]
    t, b, g = float(d['thick']), float(d['width']), float(d['gap'])
    hub, bo = float(d['hub_d']), float(d['bore'])
    if g < GAP_MIN - 1e-9:
        raise MechError(T('Die Windungen berühren sich - mehr Luft zwischen den Windungen wählen.'))
    if bo > 0.0 and hub - 2.0 * _hole_r(d, 'bore') < 2.0:
        raise MechError(T('Die Nabe ist für diese Bohrung zu klein (mindestens 1 mm Wand).'))
    C, _s, _a = spiral_line(d)
    tan, nrm = _normals(C)
    E_pt, tau, n_out = C[-1], tan[-1], -nrm[-1]                          # Ende der Spirale, Richtung, nach aussen
    cs = [mf.CrossSection.circle(hub / 2.0, max(q['seg'], 36))]
    holes = []
    end = d['end']
    if end == 'hook':                                                    # Haken: das Band biegt sich nach aussen um
        rh = max(1.5 * t, 2.0)
        cen = E_pt + n_out * rh
        a0 = math.atan2(E_pt[1] - cen[1], E_pt[0] - cen[0])
        C2 = np.vstack([C, _arc(cen, rh, a0, a0 - math.radians(200.0), q['ds'] / 2.0)])
        cs.append(_strip(C2, t))
        cs.append(_disc(C2[-1], t / 2.0, 16))
    else:
        cs.append(_strip(C, t))
        if end == 'eye':
            pr = _hole_r(d, 'eye_d') + max(t, 1.6)
            # Das Band laeuft gerade weiter bis neben die Mitte des Auges: seine Innenkante beruehrt den Kreis des Auges, aussen
            # fuellt eine Ausrundung die Ecke. (Bis 0.96.0 endete das Band stumpf VOR dem Auge - eine Ecke stand ueber, daneben
            # blieb eine Kerbe; Nutzer 2026-11-18: "hier fehlt ein Stueck".)
            cen = E_pt + tau * pr + n_out * (pr - t / 2.0)
            tail = np.vstack([C[-6:], E_pt + tau * (0.5 * pr), E_pt + tau * pr])
            cs.append(closing(_strip(tail, t) + _disc(cen, pr), min(t, 0.6 * pr)))
            holes.append(_hole(d, 'eye_d', cen, math.degrees(math.atan2(tau[1], tau[0]))))
        else:
            cs.append(_disc(E_pt, t / 2.0, 16))
    S = mf.CrossSection.batch_boolean(cs, mf.OpType.Add)
    for hcs in holes:
        S = S - hcs
    M = bore_of(S.extrude(b), d, 'bore', 'flat')
    _E, _G, rm = material(d)
    m_rad, sig_rad, L, n_free = spiral_rate(d)
    k_deg = m_rad * PI / 180.0
    # aufziehen, bis das Band Windung an Windung auf der Nabe liegt: dann fuellt es den Ring von der Nabe bis sqrt(rh^2 + L t / pi)
    n_solid = (math.sqrt((hub / 2.0) ** 2 + L * t / PI) - hub / 2.0) / t
    wind = max(0.0, (n_solid - n_free) * 360.0)
    facts = [(T('Freie Bandlänge'), '%s mm' % _n(L, 0)),
             (T('Federrate (Richtwert)'), '%s N·mm/°' % _sig(k_deg)),
             (T('Aufziehen, bis die Windungen anliegen'), T('etwa %s°') % _n(wind, 0))]
    notes = []
    if rm is not None:
        a_lim = rm / (sig_rad * PI / 180.0)
        facts.append((T('Belastbar bis etwa'), '%s° (%s N·mm)' % (_n(min(a_lim, wind), 0), _sig(k_deg * min(a_lim, wind)))))
        _limit_note(notes, rm, a_lim, wind, 'dem Anliegen der Windungen')
    if g < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Windungen beim Drucken leicht.'))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Blattfeder
def leaf_line(d):
    """Mittellinie der gewoelbten Blattfeder (von Auge zu Auge) -> C"""
    q = QUALITY[d['fine']]
    L, c = float(d['length']), float(d['camber'])
    if c < 0.02:
        n = max(8, int(L / q['ds']))
        return np.stack([np.linspace(-L / 2.0, L / 2.0, n + 1), np.zeros(n + 1)], axis=1)
    R = (L * L / 4.0 + c * c) / (2.0 * c)
    am = math.asin(min(1.0, (L / 2.0) / R))
    n = max(12, int(2.0 * am * R / q['ds']))
    th = np.linspace(-am, am, n + 1)
    return np.stack([R * np.sin(th), c - R * (1.0 - np.cos(th))], axis=1)


def leaf(d):
    t, b, L = float(d['thick']), float(d['width']), float(d['length'])
    E, _G, rm = material(d)
    W = Wire(t, b)
    facts, notes, cyl = [], [], []
    if d['form'] == 'bow':
        c = float(d['camber'])
        if c > L / 2.0:
            raise MechError(T('Die Wölbung ist zu hoch - höchstens die halbe Länge.'))
        if c > 0.02 and (L * L / 4.0 + c * c) / (2.0 * c) <= t / 2.0 + 0.2:
            raise MechError(T('Das Blatt ist für diese Wölbung zu dick.'))
        C = leaf_line(d)
        S = _strip(C, t)
        ed = float(d['eye_d'])
        if ed > 0.01:
            pr = _hole_r(d, 'eye_d') + max(t, 2.0)
            S = closing(S + _disc(C[0], pr) + _disc(C[-1], pr), min(t, 0.5 * pr))          # Ausrundung zwischen Blatt und Auge
            S = S - _hole(d, 'eye_d', C[0]) - _hole(d, 'eye_d', C[-1])
        else:
            S = S + _disc(C[0], t / 2.0, 16) + _disc(C[-1], t / 2.0, 16)
        if d['hole_d'] > 0.01:
            cyl.append((0.0, 'hole_d'))
        rate = 48.0 * E * W.Iv / L ** 3                                  # Balken auf zwei Stuetzen, Last in der Mitte
        sig_mm = rate * L / 4.0 / W.Wv
        facts.append((T('Federrate (Richtwert, Last in der Mitte)'), '%s N/mm' % _sig(rate)))
        s_full = c if c > 0.02 else None
        if s_full:
            facts.append((T('Federweg bis gestreckt'), '%s mm (%s N)' % (_n(s_full), _sig(rate * s_full))))
        what = 'der gestreckten Lage'
    else:
        lp, tp = float(d['pad']), max(float(d['pad_t']), t)
        S = mf.CrossSection.square((L, t)).translate((0.0, -t / 2.0)) + _disc((L, 0.0), t / 2.0, 16)
        S = S + mf.CrossSection.square((lp, tp)).translate((-lp, -tp / 2.0))
        rf = min((tp - t) / 2.0, t)
        if rf > 0.05:
            S = closing(S, rf)                                           # Ausrundung am Uebergang zum Block (weniger Kerbwirkung)
        nh = int(d['holes'])
        for i in range(nh):
            cyl.append((-lp * (i + 0.5) / nh, 'pad_hole'))
        rate = 3.0 * E * W.Iv / L ** 3                                   # einseitig eingespannter Balken, Last am Ende
        sig_mm = rate * L / W.Wv
        facts.append((T('Federrate (Richtwert, Last am Ende)'), '%s N/mm' % _sig(rate)))
        s_full, what = None, ''
    M = S.extrude(b)
    for x, key in cyl:                                                   # Loecher quer durch das Blatt (liegen beim Drucken waagerecht)
        if float(d[key]) > 0.01:
            if b < _hole_span(d, key) + 2.0:
                notes.append(T('Für das Loch ist die Feder zu schmal (Breite mindestens Loch + 2 mm) - weggelassen.'))
                continue
            bb = M.bounding_box()
            hole = _hole(d, key, (0.0, 0.0)).extrude(bb[4] - bb[1] + 2.0).rotate((-90.0, 0.0, 0.0))      # Form liegt in der Ebene Laenge x Breite
            M = M - hole.translate((x, bb[1] - 1.0, b / 2.0))
    if rm is not None:
        s_lim = rm / sig_mm
        s_show = min(s_lim, s_full) if s_full else s_lim
        facts.append((T('Belastbar bis etwa'), '%s mm (%s N)' % (_n(s_show), _sig(rate * s_show))))
        _limit_note(notes, rm, s_lim, s_full, what)
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Maeanderfeder
def meander_line(d):
    """Mittellinie: Lasche, halber Steg, n ganze Stege mit Boegen, halber Steg, Lasche -> (C, Y0, Schritt, rho)"""
    q = QUALITY[d['fine']]
    n, t, g, Wd = int(d['beams']), float(d['thick']), float(d['gap']), float(d['span'])
    s = t + g
    Y0 = Wd / 2.0 - s / 2.0 - t / 2.0                                    # bis hier laufen die Stege gerade
    rho = s / 2.0
    if Y0 < rho + 0.5:
        raise MechError(T('Die Feder ist für diese Stege zu schmal - breiter wählen oder Stege enger setzen.'))
    ds = q['ds'] / 2.0
    neck = max(s, 2.0)
    pts = [np.array([[-rho - neck, 0.0], [-rho, 0.0]])]
    pts.append(_arc((-rho, rho), rho, -PI / 2.0, 0.0, ds))               # Viertelbogen nach oben in den ersten halben Steg
    x, up = 0.0, True
    for i in range(n + 1):                                               # Kehre von Steg i zu Steg i + 1
        y = Y0 if up else -Y0
        pts.append(np.array([[x, y]]))
        pts.append(_arc((x + rho, y), rho, PI, 0.0, ds) if up else _arc((x + rho, y), rho, -PI, 0.0, ds))
        x += s
        up = not up
    if up:                                                               # letzter halber Steg kommt von unten
        pts.append(np.array([[x, -rho]]))
        pts.append(_arc((x + rho, -rho), rho, PI, PI / 2.0, ds))
    else:
        pts.append(np.array([[x, rho]]))
        pts.append(_arc((x + rho, rho), rho, -PI, -PI / 2.0, ds))
    pts.append(np.array([[x + rho + neck, 0.0]]))
    C = np.vstack(pts)
    return _densify(C, q['ds']), Y0, s, rho


def _densify(C, ds):
    """Lange gerade Stuecke unterteilen (fuer das Stabmodell und glatte Baender)"""
    out = [C[:1]]
    for i in range(len(C) - 1):
        L = float(np.linalg.norm(C[i + 1] - C[i]))
        k = max(1, int(math.ceil(L / (3.0 * ds))))
        out.append(C[i] + (C[i + 1] - C[i]) * (np.arange(1, k + 1) / k)[:, None])
    return np.vstack(out)


def meander_rate(d, C=None):
    """Stabmodell: beide Enden gelenkig (Bolzen im Auge), ein Ende um 1 mm in Laengsrichtung gezogen -> (N/mm, MPa je mm)"""
    if C is None:
        C = meander_line(d)[0]
    E, G, _rm = material(d)
    W = Wire(float(d['thick']), float(d['height']))
    n = len(C)
    bc = {(0, 0): 0.0, (0, 1): 0.0, (0, 2): 0.0, (0, 3): 0.0, (0, 4): 0.0,
          (n - 1, 0): 1.0, (n - 1, 1): 0.0, (n - 1, 2): 0.0, (n - 1, 3): 0.0, (n - 1, 4): 0.0}
    _u, r, f = frame_solve(_line3(C), _yref(C), W.sec(), E, G, bc)
    return float(r[n - 1, 0]), frame_stress(f, W.sec())


def meander(d):
    t, g, b = float(d['thick']), float(d['gap']), float(d['height'])
    if g < GAP_MIN - 1e-9:
        raise MechError(T('Die Stege berühren sich - mehr Luft zwischen den Stegen wählen.'))
    C = meander_line(d)[0]
    S = _strip(C, t)
    hd = float(d['hole_d']) if d['end'] == 'eye' else 0.0
    ends = (C[0], C[-1])
    if hd > 0.01:
        pr = _hole_r(d, 'hole_d') + max(t, 1.6)
        cen = (ends[0] + np.array([-pr + t / 2.0, 0.0]), ends[1] + np.array([pr - t / 2.0, 0.0]))
        S = closing(S + _disc(cen[0], pr) + _disc(cen[1], pr), min(t, 0.45 * g, 0.5 * pr))       # Ausrundung zwischen Steg und Lasche
        S = S - _hole(d, 'hole_d', cen[0]) - _hole(d, 'hole_d', cen[1])
    else:
        S = S + _disc(ends[0], t / 2.0, 16) + _disc(ends[1], t / 2.0, 16)
    M = S.extrude(b)
    rate, sig_mm = meander_rate(d, C)
    _E, _G, rm = material(d)
    n = int(d['beams'])
    facts = [(T('Federrate (Richtwert, in Längsrichtung)'), '%s N/mm' % _sig(rate)),
             (T('Druck: Stege berühren sich nach etwa'), '%s mm' % _n((n + 1) * g / 2.0))]
    notes = []
    if rm is not None:
        s_lim = rm / sig_mm
        facts.append((T('Belastbar bis etwa'), '± %s mm (%s N)' % (_n(s_lim), _sig(rate * s_lim))))
    if g < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Stege beim Drucken leicht.'))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Planarfeder
def planar_layout(d):
    q = QUALITY[d['fine']]
    ro, rw = d['d_out'] / 2.0, float(d['ring_w'])
    rh, aw, m = d['hub_d'] / 2.0, float(d['arm_w']), int(d['arms'])
    ri = ro - rw
    sweep = math.radians(float(d['sweep']))
    if ri - rh < aw + 2.0 * GAP_MIN:
        raise MechError(T('Zwischen Nabe und Ring ist kein Platz für die Arme - Ring schmaler, Nabe kleiner oder außen größer wählen.'))
    ra, rb = rh - aw / 2.0, ri + aw / 2.0                               # die Enden der Arme stecken in Nabe und Ring
    step_r = (rb - ra) * (2.0 * PI / m) / sweep                          # Abstand zweier Nachbararme laengs eines Radius
    slope = (rb - ra) / (sweep * (ra + rb) / 2.0)
    air = step_r / math.hypot(1.0, slope) - aw                           # Luft zwischen zwei Armen (quer gemessen)
    if air < GAP_MIN:
        raise MechError(T('Die Arme berühren sich - weniger Arme, kleinerer Umschlingungswinkel oder schmalere Arme.'))
    n = max(16, int(sweep * (ra + rb) / 2.0 / q['ds']))
    u = np.linspace(0.0, 1.0, n + 1)
    r = ra + (rb - ra) * u
    a = sweep * u
    C = np.stack([r * np.cos(a), r * np.sin(a)], axis=1)
    return dict(q=q, ro=ro, ri=ri, rh=rh, aw=aw, m=m, C=C, r=r, air=air, t=float(d['thick']), ra=ra, rb=rb, sweep=sweep)


def planar_rate(d, c=None):
    """Stabmodell eines Arms: am Ring fest, an der Nabe gefuehrt (hebt sich um 1 mm, ohne zu kippen) -> (N/mm aller Arme, MPa je mm)"""
    c = c or planar_layout(d)
    E, G, _rm = material(d)
    W = Wire(c['aw'], c['t'])
    u = np.linspace((c['rh'] - c['ra']) / (c['rb'] - c['ra']), (c['ri'] - c['ra']) / (c['rb'] - c['ra']), 161)   # nur das freie Stueck
    r, a = c['ra'] + (c['rb'] - c['ra']) * u, c['sweep'] * u
    C = np.stack([r * np.cos(a), r * np.sin(a)], axis=1)
    n = len(C)
    bc = {(0, k): (1.0 if k == 2 else 0.0) for k in range(6)}
    bc.update({(n - 1, k): 0.0 for k in range(6)})
    _u, r, f = frame_solve(_line3(C), _yref(C), W.sec(), E, G, bc)
    return float(r[0, 2]) * c['m'], frame_stress(f, W.sec())


def planar(d):
    c = planar_layout(d)
    q, m = c['q'], c['m']
    seg = max(q['seg'], 48)
    bo = float(d['bore'])
    if bo > 0.0 and 2.0 * c['rh'] - 2.0 * _hole_r(d, 'bore') < 2.0:
        raise MechError(T('Die Nabe ist für diese Bohrung zu klein (mindestens 1 mm Wand).'))
    arm = _strip(c['C'], c['aw'])
    cs = [mf.CrossSection.circle(c['ro'], 2 * seg) - mf.CrossSection.circle(c['ri'], 2 * seg), mf.CrossSection.circle(c['rh'], seg)]
    cs += [arm.rotate(360.0 * i / m) for i in range(m)]
    S = mf.CrossSection.batch_boolean(cs, mf.OpType.Add)
    S = closing(S, min(1.2, 0.4 * c['air'], 0.5 * c['aw']))             # die spitzen Winkel, in denen die Arme an Nabe und Ring ansetzen, ausrunden
    S = S - (mf.CrossSection.circle(c['ro'] + 5.0, 2 * seg) - mf.CrossSection.circle(c['ro'], 2 * seg))     # nichts ragt ueber den Rand
    nh, hd = int(d['holes']), float(d['hole_d'])
    notes = []
    if nh > 0 and hd > 0.01:
        if float(d['ring_w']) < _hole_span(d, 'hole_d') + 2.0:
            notes.append(T('Für die Löcher ist der Ring zu schmal (mindestens Loch + 2 mm) - weggelassen.'))
        else:
            rr = c['ro'] - float(d['ring_w']) / 2.0
            for i in range(nh):
                a = 2.0 * PI * (i + 0.5) / nh
                S = S - _hole(d, 'hole_d', (rr * math.cos(a), rr * math.sin(a)), math.degrees(a) + 90.0)       # Form laengs des Rings
    M = bore_of(S.extrude(c['t']), d, 'bore', 'flat')
    rate, sig_mm = planar_rate(d, c)
    _E, _G, rm = material(d)
    facts = [(T('Luft zwischen den Armen'), '%s mm' % _n(c['air'], 2)),
             (T('Federrate (Richtwert, senkrecht zur Scheibe)'), '%s N/mm' % _sig(rate))]
    if rm is not None:
        s_lim = rm / sig_mm
        facts.append((T('Belastbar bis etwa'), '± %s mm (%s N)' % (_n(s_lim), _sig(rate * s_lim))))
    if c['air'] < GAP_WARN:
        notes.append(T('Unter 0,4 mm Luft verkleben die Arme beim Drucken leicht.'))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Wellenfeder
WAVE_K = ((4.0, 3.88), (6.5, 2.9), (9.5, 2.3), (1e9, 2.13))               # Smalley: Faktor K je nach Wellen pro Umfang


def wave_layout(d):
    q = QUALITY[d['fine']]
    rm_, bw, t = d['dm'] / 2.0, float(d['width']), float(d['thick'])
    N, Z, H = int(d['waves']), int(d['layers']), float(d['wave_h'])
    if rm_ - bw / 2.0 < 0.5:
        raise MechError(T('Der Ring ist für diesen Durchmesser zu breit - innen bleibt kein Loch.'))
    a = (H - t) / 2.0                                                    # Ausschlag der Mittellinie
    if a < 0.15:
        raise MechError(T('Die Wellenhöhe muss größer sein als die Dicke (mindestens Dicke + 0,3 mm).'))
    fuse = min(0.4 * t, 0.3)                                             # so tief verschmelzen zwei Lagen am Scheitel
    return dict(q=q, r=rm_, bw=bw, t=t, N=N, Z=Z, a=a, fuse=fuse, pitch=2.0 * a + t - fuse, flat=bool(d['flat_ends']))


def wave_ring_line(c, k=0):
    """Mittellinie der Lage k -> (P, U, V)"""
    m = c['N'] * 2 * max(4, int(math.ceil(c['q']['seg'] * 0.75 / c['N'])))      # gerade Zahl je Welle: Tal UND Scheitel sind Ecken
    a = np.arange(m) * (2.0 * PI / m)
    co, si = np.cos(a), np.sin(a)
    z = c['a'] * np.cos(c['N'] * a + (PI if k % 2 else 0.0)) * (-1.0) + k * c['pitch']      # Lage 0 beginnt im Tal
    P = np.stack([c['r'] * co, c['r'] * si, z], axis=1)
    U = np.stack([co, si, np.zeros(m)], axis=1)
    V = np.zeros_like(P)
    V[:, 2] = 1.0
    return P, U, V


def wave_smalley(d, c=None):
    """Federrate nach der Formel von Smalley fuer Wellenfedern aus Stahlband (je halber Welle ein Biegebalken, Faktor K nach
    Wellenzahl, Lagen hintereinander) -> (N/mm, MPa je mm). Gegenprobe zum Stabmodell (weicht je nach Wellenzahl bis 25 % ab)."""
    c = c or wave_layout(d)
    E, _G, _rm = material(d)
    Dm, b, t, N, Z = 2.0 * c['r'], c['bw'], c['t'], c['N'], c['Z']
    K = next(k for lim, k in WAVE_K if N <= lim)
    rate = E * b * t ** 3 * N ** 4 * (Dm + b) / (K * Dm ** 3 * Z * (Dm - b))
    sig_n = 3.0 * PI * Dm / (4.0 * b * t * t * N * N)                    # Biegespannung je N Last
    return rate, sig_n * rate


def wave_rate(d, c=None):
    """Stabmodell einer halben Welle (vom Tal zum Scheitel) mit Spiegelbedingungen an beiden Enden; das Tal liegt auf, der Scheitel
    wird um 1 mm gedrueckt. Je Lage 2 N solcher Haelften nebeneinander, die Lagen hintereinander. -> (N/mm, MPa je mm)"""
    c = c or wave_layout(d)
    E, G, _rm = material(d)
    W = Wire(c['bw'], c['t'])
    N, h = c['N'], 48
    a = np.linspace(0.0, PI / N, h + 1)
    co, si = np.cos(a), np.sin(a)
    P = np.stack([c['r'] * co, c['r'] * si, -c['a'] * np.cos(N * a)], axis=1)
    U = np.stack([co, si, np.zeros(h + 1)], axis=1)
    ez = np.array([0.0, 0.0, 1.0])
    loc, bc = {}, {}
    for node, zval in ((0, 0.0), (h, -1.0)):
        loc[node] = np.stack([U[node], np.cross(ez, U[node]), ez])       # Achsen: radial, laengs des Umfangs, hoch
        bc.update({(node, 1): 0.0, (node, 2): zval, (node, 3): 0.0, (node, 5): 0.0})
    _u, r, f = frame_solve(P, (U[:-1] + U[1:]) / 2.0, W.sec(), E, G, bc, local=loc)
    return float(-r[h, 2]) * 2.0 * N / c['Z'], frame_stress(f, W.sec()) / c['Z']


def wave(d):
    c = wave_layout(d)
    W = Wire(c['bw'], c['t'])
    parts = []
    for k in range(c['Z']):
        P, U, V = wave_ring_line(c, k)
        parts.append(_sweep(P, U, V, W.prof, closed=True))
    if c['flat']:
        seg = len(wave_ring_line(c)[0])
        z_low = -c['a'] - c['t'] + c['fuse']
        z_top = (c['Z'] - 1) * c['pitch'] + c['a'] + c['t'] - c['fuse']
        parts.append(_ring(c['r'], z_low, seg, W.prof))
        parts.append(_ring(c['r'], z_top, seg, W.prof))
    M = union3(parts)
    bb = M.bounding_box()
    M = M.translate((0.0, 0.0, -bb[2]))
    rate, sig_mm = wave_rate(d, c)
    _E, _G, rm = material(d)
    travel = c['Z'] * (2.0 * c['a'] - c['fuse'])
    ang = math.degrees(math.atan(c['a'] * c['N'] / c['r']))
    facts = [(T('Ø innen / außen'), '%s / %s mm' % (_n(2 * c['r'] - c['bw']), _n(2 * c['r'] + c['bw']))),
             (T('Höhe entspannt'), '%s mm' % _n(bb[5] - bb[2])),
             (T('Federrate (Richtwert)'), '%s N/mm' % _sig(rate)),
             (T('Federweg bis flach'), '%s mm (%s N)' % (_n(travel), _sig(rate * travel)))]
    notes = []
    if rm is not None:
        s_lim = rm / sig_mm
        facts.append((T('Belastbar bis etwa'), '%s mm (%s N)' % (_n(min(s_lim, travel)), _sig(rate * min(s_lim, travel)))))
        if s_lim < travel:
            notes.append(T('Aus diesem Werkstoff federt sie nur ein kurzes Stück elastisch. Für den ganzen Weg ein weiches Material (TPU) wählen oder dünner bauen.'))
    if ang < 40.0:
        notes.append(T('Die Wellen steigen nur mit %s° - unter 40° hängen ihre Unterseiten beim Drucken durch: mit Stützen drucken oder höhere / mehr Wellen wählen.') % _n(ang, 0))
    return _result(d, M, facts, notes)


# ---------------------------------------------------------------- Verteiler
def spring(d):
    """-> dict(parts, facts, notes) wie die anderen Mechanik-Generatoren"""
    st = d['style']
    if st in ('spr_comp', 'spr_cone'):
        return compression(d)
    if st == 'spr_ext':
        return extension(d)
    if st == 'spr_tors':
        return torsion(d)
    if st == 'spr_spiral':
        return spiral(d)
    if st == 'spr_leaf':
        return leaf(d)
    if st == 'spr_meander':
        return meander(d)
    if st == 'spr_planar':
        return planar(d)
    return wave(d)
