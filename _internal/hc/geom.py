# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Vektor-/Matrixmathe und Grundkoerper-Netze (Einheitswuerfel [-0.5, 0.5]^3)."""
import math

# ---------------------------------------------------------------- Vektoren


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def v_len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a):
    l = v_len(a)
    if l < 1e-12:
        return (0.0, 0.0, 1.0)
    return (a[0] / l, a[1] / l, a[2] / l)


# ---------------------------------------------------------------- Matrizen (3x3, Tupel)

IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def rot_matrix(rx, ry, rz):
    """R = Rz * Ry * Rx, Winkel in Grad."""
    a, b, g = math.radians(rx), math.radians(ry), math.radians(rz)
    ca, sa = math.cos(a), math.sin(a)
    cb, sb = math.cos(b), math.sin(b)
    cg, sg = math.cos(g), math.sin(g)
    return ((cg * cb, cg * sb * sa - sg * ca, cg * sb * ca + sg * sa),
            (sg * cb, sg * sb * sa + cg * ca, sg * sb * ca - cg * sa),
            (-sb, cb * sa, cb * ca))


def axis_matrix(axis, deg):
    """Drehung um Weltachse (0=X,1=Y,2=Z)."""
    a = [0.0, 0.0, 0.0]
    a[axis] = deg
    return rot_matrix(*a)


def mat_mul(A, B):
    return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3))
                 for i in range(3))


def mat_T(A):
    return tuple(tuple(A[j][i] for j in range(3)) for i in range(3))


def mat_vec(A, v):
    return (A[0][0] * v[0] + A[0][1] * v[1] + A[0][2] * v[2],
            A[1][0] * v[0] + A[1][1] * v[1] + A[1][2] * v[2],
            A[2][0] * v[0] + A[2][1] * v[1] + A[2][2] * v[2])


def mat_trace(A):
    return A[0][0] + A[1][1] + A[2][2]


def _clean_angle(x):
    x = round(x, 6)
    if x == 0:
        x = 0.0
    if x <= -180.0:
        x += 360.0
    return x


def euler_from_matrix(R):
    """Inverse zu rot_matrix -> (rx, ry, rz) in Grad."""
    sb = max(-1.0, min(1.0, -R[2][0]))
    b = math.asin(sb)
    if abs(sb) < 0.999999:
        a = math.atan2(R[2][1], R[2][2])
        g = math.atan2(R[1][0], R[0][0])
    else:  # Gimbal Lock
        a = 0.0
        g = math.atan2(-R[0][1], R[1][1])
    return (_clean_angle(math.degrees(a)), _clean_angle(math.degrees(b)),
            _clean_angle(math.degrees(g)))


def snap_val(v, g):
    if not g:
        return v
    return round(v / g) * g


# ---------------------------------------------------------------- Netze
# Ein Netz ist eine Liste von Polygonen (Liste von (x,y,z)), gegen den
# Uhrzeigersinn von aussen gesehen (Normale zeigt nach aussen).


def _ring(n, z, r=0.5, start=0.0):
    return [(r * math.cos(start + 2 * math.pi * i / n),
             r * math.sin(start + 2 * math.pi * i / n), z) for i in range(n)]


def _dedupe(pts):
    out = []
    for p in pts:
        if not out or max(abs(p[0] - out[-1][0]), abs(p[1] - out[-1][1]),
                          abs(p[2] - out[-1][2])) > 1e-9:
            out.append(p)
    if len(out) > 1 and max(abs(out[0][0] - out[-1][0]), abs(out[0][1] - out[-1][1]),
                            abs(out[0][2] - out[-1][2])) <= 1e-9:
        out.pop()
    return out if len(out) >= 3 else None


def normalize(polys):
    """Skaliert/zentriert das Netz exakt auf [-0.5,0.5]^3."""
    mn = [1e18] * 3
    mx = [-1e18] * 3
    for poly in polys:
        for p in poly:
            for i in range(3):
                if p[i] < mn[i]:
                    mn[i] = p[i]
                if p[i] > mx[i]:
                    mx[i] = p[i]
    c = [(mn[i] + mx[i]) / 2 for i in range(3)]
    s = [1.0 / (mx[i] - mn[i]) if mx[i] - mn[i] > 1e-9 else 1.0 for i in range(3)]
    return [[((p[0] - c[0]) * s[0], (p[1] - c[1]) * s[1], (p[2] - c[2]) * s[2])
             for p in poly] for poly in polys]


def screw_size(p):
    """Aussenmasse (x, y, z) der Schraube in mm: Durchmesser = groesserer Durchmesser + Toleranz, Hoehe = Kopf + Gewinde."""
    w = max(float(p['head_d']), float(p['d'])) + float(p['tol'])
    return (w, w, float(p['head_l']) + float(p['thread_l']))


def mesh_screw(p):
    """Schraube aus zwei Zylindern als ein geschlossenes Netz (Drehkoerper): Schaft unten (z = 0 ... Gewindelaenge), Kopf darueber.
    Beide Durchmesser sind um die Toleranz groesser (Druckspiel)."""
    n = max(3, int(p['sides']))
    tol = float(p['tol'])
    rh, rs = (float(p['head_d']) + tol) / 2.0, (float(p['d']) + tol) / 2.0
    tl, hl = float(p['thread_l']), float(p['head_l'])
    prof = [(rs, 0.0), (rs, tl), (rh, tl), (rh, tl + hl)]

    def ring(r, z):
        return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z) for i in range(n)]
    rings = [ring(r, z) for r, z in prof]
    polys = [rings[0][::-1], rings[-1]]
    for a, b, (pa, pb) in zip(rings[:-1], rings[1:], zip(prof[:-1], prof[1:])):
        if abs(pa[0] - pb[0]) < 1e-9 and abs(pa[1] - pb[1]) < 1e-9:
            continue
        for i in range(n):
            j = (i + 1) % n
            polys.append([a[i], a[j], b[j], b[i]])
    return polys


def mesh_boxtube(k):
    """Hohler Quader (rechteckiges Rohr, oben und unten offen): Wand ueber das Verhaeltnis k (Innen/Aussen) wie beim hohlen Zylinder."""
    k = max(0.001, min(0.95, float(k)))
    def ring(a, z):
        return [(a, a, z), (-a, a, z), (-a, -a, z), (a, -a, z)]
    ot, ob, it, ib = ring(0.5, 0.5), ring(0.5, -0.5), ring(0.5 * k, 0.5), ring(0.5 * k, -0.5)
    polys = []
    for i in range(4):
        j = (i + 1) % 4
        polys.append([ot[i], ot[j], it[j], it[i]])        # Oberseite (Ring)
        polys.append([ib[i], ib[j], ob[j], ob[i]])        # Unterseite (Ring)
        polys.append([ob[i], ob[j], ot[j], ot[i]])        # Aussenwand
        polys.append([it[i], it[j], ib[j], ib[i]])        # Innenwand
    return polys


def mesh_box():
    a = 0.5
    return [
        [(-a, -a, a), (a, -a, a), (a, a, a), (-a, a, a)],
        [(-a, -a, -a), (-a, a, -a), (a, a, -a), (a, -a, -a)],
        [(a, -a, -a), (a, a, -a), (a, a, a), (a, -a, a)],
        [(-a, -a, -a), (-a, -a, a), (-a, a, a), (-a, a, -a)],
        [(-a, a, -a), (-a, a, a), (a, a, a), (a, a, -a)],
        [(-a, -a, -a), (a, -a, -a), (a, -a, a), (-a, -a, a)],
    ]


def mesh_cylinder(n):
    n = max(3, int(n))
    top, bot = _ring(n, 0.5), _ring(n, -0.5)
    polys = [top, bot[::-1]]
    for i in range(n):
        j = (i + 1) % n
        polys.append([bot[i], bot[j], top[j], top[i]])
    return normalize(polys)


def mesh_cone(n, start=0.0, r=0.5, top=0.0):
    """top = Radius oben / Radius unten (0 = Spitze)."""
    n = max(3, int(n))
    base = _ring(n, -0.5, r, start)
    polys = [base[::-1]]
    if top <= 1e-6:
        apex = (0.0, 0.0, 0.5)
        for i in range(n):
            polys.append([base[i], base[(i + 1) % n], apex])
    else:
        tr = _ring(n, 0.5, r * min(top, 0.95), start)
        polys.append(tr)
        for i in range(n):
            j = (i + 1) % n
            polys.append([base[i], base[j], tr[j], tr[i]])
    return normalize(polys)


def mesh_pyramid():
    return mesh_cone(4, math.pi / 4, 0.5 * math.sqrt(2))


def mesh_sphere(seg, half=False):
    seg = max(6, int(seg))
    rings = max(4, seg // 2)
    if half:
        steps = max(2, rings // 2)
        phis = [(math.pi / 2) * j / steps for j in range(steps + 1)]
    else:
        phis = [-math.pi / 2 + math.pi * j / rings for j in range(rings + 1)]
    ring_pts = []
    for k, phi in enumerate(phis):
        z = 0.5 * math.sin(phi)
        r = 0.5 * math.cos(phi)
        if k == 0 and not half:
            r, z = 0.0, -0.5
        if k == len(phis) - 1:
            r, z = 0.0, 0.5
        ring_pts.append([(r * math.cos(2 * math.pi * i / seg),
                          r * math.sin(2 * math.pi * i / seg), z) for i in range(seg)])
    polys = []
    for k in range(len(phis) - 1):
        A, B = ring_pts[k], ring_pts[k + 1]
        for i in range(seg):
            j = (i + 1) % seg
            q = _dedupe([A[i], A[j], B[j], B[i]])
            if q:
                polys.append(q)
    if half:
        polys.append(ring_pts[0][::-1])
    return normalize(polys)


def mesh_torus(seg, tube=12, inner=0.5):
    """inner = Loch-Durchmesser / Aussendurchmesser (X)."""
    seg = max(6, int(seg))
    tube = max(6, min(int(tube), seg))
    inner = max(0.001, min(0.95, float(inner)))
    R, r = (1 + inner) / 4, (1 - inner) / 4
    pts = []
    for i in range(seg):
        u = 2 * math.pi * i / seg
        row = []
        for j in range(tube):
            v = 2 * math.pi * j / tube
            row.append(((R + r * math.cos(v)) * math.cos(u),
                        (R + r * math.cos(v)) * math.sin(u), r * math.sin(v)))
        pts.append(row)
    polys = []
    for i in range(seg):
        i2 = (i + 1) % seg
        for j in range(tube):
            j2 = (j + 1) % tube
            polys.append([pts[i][j], pts[i2][j], pts[i2][j2], pts[i][j2]])
    return normalize(polys)


def mesh_tube(n, inner):
    n = max(3, int(n))
    inner = max(0.001, min(0.95, float(inner)))
    ot, ob = _ring(n, 0.5), _ring(n, -0.5)
    it, ib = _ring(n, 0.5, 0.5 * inner), _ring(n, -0.5, 0.5 * inner)
    polys = []
    for i in range(n):
        j = (i + 1) % n
        polys.append([ot[i], ot[j], it[j], it[i]])              # Deckel oben
        polys.append([ib[i], ib[j], ob[j], ob[i]])              # Boden unten
        polys.append([ob[i], ob[j], ot[j], ot[i]])              # Aussenwand
        polys.append([it[i], it[j], ib[j], ib[i]])              # Innenwand
    return normalize(polys)


def _extrude_y(profile):
    """Prisma entlang Y; profile = CCW-Punkte in (x,z)."""
    n = len(profile)
    polys = [[(x, -0.5, z) for x, z in profile],
             [(x, 0.5, z) for x, z in profile][::-1]]
    for k in range(n):
        a, b = profile[k], profile[(k + 1) % n]
        polys.append([(a[0], -0.5, a[1]), (a[0], 0.5, a[1]),
                      (b[0], 0.5, b[1]), (b[0], -0.5, b[1])])
    return polys


def mesh_wedge():
    return _extrude_y([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5)])


def mesh_roof():
    return _extrude_y([(-0.5, -0.5), (0.5, -0.5), (0.0, 0.5)])


# kind -> (Generator, Standard-Parameter)
DEFAULT_PARAMS = {
    'box': {'inner': 0.0, 'bend_r': 1.0}, 'pyramid': {}, 'wedge': {}, 'roof': {},
    'cylinder': {'sides': 32, 'inner': 0.0, 'bend_r': 1.0}, 'cone': {'sides': 32, 'top': 0.0},
    'sphere': {'detail': 20}, 'dome': {'detail': 20},
    'torus': {'detail': 28, 'inner': 0.5}, 'tube': {'sides': 32, 'inner': 0.6, 'bend_r': 1.0},
    'group': {}, 'mesh': {},
    'star': {'points': 5, 'inner': 0.45}, 'heart': {}, 'rbox': {'radius': 0.2},
    'paraboloid': {'detail': 24}, 'roundroof': {}, 'icosa': {},
    'gear': {'teeth': 16, 'depth': 0.18, 'bore': 0.25, 'twist': 0},
    'spring': {'turns': 6, 'wire': 0.04}, 'text': {'text': 'Honey', 'font': 'arial', 'detail': 6, 'fit_depth': 0.3, 'fit_rot': 0.0},
    # Schraube als Ausschnitt-Werkzeug: Kopf + Schaft (zwei Zylinder, kein Gewinde); Masse in mm, tol = Druck-Toleranz auf beide Durchmesser
    'screw': {'d': 3.0, 'head_d': 5.5, 'head_l': 3.0, 'thread_l': 10.0, 'tol': 0.15, 'sides': 32},
}

# kind -> [(key, Label, min, max, ganzzahlig)]
PARAM_SPECS = {
    'box': [('wall_mm', 'Wanddicke fest (mm, 0 = massiv)', 0.0, 1e6, False), ('bend_r', 'Biegeradius (x Breite)', 0.55, 20.0, False)],
    'cylinder': [('sides', 'Seiten', 3, 256, True), ('wall_mm', 'Wanddicke fest (mm, 0 = massiv)', 0.0, 1e6, False),
                 ('bend_r', 'Biegeradius (x Ø)', 0.55, 20.0, False)],
    'cone': [('sides', 'Seiten', 3, 256, True), ('top', 'Ø oben Anteil (0-0.95)', 0.0, 0.95, False),
             ('top_mm', 'Ø oben fest (mm)', 0.0, 1e6, False)],
    'sphere': [('detail', 'Detail', 6, 256, True)],
    'dome': [('detail', 'Detail', 6, 256, True)],
    'torus': [('detail', 'Detail', 8, 128, True), ('inner', 'Innen-Ø Anteil (0.001-0.95)', 0.001, 0.95, False),
              ('inner_mm', 'Innen-Ø fest (mm)', 0.0, 1e6, False)],
    'tube': [('sides', 'Seiten', 3, 256, True), ('inner', 'Innen-Ø Anteil (0.001-0.95)', 0.001, 0.95, False),
             ('inner_mm', 'Innen-Ø fest (mm)', 0.0, 1e6, False),
             ('bend_r', 'Biegeradius (x Außen-Ø)', 0.55, 20.0, False)],
    'star': [('points', 'Zacken', 3, 24, True), ('inner', 'Innenradius (0.1-0.9)', 0.1, 0.9, False)],
    'rbox': [('radius', 'Rundung (0.01-0.5)', 0.01, 0.5, False)],
    'paraboloid': [('detail', 'Detail', 6, 128, True)],
    'gear': [('teeth', 'Zähne', 5, 80, True), ('depth', 'Zahnhöhe (0.03-0.45)', 0.03, 0.45, False),
             ('bore', 'Bohrung (0-0.8)', 0.0, 0.8, False), ('twist', 'Schrägung (°)', -180, 180, False)],
    'spring': [('turns', 'Windungen', 1, 40, True), ('wire', 'Drahtdicke (0.01-0.2)', 0.01, 0.2, False)],
    'text': [('text', 'Text', 'str', 'str', False), ('font', 'Schrift', 'str', 'str', False),
             ('detail', 'Detail (Glätte 1-12)', 1, 12, True),
             ('tb_x', 'Biegung um X (°)', -360.0, 360.0, False), ('tb_y', 'Biegung um Y (°)', -360.0, 360.0, False),
             ('tb_z', 'Biegung um Z (°)', -360.0, 360.0, False),
             ('fit_depth', 'Anpassung: Tiefe im Objekt (mm)', -50.0, 50.0, False),
             ('fit_rot', 'Anpassung: Drehung auf der Fläche (°)', -180.0, 180.0, False)],
    'screw': [('head_d', 'Kopf: Durchmesser (mm)', 0.2, 500.0, False), ('head_l', 'Kopf: Länge (mm)', 0.1, 500.0, False),
              ('d', 'Gewinde: Durchmesser (mm)', 0.2, 500.0, False), ('thread_l', 'Gewinde: Länge (mm)', 0.1, 2000.0, False),
              ('tol', 'Toleranz (mm)', 0.0, 3.0, False), ('sides', 'Seiten', 3, 256, True)],
}

_MESH_CACHE = {}
_CACHE_MAX = 600


def get_mesh(kind, params):
    """Liefert [(verts, None), ...] (gecacht)."""
    if kind == 'text':
        if params.get('tbend') and params.get('d0'):
            from . import textbend
            if textbend.is_bent(params):
                return textbend.unit(params)            # gebogener Text: eigener kleiner Cache (grosse Netze)
        params = {k: params[k] for k in ('text', 'font', 'detail') if k in params}
    if kind == 'image':                                 # Bild-Ebene: ein Quader, das Bild zeichnet glrender (imgplane)
        params = {}
    if 'offs' in params or 'tolg' in params:            # Toleranz kommt erst aufs fertige Netz (Obj.base_polys, hc.offset)
        params = {k: v for k, v in params.items() if k not in ('offs', 'tolg')}
    key = (kind, tuple(sorted(params.items())))
    m = _MESH_CACHE.get(key)
    if m is not None:
        return m
    p = dict(DEFAULT_PARAMS.get(kind, {}))
    p.update(params)
    if kind in ('box', 'cylinder'):
        from . import tubebend
        p['_k'] = kind
    if kind == 'box':
        if tubebend.is_bent(p):
            polys = normalize(tubebend.polys_mm(p))
        else:
            polys = mesh_boxtube(p['inner']) if p['inner'] > 0 else mesh_box()
    elif kind == 'cylinder':
        if tubebend.is_bent(p):
            polys = normalize(tubebend.polys_mm(p))            # gebogener/verdrehter Zylinder (auch Sechskant/Dreieck)
        else:
            polys = mesh_tube(p['sides'], p['inner']) if p['inner'] > 0 else mesh_cylinder(p['sides'])
    elif kind == 'image':
        polys = mesh_box()
    elif kind == 'cone':
        polys = mesh_cone(p['sides'], top=p['top'])
    elif kind == 'pyramid':
        polys = mesh_pyramid()
    elif kind == 'sphere':
        polys = mesh_sphere(p['detail'])
    elif kind == 'dome':
        polys = mesh_sphere(p['detail'], True)
    elif kind == 'torus':
        polys = mesh_torus(p['detail'], max(8, p['detail'] // 2), p['inner'])
    elif kind == 'tube':
        from . import tubebend
        if tubebend.is_bent(p):
            polys = normalize(tubebend.polys_mm(p))      # gebogene Roehre (mm), Groesse = Huelle (siehe scene.tube_update)
        else:
            polys = mesh_tube(p['sides'], p['inner'])
    elif kind == 'screw':
        polys = normalize(mesh_screw(p))
    elif kind == 'wedge':
        polys = mesh_wedge()
    elif kind == 'roof':
        polys = mesh_roof()
    elif kind in ('star', 'heart', 'rbox', 'paraboloid', 'roundroof', 'icosa', 'gear', 'spring'):
        from . import gen
        if kind == 'star':
            polys = gen.mesh_star(p['points'], p['inner'])
        elif kind == 'heart':
            polys = gen.mesh_heart()
        elif kind == 'rbox':
            polys = gen.mesh_rbox(p['radius'])
        elif kind == 'paraboloid':
            polys = gen.mesh_paraboloid(p['detail'])
        elif kind == 'roundroof':
            polys = gen.mesh_roundroof()
        elif kind == 'icosa':
            polys = gen.mesh_icosahedron()
        elif kind == 'gear':
            polys = gen.mesh_gear(p['teeth'], p['depth'], p['bore'], p['twist'])
        else:
            polys = gen.mesh_spring(p['turns'], p['wire'])
    elif kind == 'text':
        from .textgen import mesh_text
        polys = mesh_text(p['text'], p.get('font', 'arial'), p.get('detail', 6))
    else:
        raise ValueError(kind)
    m = [(poly, None) for poly in polys]
    if len(_MESH_CACHE) > _CACHE_MAX:
        _MESH_CACHE.clear()
    _MESH_CACHE[key] = m
    return m
