# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Exakte Koerper (B-Rep) ueber OpenCascade (Python-Paket OCP): Grundformen und zusammengefuegte Gruppen werden mit ihren
ECHTEN Flaechen (Ebene, Zylinder, Kegel, Kugel, Torus) nachgebaut; die Kantenabrundung ist dann die Rollkugel-Flaeche selbst
(Zylinder-, Torus-, Kugelstueck) und wird erst danach so fein vernetzt wie gewuenscht - gleichmaessige Streifen statt Raster.

Nur bekannte, unverformte Grundformen (auch hohl, auch in verschachtelten Gruppen). Alles andere (Netze, Text, Verformtes,
Generator-Netze) -> None, dann rechnen die Netz-Verfahren (hc.ballround, hc.fillet).

Lizenz: OpenCascade LGPL 2.1 (mit Ausnahme), OCP Apache 2.0 - als eigene Bibliothek in libs, unveraendert."""
import math
import os
import sys

import numpy as np

SMOOTH_SIDES = 16          # wie roundfeat: ab so vielen Seiten gilt ein Zylinder / Kegel als rund
SHARP_DEG = 4.0            # ab diesem Knick gilt eine Kante des exakten Koerpers als scharf
ROUND_KINDS = ('cylinder', 'cone', 'tube', 'sphere', 'dome', 'torus')
POLY_KINDS = ('box', 'pyramid', 'wedge', 'roof', 'icosa', 'star')
FORM_KEYS = ('bends', 'twists', 'taper', 'ftwist', 'shear', 'slope', 'sdrop', 'narrow', 'surf', 'shell', 'tbend', 'rnd', 'offs')
LAST = {}
_OK = None
_KIND = ['r']              # 'r' = Abrundung (Rollkugel), 'c' = Fase (gleicher Abstand auf beiden Flaechen) - siehe kind()


class kind:
    """Fuer die Dauer eines Blocks Abrundung ('r') oder Fase ('c') rechnen:  with kind('c'): ...
    Alles Weitere (Stufen, Radius begrenzen, Stege, Hilfsprozess) ist fuer beide gleich; der 'Radius' ist bei der Fase der
    Abstand der neuen Kanten von der alten, gemessen auf jeder der beiden Flaechen (in Fusion: 'Equal Distance')."""

    def __init__(self, k):
        self.k = 'c' if k == 'c' else 'r'

    def __enter__(self):
        self.old = _KIND[0]
        _KIND[0] = self.k
        return self

    def __exit__(self, *a):
        _KIND[0] = self.old
        return False


def kind_of(steps):
    """Schritte 0 bedeuten ueberall: Fase statt Abrundung (so traegt jedes (Radius, Schritte)-Paar die Art mit)."""
    return 'c' if int(steps or 0) <= 0 else 'r'


def available():
    """Ist OpenCascade (OCP) da?"""
    global _OK
    if _OK is None:
        libs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs')
        if os.path.isdir(libs) and libs not in sys.path:
            sys.path.append(libs)
        try:
            import OCP  # noqa
            from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet  # noqa
            _OK = True
        except Exception:  # noqa
            _OK = False
    return _OK


class _N:
    """Die gebrauchten OCP-Namen (erst beim ersten Gebrauch geladen - das Laden dauert rund 0,4 s)."""
    ok = False


def _load():
    if _N.ok:
        return _N
    from OCP import (BRep, BRepAdaptor, BRepAlgoAPI, BRepBuilderAPI, BRepCheck, BRepFilletAPI, BRepGProp, BRepLib, BRepMesh,
                     BRepPrimAPI, BRepTools, GeomAbs, GProp, ShapeFix, ShapeUpgrade, TopAbs, TopExp, TopLoc, TopoDS, TopTools,
                     gp, BRepClass3d, BRepExtrema, GeomLProp, Geom, GC, ShapeAnalysis, BRepOffsetAPI, Precision, BRepLProp,
                     GCPnts, BOPAlgo, Message, Standard, BRepTopAdaptor)
    for m in (BRep, BRepAdaptor, BRepAlgoAPI, BRepBuilderAPI, BRepCheck, BRepFilletAPI, BRepGProp, BRepLib, BRepMesh, BRepPrimAPI,
              BRepTools, GeomAbs, GProp, ShapeFix, ShapeUpgrade, TopAbs, TopExp, TopLoc, TopoDS, TopTools, gp, BRepClass3d,
              BRepExtrema, GeomLProp, Geom, GC, ShapeAnalysis, BRepOffsetAPI, Precision, BRepLProp, GCPnts, BOPAlgo, Message,
              Standard, BRepTopAdaptor):
        for k in dir(m):
            if not k.startswith('_'):
                setattr(_N, k, getattr(m, k))
    if not hasattr(_N, 'TopTools_IndexedDataMapOfShapeListOfShape'):     # OCP 8: Sammlungen liegen in OCP.collections
        from OCP import collections as _col
        _N.TopTools_IndexedDataMapOfShapeListOfShape = _col.IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher
        _N.TopTools_ListOfShape = _col.List_TopoDS_Shape
    td = _N.TopoDS                                          # je nach OCP-Version Klasse (Edge_s) oder Modul (Edge)
    for k in ('Edge', 'Face', 'Shell', 'Vertex', 'Solid', 'Wire'):
        setattr(_N, 'to_' + k.lower(), getattr(td, k + '_s', None) or getattr(td, k))
    _N.ok = True
    return _N


# ---------------------------------------------------------------- Grundformen
def _rot3(o):
    from .geom import rot_matrix
    return np.asarray(rot_matrix(*o.rot), dtype=np.float64)


def _trsf(M, t):
    """3x3-Matrix (Drehung, gleichmaessiger Massstab, Spiegelung) + Verschiebung -> gp_Trsf."""
    N = _load()
    T = N.gp_Trsf()
    T.SetValues(float(M[0][0]), float(M[0][1]), float(M[0][2]), float(t[0]),
                float(M[1][0]), float(M[1][1]), float(M[1][2]), float(t[1]),
                float(M[2][0]), float(M[2][1]), float(M[2][2]), float(t[2]))
    return T


def _apply(shape, M, t):
    """Lineare Abbildung x -> M x + t auf einen Koerper; gleichmaessig -> Flaechen bleiben exakt, sonst Freiformflaechen."""
    N = _load()
    M = np.asarray(M, dtype=np.float64)
    G = M.T @ M
    s2 = np.trace(G) / 3.0
    if s2 <= 1e-18:
        return None
    if np.abs(G - s2 * np.eye(3)).max() <= 1e-9 * s2:
        return N.BRepBuilderAPI_Transform(shape, _trsf(M, t), True).Shape()
    g = N.gp_GTrsf()
    for i in range(3):
        for j in range(3):
            g.SetValue(i + 1, j + 1, float(M[i][j]))
        g.SetValue(i + 1, 4, float(t[i]))
    return N.BRepBuilderAPI_GTransform(shape, g, True).Shape()


def poly_solid(polys):
    """Geschlossenes Vieleck-Netz ([[(x,y,z), ...], ...], Flaechen nach aussen) -> Koerper mit ebenen Flaechen."""
    N = _load()
    sew = N.BRepBuilderAPI_Sewing(1e-6)
    n = 0
    for poly in polys:
        if len(poly) < 3:
            continue
        mp = N.BRepBuilderAPI_MakePolygon()
        for p in poly:
            mp.Add(N.gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        mp.Close()
        if not mp.IsDone():
            return None
        mf = N.BRepBuilderAPI_MakeFace(mp.Wire(), True)
        if not mf.IsDone():
            return None
        sew.Add(mf.Face())
        n += 1
    if n < 4:
        return None
    sew.Perform()
    sh = sew.SewedShape()
    if sh.ShapeType() != N.TopAbs_SHELL:
        shells = []
        ex = N.TopExp_Explorer(sh, N.TopAbs_SHELL)
        while ex.More():
            shells.append(ex.Current())
            ex.Next()
        if not shells:
            return None
        if len(shells) > 1:                             # mehrere Koerper (z. B. ganzes Planetengetriebe) - frueher nur der erste
            return _poly_multi(N, shells)
        sh = shells[0]
    ms = N.BRepBuilderAPI_MakeSolid(N.to_shell(sh))
    if not ms.IsDone():
        return None
    sol = ms.Solid()
    N.BRepLib.OrientClosedSolid_s(sol)
    u = N.ShapeUpgrade_UnifySameDomain(sol, True, True, False)
    u.Build()
    return u.Shape()


def _poly_multi(N, shells):
    """Mehrere geschlossene Huellen -> Koerper (0.112.4): nach aussen gerichtete Huellen sind Koerper, nach innen gerichtete
    (negatives Volumen) Hohlraeume - die werden vom Koerper abgezogen, der sie umschliesst. -> Verbund aller Koerper oder None."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    solids, holes = [], []
    for sh in shells:
        ms = N.BRepBuilderAPI_MakeSolid(N.to_shell(sh))
        if not ms.IsDone():
            continue
        sol = ms.Solid()
        v = _volume(sol)
        N.BRepLib.OrientClosedSolid_s(sol)
        bb = Bnd_Box()
        BRepBndLib.Add_s(sol, bb)
        (holes if v < 0 else solids).append([sol, [float(x) for x in bb.Get()], abs(v)])
    if not solids:
        return None
    for hs, hb, _hv in holes:                         # in den kleinsten Koerper, dessen Huelle den Hohlraum umschliesst
        cand = [q for q in solids if all(q[1][i] <= hb[i] + 1e-6 for i in range(3)) and all(q[1][i + 3] >= hb[i + 3] - 1e-6 for i in range(3))]
        if not cand:
            continue
        q = min(cand, key=lambda x: x[2])
        op = N.BRepAlgoAPI_Cut(q[0], hs)
        if op.IsDone():
            q[0] = op.Shape()
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRep import BRep_Builder
    comp, bld = TopoDS_Compound(), BRep_Builder()
    bld.MakeCompound(comp)
    for q in solids:
        u = N.ShapeUpgrade_UnifySameDomain(q[0], True, True, False)
        u.Build()
        bld.Add(comp, u.Shape())
    return comp


def _mm_polys(o, params=None):
    """Netz der Grundform in mm um den Ursprung (Groesse und Spiegelung eingerechnet, noch nicht gedreht)."""
    from .geom import get_mesh
    p = params if params is not None else {k: v for k, v in o.params.items() if k not in ('rnd', 'rnda', 'rndx')}
    s = [o.size[i] * o.flip[i] for i in range(3)]
    mir = (o.flip[0] * o.flip[1] * o.flip[2]) < 0
    out = []
    for verts, _c in get_mesh(o.kind, p):
        q = [(v[0] * s[0], v[1] * s[1], v[2] * s[2]) for v in verts]
        out.append(q[::-1] if mir else q)
    return out


def _ell_prism(ax, ay, z0, h):
    """Gerader Zylinder mit Kreis- oder Ellipsen-Grundflaeche (Halbachsen ax, ay) von z0 bis z0 + h."""
    N = _load()
    if abs(ax - ay) <= 1e-9 * max(ax, ay):
        return N.BRepPrimAPI_MakeCylinder(N.gp_Ax2(N.gp_Pnt(0, 0, z0), N.gp_Dir(0, 0, 1)), ax, h).Shape()
    if ax >= ay:
        el = N.gp_Elips(N.gp_Ax2(N.gp_Pnt(0, 0, z0), N.gp_Dir(0, 0, 1), N.gp_Dir(1, 0, 0)), ax, ay)
    else:
        el = N.gp_Elips(N.gp_Ax2(N.gp_Pnt(0, 0, z0), N.gp_Dir(0, 0, 1), N.gp_Dir(0, 1, 0)), ay, ax)
    e = N.BRepBuilderAPI_MakeEdge(el).Edge()
    w = N.BRepBuilderAPI_MakeWire(e).Wire()
    f = N.BRepBuilderAPI_MakeFace(w, True).Face()
    return N.BRepPrimAPI_MakePrism(f, N.gp_Vec(0, 0, h)).Shape()


def _inner_ratio(o):
    """Loch-Anteil (Innen / Aussen) einer hohlen Form."""
    p = o.params
    k = float(p.get('inner', 0) or 0)
    return max(0.0, min(0.95, k))


def _local_shape(o):
    """Grundform als exakter Koerper in mm um den Ursprung (Groesse und Spiegelung eingerechnet, nicht gedreht) oder None."""
    N = _load()
    p = o.params
    kind = o.kind
    sx, sy, sz = (abs(float(v)) for v in o.size)
    if min(sx, sy, sz) <= 1e-6:
        return None
    sides = int(p.get('sides', 0) or 0)
    flipz = o.flip[2] < 0
    sh = None
    if kind in ('cylinder', 'tube') and sides >= SMOOTH_SIDES:
        sh = _ell_prism(sx / 2, sy / 2, -sz / 2, sz)
        k = _inner_ratio(o) if kind == 'cylinder' else max(0.001, min(0.95, float(p.get('inner', 0.6))))
        if k > 0:
            hole = _ell_prism(k * sx / 2, k * sy / 2, -sz / 2 - 1.0, sz + 2.0)
            sh = N.BRepAlgoAPI_Cut(sh, hole).Shape()
    elif kind == 'cone' and sides >= SMOOTH_SIDES:
        top = float(p.get('top', 0.0) or 0.0)
        top = 0.0 if top <= 1e-6 else min(top, 0.95)
        r1 = sx / 2
        sh = N.BRepPrimAPI_MakeCone(N.gp_Ax2(N.gp_Pnt(0, 0, -sz / 2), N.gp_Dir(0, 0, 1)), r1, r1 * top, sz).Shape()
        if abs(sx - sy) > 1e-9 * max(sx, sy):
            sh = _apply(sh, np.diag([1.0, sy / sx, 1.0]), (0, 0, 0))
        if flipz:
            sh = _apply(sh, np.diag([1.0, 1.0, -1.0]), (0, 0, 0))
    elif kind == 'sphere':
        sh = N.BRepPrimAPI_MakeSphere(sx / 2).Shape()
        if abs(sx - sy) > 1e-9 * sx or abs(sx - sz) > 1e-9 * sx:
            sh = _apply(sh, np.diag([1.0, sy / sx, sz / sx]), (0, 0, 0))
    elif kind == 'dome':
        r = sx / 2
        sh = N.BRepPrimAPI_MakeSphere(N.gp_Ax2(N.gp_Pnt(0, 0, 0), N.gp_Dir(0, 0, 1)), r, 0.0, math.pi / 2).Shape()
        kz = sz / r
        M = np.diag([1.0, sy / sx, (-kz if flipz else kz)])
        sh = _apply(sh, M, (0, 0, (sz / 2 if flipz else -sz / 2)))
    elif kind == 'torus':
        k = max(0.001, min(0.95, float(p.get('inner', 0.5))))
        R, r = (1 + k) / 4 * sx, (1 - k) / 4 * sx
        sh = N.BRepPrimAPI_MakeTorus(R, r).Shape()
        kz = sz / (2 * r)
        if abs(sx - sy) > 1e-9 * sx or abs(kz - 1.0) > 1e-9:
            sh = _apply(sh, np.diag([1.0, sy / sx, kz]), (0, 0, 0))
    elif kind == 'box' and not _inner_ratio(o):
        sh = N.BRepPrimAPI_MakeBox(N.gp_Pnt(-sx / 2, -sy / 2, -sz / 2), sx, sy, sz).Shape()
    elif kind in POLY_KINDS or (kind in ('cylinder', 'cone', 'tube') and 3 <= sides < SMOOTH_SIDES):
        sh = poly_solid(_mm_polys(o))
    return sh


def can_shape(o):
    """Laesst sich das Objekt (Grundform oder Gruppe daraus) als exakter Koerper nachbauen?"""
    if o.kind == 'group':
        if not o.children or any(o.params.get(k) for k in FORM_KEYS):
            return False
        return all(can_shape(c) for c in o.children if not c.hidden)
    if o.wrap is not None or o.fillet_src is not None or o.sel_base is not None:
        return False
    p = o.params
    if any(p.get(k) for k in FORM_KEYS):
        return False
    sides = int(p.get('sides', 0) or 0)
    if o.kind in ROUND_KINDS:
        return o.kind in ('sphere', 'dome', 'torus') or sides >= 3
    return o.kind in POLY_KINDS


def shape_of(o, sharp=False):
    """Objekt (Grundform oder Gruppe) als exakter Koerper in Weltkoordinaten (mm) oder None.
    sharp=True: eine eigene Kantenabrundung der Teile (rnda / rndg) wird weggelassen."""
    N = _load()
    if o.kind == 'group':
        return _group_shape(o, sharp)
    if not can_shape(o):
        return None
    sh = _local_shape(o)
    if sh is None:
        return None
    ra = o.params.get('rnda')
    if ra and not sharp:
        with kind(kind_of(ra[1])):
            sh, _info = fillet_all(sh, float(ra[0]))
        if sh is None:
            return None
    return _apply(sh, _rot3(o), o.pos)


def _fuse(shapes):
    N = _load()
    if not shapes:
        return None
    if len(shapes) == 1:
        return shapes[0]
    acc = shapes[0]
    for s in shapes[1:]:
        op = N.BRepAlgoAPI_Fuse(acc, s)
        if not op.IsDone():
            return None
        acc = op.Shape()
    return acc


def _unify(sh):
    N = _load()
    try:
        u = N.ShapeUpgrade_UnifySameDomain(sh, True, True, False)
        u.Build()
        return u.Shape()
    except Exception:  # noqa
        return sh


def members_shape(children, sharp=True, mods=None):
    """Vereinigung der Koerper minus Vereinigung der Loecher (wie scene.evaluate_arrays) im System der Kinder.
    mods: {id(Kind): Ersatzkoerper} (siehe defin)."""
    N = _load()
    solids, holes = [], []
    for c in children:
        if c.hidden:
            continue
        s = mods.get(id(c)) if mods else None
        if s is None:
            s = shape_of(c, sharp)
        if s is None:
            return None
        (holes if c.hole else solids).append(s)
    if not solids:
        solids, holes = holes, []
    acc = _fuse(solids)
    if acc is None:
        return None
    for h in holes:
        op = N.BRepAlgoAPI_Cut(acc, h)
        if not op.IsDone():
            return None
        acc = op.Shape()
    return _unify(acc)


def _group_shape(g, sharp):
    """Gruppe: Kinder zusammenfuegen (ihr System), dann Lage / Drehung / Massstab der Gruppe."""
    if not can_shape(g):
        return None
    sh = members_shape(g.children, sharp)
    if sh is None:
        return None
    rg = g.params.get('rndg')
    if rg and not sharp:
        k = [abs(g.size[i]) / max(g.s0[i], 1e-9) for i in range(3)]
        km = abs(k[0] * k[1] * k[2]) ** (1.0 / 3.0) or 1.0
        with kind(kind_of(rg[1])):
            sh, _info = fillet_all(sh, float(rg[0]) / km)
        if sh is None:
            return None
    k = np.asarray([g.flip[i] * g.size[i] / g.s0[i] for i in range(3)], dtype=np.float64)
    M = _rot3(g) @ np.diag(k)
    t = np.asarray(g.pos, dtype=np.float64) - M @ np.asarray(g.c0, dtype=np.float64)
    return _apply(sh, M, t)


# ---------------------------------------------------------------- Kanten
def _face_normal(N, face, edge, t):
    """Aeussere Normale der Flaeche am Kantenpunkt (Parameter t der Kante) oder None."""
    try:
        c2, f, l = None, 0.0, 0.0
        res = N.BRep_Tool.CurveOnSurface_s(edge, face, 0.0, 0.0)
        if isinstance(res, tuple):
            c2 = res[0]
        else:
            c2 = res
        if c2 is None:
            return None
        uv = c2.Value(t)
        surf = N.BRep_Tool.Surface_s(face)
        pr = N.GeomLProp_SLProps(surf, uv.X(), uv.Y(), 1, 1e-9)
        if not pr.IsNormalDefined():
            return None
        d = pr.Normal()
        n = np.array([d.X(), d.Y(), d.Z()])
        if face.Orientation() == N.TopAbs_REVERSED:
            n = -n
        return n
    except Exception:  # noqa
        return None


_SHARP = {}                # (id(Koerper), min_deg) -> (Koerper, scharfe Kanten) - gilt fuer einen Auftrag (job leert)


def sharp_edges(shape, min_deg=SHARP_DEG):
    """Scharfe Kanten des Koerpers: [(Kante, Knick in Grad, Laenge mm, Mitte, vorspringend?)] - ohne Naehte und Glattes.
    Je Koerper nur einmal gesucht (seit 0.120.0: am Korb mit Waben dreimal je 1 s)."""
    key = (id(shape), float(min_deg))
    v = _SHARP.get(key)
    if v is not None and v[0] is shape:
        return list(v[1])
    out = _sharp_edges(shape, min_deg)
    if len(_SHARP) > 24:
        _SHARP.clear()
    _SHARP[key] = (shape, out)
    return list(out)


def _sharp_edges(shape, min_deg=SHARP_DEG):
    N = _load()
    emap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_EDGE, N.TopAbs_FACE, emap)
    out = []
    for i in range(1, emap.Extent() + 1):
        e = N.to_edge(emap.FindKey(i))
        if N.BRep_Tool.Degenerated_s(e):
            continue
        fl = emap.FindFromIndex(i)
        faces = [N.to_face(f) for f in fl]
        if len(faces) != 2 or faces[0].IsSame(faces[1]):
            continue                                        # Naht einer geschlossenen Flaeche oder offener Rand
        try:
            cv = N.BRepAdaptor_Curve(e)
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
        except Exception:  # noqa
            continue
        worst, conv = 0.0, True
        for s in (0.5, 0.2, 0.8):
            t = f0 + (l0 - f0) * s
            n1, n2 = _face_normal(N, faces[0], e, t), _face_normal(N, faces[1], e, t)
            if n1 is None or n2 is None:
                continue
            c = float(np.clip(np.dot(n1, n2), -1.0, 1.0))
            a = math.degrees(math.acos(c))
            if a > worst:
                worst = a
                # vorspringend: die Kante laeuft (in der Flaeche 1, Umlaufsinn der Flaeche) so, dass n1 x Richtung nach innen zeigt
                d1 = cv.DN(t, 1)
                tv = np.array([d1.X(), d1.Y(), d1.Z()])
                eo = None
                ex = N.TopExp_Explorer(faces[0], N.TopAbs_EDGE)
                while ex.More():
                    if ex.Current().IsSame(e):
                        eo = ex.Current().Orientation()
                        break
                    ex.Next()
                if eo == N.TopAbs_REVERSED:
                    tv = -tv
                inw = np.cross(n1, tv)                      # zeigt in die Flaeche 1 hinein
                conv = float(np.dot(inw, n2)) < 0.0
        if worst < min_deg:
            continue
        gp_ = N.GProp_GProps()
        N.BRepGProp.LinearProperties_s(e, gp_)
        pm = cv.Value(f0 + (l0 - f0) * 0.5)
        out.append((e, worst, float(gp_.Mass()), (pm.X(), pm.Y(), pm.Z()), conv, faces[0], faces[1]))
    return out


# ---------------------------------------------------------------- Rundung
def _valid(sh):
    N = _load()
    try:
        return bool(N.BRepCheck_Analyzer(sh).IsValid())
    except Exception:  # noqa
        return False


def _volume(sh):
    N = _load()
    g = N.GProp_GProps()
    N.BRepGProp.VolumeProperties_s(sh, g)
    return float(g.Mass())


_NEW = {}                  # id(gerundeter Koerper) -> (Koerper, seine NEUEN Flaechen: Rundungen und Eckstuecke) - fuer die Fase als Sehne


def _remember_new(N, mk, shape, res, items=None):
    """Welche Flaechen des Ergebnisses sind neu (nicht aus einer Flaeche des Ausgangskoerpers hervorgegangen)? Dazu je Kante
    aus items die Flaechen, die aus ihr entstanden sind (fuer 'einige Kanten Fase, andere rund', siehe _chord_faces)."""
    try:
        old = {}
        ex = N.TopExp_Explorer(shape, N.TopAbs_FACE)
        while ex.More():
            f = ex.Current()
            ex.Next()
            lst = mk.Modified(f)
            got = [N.to_face(x) for x in lst] if not lst.IsEmpty() else ([] if mk.IsDeleted(f) else [N.to_face(f)])
            for g in got:
                old.setdefault(g.__hash__(), []).append(g)
        new = []
        ex = N.TopExp_Explorer(res, N.TopAbs_FACE)
        while ex.More():
            f = N.to_face(ex.Current())
            ex.Next()
            if not any(g.IsSame(f) for g in old.get(f.__hash__(), ())):
                new.append(f)
        gen = None
        if items is not None:
            gen = []
            for e, _r in items:
                try:
                    gen.append([N.to_face(x) for x in mk.Generated(e)])
                except Exception:  # noqa
                    gen.append([])
        if len(_NEW) > 40:
            _NEW.clear()
        _NEW[id(res)] = (res, new, gen)
    except Exception:  # noqa
        pass


def new_faces(res):
    """Die neuen Flaechen (Rundungen, Eckstuecke) eines mit _try_fillet gerundeten Koerpers oder None."""
    v = _NEW.get(id(res))
    return v[1] if v is not None and v[0] is res else None


_CHORD = {}                # id(gerundeter Koerper) -> (Koerper, die Flaechen, die beim Vernetzen zur Fase werden) - selektives Glaetten


def chord_faces(res):
    """Die Flaechen eines mit fillet_some gerundeten Koerpers, die als Sehne (Fase) vernetzt werden, oder None."""
    v = _CHORD.get(id(res))
    return v[1] if v is not None and v[0] is res else None


def _chord_faces(N, res, kinds):
    """Die Rundung ist fertig, einige der Kanten sollen aber FASEN sein (kinds je Kante der Reihe nach: 'c' / 'r'). Welche
    der neuen Flaechen werden zur Sehne? Die Rundungen der Fasen-Kanten, dazu Eckstuecke und mitgelaufene (tangential
    anschliessende) Stuecke, die an eine solche Flaeche grenzen. -> Liste der Flaechen oder None (unbekannt)."""
    v = _NEW.get(id(res))
    if v is None or v[0] is not res:
        return None
    new, gen = v[1], v[2]
    if all(k == 'c' for k in kinds):
        return list(new)
    if not gen or len(gen) != len(kinds):
        return None

    def find(f):
        for i, g in enumerate(new):
            if g.IsSame(f):
                return i
        return -1

    state = {}
    for lst, k in zip(gen, kinds):
        for f in lst:
            i = find(f)
            if i >= 0 and state.get(i) != 'c':
                state[i] = k
    if 'c' not in state.values():
        return None
    emap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(res, N.TopAbs_EDGE, N.TopAbs_FACE, emap)
    adj = {}
    for i in range(1, emap.Extent() + 1):
        fs = [find(N.to_face(f)) for f in emap.FindFromIndex(i)]
        fs = [x for x in fs if x >= 0]
        for a in fs:
            for b in fs:
                if a != b:
                    adj.setdefault(a, set()).add(b)
    for _n in range(len(new)):
        more = False
        for i in range(len(new)):
            if i not in state and any(state.get(j) == 'c' for j in adj.get(i, ())):
                state[i] = 'c'
                more = True
        if not more:
            break
    return [new[i] for i in range(len(new)) if state.get(i) == 'c']


# ---------------------------------------------------------------- ein Rundungs-Werkzeug je Koerper (seit 0.120.0)
REUSE_BUILDER = True       # Kanten fuer Kantenzuege UND ersten Versuch nur EINMAL anmelden: Add kostet bei OpenCascade rund 10 ms je
                           # Kante (Korb mit Waben: 17 s fuer 1792 Kanten - bisher fuer die Kantenzuege und noch einmal fuer den Versuch).
                           # Der Versuch setzt danach nur die Radien (SetRadius; gemessen: dasselbe Ergebnis, Volumen gleich). Ein schon
                           # GERECHNETES Werkzeug wird nie wieder benutzt: nach Reset hing die zweite Rechnung ueber 4 Minuten (statt 11 s)
GEN_MAX = 400              # bis zu so vielen Kanten merkt sich _remember_new, welche Flaechen aus welcher Kante entstanden (selektives
                           # Glaetten mit Fasen und Rundungen; Generated je Kante kostet bei grossen Koerpern viele Sekunden)


class _Fil:
    """Rundungs-Werkzeug (BRepFilletAPI_MakeFillet) eines Koerpers, das ueber mehrere Versuche eines Auftrags lebt."""

    def __init__(self, N, shape):
        self.N = N
        self.shape = shape
        self.mk = N.BRepFilletAPI_MakeFillet(shape)
        self.built = False

    def contour(self, e):
        try:
            return int(self.mk.Contour(e))
        except Exception:  # noqa
            return 0

    def add(self, edges, r=1.0):
        """Kanten anmelden, die noch keinem Kantenzug angehoeren (OpenCascade nimmt tangential anschliessende Kanten mit).
        Bei vielen Kanten (rund 10 ms je Kante) mit Fortschritt: der Abschnitt des Balkens fuer die Versuche beginnt danach."""
        todo = [e for e in edges if not self.contour(e)]
        n = len(todo)
        a = _PROG['frac']
        b = _PROG['lo'] + 0.6 * (_PROG['hi'] - _PROG['lo'])
        for i, e in enumerate(todo):
            if n >= 200 and i % 64 == 0:
                _progress(a + (b - a) * i / n, 'Rundung wird vorbereitet (Kante %d von %d)' % (i, n))
            if i and self.contour(e):
                continue                                    # schon mit einer tangential anschliessenden Kante gekommen
            try:
                self.mk.Add(float(r), e)
            except Exception:  # noqa
                pass
        if n >= 200 and b > _PROG['lo']:
            _PROG['lo'] = b

    def prepare(self, items):
        """Genau diese Kanten mit diesen Radien: fehlende anmelden, uebrige Kantenzuege abmelden, Radien setzen."""
        mk = self.mk
        want = {}
        for e, r in items:
            want.setdefault(e.__hash__(), []).append(e)
        drop = []
        for ic in range(1, mk.NbContours() + 1):
            es = [mk.Edge(ic, j) for j in range(1, mk.NbEdges(ic) + 1)]
            if not any(any(w.IsSame(x) for w in want.get(x.__hash__(), ())) for x in es):
                drop.append(es[0])
        for e in drop:
            try:
                mk.Remove(e)
            except Exception:  # noqa
                pass
        self.add([e for e, _r in items])
        low = {}                                            # ein Radius je Kantenzug von OpenCascade: der kleinste gewuenschte
        for e, r in items:
            ic = self.contour(e)
            if ic:
                low[ic] = min(low.get(ic, float(r)), float(r))
        for ic, r in low.items():
            for j in range(1, mk.NbEdges(ic) + 1):
                mk.SetRadius(r, ic, j)

    def build(self):
        self.built = True
        self.mk.Build()
        return self.mk.IsDone()


_FIL = []                  # [(Koerper, _Fil)] - hoechstens zwei; ein Werkzeug haelt nach dem Rechnen viel Speicher (job leert)


def _fil_for(shape):
    """Das noch nicht gerechnete Werkzeug des Koerpers (mit den schon angemeldeten Kanten) oder ein frisches."""
    for i, (s, f) in enumerate(_FIL):
        if s is shape:
            if not f.built:
                return f
            f = _Fil(_load(), shape)
            _FIL[i] = (shape, f)
            return f
    f = _Fil(_load(), shape)
    _FIL.insert(0, (shape, f))
    del _FIL[2:]
    return f


# ---------------------------------------------------------------- Rundung in Scheiben (seit 0.120.0)
# OpenCascade braucht beim Anmelden JEDER Kante Zeit, die mit der Groesse des ganzen Koerpers waechst (gemessen: Quader 0,15 ms,
# Platte mit 100 Loechern 5 ms, Korb mit Waben 10 ms je Kante) - grosse Koerper kosten so quadratisch viel. In Scheiben geteilt
# (Schnittebenen weit weg von jeder Ecke), jede Scheibe einzeln gerundet und wieder vereinigt: am Korb mit Waben 4,8 s statt 29 s,
# die Naehte exakt (Volumen je Scheibe gleich auf 0,0001 mm3).
SPLIT_MIN = 300            # ab so vielen Kanten wird in Scheiben gerundet
SPLIT_EDGES = 350          # Ziel: so viele Kanten je Scheibe
SPLIT_MAX = 12             # hoechstens so viele Scheiben
SPLIT_MARGIN = 0.5         # (mm) jede Schnittebene mindestens so weit von jeder Ecke weg (und von den Rundungs-Enden gewoelbter
SPLIT_MARGIN_R = 4.0       # Flaechen / Kanten) - und mindestens so viele groesste Radien
_NOSPLIT = [0]             # > 0: nicht teilen (in einer Scheibe selbst; die Fase als Sehne braucht die neuen Flaechen des Ganzen)
_SPLITS = {}               # id(vereinigtes Ergebnis) -> Angaben je Scheibe (fuer das Nachbessern gefalteter Ecken, _unfold_split)
_SLABS = {}                # (id(Koerper), Achse, Schnitte) -> (Koerper, Scheiben mit ihren Kanten) - gilt fuer einen Auftrag
_SLAB_RES = {}             # (id(Scheibe), Radien) -> gerundete Scheibe - Wiederholungen rechnen nur geaenderte Scheiben neu


def _split_wanted(n_edges):
    return n_edges >= SPLIT_MIN and _NOSPLIT[0] == 0 and _KIND[0] == 'r'


def _bbox(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    b = Bnd_Box()
    BRepBndLib.Add_s(shape, b)
    return b.Get()


def _curve_pts(N, e, ts=(0.0, 0.5, 1.0)):
    cv = N.BRepAdaptor_Curve(e)
    f0, l0 = cv.FirstParameter(), cv.LastParameter()
    out = []
    for t in ts:
        p = cv.Value(f0 + (l0 - f0) * float(t))
        out.append((p.X(), p.Y(), p.Z()))
    return np.asarray(out, dtype=np.float64)


def _split_plan(shape, mids, rmax):
    """Schnittebenen: (Achse, [Lagen]) oder None. Jede Ebene liegt mindestens m von jeder Ecke weg, ebenso von den aeussersten
    Stellen gewoelbter Flaechen und gekruemmter Kanten (dort wuerde sie sie streifen); die Lagen teilen die Kanten moeglichst gleich."""
    N = _load()
    m = max(SPLIT_MARGIN, SPLIT_MARGIN_R * float(rmax))
    V = []
    ex = N.TopExp_Explorer(shape, N.TopAbs_VERTEX)
    while ex.More():
        p = N.BRep_Tool.Pnt_s(N.to_vertex(ex.Current()))
        V.append((p.X(), p.Y(), p.Z()))
        ex.Next()
    if not V:
        return None
    V = np.asarray(V, dtype=np.float64)
    ext = []                                                # Ausdehnung gewoelbter Flaechen und gekruemmter Kanten
    for typ, flat in ((N.TopAbs_FACE, N.GeomAbs_Plane), (N.TopAbs_EDGE, N.GeomAbs_Line)):
        ex = N.TopExp_Explorer(shape, typ)
        while ex.More():
            s = ex.Current()
            ex.Next()
            try:
                t = (N.BRepAdaptor_Surface(N.to_face(s)).GetType() if typ == N.TopAbs_FACE
                     else N.BRepAdaptor_Curve(N.to_edge(s)).GetType())
            except Exception:  # noqa
                continue
            if t != flat:
                ext.append(_bbox(s))
    ext = np.asarray(ext, dtype=np.float64).reshape(-1, 6)
    mids = np.asarray(mids, dtype=np.float64).reshape(-1, 3)
    n = len(mids)
    k = int(min(SPLIT_MAX, max(2, math.ceil(n / float(SPLIT_EDGES)))))
    best = None
    for ax in range(3):
        bad = np.concatenate([V[:, ax], ext[:, ax], ext[:, ax + 3]]) if len(ext) else V[:, ax]
        bad = np.unique(np.round(bad, 7))
        lo_all, hi_all = float(V[:, ax].min()), float(V[:, ax].max())
        gaps = []                                           # erlaubte Bereiche zwischen den gesperrten
        prev = lo_all + m
        for x in bad:
            if x - m > prev:
                gaps.append((prev, x - m))
            prev = max(prev, x + m)
        if hi_all - m > prev:
            gaps.append((prev, hi_all - m))
        gaps = [(a, b) for a, b in gaps if b > a + 1e-6]
        if not gaps:
            continue
        sm = np.sort(mids[:, ax])
        cuts = []
        for j in range(1, k):
            q = float(sm[min(n - 1, int(j * n / k))])
            c = None
            for a, b in gaps:
                cand = min(max(q, a), b)
                if c is None or abs(cand - q) < abs(c - q):
                    c = cand
            if c is not None and all(abs(c - c2) > 2.0 * m for c2 in cuts):
                cuts.append(c)
        cuts.sort()
        if not cuts:
            continue
        cnt = np.histogram(mids[:, ax], bins=[-1e9] + cuts + [1e9])[0]
        score = int(cnt.max())
        if best is None or score < best[0]:
            best = (score, ax, cuts)
    if best is None or best[0] > 0.8 * n:
        return None
    return best[1], best[2]


def _slab(shape, ax, lo, hi):
    """Scheibe des Koerpers zwischen zwei Ebenen senkrecht zur Achse ax (lo / hi None = offen)."""
    N = _load()
    x0, y0, z0, x1, y1, z1 = _bbox(shape)
    a = [x0 - 10.0, y0 - 10.0, z0 - 10.0]
    b = [x1 + 10.0, y1 + 10.0, z1 + 10.0]
    if lo is not None:
        a[ax] = float(lo)
    if hi is not None:
        b[ax] = float(hi)
    try:
        box = N.BRepPrimAPI_MakeBox(N.gp_Pnt(*a), N.gp_Pnt(*b)).Shape()
        op = N.BRepAlgoAPI_Common(shape, box)
        if not op.IsDone():
            return None
        return op.Shape()
    except Exception:  # noqa
        return None


def _on_cut(P, ax, cuts):
    """Liegen alle Punkte P (n,3) in einer der Schnittebenen?"""
    return any(bool(np.all(np.abs(P[:, ax] - c) < 1e-6)) for c in cuts)


def _edge_tree(N, edges):
    """Abtastpunkte der Kanten (41 je Kante) als Suchbaum -> (Baum, Nummer der Kante je Punkt)."""
    from scipy.spatial import cKDTree
    SP, own = [], []
    for k, e in enumerate(edges):
        P = _curve_pts(N, e, np.linspace(0.0, 1.0, 41))
        SP.append(P)
        own.extend([k] * len(P))
    return cKDTree(np.concatenate(SP)), np.asarray(own)


def _match_edges(N, sed, edges, tree, own, ax, cuts):
    """Kanten eines Teilkoerpers (sharp_edges) ihren Ausgangskanten zuordnen: Anfang, Mitte und Ende muessen auf ihr liegen.
    Kanten in einer Schnittebene bleiben aussen vor (innere Naht, bleibt scharf). -> [(Nummer der Ausgangskante, Kantentupel)]
    in der Reihenfolge des ganzen Koerpers (die Ecken rechnet OpenCascade je nach Reihenfolge verschieden) oder None."""
    out = []
    for e in sed:
        Q = _curve_pts(N, e[0], (0.1, 0.5, 0.9))
        if _on_cut(Q, ax, cuts):
            continue
        _d, ii = tree.query(Q[1], k=min(12, len(own)))
        best = None
        for k in dict.fromkeys(int(x) for x in np.atleast_1d(own[ii])):
            dm = 0.0
            for q in Q:
                dd = N.BRepExtrema_DistShapeShape(N.BRepBuilderAPI_MakeVertex(N.gp_Pnt(*q)).Vertex(), edges[k])
                dm = max(dm, dd.Value() if dd.IsDone() else 1e9)
            if best is None or dm < best[0]:
                best = (dm, k)
        if best is None or best[0] > 1e-5:
            return None
        out.append((best[1], e))
    out.sort(key=lambda q: q[0])
    return out


def _slabs(shape, edges, ax, cuts):
    """Die Scheiben und je Scheibe ihre Kanten mit der Nummer der Ausgangskante: [(Scheibe, [(Nummer, Kantentupel)])] oder None
    (eine Kante liess sich keiner Ausgangskante zuordnen - dann wird am Stueck gerundet)."""
    key = (id(shape), int(ax), tuple(round(float(c), 9) for c in cuts), len(edges))
    v = _SLABS.get(key)
    if v is not None and v[0] is shape:
        return v[1]
    N = _load()
    tree, own = _edge_tree(N, edges)
    bounds = [None] + list(cuts) + [None]
    parts = []
    for i in range(len(cuts) + 1):
        sl = _slab(shape, ax, bounds[i], bounds[i + 1])
        if sl is None:
            return None
        sitems = _match_edges(N, sharp_edges(sl), edges, tree, own, ax, cuts)
        if sitems is None:
            return None
        parts.append((sl, sitems))
    if len(_SLABS) > 4:
        _SLABS.clear()
    _SLABS[key] = (shape, parts)
    return parts


def _fuse_parts(results):
    """Gerundete Scheiben vereinigen (die Schnittflaechen fallen weg) -> ein gueltiger Koerper oder None."""
    N = _load()
    try:
        args, tools = N.TopTools_ListOfShape(), N.TopTools_ListOfShape()
        args.Append(results[0])
        for r in results[1:]:
            tools.Append(r)
        fu = N.BRepAlgoAPI_Fuse()
        fu.SetArguments(args)
        fu.SetTools(tools)
        fu.SetRunParallel(True)
        fu.Build()
        if not fu.IsDone():
            return None
        sh = _unify(fu.Shape())
        ns = 0
        ex = N.TopExp_Explorer(sh, N.TopAbs_SOLID)
        while ex.More():
            ns += 1
            ex.Next()
        if ns != 1 or not _valid(sh):
            return None
        return sh
    except Exception:  # noqa
        return None


def _try_split(shape, items):
    """_try_fillet in Scheiben. -> (Koerper oder None, fehlerhafte Nummern in items oder None) oder None = nicht teilbar (dann
    rechnet der Aufrufer am Stueck)."""
    N = _load()
    edges = [e for e, _r in items]
    rads = [float(r) for _e, r in items]
    mids = np.asarray([_curve_pts(N, e, (0.5,))[0] for e in edges])
    plan = _split_plan(shape, mids, max(rads))
    if plan is None:
        return None
    ax, cuts = plan
    parts = _slabs(shape, edges, ax, cuts)
    if parts is None:
        return None
    results, bad, unknown = [], set(), False
    _NOSPLIT[0] += 1
    try:
        for i, (sl, sitems) in enumerate(parts):
            if not sitems:
                results.append(sl)
                continue
            its = [(e[0], rads[k]) for k, e in sitems]
            key = (id(sl), tuple(round(r, 9) for _e, r in its))
            hit = _SLAB_RES.get(key)
            if hit is not None and hit[0] is sl:
                results.append(hit[1])
                continue
            _progress(None, 'Kanten werden gerundet (Scheibe %d von %d)' % (i + 1, len(parts)))
            res_i, b = _fillet_once(sl, its)
            if res_i is None:
                if b:
                    bad |= {sitems[j][0] for j in b}
                else:
                    unknown = True
                continue
            if len(_SLAB_RES) > 64:
                _SLAB_RES.clear()
            _SLAB_RES[key] = (sl, res_i)
            results.append(res_i)
    finally:
        _NOSPLIT[0] -= 1
    if bad or unknown:
        return None, (bad or None)
    _progress(None, 'Scheiben werden zusammengefügt')
    fused = _fuse_parts(results)
    if fused is None:
        return None                                         # Naht passt nicht: am Stueck rechnen
    if len(_SPLITS) > 8:
        _SPLITS.clear()
    _SPLITS[id(fused)] = dict(res=fused, ax=ax, cuts=list(cuts), rads=rads, results=list(results),
                              parts=[(sl, [e for _k, e in sitems], [rads[k] for k, _e in sitems]) for sl, sitems in parts])
    return fused, set()


def _try_fillet(shape, items):
    """items = [(Kante, Radius)] -> (Koerper oder None, fehlerhafte Kanten-Nummern (Menge) oder None = unbekannt).
    Viele Kanten: in Scheiben (_try_split), sonst / wenn sich nicht teilen laesst am Stueck (_fillet_once)."""
    if _KIND[0] != 'c' and _split_wanted(len(items)):
        out = _try_split(shape, items)
        if out is not None:
            return out
    return _fillet_once(shape, items)


def _fillet_once(shape, items):
    """Ein Versuch am Stueck: items = [(Kante, Radius)] -> (Koerper oder None, fehlerhafte Kanten-Nummern oder None)."""
    N = _load()
    if _KIND[0] == 'c':                                     # Fase: gleicher Abstand auf beiden Flaechen
        try:
            mk = N.BRepFilletAPI_MakeChamfer(shape)
            for e, r in items:
                mk.Add(float(r), e)
            mk.Build()
            if mk.IsDone():
                res = mk.Shape()
                if _valid(res):
                    return res, set()
        except Exception:  # noqa
            pass
        return None, None                                   # (das Fasen-Werkzeug nennt die Kantenzuege nicht, die scheitern)
    if REUSE_BUILDER:
        fil = _fil_for(shape)
        mk = fil.mk
        try:
            fil.prepare(items)
            done = fil.build()
        except Exception:  # noqa
            done = False
    else:
        mk = N.BRepFilletAPI_MakeFillet(shape)
        for e, r in items:
            mk.Add(float(r), e)
        try:
            mk.Build()
            done = mk.IsDone()
        except Exception:  # noqa
            done = False
    if done:
        spots = []
        try:
            res = mk.Shape()
            an = N.BRepCheck_Analyzer(res)
            if an.IsValid():
                _remember_new(N, mk, shape, res, items if len(items) <= GEN_MAX else None)
                return res, set()
            # Fertig gerechnet, aber die Pruefung beanstandet einzelne Stellen (z. B. sich kreuzende Raender an einer winzigen
            # Kante, Korb mit Waben 0.120.0) - OpenCascade nennt dann keinen Kantenzug. Die Stellen selbst suchen.
            spots = _invalid_spots(N, res, an)
        except Exception:  # noqa
            spots = []
        if spots:
            near = _items_near(N, items, spots)
            if near:
                return None, near
        return None, None
    bad = set()
    try:
        idx = {}
        for k, (e, _r) in enumerate(items):
            idx.setdefault(e.__hash__(), []).append(k)
        for i in range(1, mk.NbFaultyContours() + 1):
            ic = mk.FaultyContour(i)
            for j in range(1, mk.NbEdges(ic) + 1):
                e = mk.Edge(ic, j)
                for k in idx.get(e.__hash__(), ()):
                    if items[k][0].IsSame(e):
                        bad.add(k)
        for i in range(1, mk.NbFaultyVertices() + 1):
            v = mk.FaultyVertex(i)
            for k, (e, _r) in enumerate(items):
                ex = N.TopExp_Explorer(e, N.TopAbs_VERTEX)
                while ex.More():
                    if ex.Current().IsSame(v):
                        bad.add(k)
                        break
                    ex.Next()
    except Exception:  # noqa
        pass
    return None, (bad or None)


SPOT_SIZE = 3.0            # (mm) beanstandete Teile (Draht, Kante, Ecke, Flaeche) bis zu dieser Groesse gelten als Stelle
SPOT_NEAR = 0.35           # (mm) Kanten so nah an einer beanstandeten Stelle (oder naeher als 2,5 x ihr Radius) gelten als Ursache


def _invalid_spots(N, res, an):
    """Mittelpunkte der kleinen Teile, die BRepCheck am gerundeten Koerper beanstandet (Draehte, die sich selbst schneiden,
    Kanten, Ecken, kleine Flaechen). Grosse beanstandete Flaechen zaehlen nicht - ihr Fehler steckt in einem ihrer Draehte."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    out = []
    for typ in (N.TopAbs_WIRE, N.TopAbs_EDGE, N.TopAbs_VERTEX, N.TopAbs_FACE):
        ex = N.TopExp_Explorer(res, typ)
        seen = set()
        while ex.More():
            s = ex.Current()
            ex.Next()
            h = s.__hash__()
            if h in seen:
                continue
            seen.add(h)
            r_ = an.Result(s)
            if r_ is None:
                continue
            bad = any('NoError' not in str(x) for x in r_.Status())
            if not bad:
                try:
                    r_.InitContextIterator()
                    while r_.MoreShapeInContext() and not bad:
                        bad = any('NoError' not in str(x) for x in r_.StatusOnShape())
                        r_.NextShapeInContext()
                except Exception:  # noqa
                    pass
            if not bad:
                continue
            b = Bnd_Box()
            BRepBndLib.Add_s(s, b)
            if b.IsVoid():
                continue
            x0, y0, z0, x1, y1, z1 = b.Get()
            if max(x1 - x0, y1 - y0, z1 - z0) <= SPOT_SIZE:
                out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0))
    return out


def _items_near(N, items, spots):
    """Nummern der Eintraege [(Kante, Radius)], deren Kante einer Stelle naeher kommt als SPOT_NEAR bzw. 2,5 x ihr Radius."""
    from scipy.spatial import cKDTree
    tree = cKDTree(np.asarray(spots, dtype=np.float64))
    out = set()
    for k, (e, r) in enumerate(items):
        try:
            cv = N.BRepAdaptor_Curve(e)
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
            P = []
            for s in np.linspace(0.0, 1.0, 9):
                p = cv.Value(f0 + (l0 - f0) * float(s))
                P.append((p.X(), p.Y(), p.Z()))
            d, _i = tree.query(np.asarray(P))
            if float(np.min(d)) < max(SPOT_NEAR, 2.5 * float(r)):
                out.add(k)
        except Exception:  # noqa
            pass
    return out


# ---------------------------------------------------------------- Platz fuer die Eckstuecke (seit 0.120.0)
CORNER_K_SAME = 1.1        # Ecke, an der nur vorspringende (oder nur einspringende) Kanten gerundet werden: das Eckstueck braucht auf
                           # jeder anliegenden Kante etwa einen Radius Platz (Kugelecke), dazu etwas Luft
CORNER_K_MIX = 2.5         # gemischte Ecke (vor- UND einspringende Kanten): gemessen am Korb mit Waben (Projekt "test", 0.120.0) - an
                           # einer 0,21 mm kurzen Kante zwischen zwei solchen Ecken gelang die Rundung erst mit 0,04 mm (Laenge / 5);
                           # mit 0,07 / 0,1 / 0,15 mm kreuzten sich dort die Raender der Rundungen (der ganze Koerper war ungueltig)


def _corner_graph(shape, ed):
    """-> (Ecken: je Ecke die Nummern der anliegenden scharfen Kanten, je Kante die Nummern ihrer Ecken)."""
    N = _load()
    vmap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_VERTEX, N.TopAbs_EDGE, vmap)
    byh = {}
    for k, e in enumerate(ed):
        byh.setdefault(e[0].__hash__(), []).append(k)
    vert, ev = [], [[] for _ in ed]
    for i in range(1, vmap.Extent() + 1):
        ks = set()
        for e in vmap.FindFromIndex(i):
            for k in byh.get(e.__hash__(), ()):
                if ed[k][0].IsSame(e):
                    ks.add(k)
        if len(ks) >= 2:
            vi = len(vert)
            vert.append(sorted(ks))
            for k in ks:
                ev[k].append(vi)
    return vert, ev


def corner_caps(shape, ed, rad, cont=None, graph=None):
    """Platz fuer die Eckstuecke: Wo sich gerundete Kanten an einer Ecke treffen, braucht das Eckstueck auf jeder anliegenden Kante
    etwa k x den groessten Radius dort (k = CORNER_K_SAME, an gemischten Ecken CORNER_K_MIX). Ist eine Kante kuerzer als der Platz,
    den die Eckstuecke an ihren beiden Enden brauchen, werden die Radien an diesen Ecken so weit verkleinert, dass er reicht - sonst
    ueberlappen die Eckstuecke und OpenCascade scheitert oder liefert sich kreuzende Raender (ungueltiger Koerper).
    rad: Radius je Kante (0 = bleibt scharf); cont: Kantenzug je Kante (ein Radius je Zug).
    -> (Radien je Kante, Anzahl verkleinerter Kanten)."""
    rad = [float(x) for x in rad]
    n = len(ed)
    if cont is None:
        cont = list(range(n))
    vert, ev = graph if graph is not None else _corner_graph(shape, ed)
    conv = [bool(e[4]) for e in ed]
    L = [float(e[2]) for e in ed]

    def kf(v):
        ks = [k for k in vert[v] if rad[k] > 0]
        if len({cont[k] for k in ks}) < 2:
            return 0.0                                      # keine Ecke: nur ein Kantenzug laeuft hindurch
        return CORNER_K_MIX if len({conv[k] for k in ks}) > 1 else CORNER_K_SAME

    capped = set()
    order = sorted(range(n), key=lambda k: L[k])
    for _it in range(8):
        changed = False
        for k in order:
            if rad[k] <= 0 or not ev[k]:
                continue
            kv = [kf(v) for v in ev[k]]
            if not any(kv):
                continue
            # kurz ist eine Kante, wenn schon gleichartige Eckstuecke an ihren Enden nicht Platz haetten; erst dann zaehlt der
            # groessere Bedarf gemischter Ecken (am Korb mit Waben gelangen gemischte Ecken an Kanten ab 2,2 x Radius Laenge ohne
            # Verkleinern - nur die 0,21-mm-Kanten brauchten es; so bleiben die uebrigen 216 Kanten beim vollen Radius)
            m_ = [max(rad[j] for j in vert[v]) for v in ev[k]]
            if sum(CORNER_K_SAME * m for a, m in zip(kv, m_) if a > 0) <= L[k] * (1.0 + 1e-9):
                continue
            need = sum(a * m for a, m in zip(kv, m_))
            if need <= L[k] * (1.0 + 1e-9):
                continue
            cap = L[k] / max(sum(kv), 1e-9)
            for a, v in zip(kv, ev[k]):
                if a <= 0:
                    continue
                for j in vert[v]:
                    if rad[j] > cap:
                        rad[j] = cap
                        capped.add(j)
                        changed = True
        if not changed:
            break
    if capped:                                              # ein Radius je Kantenzug: der kleinste seiner Kanten
        low = {}
        for k in range(n):
            if rad[k] > 0:
                low[cont[k]] = min(low.get(cont[k], rad[k]), rad[k])
        for k in range(n):
            if rad[k] > 0:
                rad[k] = low[cont[k]]
    return rad, len(capped)


_GRAPH = {}                # (id(Koerper), Anzahl Kanten) -> (Koerper, Kantenzuege, Ecken) - gilt fuer einen Auftrag


def _graph(shape, ed):
    """Kantenzuege und Ecken eines Koerpers, je Auftrag nur einmal gerechnet."""
    key = (id(shape), len(ed), tuple(e[0].__hash__() for e in ed[:8]))
    v = _GRAPH.get(key)
    if v is None or v[0] is not shape:
        if len(_GRAPH) > 16:
            _GRAPH.clear()
        cont, _nc = _partition(shape, ed)
        v = (shape, cont, _corner_graph(shape, ed))
        _GRAPH[key] = v
    return v[1], v[2]


def _nurbs(shape):
    """Alle Flaechen als Freiformflaechen (NURBS): OpenCascade rechnet die Rundung dann mit dem allgemeinen Verfahren statt
    mit den Sonderfaellen fuer Ebene / Zylinder - die scheitern an manchen Ecken (z. B. Bogen zwischen Schraege und Wand)."""
    N = _load()
    try:
        return N.BRepBuilderAPI_NurbsConvert(shape, True).Shape()
    except Exception:  # noqa
        return None


TANGENT_COS = math.cos(math.radians(2.0))     # zwei Kanten gehen tangential ineinander ueber, wenn ihre Richtungen so wenig abweichen


def _partition_own(shape, ed):
    """Kantenzuege ohne OpenCascade-Werkzeug (das Anmelden aller Kanten kostet bei grossen Koerpern viele Sekunden): treffen sich an
    einer Ecke genau zwei scharfe Kanten und gehen sie tangential ineinander ueber, gehoeren sie zu einem Zug. (Das Werkzeug je Scheibe gleicht danach
    selbst ab: je Kantenzug von OpenCascade gilt der kleinste gewuenschte Radius, siehe _Fil.prepare.) -> (Zug je Kante, Anzahl)"""
    N = _load()
    n = len(ed)
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    vmap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_VERTEX, N.TopAbs_EDGE, vmap)
    byh = {}
    for k, e in enumerate(ed):
        byh.setdefault(e[0].__hash__(), []).append(k)
    for i in range(1, vmap.Extent() + 1):
        ks = set()
        for e in vmap.FindFromIndex(i):
            for k in byh.get(e.__hash__(), ()):
                if ed[k][0].IsSame(e):
                    ks.add(k)
        if len(ks) != 2:
            continue                                        # wie OpenCascade: nur wo genau zwei scharfe Kanten zusammenkommen (am
                                                            # Korb mit Waben verband die lockere Regel 16 Zuege zu 3 - andere Radien
                                                            # an der Ecke hinten links oben, dort faltete die Eckflaeche)
        p = N.BRep_Tool.Pnt_s(N.to_vertex(vmap.FindKey(i)))
        v = np.array([p.X(), p.Y(), p.Z()])
        dirs = {}
        for k in ks:                                        # Richtung jeder Kante von der Ecke weg
            try:
                cv = N.BRepAdaptor_Curve(ed[k][0])
                for t, sg in ((cv.FirstParameter(), 1.0), (cv.LastParameter(), -1.0)):
                    q = cv.Value(t)
                    if np.linalg.norm(np.array([q.X(), q.Y(), q.Z()]) - v) < 1e-5:
                        d1 = cv.DN(t, 1)
                        d = sg * np.array([d1.X(), d1.Y(), d1.Z()])
                        ln = np.linalg.norm(d)
                        if ln > 1e-12:
                            dirs[k] = d / ln
                        break
            except Exception:  # noqa
                pass
        kl = sorted(dirs)
        for a in range(len(kl)):
            for b in range(a + 1, len(kl)):
                if float(np.dot(dirs[kl[a]], dirs[kl[b]])) < -TANGENT_COS:
                    ra, rb = find(kl[a]), find(kl[b])
                    if ra != rb:
                        par[ra] = rb
    ids, out = {}, []
    for k in range(n):
        out.append(ids.setdefault(find(k), len(ids)))
    return out, len(ids)


def _partition(shape, ed):
    """Kantenzuege: OpenCascade fasst tangential anschliessende Kanten zu einem Zug zusammen (ein Radius je Zug).
    -> (Zug je Kante (Liste), Anzahl Zuege)."""
    N = _load()
    if _split_wanted(len(ed)):                              # wird in Scheiben gerundet: kein Werkzeug fuer den ganzen Koerper anlegen
        return _partition_own(shape, ed)
    if REUSE_BUILDER:                                       # dasselbe Werkzeug wie die Versuche danach: Kanten nur einmal anmelden
        fil = _fil_for(shape)
        fil.add([e[0] for e in ed])
        raw = [fil.contour(e[0]) - 1 for e in ed]
    else:
        mk = N.BRepFilletAPI_MakeFillet(shape)
        for e in ed:
            try:
                mk.Add(1.0, e[0])
            except Exception:  # noqa
                pass
        raw = []
        for e in ed:
            try:
                raw.append(int(mk.Contour(e[0])) - 1)
            except Exception:  # noqa
                raw.append(-1)
    out, ids = [], {}
    for c in raw:                                           # fortlaufend nummerieren (nur Gruppen-Namen, keine Nummern von OpenCascade)
        if c < 0:
            out.append(-1)
        else:
            out.append(ids.setdefault(c, len(ids)))
    n = len(ids)
    for k, c in enumerate(out):
        if c < 0:
            out[k] = n
            n += 1
    return out, n


def _face_width(N, face, edge, t, cls=None, cap=None):
    """Wie weit reicht die Flaeche von der Kante (Parameter t) aus quer in die Flaeche hinein?
    cap: so breit genuegt (seit 0.120.0) - reicht die Flaeche mindestens so weit, wird nicht weiter gesucht: (cap, None).
    -> (Breite mm, Austrittspunkt (x, y, z)) oder None = unbekannt."""
    try:
        res = N.BRep_Tool.CurveOnSurface_s(edge, face, 0.0, 0.0)
        c2 = res[0] if isinstance(res, tuple) else res
        if c2 is None:
            return None
        uv = c2.Value(t)
        surf = N.BRep_Tool.Surface_s(face)
        P = N.gp_Pnt()
        Su, Sv = N.gp_Vec(), N.gp_Vec()
        surf.D1(uv.X(), uv.Y(), P, Su, Sv)
        su = np.array([Su.X(), Su.Y(), Su.Z()])
        sv = np.array([Sv.X(), Sv.Y(), Sv.Z()])
        nrm = np.cross(su, sv)
        ln = np.linalg.norm(nrm)
        if ln < 1e-12:
            return None
        nrm /= ln
        d2 = c2.DN(t, 1)                                     # Richtung der Kante in (u, v)
        tv = su * d2.X() + sv * d2.Y()
        lt = np.linalg.norm(tv)
        if lt < 1e-12:
            return None
        tv /= lt
        d = np.cross(nrm, tv)                               # quer zur Kante in der Flaeche
        A = np.stack([su, sv], axis=1)                      # in (u, v) umrechnen: su*a + sv*b = d (kleinste Quadrate)
        ab = np.linalg.lstsq(A, d, rcond=None)[0]
        if cls is None:
            cls = N.BRepTopAdaptor_FClass2d(face, 1e-7)
        sign = 0
        for sg in (1.0, -1.0):                              # welche Seite liegt in der Flaeche?
            q = N.gp_Pnt2d(uv.X() + sg * ab[0] * 1e-3, uv.Y() + sg * ab[1] * 1e-3)
            if cls.Perform(q) == N.TopAbs_IN:
                sign = sg
                break
        if not sign:
            return None
        lo, hi = 1e-3, None
        s = 0.05
        smax = 400.0 if cap is None else max(0.05, min(400.0, float(cap)))
        while True:
            s_ = min(s, smax)
            q = N.gp_Pnt2d(uv.X() + sign * ab[0] * s_, uv.Y() + sign * ab[1] * s_)
            if cls.Perform(q) != N.TopAbs_IN:
                hi = s_
                break
            lo = s_
            if s_ >= smax:
                break
            s *= 1.6
        if hi is None:
            return smax, None
        for _ in range(10):                                  # 10 Halbierungen: genauer als 0,1 % (bis 0.119: 14)
            m = 0.5 * (lo + hi)
            q = N.gp_Pnt2d(uv.X() + sign * ab[0] * m, uv.Y() + sign * ab[1] * m)
            if cls.Perform(q) == N.TopAbs_IN:
                lo = m
            else:
                hi = m
        pe = surf.Value(uv.X() + sign * ab[0] * lo, uv.Y() + sign * ab[1] * lo)
        return lo, (pe.X(), pe.Y(), pe.Z())
    except Exception:  # noqa
        return None


FIT = 0.97                 # Rundungen auf einer schmalen Flaeche duerfen zusammen hoechstens diesen Anteil der Breite belegen


def edge_limits(shape, ed, r):
    """Groesster Radius je scharfer Kante, der auf den beiden anliegenden Flaechen Platz hat: die Rundung belegt auf jeder
    Flaeche einen Streifen der Breite r * tan(Knick / 2). Liegt gegenueber wieder eine scharfe Kante, teilen sich beide
    Rundungen die Breite (bei gleichem Radius: r * (tan + tan') <= Breite). Gemessen an drei Stellen der Kante, es gilt die
    mittlere (eine Flaeche, die zu einer Ecke hin spitz zulaeuft, ist kein schmaler Streifen)."""
    N = _load()
    emap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_EDGE, N.TopAbs_FACE, emap)
    pts, tgs = [], []
    fase = _KIND[0] == 'c'                                  # Fase: der Streifen auf jeder Flaeche ist genau der Abstand
    for e in ed:                                            # Stuetzpunkte aller scharfen Kanten: wer liegt gegenueber?
        try:
            cv = N.BRepAdaptor_Curve(e[0])
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
            tg = 1.0 if fase else math.tan(math.radians(min(e[1], 170.0)) / 2.0)
            for s in np.linspace(0.0, 1.0, 25):
                p = cv.Value(f0 + (l0 - f0) * float(s))
                pts.append((p.X(), p.Y(), p.Z()))
                tgs.append(tg)
        except Exception:  # noqa
            pass
    tree = None
    if pts:
        from scipy.spatial import cKDTree
        tree = cKDTree(np.asarray(pts))
        tgs = np.asarray(tgs)
    tgmax = float(np.max(tgs)) if len(tgs) else 1.0
    clsc = {}
    out = []
    for e in ed:
        lim = float(r)
        try:
            fl = emap.FindFromKey(e[0])
            faces = [N.to_face(f) for f in fl]
            cv = N.BRepAdaptor_Curve(e[0])
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
            tg = 1.0 if fase else math.tan(math.radians(min(e[1], 170.0)) / 2.0)
            for f in faces:
                key = f.__hash__()
                cl = clsc.get(key)
                if cl is None:
                    cl = clsc[key] = N.BRepTopAdaptor_FClass2d(f, 1e-7)
                ls = []
                # so breit genuegt: dann begrenzt diese Flaeche den Radius r nicht, auch nicht mit einer scharfen Kante gegenueber
                # (seit 0.120.0 - vorher wurde bis 400 mm gesucht; am Korb mit Waben halbiert das die Zeit)
                cap = float(r) * (tg + tgmax) / FIT * 1.02
                for s in (0.5, 0.15, 0.85):
                    w = _face_width(N, f, e[0], f0 + (l0 - f0) * s, cl, cap)
                    if w is None:
                        continue
                    wid, pe = w
                    tg2 = 0.0
                    if pe is not None and tree is not None:
                        dd, ii = tree.query(np.asarray(pe))
                        if dd <= 0.08 * e[2] + 0.3:         # gegenueber liegt eine scharfe Kante
                            tg2 = float(tgs[ii])
                    ls.append(FIT * wid / max(tg + tg2, 1e-6))
                if ls:
                    lim = min(lim, float(np.median(ls)))
        except Exception:  # noqa
            pass
        out.append(lim)
    return out


RED_STEPS = (0.97, 0.85, 0.7, 0.55, 0.4, 0.28)     # so wird der Radius eines Kantenzugs zurueckgenommen, der nicht gelingt
R_MIN = 0.12               # (mm) kleiner wird nicht gerundet: der Zug bleibt scharf
TRIES = 14                 # hoechstens so viele Versuche je Koerper-Fassung
TIME_MAX = 6.0             # (s) danach kein weiterer Versuch - bei grossen Koerpern mehr (time_for)
TIME_PER_EDGE = 0.03       # (s) je scharfer Kante: ein Versuch dauert bei 1800 Kanten rund 11 s (Korb mit Waben, 0.120.0)
SLOW_TRY = 3.0             # (s) dauert ein Versuch laenger, bleibt es beim gelungenen einheitlichen Radius: weitere Versuche mit Radius
                           # je Kantenzug kosten bei grossen Koerpern je 10-15 s und scheiterten dort (Korb mit Waben, 0.120.0; bis 0.119: 10 s)
REDUCE_AFTER_UNI = 2       # Versuche mit Radius je Kantenzug, wenn ein einheitlicher (begrenzter) Radius schon gelungen ist
SPOT_SHRINK = 0.35         # beanstandete oder gescheiterte Stelle: die Radien der Kantenzuege dort werden so verkleinert ...
SPOT_FIXES = 2             # ... hoechstens so oft je Versuch, bevor der naechstkleinere einheitliche Radius drankommt


def time_for(n_edges, base=TIME_MAX):
    """Zeit fuer die Versuche eines Koerpers mit n scharfen Kanten (seit 0.119.0). Vorher galten feste 6 s - bei einem Korb
    mit Wabenwaenden (1800 Kanten) verbrauchte schon das Ausmessen der Engstellen diese Zeit, ohne einen einzigen Versuch."""
    return max(float(base), TIME_PER_EDGE * int(n_edges))


_LIMITS = {}               # (id(Koerper), r, Anzahl Kanten, Art) -> Grenzen je Kante: gilt fuer einen Auftrag (job setzt zurueck)


def _limits(shape, ed, r):
    """edge_limits, je Auftrag nur einmal gerechnet (_room und fillet_limited fragen dasselbe - bei grossen Koerpern einige s)."""
    key = (id(shape), round(float(r), 9), len(ed), _KIND[0], tuple(e[0].__hash__() for e in ed[:8]))
    v = _LIMITS.get(key)
    if v is None or v[0] is not shape:
        if len(_LIMITS) > 16:
            _LIMITS.clear()
        _progress(0.06, 'Platz an den Kanten wird gemessen')
        v = (shape, edge_limits(shape, ed, r))
        _LIMITS[key] = v
    return list(v[1])


def _reduce_loop(shape, ed, r, lim, info, t_end=None, tries=TRIES):
    """Runden mit Radius je Kantenzug; misslingt ein Zug, wird sein Radius schrittweise zurueckgenommen. An engen Ecken werden
    die Radien vorab verkleinert (corner_caps, seit 0.120.0).
    -> (Koerper, geplanter Radius je Kante, Guete 0..1, tatsaechlicher Radius je Kante) oder (None, None, 0, None)."""
    import time
    cont, graph = _graph(shape, ed)
    nc = (max(cont) + 1) if cont else 0
    rad = [float(r)] * nc
    for k, c in enumerate(cont):
        rad[c] = min(rad[c], lim[k])
    base = list(rad)
    step = [0] * nc
    alive = [rad[c] >= R_MIN for c in range(nc)]
    L = np.asarray([e[2] for e in ed], dtype=np.float64)
    glob = 0
    for _it in range(int(tries)):
        if t_end is not None and time.perf_counter() > t_end:
            break
        plan = [rad[cont[k]] if alive[cont[k]] else 0.0 for k in range(len(ed))]
        act, _nc = corner_caps(shape, ed, plan, cont, graph)
        idx = [k for k in range(len(ed)) if act[k] > 0]
        items = [(ed[k][0], act[k]) for k in idx]
        if not items:
            return None, None, 0.0, None
        res, bad = _try_fillet(shape, items)
        info['tries'] = info.get('tries', 0) + 1
        if res is not None:
            q = float((L * np.asarray(plan)).sum() / max(1e-9, (L * float(r)).sum()))
            return res, plan, q, act
        if not bad:                                         # Ursache unbekannt: alle Zuege etwas zuruecknehmen
            glob += 1
            if glob > 3:
                return None, None, 0.0, None
            for c in range(nc):
                rad[c] *= 0.8
                alive[c] = alive[c] and rad[c] >= R_MIN
            continue
        for c in sorted({cont[idx[k]] for k in bad}):
            if step[c] < len(RED_STEPS):
                rad[c] = base[c] * RED_STEPS[step[c]]
                step[c] += 1
            else:
                alive[c] = False
            if rad[c] < R_MIN:
                alive[c] = False
    return None, None, 0.0, None


def _info(r, n=0):
    return dict(edges=n, full=False, rmin=float(r), sharp=0, limited=0, nurbs=False, tries=0, r=float(r), fins=0)


_RAD = {}                  # id(gerundeter Koerper) -> (Koerper, Ausgangskoerper, seine scharfen Kanten, Radius je Kante) - fuer _unfold


def _done(info, r, res, re_, nurbs, esh=None, eds=None, act=None):
    """Ergebnis eintragen. re_: geplanter Radius je Kante (danach richten sich full / rmin / limited / sharp - so sieht die
    Rundung aus); act: tatsaechlicher Radius je Kante, wo corner_caps oder die Nachbesserung an winzigen Ecken verkleinert hat
    (info caps = so viele Kanten, cap_min = ihr kleinster Radius)."""
    a = np.asarray(re_, dtype=np.float64)
    info.update(full=bool((a >= r * 0.999).all()), rmin=float(a[a > 0].min()) if (a > 0).any() else 0.0,
                sharp=int((a <= 0).sum()), limited=int(((a > 0) & (a < r * 0.999)).sum()), nurbs=nurbs)
    act = list(re_) if act is None else list(act)
    b = np.asarray(act, dtype=np.float64)
    if len(b) == len(a):
        cp = (a > 0) & (b < a * 0.999)
        info['caps'] = int(cp.sum())
        info['cap_min'] = float(b[cp].min()) if cp.any() else 0.0
    if esh is not None and eds is not None and len(eds) == len(act):
        if len(_RAD) > 16:
            _RAD.clear()
        _RAD[id(res)] = (res, esh, list(eds), [float(x) for x in act])
    return res, info


def _plausible(v0, res):
    try:
        v1 = _volume(res)
    except Exception:  # noqa
        return False
    return 0.5 * v0 <= v1 <= 1.2 * v0


def fillet_plain(shape, r, min_deg=SHARP_DEG, only=None, info=None, nurbs=True):
    """Alle scharfen Kanten mit dem vollen Radius r (an engen Ecken kleiner, corner_caps): erst auf den exakten Flaechen, dann auf
    Freiformflaechen. -> (Koerper, info) oder (None, info)."""
    info = info if info is not None else _info(r)
    ed = sharp_edges(shape, min_deg) if only is None else list(only)
    info['edges'] = len(ed)
    if not ed:
        info['full'] = True
        return shape, info
    v0 = _volume(shape)
    cont, graph = _graph(shape, ed)
    act, _nc = corner_caps(shape, ed, [float(r)] * len(ed), cont, graph)
    res, _bad = _try_fillet(shape, [(e[0], a) for e, a in zip(ed, act) if a > 0])
    info['tries'] += 1
    if res is not None and _plausible(v0, res):
        return _done(info, r, res, [float(r)] * len(ed), False, shape, ed, act)
    if only is None and nurbs:
        shn = _nurbs(shape)
        if shn is not None:
            edn = sharp_edges(shn, min_deg)
            if len(edn) == len(ed):
                contn, graphn = _graph(shn, edn)
                actn, _nc = corner_caps(shn, edn, [float(r)] * len(edn), contn, graphn)
                res, _bad = _try_fillet(shn, [(e[0], a) for e, a in zip(edn, actn) if a > 0])
                info['tries'] += 1
                if res is not None and _plausible(v0, res):
                    return _done(info, r, res, [float(r)] * len(edn), True, shn, edn, actn)
    return None, info


UNI_STEPS = (0.97, 0.87, 0.77, 0.67, 0.57, 0.47, 0.37, 0.27)     # einheitlicher Radius: diese Anteile von r kommen in Frage
UNI_OK = 0.3               # ab diesem Anteil von r gilt ein einheitlicher (begrenzter) Radius als gutes Ergebnis


def fillet_limited(shape, r, min_deg=SHARP_DEG, only=None, info=None, time_max=TIME_MAX):
    """Der volle Radius passt nicht: (1) den groessten EINHEITLICHEN Radius suchen, der ueberall passt (schmale Flaechen
    begrenzen ihn; sieht gleichmaessig aus), (2) ist der sehr klein, den Radius nur je Kantenzug dort zuruecknehmen, wo er
    nicht passt - notfalls bleiben einzelne Zuege scharf. An engen Ecken (sehr kurze Kanten) wird vorab verkleinert
    (corner_caps); scheitert ein Versuch an einzelnen Stellen, werden nur dort die Radien verkleinert und neu gerechnet (seit
    0.120.0: so gelingt der Korb mit Waben im Projekt "test" ganz, auch die hintere Wand). -> (Koerper, info) oder (None, info)."""
    import time
    info = info if info is not None else _info(r)
    ed = sharp_edges(shape, min_deg) if only is None else list(only)
    info['edges'] = len(ed)
    if not ed:
        info['full'] = True
        return shape, info
    v0 = _volume(shape)
    lim = _limits(shape, ed, r)
    # die Zeit fuer die Versuche beginnt erst NACH dem Ausmessen (das dauert bei grossen Koerpern selbst einige s) und waechst mit
    # der Zahl der Kanten (seit 0.119.0; vorher feste 6 s ab Beginn - der Korb mit Wabenwaenden bekam keinen einzigen Versuch)
    t_end = time.perf_counter() + time_for(len(ed), time_max)
    rho = min(min(lim), float(r) * UNI_STEPS[0])
    cand = [round(rho, 6)] + [round(float(r) * f, 6) for f in UNI_STEPS if float(r) * f < rho * 0.98]
    cand = [c for c in cand if c >= R_MIN]

    probe = {}

    def attempt(sh_, ed_, c, nurbs):
        """Einheitlicher Radius c - an engen Ecken kleiner (corner_caps). Scheitert der Versuch an genannten oder beanstandeten
        Stellen, werden nur dort die Radien verkleinert (SPOT_SHRINK, hoechstens SPOT_FIXES-mal).
        -> (Koerper, Radius je Kante) oder (None, None)."""
        cont_, graph_ = _graph(sh_, ed_)
        rad, _nc = corner_caps(sh_, ed_, [c] * len(ed_), cont_, graph_)
        for fix in range(SPOT_FIXES + 1):
            idx = [k for k in range(len(ed_)) if rad[k] > 0]
            t0 = time.perf_counter()
            res, bad = _try_fillet(sh_, [(ed_[k][0], rad[k]) for k in idx])
            info['tries'] += 1
            if not nurbs and 'dt' not in probe:
                probe['dt'] = time.perf_counter() - t0
            if res is not None and _plausible(v0, res):
                return res, rad
            if not bad or fix == SPOT_FIXES or time.perf_counter() > t_end:
                return None, None
            hit = {cont_[idx[b]] for b in bad}
            for k in range(len(ed_)):
                if cont_[k] in hit:
                    rad[k] *= SPOT_SHRINK
            info['spot_fixes'] = info.get('spot_fixes', 0) + 1
            _progress(None, 'Engstellen werden nachgebessert (Versuch %d)' % (fix + 2))
        return None, None

    def search(sh_, ed_, nurbs, upto):
        """Groesster Kandidat (Liste absteigend, nur die ersten 'upto'), der gelingt - Suche durch Halbieren."""
        found = None
        lo, hi = 0, upto - 1
        first = True
        while lo <= hi and time.perf_counter() < t_end:
            mid = lo if first else (lo + hi) // 2           # zuerst die gemessene Engstelle selbst (meist ist sie die Grenze)
            first = False
            res, rad = attempt(sh_, ed_, cand[mid], nurbs)
            if res is not None:
                found = (cand[mid], res, nurbs, mid, sh_, ed_, rad)
                hi = mid - 1
            else:
                lo = mid + 1
        return found

    uni = search(shape, ed, False, len(cand)) if cand else None
    if only is None and cand and (uni is None or uni[3] > 0) and time.perf_counter() < t_end:
        shn = _nurbs(shape)                                 # wo noetig auf Freiformflaechen: nur die groesseren Radien
        edn = sharp_edges(shn, min_deg) if shn is not None else []
        if shn is not None and len(edn) == len(ed):
            un = search(shn, edn, True, len(cand) if uni is None else uni[3])
            if un is not None:
                uni = un
    if uni is not None and uni[0] >= UNI_OK * float(r):
        return _done(info, r, uni[1], [uni[0]] * len(uni[5]), uni[2], uni[4], uni[5], uni[6])
    best = None
    slow = probe.get('dt', 0.0) > SLOW_TRY
    if time.perf_counter() < t_end and not (uni is not None and slow):
        # gibt es schon einen einheitlichen Radius, nur noch kurz nach einem besseren Ergebnis mit Radius je Kantenzug suchen
        # (am Korb mit Waben scheiterten alle 5 Versuche - 28 s umsonst); bei grossen Koerpern (ein Versuch ueber 3 s) gar nicht
        capped = uni is not None and probe.get('dt', 0.0) > 2.0      # kleine Koerper (Versuch unter 2 s): wie bisher
        res, re_, q, act = _reduce_loop(shape, ed, r, lim, info, t_end, tries=REDUCE_AFTER_UNI if capped else TRIES)
        if res is not None and _plausible(v0, res):
            best = (q, res, re_, False, act)
    if uni is not None and (best is None or best[0] < 1.25 * uni[0] / float(r) or min(best[2]) <= 0.0):
        return _done(info, r, uni[1], [uni[0]] * len(uni[5]), uni[2], uni[4], uni[5], uni[6])
    if best is None:
        return None, info
    return _done(info, r, best[1], best[2], best[3], shape, ed, best[4])


def _room(shape, r, min_deg=SHARP_DEG, only=None):
    """Wie viel vom Radius r hat an der engsten gemessenen Stelle Platz (Anteil 0..1)?"""
    try:
        ed = sharp_edges(shape, min_deg) if only is None else list(only)
        if not ed:
            return 1.0
        return min(1.0, min(_limits(shape, ed, r)) / (float(r) * UNI_STEPS[0]))
    except Exception:  # noqa
        return 1.0


def _first(shape, r, min_deg, only, info):
    """Erster Anlauf mit dem vollen Radius - ausser eine Flaeche ist messbar viel zu schmal (dann waere er sicher vergebens;
    ist sie nur knapp zu schmal, entfaellt der langsame Versuch auf Freiformflaechen)."""
    room = _room(shape, r, min_deg, only)
    if room < 0.75:
        ed = sharp_edges(shape, min_deg) if only is None else list(only)
        info['edges'] = len(ed)
        return None, info
    return fillet_plain(shape, r, min_deg, only, info, nurbs=room >= 0.999)


def fillet_all(shape, r, min_deg=SHARP_DEG, only=None):
    """Alle scharfen Kanten (oder nur 'only' = Auswahl aus sharp_edges) mit der Rollkugel vom Radius r runden.
    Stufen: (1) alles mit r auf den exakten Flaechen, (2) dasselbe auf Freiformflaechen, (3) Radius je Kantenzug dort
    zuruecknehmen, wo er nicht passt, notfalls einzelne Zuege scharf lassen.
    -> (Koerper, info) oder (None, info). info: edges, full (alles mit r), rmin (kleinster Radius), sharp (scharf gelassene
    Kanten), limited (Kanten mit kleinerem Radius), nurbs, tries."""
    info = _info(r)
    res, info = _first(shape, r, min_deg, only, info)
    if res is not None:
        return res, info
    return fillet_limited(shape, r, min_deg, only, info)


# ---------------------------------------------------------------- auslaufende Stege
FEATHER_DEG = 135.0        # Kante mit so grossem Knick (Material-Winkel unter 45 Grad) gilt als Schneide
REACH = 1.1                # eine Flaeche gilt als erreichbar, wenn irgendwo eine Kugel mit r * REACH anliegen kann
FIN_LOSS = 0.08            # so viel Volumen (Anteil) darf das Abtragen der Stege hoechstens kosten
POLY_HOLES = ('box', 'pyramid', 'wedge', 'roof', 'icosa')


def _poly_planes(polys):
    """Ebenen eines konvexen Vielflachs aus seinen Flaechen: [(n, d)] mit n.x <= d im Innern."""
    out = []
    for poly in polys:
        P = np.asarray(poly, dtype=np.float64)
        if len(P) < 3:
            continue
        n = np.zeros(3)
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            n += np.cross(a, b)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        d = float(n @ P.mean(0))
        if not any(float(n @ m) > 1.0 - 1e-9 and abs(d - dm) < 1e-7 for m, dm in out):
            out.append((n, d))
    return out


def _polytope(planes, inner):
    """Konvexes Vielflach aus Halbraeumen n.x <= d -> Dreiecke [[p0, p1, p2], ...] (nach aussen) oder None."""
    try:
        from scipy.spatial import ConvexHull, HalfspaceIntersection
        H = np.asarray([list(n) + [-d] for n, d in planes], dtype=np.float64)
        hs = HalfspaceIntersection(H, np.asarray(inner, dtype=np.float64))
        V = hs.intersections
        V = V[np.isfinite(V).all(1)]
        if len(V) < 4:
            return None
        hull = ConvexHull(V)
        c = V[hull.vertices].mean(0)
        tris = []
        for s, eq in zip(hull.simplices, hull.equations):
            a, b, cc = V[s[0]], V[s[1]], V[s[2]]
            if np.dot(np.cross(b - a, cc - a), eq[:3]) < 0:
                b, cc = cc, b
            tris.append([tuple(a), tuple(b), tuple(cc)])
        return tris
    except Exception:  # noqa
        return None


def _tri_samples(T, step, cap=400):
    """Punkte auf Dreiecken (n,3,3) im Raster mit etwa 'step' Abstand -> (Punkte, Nummer des Dreiecks)."""
    pts, tid = [], []
    for i, t in enumerate(T):
        a, b, c = t
        L = max(np.linalg.norm(b - a), np.linalg.norm(c - b), np.linalg.norm(a - c))
        k = int(min(max(2, math.ceil(L / max(step, 1e-6))), 40))
        uu, vv = np.meshgrid(np.arange(k), np.arange(k), indexing='ij')
        m = (uu + vv) <= k - 1
        u = (uu[m] + 1.0 / 3.0) / k
        v = (vv[m] + 1.0 / 3.0) / k
        P = a[None] + (b - a)[None] * u[:, None] + (c - a)[None] * v[:, None]
        if len(P) > cap:
            P = P[np.linspace(0, len(P) - 1, cap).astype(int)]
        pts.append(P)
        tid.append(np.full(len(P), i))
    if not pts:
        return np.zeros((0, 3)), np.zeros(0, dtype=int)
    return np.concatenate(pts), np.concatenate(tid)


def defin(children, r, sh=None):
    """Auslaufende Stege abtragen: Bleibt neben einem ebenen Ausschnitt (Loch-Quader, -Keil ...) ein Rest stehen, der in einer
    Schneide auslaeuft und ueberall duenner ist als die Rollkugel (2 r), dann laesst sich dort nichts runden - wie die Kugel
    selbst es taete, wird der Steg entfernt: die Lochflaeche rueckt um die Stegdicke nach aussen.
    -> (neuer scharfer Koerper, Anzahl Stege) oder (None, 0)."""
    N = _load()
    kids = [c for c in children if not c.hidden]
    cand = [(i, c) for i, c in enumerate(kids) if c.hole and can_shape(c) and
            (c.kind in POLY_HOLES or (c.kind in ('cylinder', 'cone') and 3 <= int(c.params.get('sides', 0) or 0) < SMOOTH_SIDES))
            and not _inner_ratio(c)]
    if not cand or not any(not c.hole for c in kids):
        return None, 0
    try:
        from . import deform as df
        if sh is None:
            sh = members_shape(children, True)
        if sh is None:
            return None, 0
        ed = sharp_edges(sh)
        feather = [e for e in ed if e[4] and e[1] >= FEATHER_DEG]
        if not feather:
            return None, 0
        T, fid = mesh_of(sh, 0.02, 12.0)
        fld = df.Field(T, exact=True)
        if fld.rt is None or not len(T):
            return None, 0
        faces = []
        ex = N.TopExp_Explorer(sh, N.TopAbs_FACE)
        while ex.More():
            faces.append(N.to_face(ex.Current()))
            ex.Next()
        ffeather = set()
        for e in feather:
            for f in e[5:7]:
                for k, g in enumerate(faces):
                    if g.IsSame(f):
                        ffeather.add(k)
        nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-30)[:, None]
        rho = float(r) * REACH
        mods, count = {}, 0
        for i, c in cand:
            polys = [[tuple(p) for p in pts] for pts, _col in c.world_polys()]
            planes = _poly_planes(polys)
            moved = list(planes)
            hit = False
            for pi, (n, d) in enumerate(planes):
                sel = np.zeros(len(T), dtype=bool)
                for k in ffeather:
                    tk = np.nonzero(fid == k)[0]
                    if not len(tk):
                        continue
                    if (nrm[tk] @ n < -0.99999).all() and np.abs(T[tk].reshape(-1, 3) @ n - d).max() < 1e-5:
                        sel[tk] = True
                if not sel.any():
                    continue
                # liegt auf dieser Lochebene noch eine weitere Flaeche des Koerpers ohne Schneide? dann nicht anfassen
                on = (nrm @ n < -0.99999) & (np.abs(T.reshape(-1, 3) @ n - d).reshape(-1, 3).max(1) < 1e-5)
                if (on & ~sel).any():
                    continue
                P, _tid = _tri_samples(T[sel], 0.35 * float(r))
                if not len(P):
                    continue
                dd, _g, _v = fld.rt.query(np.ascontiguousarray(P + rho * n), 1e6)     # -n_S = +n: ins Material hinein
                if (dd <= -rho * 0.98).any():
                    continue                                # die Kugel kann irgendwo anliegen: kein Steg
                thick = np.zeros(len(P))
                open_ = np.ones(len(P), dtype=bool)
                ss = np.linspace(0.02, 2.4 * rho, 60)
                for s in ss:
                    d2, _g, _v = fld.rt.query(np.ascontiguousarray(P[open_] + s * n), 1e6)
                    out_ = d2 > 0
                    ii = np.nonzero(open_)[0]
                    thick[ii[out_]] = s
                    open_[ii[out_]] = False
                    if not open_.any():
                        break
                if open_.any():
                    continue                                # dahinter liegt dickes Material: kein Steg
                moved[pi] = (n, d + float(thick.max()) + 0.02)
                hit = True
                count += 1
            if hit:
                inner = np.asarray([p for poly in polys for p in poly], dtype=np.float64).mean(0)
                tris = _polytope(moved, inner)
                if tris is None:
                    return None, 0
                sol = poly_solid(tris)
                if sol is None:
                    return None, 0
                mods[id(c)] = sol
        if not mods:
            return None, 0
        sh2 = members_shape(children, True, mods)
        if sh2 is None or not _valid(sh2):
            return None, 0
        v0, v1 = _volume(sh), _volume(sh2)
        if not (v0 * (1.0 - FIN_LOSS) <= v1 <= v0 * 1.0001):
            return None, 0
        return sh2, count
    except Exception:  # noqa
        return None, 0


def round_members(children, r, min_deg=SHARP_DEG, art='r'):
    """Zusammengefuegten Koerper (Kinder einer Gruppe, ihr System) rundum runden - oder fasen (art='c').
    -> (gerundeter Koerper, scharfer Koerper, info) oder (None, scharfer Koerper oder None, info)."""
    if art != 'c':
        return _round_members(children, r, min_deg)
    # Fase. (1) Das Fasen-Werkzeug von OpenCascade mit vollem Abstand (gleicher Abstand auf beiden Flaechen, wie "Equal
    # Distance" in Fusion) - auch nach dem Abtragen auslaufender Stege. Es scheitert aber an vielen Ecken, an denen sich drei
    # Fasen auf gewoelbten Flaechen treffen. (2) Dann die Rundung mit demselben Mass rechnen (die gelingt, notfalls mit
    # begrenztem Radius) und beim Vernetzen jede Rundung durch ihre SEHNE ersetzen: die Flaeche zwischen den beiden
    # Beruehrlinien. An rechtwinkligen Kanten ist das dieselbe Fase; an spitzen Kanten wird sie breiter (sie beginnt, wo auch
    # die Rundung beginnt).
    info = _info(r)
    info['chamfer'] = True
    sh = members_shape(children, True)
    if sh is None:
        info['why'] = 'keine exakte Form'
        return None, None, info
    with kind('c'):
        res, info = _first(sh, r, min_deg, None, info)
        if res is None:
            sh2, fins = defin(children, r, sh)
            if sh2 is not None:
                res, info = _first(sh2, r, min_deg, None, info)
                if res is not None:
                    info['fins'] = fins
                    sh = sh2
    if res is not None:
        info['chord'] = False
        return res, sh, info
    tries = info.get('tries', 0)
    _NOSPLIT[0] += 1                                        # die Fase als Sehne braucht die neuen Flaechen des ganzen Koerpers
    try:
        res, sh, info = _round_members(children, r, min_deg)
    finally:
        _NOSPLIT[0] -= 1
    info['chamfer'] = True
    info['chord'] = True
    info['tries'] = info.get('tries', 0) + tries
    return res, sh, info


_SHAPE_HOOK = [None]       # wird mit dem scharfen Koerper aufgerufen, sobald er steht (job: zweiten Weg starten, _side_start)


def _round_members(children, r, min_deg=SHARP_DEG):
    info = _info(r)
    sh = members_shape(children, True)
    if sh is None:
        info['why'] = 'keine exakte Form'
        return None, None, info
    if _SHAPE_HOOK[0] is not None:
        try:
            _SHAPE_HOOK[0](sh)
        except Exception:  # noqa
            pass
    res, info = _first(sh, r, min_deg, None, info)
    if res is not None:
        return res, sh, info
    sh2, fins = defin(children, r, sh)
    if sh2 is not None:
        info['fins'] = fins
        res, info = _first(sh2, r, min_deg, None, info)
        if res is not None:
            return res, sh2, info
        sh = sh2
    res, info = fillet_limited(sh, r, min_deg, None, info)
    return res, sh, info


# ---------------------------------------------------------------- Vernetzen
def mesh_of(shape, lin=0.01, ang_deg=6.0):
    """Koerper -> Dreiecke (n,3,3) float64 (Flaechen nach aussen), dazu je Dreieck die Nummer seiner Flaeche."""
    N = _load()
    N.BRepMesh_IncrementalMesh(shape, float(lin), False, math.radians(float(ang_deg)), True)
    tris, fid = [], []
    ex = N.TopExp_Explorer(shape, N.TopAbs_FACE)
    k = 0
    while ex.More():
        f = N.to_face(ex.Current())
        loc = N.TopLoc_Location()
        tr = N.BRep_Tool.Triangulation_s(f, loc)
        if tr is not None:
            T = loc.Transformation()
            ident = loc.IsIdentity()
            nn = tr.NbNodes()
            P = np.empty((nn, 3), dtype=np.float64)
            for i in range(1, nn + 1):
                p = tr.Node(i)
                if not ident:
                    p = p.Transformed(T)
                P[i - 1] = (p.X(), p.Y(), p.Z())
            nt = tr.NbTriangles()
            I = np.empty((nt, 3), dtype=np.int64)
            for i in range(1, nt + 1):
                I[i - 1] = tr.Triangle(i).Get()
            I -= 1
            if f.Orientation() == N.TopAbs_REVERSED:
                I = I[:, ::-1]
            tris.append(P[I])
            fid.append(np.full(nt, k, dtype=np.int32))
        k += 1
        ex.Next()
    if not tris:
        return np.zeros((0, 3, 3)), np.zeros(0, dtype=np.int32)
    return np.concatenate(tris), np.concatenate(fid)


# ---------------------------------------------------------------- Auftrag (Hilfsprozess mit Absturzschutz)
MESH_MULT = 1.5            # Streifen je Viertelbogen = Schritte x MESH_MULT (die exakte Rundung kostet fast nichts: fein vernetzen)
CHORD_ANG = 1.5            # (Grad) Fase als Sehne: Winkelschritt der Raender
CHORD_LIN = 2.0            # (mm) ... und ihre erlaubte Sehnenabweichung (so gross, dass allein der Winkel teilt)
STRIPS_MAX = 32            # mehr Streifen je Viertelbogen bringen nichts Sichtbares mehr (selektives Glaetten kennt bis 32 Schritte)
MESH_LIN = 0.004           # (mm) groesste Abweichung der Dreiecke von der echten Flaeche
NEBEN_NACH = 4.0           # Sekunden, nach denen neben der laufenden Rechnung ein anderer Weg versucht wird (_Server.run, 0.171.0)
TIMEOUT = 40               # Sekunden fuer die Rechnung im Hilfsprozess (Zeichnung, ...)
ROUND_TIMEOUT = 300        # ... fuer die Rundung eines ganzen Koerpers (bis 0.118: 40). Seit 0.119.0 zeigt das Programm dabei den
#                            Fortschritt und laesst abbrechen; ein Korb mit Wabenwaenden braucht 1-2 Minuten
RESTARTS = 4               # so oft wird nach einem Absturz der Bibliothek neu angesetzt (der Versuch, der abstuerzte, entfaellt)
IN_PROCESS = False         # True: ohne Hilfsprozess rechnen (Tests; ein Absturz der Bibliothek beendet dann das Programm)
IN_WORKER = False
_SKIP = set()              # Nummern der Rundungsversuche, die ausgelassen werden (beim letzten Mal abgestuerzt)
_COUNT = [0]
_LOG = [None]


_PROG = dict(frac=0.0, lo=0.0, hi=1.0)                        # Fortschritt des Auftrags (Hilfsprozess -> Protokoll -> Anzeige)


def _progress(frac, text, lo=None, hi=None):
    """Fortschritt ins Protokoll schreiben (Zeile 'p <Anteil> <Text>'); das Programm liest sie beim Warten und zeigt sie unten
    links (seit 0.119.0). frac None = Anteil wie zuletzt. lo/hi: Abschnitt des Balkens fuer die folgende Stufe."""
    if lo is not None:
        _PROG['lo'], _PROG['hi'] = float(lo), float(hi)
    if frac is not None:
        _PROG['frac'] = max(_PROG['frac'], min(1.0, float(frac)))
    f = _LOG[0]
    if f is None:
        return
    try:
        f.write('p %.4f %s\n' % (_PROG['frac'], str(text).replace(chr(10), ' ')))
        f.flush()
    except Exception:  # noqa
        pass


def _guarded(fn):
    """Jeden Rundungsversuch vorher ins Protokoll schreiben: stuerzt die Bibliothek dabei ab, weiss der naechste Anlauf,
    welchen Versuch er auslassen muss."""
    def wrap(shape, items):
        k = _COUNT[0]
        _COUNT[0] += 1
        if k in _SKIP:
            return None, None
        lo, hi = _PROG['lo'], _PROG['hi']                   # jeder Versuch schiebt den Balken in seinem Abschnitt ein Stueck weiter
        _progress(lo + (hi - lo) * (1.0 - 0.72 ** (k + 1)), 'Kanten werden gerundet (Versuch %d)' % (k + 1))
        f = _LOG[0]
        if f is not None:
            f.write('s %d\n' % k)
            f.flush()
            os.fsync(f.fileno())
        res = fn(shape, items)
        if f is not None:
            f.write('e %d\n' % k)
            f.flush()
        return res
    return wrap


def _lite(d):
    """Objekt aus seiner gespeicherten Beschreibung - ohne das Netz einer Gruppe zu berechnen (hier zaehlen nur die Masse)."""
    from . import scene as sc
    o = sc.Obj(d['kind'], d['pos'], d['size'], d['rot'], d.get('color', '#888888'), d.get('hole', False), d.get('params'),
               d.get('name'), new_id=False)
    o.flip = list(d.get('flip', [1, 1, 1]))
    o.hidden = d.get('hidden', False)
    if o.kind == 'group':
        o.children = [_lite(c) for c in d.get('children', [])]
        o.c0 = tuple(d['c0'])
        o.s0 = tuple(d['s0'])
    o._tris = d.get('tris')                               # Netz (nur im Zeichnungs-Auftrag mitgegeben)
    o._selr = d.get('selr')                               # gewaehlte Kanten mit Rundung/Fase (nur im Zeichnungs-Auftrag)
    return o


def _spec(o):
    """Beschreibung eines Objekts fuer den Hilfsprozess (nur was der exakte Koerper braucht)."""
    d = dict(kind=o.kind, pos=[float(v) for v in o.pos], size=[float(v) for v in o.size], rot=[float(v) for v in o.rot],
             flip=[int(v) for v in o.flip], hole=bool(o.hole), hidden=bool(o.hidden),
             params={k: v for k, v in o.params.items() if not k.startswith('_')})
    if o.kind == 'group':
        d['children'] = [_spec(c) for c in o.children]
        d['c0'] = [float(v) for v in o.c0]
        d['s0'] = [float(v) for v in o.s0]
    return d


def weld(T, tol=1e-6):
    """Dreiecke (n,3,3) -> (Punkte, Dreiecke als Nummern) mit zusammengefassten Punkten, ohne entartete Dreiecke."""
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    P = T.reshape(-1, 3)
    key = np.round(P / tol).astype(np.int64)
    from . import bigmesh
    first, inv = bigmesh.uniq3(key)
    V = P[first]
    F = inv.reshape(-1, 3)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    return V, F[ok], ok


def closed(F):
    """Ist das Netz geschlossen und sauber (jede Kante genau einmal in jeder Richtung)?"""
    if not len(F):
        return False
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    n = int(F.max()) + 1
    a = e[:, 0].astype(np.int64) * n + e[:, 1]
    b = e[:, 1].astype(np.int64) * n + e[:, 0]
    ua, ca = np.unique(a, return_counts=True)
    if (ca != 1).any():
        return False
    return bool(np.isin(b, ua).all())


def strips(steps):
    """Streifen je Viertelbogen fuer die gewaehlte Feinheit (Schritte 4 / 10 / 16 -> 6 / 15 / 24)."""
    return max(4, min(STRIPS_MAX, int(round(max(1, int(steps)) * MESH_MULT))))


def mesh_stl(shape, lin, ang_deg):
    """Koerper vernetzen und als Dreiecke (n,3,3) float32 holen - ueber eine binaere STL-Datei (das Auslesen Punkt fuer
    Punkt dauert in Python bei 100 000 Dreiecken rund eine Sekunde, so sind es Millisekunden)."""
    from . import tmpdir
    N = _load()
    from OCP.StlAPI import StlAPI_Writer
    try:
        N.BRepTools.Clean_s(shape)
    except Exception:  # noqa
        pass
    N.BRepMesh_IncrementalMesh(shape, float(lin), False, math.radians(float(ang_deg)), True)
    path = tmpdir.datei('hc_brep_', '.stl')
    try:
        w = StlAPI_Writer()
        w.ASCIIMode = False
        if not w.Write(shape, path):
            return None
        raw = np.fromfile(path, dtype=np.uint8)
    finally:
        tmpdir.weg(path)
    if len(raw) < 84:
        return None
    n = int(np.frombuffer(raw[80:84].tobytes(), dtype='<u4')[0])
    if n <= 0 or len(raw) < 84 + 50 * n:
        return None
    rec = np.frombuffer(raw[84:84 + 50 * n].tobytes(), dtype=np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]))
    return np.ascontiguousarray(rec['v'])


def weld32(T):
    """Dreiecke (n,3,3) float32 -> (Punkte, Dreiecke als Nummern, behalten): gleiche Punkte zusammengefasst (bitgleich - die
    Vernetzung teilt die Punkte der Kanten zwischen den Flaechen), entartete Dreiecke entfernt."""
    P = np.ascontiguousarray(T.reshape(-1, 3))
    key = P.view(np.dtype((np.void, P.dtype.itemsize * 3))).ravel()
    _u, first, inv = np.unique(key, return_index=True, return_inverse=True)
    F = inv.reshape(-1, 3)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    return P[first], F[ok], ok


def mesh_round(shape, steps, chord=None, mixed=False):
    """Gerundeten Koerper vernetzen: Feinheit aus den Schritten; gekruemmte Flaechen mit gleichmaessigen Streifen (hc.breptess).
    chord: Flaechen, die zur Fase (Sehne) werden; mixed: daneben gibt es gewaehlte Rundungen - die bekommen die gewaehlte
    Feinheit, nur die Fasen und ihre Raender werden fein geteilt.
    -> Dreiecke (n,3,3) float32 (geschlossenes Netz) oder None."""
    ang = 90.0 / strips(steps if int(steps or 0) > 0 else 10)      # (Fase: gebogene Flaechen so fein wie bei "Fein")
    N = _load()
    try:
        from . import breptess
        if chord is not None and mixed and ang > CHORD_ANG * 1.5:
            try:
                T, _n = breptess.mesh(N, shape, MESH_LIN, CHORD_ANG, chord=chord, lin_edges=CHORD_LIN, ang_round=ang)
                if T is not None and len(T):
                    V, F, ok = weld32(T + np.float32(0.0))
                    if closed(F):
                        return np.ascontiguousarray(V[F])
            except Exception:  # noqa
                pass                                        # dann alles fein (wie die Fasen)
        if chord is not None:
            # Fase als Sehne: die Raender NUR nach dem Winkel teilen (grosse Sehnenabweichung erlaubt) - dann bekommen die beiden
            # Beruehrlinien einer Fasenflaeche gleich viele, einander gegenueberliegende Punkte und die Flaeche zerfaellt in ebene
            # Vierecke. Nach der Sehnenabweichung geteilt, haette die laengere Linie mehr Punkte: Zickzack in der Schattierung.
            T, _n = breptess.mesh(N, shape, MESH_LIN, CHORD_ANG, chord=chord, lin_edges=CHORD_LIN)
        else:
            T, _n = breptess.mesh(N, shape, MESH_LIN, ang, chord=chord)
        if T is not None and len(T):
            V, F, ok = weld32(T + np.float32(0.0))
            if closed(F):
                return np.ascontiguousarray(V[F])
    except Exception:  # noqa
        pass
    if chord is not None:                                   # Fase als Sehne: ohne die eigene Vernetzung gibt es sie nicht
        return None
    for lin in (MESH_LIN, MESH_LIN * 0.5, MESH_LIN * 2.5):       # Rueckfall: das Netz von OpenCascade unveraendert
        T = mesh_stl(shape, lin, ang)
        if T is None or not len(T):
            continue
        T = T + np.float32(0.0)                             # -0.0 -> 0.0 (sonst gelten gleiche Punkte als verschieden)
        V, F, ok = weld32(T)
        if closed(F):
            return np.ascontiguousarray(V[F])
    return None


def _edge_samples(N, ed, n=33):
    """Stuetzpunkte auf den scharfen Kanten: (Punkte (m,3), Nummer der Kante je Punkt)."""
    pts, idx = [], []
    for k, e in enumerate(ed):
        try:
            cv = N.BRepAdaptor_Curve(e[0])
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
            for s in np.linspace(0.0, 1.0, n):
                p = cv.Value(f0 + (l0 - f0) * float(s))
                pts.append((p.X(), p.Y(), p.Z()))
                idx.append(k)
        except Exception:  # noqa
            pass
    return np.asarray(pts, dtype=np.float64).reshape(-1, 3), np.asarray(idx, dtype=np.int64)


MATCH_TOL = 0.35           # (mm) so weit darf ein angeklicktes Netz-Kantenstueck von der exakten Kante entfernt liegen (Sehnenfehler)


def match_edges(shape, wants, ed=None, kinds=None):
    """Angeklickte Kantenstuecke des Netzes (wants = [(x0, y0, z0, x1, y1, z1, r), ...], Welt-mm) den scharfen Kanten des exakten
    Koerpers zuordnen. Ein achter Wert > 0,5 heisst: diese Kante wird gefast statt gerundet - kinds (dict) nimmt dann je
    Kante 'c' / 'r' auf. -> ({Nummer der Kante: Radius}, Anzahl nicht zugeordneter Stuecke, Kantenliste)."""
    from scipy.spatial import cKDTree
    N = _load()
    ed = sharp_edges(shape) if ed is None else ed
    if not ed or not len(wants):
        return {}, len(wants), ed
    P, idx = _edge_samples(N, ed)
    if not len(P):
        return {}, len(wants), ed
    tree = cKDTree(P)
    W = np.asarray([(list(w) + [0.0])[:8] for w in wants], dtype=np.float64).reshape(-1, 8)
    out, miss = {}, 0
    for w in W:
        a, b, r = w[0:3], w[3:6], float(w[6])
        best, seen = {}, 0
        for q in (0.5 * (a + b), a + 0.25 * (b - a), a + 0.75 * (b - a)):
            dd, ii = tree.query(q, k=min(6, len(P)))
            near = {}                                       # je Kante der kleinste Abstand dieses Punktes
            for d_, i_ in zip(np.atleast_1d(dd), np.atleast_1d(ii)):
                k = int(idx[i_])
                # genauer: Abstand zum Streckenzug der Kante (Nachbar-Stuetzpunkte)
                j = int(i_)
                dmin = float(d_)
                for jj in (j - 1, j + 1):
                    if 0 <= jj < len(P) and idx[jj] == k:
                        p0, p1 = P[j], P[jj]
                        v = p1 - p0
                        t = float(np.clip(np.dot(q - p0, v) / max(float(np.dot(v, v)), 1e-30), 0.0, 1.0))
                        dmin = min(dmin, float(np.linalg.norm(q - (p0 + t * v))))
                near[k] = min(near.get(k, np.inf), dmin)
            for k, d_ in near.items():                      # ueber die drei Punkte des Stuecks: der groesste Abstand zaehlt
                best[k] = max(best[k], d_) if k in best else (d_ if seen == 0 else np.inf)
            for k in list(best):
                if k not in near:
                    best[k] = np.inf
            seen += 1
        best = {k: v for k, v in best.items() if np.isfinite(v)}
        if not best:
            miss += 1
            continue
        k = min(best, key=best.get)
        if best[k] > MATCH_TOL + 0.02 * float(np.linalg.norm(b - a)):
            miss += 1
            continue
        out[k] = max(out.get(k, 0.0), r)
        if kinds is not None:
            kinds[k] = 'c' if (w[7] > 0.5 or kinds.get(k) == 'c') else 'r'
    return out, miss, ed


def _some(shape, eds, rad, info, v0, full_only=False):
    """Die Kanten eds (aus sharp_edges(shape)) mit den Massen rad bearbeiten - Abrundung oder, in 'with kind("c")', Fase:
    erst das volle Mass (exakt, dann auf Freiformflaechen), sonst alle gemeinsam verkleinert (nicht mit full_only).
    -> (Koerper, info) oder (None, info)."""
    import time
    rmax = max(rad)

    def attempt(sh_, eds_, scale=1.0):
        res, _bad = _try_fillet(sh_, [(e[0], r_ * scale) for e, r_ in zip(eds_, rad)])
        info['tries'] += 1
        return res if (res is not None and _plausible(v0, res)) else None

    res = attempt(shape, eds)
    if res is not None:
        return _done(info, rmax, res, [rmax] * len(eds), False)
    # auf Freiformflaechen: dieselben Kanten ueber ihre Mitte wiederfinden
    shn = _nurbs(shape)
    edn_sel = None
    if shn is not None:
        from scipy.spatial import cKDTree
        edn = sharp_edges(shn)
        if edn:
            tree = cKDTree(np.asarray([e[3] for e in edn], dtype=np.float64))
            dd, ii = tree.query(np.asarray([e[3] for e in eds], dtype=np.float64))
            if float(np.max(dd)) < 1e-3 and len(set(ii.tolist())) == len(eds):
                edn_sel = [edn[int(i)] for i in ii]
                res = attempt(shn, edn_sel)
                if res is not None:
                    return _done(info, rmax, res, [rmax] * len(eds), True)
    if full_only:
        info['why'] = 'volles Mass nicht moeglich'
        return None, info
    # Radius zuruecknehmen: erst gemeinsam (gleichmaessig), wie bei der ganzen Rundung
    t_end = time.perf_counter() + TIME_MAX
    lim = edge_limits(shape, eds, rmax)
    room = min(1.0, min(l_ / max(r_, 1e-9) for l_, r_ in zip(lim, rad)))
    cand = sorted({round(room * UNI_STEPS[0], 4)} | {f for f in UNI_STEPS if f < room * 0.98}, reverse=True)
    for sc_ in cand:
        if time.perf_counter() > t_end or rmax * sc_ < R_MIN:
            break
        res = attempt(shape, eds, sc_)
        nb = False
        if res is None and edn_sel is not None:
            res = attempt(shn, edn_sel, sc_)
            nb = True
        if res is not None:
            return _done(info, rmax, res, [r_ * sc_ for r_ in rad], nb)
    info['why'] = 'Rundung nicht moeglich'
    return None, info


REMNANT_TOL = 0.02         # (mm) so nah muss die Mitte einer Kante des gerundeten Koerpers an einer Ausgangskante liegen, um ihr Rest zu sein


def _remnants(N, ed, base, want):
    """Nach dem Runden anderer Kanten: die Reste der scharfen Ausgangskanten want = {Nummer in ed: Abstand} im Koerper base
    wiederfinden (die Rundungen haben sie an den Enden gekuerzt). OpenCascade fuehrt eine Fase ueber tangential anschliessende
    Kanten weiter - z. B. um die Boegen gerundeter Ecken herum. fremd = True, wenn sie dabei auf eine NICHT gewaehlte
    Ausgangskante geriete (dann wuerde mehr gefast als gewaehlt).
    -> ([(Kante (wie sharp_edges), Abstand)], fremd)."""
    from scipy.spatial import cKDTree
    P, idx = _edge_samples(N, ed, 129)
    if not len(P):
        return [], False
    tree = cKDTree(P)

    def owner(q):
        q = np.asarray(q, dtype=np.float64)
        dd, ii = tree.query(q, k=min(4, len(P)))
        best, bk = np.inf, -1
        for d_, i_ in zip(np.atleast_1d(dd), np.atleast_1d(ii)):
            j = int(i_)
            k = int(idx[j])
            dmin = float(d_)
            for jj in (j - 1, j + 1):
                if 0 <= jj < len(P) and idx[jj] == k:
                    p0, p1 = P[j], P[jj]
                    v = p1 - p0
                    t = float(np.clip(np.dot(q - p0, v) / max(float(np.dot(v, v)), 1e-30), 0.0, 1.0))
                    dmin = min(dmin, float(np.linalg.norm(q - (p0 + t * v))))
            if dmin < best:
                best, bk = dmin, k
        return bk if best < REMNANT_TOL else -1

    items = []
    for e1 in sharp_edges(base):
        k = owner(e1[3])
        if k in want:
            items.append((e1, float(want[k])))
    if not items:
        return [], False
    fremd = False
    try:
        mk = N.BRepFilletAPI_MakeChamfer(base)
        for e1, d in items:
            mk.Add(float(d), e1[0])
        for ic in range(1, mk.NbContours() + 1):
            for j in range(1, mk.NbEdges(ic) + 1):
                cv = N.BRepAdaptor_Curve(mk.Edge(ic, j))
                pm = cv.Value(0.5 * (cv.FirstParameter() + cv.LastParameter()))
                k = owner((pm.X(), pm.Y(), pm.Z()))
                if k >= 0 and k not in want:
                    fremd = True
    except Exception:  # noqa
        pass
    return items, fremd


def fillet_some(shape, wants, chord_ok=True):
    """Nur die angeklickten Kanten bearbeiten: Mass je Kante, Abrundung oder Fase je Kante (achter Wert, siehe match_edges).
    Mit Fasen:  1. die echte Fase mit vollem Abstand - gewaehlte Rundungen zuerst, die Fase danach auf dem gerundeten Koerper
    (sie laeuft dann um gerundete Ecken herum; nur, wenn sie dabei bei den gewaehlten Kanten bleibt).  2. (chord_ok) alle
    gewaehlten Kanten zusammen RUNDEN - die Rundungen der Fasen-Kanten werden beim Vernetzen zur Sehne (chord_faces). Ohne
    chord_ok statt dessen die echte Fase mit kleinerem Abstand.
    -> (Koerper, info) oder (None, info)."""
    N = _load()
    info = _info(max([float(w[6]) for w in wants] or [0.0]))
    info['select'] = True
    ed = sharp_edges(shape)
    kd = {}
    sel, miss, ed = match_edges(shape, wants, ed, kinds=kd)
    info['edges'] = len(sel)
    info['miss'] = int(miss)
    if not sel:
        info['why'] = 'gewaehlte Kanten nicht gefunden'
        return None, info
    ks = sorted(sel)
    eds = [ed[k] for k in ks]
    rad = [float(sel[k]) for k in ks]
    art = [kd.get(k, 'r') for k in ks]
    v0 = _volume(shape)
    if 'c' not in art:
        return _some(shape, eds, rad, info, v0)
    info['chamfer'] = True
    info['chord'] = False
    info['mixed'] = 'r' in art
    ic = [i for i, a_ in enumerate(art) if a_ == 'c']
    ir = [i for i, a_ in enumerate(art) if a_ != 'c']
    base, fremd, inf_r = shape, False, None
    items = [(eds[i], rad[i]) for i in ic]
    if ir:
        base, inf_r = _some(shape, [eds[i] for i in ir], [rad[i] for i in ir], _info(max(rad[i] for i in ir)), v0)
        info['tries'] += inf_r['tries']
        if base is not None:
            items, fremd = _remnants(N, ed, base, {ks[i]: rad[i] for i in ic})
    if base is not None and items and not fremd:
        with kind('c'):
            res, inf_c = _some(base, [e for e, _d in items], [d for _e, d in items], _info(max(d for _e, d in items)), v0,
                               full_only=chord_ok)
        info['tries'] += inf_c['tries']
        if res is not None:
            both = [inf_c] + ([inf_r] if inf_r is not None else [])
            info.update(full=all(x['full'] for x in both), rmin=min(x['rmin'] for x in both),
                        nurbs=any(x['nurbs'] for x in both), limited=sum(x['limited'] for x in both), sharp=0)
            return res, info
    if not chord_ok:
        info['why'] = 'Fase nicht moeglich'
        return None, info
    res, info = _some(shape, eds, rad, info, v0)
    if res is None:
        return None, info
    cf = _chord_faces(N, res, art)
    if not cf:
        info['why'] = 'Fase nicht moeglich'
        return None, info
    info['chord'] = True
    if len(_CHORD) > 40:
        _CHORD.clear()
    _CHORD[id(res)] = (res, cf)
    return res, info


def reference(shape, wants, steps, turn=6.0):
    """Vergleich fuer die Guetepruefung (hc.selrcheck), wenn der Koerper gewoelbte Flaechen hat: das angeklickte Netz weicht dort um die
    Sehnenhoehe seiner Facetten vom exakten Koerper ab. -> (scharfer Koerper als Dreiecke, gewaehlte Kanten in kurzen Stuecken
    (m,14): Anfang, Ende, beide Flaechenrichtungen, vorspringend?, Radius (Fase: negativ)) oder (None, None)."""
    N = _load()
    kd = {}
    sel, _miss, ed = match_edges(shape, wants, None, kinds=kd)
    out = []
    for k, r in sel.items():
        e, conv, f1, f2 = ed[k][0], ed[k][4], ed[k][5], ed[k][6]
        cv = N.BRepAdaptor_Curve(e)
        t0, t1 = cv.FirstParameter(), cv.LastParameter()
        ts = np.linspace(t0, t1, 65)
        d = [cv.DN(float(t), 1) for t in ts]
        d = np.array([(q.X(), q.Y(), q.Z()) for q in d])
        d /= np.maximum(np.linalg.norm(d, axis=1), 1e-30)[:, None]
        w = float(np.degrees(np.arccos(np.clip((d[1:] * d[:-1]).sum(1), -1.0, 1.0))).sum())
        n = max(1, int(math.ceil(w / turn)))
        ts = np.linspace(t0, t1, n + 1)
        P = [cv.Value(float(t)) for t in ts]
        for i in range(n):
            tm = 0.5 * float(ts[i] + ts[i + 1])
            n1, n2 = _face_normal(N, f1, e, tm), _face_normal(N, f2, e, tm)
            if n1 is None or n2 is None:
                continue
            a, b = P[i], P[i + 1]
            out.append([a.X(), a.Y(), a.Z(), b.X(), b.Y(), b.Z(), *map(float, n1), *map(float, n2), 1.0 if conv else 0.0,
                        -float(r) if kd.get(k) == 'c' else float(r)])
    if not out:
        return None, None
    T = mesh_round(shape, max(16, int(steps)))
    return (T, np.asarray(out, dtype=np.float64)) if T is not None else (None, None)


def _curved(shape):
    """Hat der Koerper gewoelbte Flaechen?"""
    N = _load()
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    ex = N.TopExp_Explorer(shape, N.TopAbs_FACE)
    while ex.More():
        if BRepAdaptor_Surface(N.to_face(ex.Current())).GetType() != GeomAbs_Plane:
            return True
        ex.Next()
    return False


def job_select(spec):
    """Auftrag 'nur gewaehlte Kanten': spec = dict(obj=Beschreibung, want=[[x0,y0,z0,x1,y1,z1,r], ...], steps)."""
    steps = int(spec.get('steps', 8))
    if spec.get('netz') is not None:                        # Netz mit ebenen Flaechen statt eines Objekts (netz_job)
        try:
            sh = poly_solid(spec['netz'])
        except Exception:  # noqa
            sh = None
    else:
        sh = shape_of(_lite(spec['obj']), False)
    if sh is None:
        return dict(ok=False, info=dict(why='keine exakte Form'))
    wants = spec.get('want') or []
    res, info = fillet_some(sh, wants)
    if res is None:
        info.setdefault('why', 'Rundung nicht moeglich')
        return dict(ok=False, info=info)
    T = mesh_round(res, steps, chord_faces(res) if info.get('chord') else None, bool(info.get('mixed')))
    if T is None and info.get('chord'):                     # die Sehne liess sich nicht vernetzen: echte Fase, kleinerer Abstand
        res, info = fillet_some(sh, wants, chord_ok=False)
        if res is None:
            info.setdefault('why', 'Fase nicht moeglich')
            return dict(ok=False, info=info)
        T = mesh_round(res, steps)
    if T is None:
        info['why'] = 'Netz nicht geschlossen'
        return dict(ok=False, info=info)
    info['strips'] = strips(max(1, steps))
    out = dict(ok=True, tris=T, info=info)
    try:
        if _curved(sh):
            out['ref'], out['kant'] = reference(sh, wants, steps)
    except Exception:  # noqa - ohne Vergleich gilt das angeklickte Netz
        pass
    return out


HLR_CLASSES = ('vis', 'hid', 'smooth', 'smooth_hid', 'cut')    # sichtbar, verdeckt, Tangentenkanten (sichtbar / verdeckt), Schnittflaeche
POLY_DRAW = ('gear', 'heart', 'rbox', 'paraboloid', 'roundroof', 'star', 'icosa', 'text')   # fuer die Zeichnung als Vielflaechner
POLY_TOL_DEG = 12.0                    # Facetten-Knick, bis zu dem eine Kante nur als Umriss gezeichnet wird (Zahnflanken, Bohrungen aus Netzen)


def _pts3(e, defl):
    """Kante -> Punkte (3D) fuer Linien."""
    N = _load()
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    c = N.BRepAdaptor_Curve(e)
    if c.GetType() == N.GeomAbs_Line:
        return [c.Value(c.FirstParameter()), c.Value(c.LastParameter())]
    d = GCPnts_QuasiUniformDeflection(c, defl)
    if d.IsDone() and d.NbPoints() >= 2:
        return [d.Value(i + 1) for i in range(d.NbPoints())]
    return [c.Value(c.FirstParameter()), c.Value(c.LastParameter())]


def _hlr_edges(comp, defl):
    """Kanten eines HLR-Ergebnisses als Linienzuege (2D, Blatt-Koordinaten des Projektors)."""
    N = _load()
    out = []
    if comp is None or comp.IsNull():
        return out
    ex = N.TopExp_Explorer(comp, N.TopAbs_EDGE)
    while ex.More():
        e = N.to_edge(ex.Current())
        ex.Next()
        try:
            pts = _pts3(e, defl)
        except Exception:  # noqa
            continue
        out.append([(p.X(), p.Y()) for p in pts])
    return out


def _poly_edges(shape, tol_deg=POLY_TOL_DEG):
    """Kanten zwischen zwei EBENEN Flaechen mit kleinem Knick (Facetten eines Netzes: Zahnflanken, vieleckige Bohrungen)
    -> [(Kante, Flaeche 1, Flaeche 2, Normale 1, Normale 2)]."""
    N = _load()
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCP.TopExp import TopExp
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.GeomLib import GeomLib_IsPlanarSurface
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopoDS import TopoDS
    m = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_EDGE, N.TopAbs_FACE, m)
    cmax = math.cos(math.radians(tol_deg))
    out = []
    for i in range(1, m.Extent() + 1):
        fl = m.FindFromIndex(i)
        if fl.Extent() != 2:
            continue
        fs = [TopoDS.Face_s(fl.First()), TopoDS.Face_s(fl.Last())]
        ns = []
        for f in fs:
            s = BRepAdaptor_Surface(f)
            if s.GetType() == GeomAbs_Plane:
                d = s.Plane().Axis().Direction()
            elif GeomLib_IsPlanarSurface(BRep_Tool.Surface_s(f), 1e-6).IsPlanar():   # ungleich gestreckte Gruppe: ebene Freiformflaeche
                um, vm = (s.FirstUParameter() + s.LastUParameter()) / 2.0, (s.FirstVParameter() + s.LastVParameter()) / 2.0
                p, du, dv = N.gp_Pnt(), N.gp_Vec(), N.gp_Vec()
                s.D1(um, vm, p, du, dv)
                d = du.Crossed(dv)
                if d.Magnitude() < 1e-12:
                    break
                d.Normalize()
            else:
                break
            n = np.array([d.X(), d.Y(), d.Z()])
            ns.append(-n if f.Orientation() == TopAbs_REVERSED else n)
        if len(ns) != 2 or float(ns[0] @ ns[1]) < cmax:
            continue
        out.append((TopoDS.Edge_s(m.FindKey(i)), fs[0], fs[1], ns[0], ns[1]))
    return out


def _poly_view(edges, nv):
    """Je Ansicht: Facettenkante, an der die Flaechen zum Betrachter / von ihm weg zeigen (Umriss) -> scharf, sonst glatt."""
    from OCP.BRep import BRep_Builder
    from OCP.GeomAbs import GeomAbs_C0, GeomAbs_G1
    b = BRep_Builder()
    d = np.asarray(nv, dtype=np.float64)
    for e, f1, f2, n1, n2 in edges:
        sil = float(n1 @ d) * float(n2 @ d) <= 0.0
        b.Continuity(e, f1, f2, GeomAbs_C0 if sil else GeomAbs_G1)


def hlr_lines(shapes, views, defl=0.002, poly=False):
    """Verdeckte-Kanten-Rechnung (exakt, HLRBRep_Algo) fuer Ansichten views = [(Normale zum Betrachter (3), x-Richtung (3))].
    -> je Ansicht dict(Klasse -> [Linienzug [(h, v), ...]]) mit den Klassen HLR_CLASSES; h, v in mm (Ursprung = Weltursprung).
    poly: Facettenkanten (Netze) nur dort zeichnen, wo sie in der Ansicht Umriss sind."""
    N = _load()
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.HLRAlgo import HLRAlgo_Projector
    try:                                                # tangentiale Uebergaenge (Rundungen) als glatt markieren -> Klasse 'smooth'
        from OCP.BRepLib import BRepLib
        for sh in shapes:
            BRepLib.EncodeRegularity_s(sh, 1e-3)
    except Exception:  # noqa
        pass
    pe = []
    if poly:
        for sh in shapes:
            pe += _poly_edges(sh)
    out = []
    for nv, xv in views:
        if pe:
            _poly_view(pe, nv)
        algo = HLRBRep_Algo()
        for sh in shapes:
            algo.Add(sh)
        ax = N.gp_Ax2(N.gp_Pnt(0.0, 0.0, 0.0), N.gp_Dir(*[float(v) for v in nv]), N.gp_Dir(*[float(v) for v in xv]))
        algo.Projector(HLRAlgo_Projector(ax))
        algo.Update()
        algo.Hide()
        hs = HLRBRep_HLRToShape(algo)
        r = {'vis': _hlr_edges(hs.VCompound(), defl) + _hlr_edges(hs.OutLineVCompound(), defl),
             'hid': _hlr_edges(hs.HCompound(), defl) + _hlr_edges(hs.OutLineHCompound(), defl),
             'smooth': _hlr_edges(hs.Rg1LineVCompound(), defl), 'smooth_hid': _hlr_edges(hs.Rg1LineHCompound(), defl), 'cut': []}
        out.append(r)
    return out


def _section(shape, ax, coord, sign, nv, xv, defl):
    """Schnitt: Material auf der Seite des Betrachters (Achse ax, ab coord in Richtung sign) weg -> (Rest, Schnittflaechen-Raender
    als Linienzuege in der Ansicht)."""
    N = _load()
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    bb = Bnd_Box()
    BRepBndLib.Add_s(shape, bb)
    v = bb.Get()
    lo, hi = [v[0] - 5.0, v[1] - 5.0, v[2] - 5.0], [v[3] + 5.0, v[4] + 5.0, v[5] + 5.0]
    if sign > 0:
        lo[ax] = coord
    else:
        hi[ax] = coord
    box = N.BRepPrimAPI_MakeBox(N.gp_Pnt(*lo), N.gp_Pnt(*hi)).Shape()
    op = N.BRepAlgoAPI_Cut(shape, box)
    if not op.IsDone():
        return None, []
    rest = op.Shape()
    X = np.asarray(xv, dtype=np.float64)
    Y = np.cross(np.asarray(nv, dtype=np.float64), X)
    segs = []
    ex = N.TopExp_Explorer(rest, N.TopAbs_FACE)
    while ex.More():
        f = N.to_face(ex.Current())
        ex.Next()
        s = BRepAdaptor_Surface(f)
        if s.GetType() != GeomAbs_Plane:
            continue
        pl = s.Plane()
        d, o = pl.Axis().Direction(), pl.Location()
        if abs((d.X(), d.Y(), d.Z())[ax]) < 1.0 - 1e-9 or abs((o.X(), o.Y(), o.Z())[ax] - coord) > 1e-6:
            continue
        ee = N.TopExp_Explorer(f, N.TopAbs_EDGE)
        while ee.More():
            e = N.to_edge(ee.Current())
            ee.Next()
            try:
                pts = _pts3(e, defl)
            except Exception:  # noqa
                continue
            P = np.array([[p.X(), p.Y(), p.Z()] for p in pts])
            segs.append([(float(q @ X), float(q @ Y)) for q in P])
    return rest, segs


def _tri_polys(polys):
    """Vielecke fuer poly_solid: nicht ebene Vierecke (verdrehte Netze) in Dreiecke teilen."""
    out = []
    for p in polys:
        P = np.asarray(p, dtype=np.float64)
        if len(P) > 3:
            n = np.cross(P[1] - P[0], P[2] - P[0])
            ln = float(np.linalg.norm(n))
            if ln > 1e-12 and float(np.max(np.abs((P - P[0]) @ (n / ln)))) > 1e-7:
                out += [[tuple(P[0]), tuple(P[i]), tuple(P[i + 1])] for i in range(1, len(P) - 1)]
                continue
        out.append([tuple(q) for q in P])
    return out


def _has_selr(o):
    return bool(getattr(o, '_selr', None)) or (o.kind == 'group' and any(_has_selr(c) for c in (o.children or ())))


def drawing_shape(o, flags):
    """Koerper fuer die Zeichnung (siehe _drawing_shape); gewaehlte Kanten (o._selr, Selektives Glaetten) werden danach exakt
    gerundet bzw. gefast (fillet_some, echte Fase) - scheitert das, bleibt die Form scharf (flags['sharp'])."""
    sh = _drawing_shape(o, flags)
    sw = getattr(o, '_selr', None)
    if sh is None or not sw:
        return sh
    try:
        res, info = fillet_some(sh, [list(w) for w in sw], chord_ok=False)
    except Exception:  # noqa
        res, info = None, {}
    if res is None:
        if getattr(o, '_tris', None):                   # HoneyCADs eigenes Ergebnis als Vielflaechner (Form stimmt, Maße exakt)
            try:
                ps = poly_solid(_tri_polys(o._tris))
            except Exception:  # noqa
                ps = None
            if ps is not None:
                flags['poly'] = True
                return ps
        flags['sharp'] = True
        return sh
    flags['selr_edges'] = int(flags.get('selr_edges', 0)) + int(info.get('edges', 0))
    return res


def _drawing_shape(o, flags):
    """Koerper fuer die Zeichnung: exakt (shape_of); sonst - nur hier - als Vielflaechner aus dem Netz (HoneyCAD-Zahnrad, Stern ...,
    Generator-Netze). Rundung, an der OpenCascade scheitert: scharf (flags['sharp']). -> Koerper (Elternsystem) oder None."""
    N = _load()
    if o.kind == 'group':
        sh = None
        try:
            if not _has_selr(o):
                sh = shape_of(o, False)
        except Exception:  # noqa
            sh = None
        if sh is not None:
            return sh
        kids, holes = [], []
        for c in o.children:
            if c.hidden:
                continue
            s = drawing_shape(c, flags)
            if s is None:
                return None
            (holes if c.hole else kids).append(s)
        if not kids:
            kids, holes = holes, []
        acc = _fuse(kids)
        if acc is None:
            return None
        for h in holes:
            op = N.BRepAlgoAPI_Cut(acc, h)
            if not op.IsDone():
                return None
            acc = op.Shape()
        acc = _unify(acc)
        rg = o.params.get('rndg')
        if rg and float(rg[0]) > 0:
            k = [abs(o.size[i]) / max(o.s0[i], 1e-9) for i in range(3)]
            km = abs(k[0] * k[1] * k[2]) ** (1.0 / 3.0) or 1.0
            try:
                with kind(kind_of(rg[1])):
                    r2, _info = fillet_all(acc, float(rg[0]) / km)
            except Exception:  # noqa
                r2 = None
            if r2 is not None:
                acc = r2
            else:
                flags['sharp'] = True
        kk = np.asarray([o.flip[i] * o.size[i] / o.s0[i] for i in range(3)], dtype=np.float64)
        M = _rot3(o) @ np.diag(kk)
        t = np.asarray(o.pos, dtype=np.float64) - M @ np.asarray(o.c0, dtype=np.float64)
        return _apply(acc, M, t)
    sh = None
    try:
        sh = shape_of(o, False)
    except Exception:  # noqa
        sh = None
    if sh is None and o.params.get('rnda') and can_shape(o):
        try:
            sh = shape_of(o, True)
        except Exception:  # noqa
            sh = None
        if sh is not None:
            flags['sharp'] = True
    if sh is None and o.kind == 'mesh' and getattr(o, '_tris', None):
        sh = poly_solid(_tri_polys(o._tris))
        if sh is not None:
            flags['poly'] = True
    if sh is None and o.kind in POLY_DRAW and not any(o.params.get(k) for k in FORM_KEYS):
        p = {k: v for k, v in o.params.items() if k not in ('rnd', 'rnda', 'rndx')}
        s0 = poly_solid(_tri_polys(_mm_polys(o, p)))
        if s0 is not None:
            sh = _apply(s0, _rot3(o), o.pos)
            flags['poly'] = True
    return sh


def job_hlr(spec):
    """Auftrag 'Linien fuer die technische Zeichnung': spec = dict(objs=[Beschreibung], views=[[n, x], ...], defl,
    cuts={Ansicht: [Achse, Wert, Seite]}) -> dict(ok, tris=Strecken (m,3,3): [[h0, v0, 0], [h1, v1, 0], [Ansicht, Klasse, Zug]], info)."""
    objs = [_lite(d) for d in spec['objs']]
    flags = {}
    shapes = []
    for o in objs:
        sh = drawing_shape(o, flags)
        if sh is None:
            return dict(ok=False, info=dict(why='keine exakte Form: %s' % o.kind))
        shapes.append(sh)
    if len(shapes) > 1:
        fu = _fuse(shapes)                              # vereinigt: keine Linien, wo sich Teile durchdringen
        if fu is not None:
            shapes = [_unify(fu)]
    defl = float(spec.get('defl', 0.002))
    cuts = {int(k): v for k, v in (spec.get('cuts') or {}).items()}
    poly = bool(flags.get('poly'))
    res = []
    for vi, view in enumerate(spec['views']):
        if vi in cuts and len(shapes) == 1:
            ax, cc, sg = cuts[vi]
            rest, segs = _section(shapes[0], int(ax), float(cc), int(sg), view[0], view[1], defl)
            if rest is not None:
                r = hlr_lines([rest], [view], defl, poly)[0]
                r['hid'], r['smooth_hid'] = [], []
                r['cut'] = segs
                res.append(r)
                continue
        res.append(hlr_lines(shapes, [view], defl, poly)[0])
    box = None
    try:                                                # exakte Huelle (analytische Flaechen, ohne Netz und Toleranz)
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        bb = Bnd_Box()
        for sh in shapes:
            BRepBndLib.AddOptimal_s(sh, bb, False, False)
        box = [float(v) for v in bb.Get()]
    except Exception:  # noqa
        box = None
    rows = []
    k = 0
    for vi, r in enumerate(res):
        for ci, cls in enumerate(HLR_CLASSES):
            for pl in r[cls]:
                for (a, b) in zip(pl[:-1], pl[1:]):
                    rows.append([[a[0], a[1], 0.0], [b[0], b[1], 0.0], [float(vi), float(ci), float(k)]])
                k += 1
    return dict(ok=True, tris=np.asarray(rows, dtype=np.float64).reshape(-1, 3, 3),
                info=dict(n=len(rows), lines=k, box=box, sharp=bool(flags.get('sharp')), poly=poly,
                              selr=int(flags.get('selr_edges', 0))))


def _spec_draw(o):
    """Beschreibung fuer den Zeichnungs-Auftrag: wie _spec, Netze (Generatoren, Importe) mit ihren Dreiecken im Elternsystem."""
    d = _spec(o)
    sw = getattr(o, '_selr', None)
    if sw:
        d['selr'] = [[float(x) for x in w] for w in sw]
        fb = getattr(o, '_fb_tris', None)
        if fb is not None and len(fb) <= MAX_DRAW_TRIS:  # Rueckfall, wenn OpenCascade die Auswahl nicht rundet: eigenes Netz
            d['tris'] = np.round(np.asarray(fb, dtype=np.float64).reshape(-1, 3, 3), 6).tolist()
    if o.kind == 'group':
        d['children'] = [_spec_draw(c) for c in o.children]
    elif o.kind == 'mesh':
        from . import scene as sc
        try:
            d['tris'] = np.round(np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3), 6).tolist()
        except Exception:  # noqa
            pass
    return d


def drawable(o):
    """Laesst sich das Objekt fuer die Zeichnung als Koerper aufbauen (exakt oder als Vielflaechner)?"""
    if o.kind == 'group':
        return bool(o.children) and not any(o.params.get(k) for k in FORM_KEYS) and all(drawable(c) for c in o.children if not c.hidden)
    if can_shape(o):
        return True
    if o.wrap is not None or o.sel_base is not None or any(o.params.get(k) for k in FORM_KEYS):
        return False
    if o.kind == 'mesh':
        try:
            from . import scene as sc
            return 0 < len(sc.world_tri_array(o)[0]) <= MAX_DRAW_TRIS
        except Exception:  # noqa
            return False
    return o.kind in POLY_DRAW


MAX_DRAW_TRIS = 60000


def hlr_job(objs, views, defl=0.002, timeout=None, cuts=None):
    """Linien der Ansichten (im Hilfsprozess) -> (je Ansicht dict(Klasse -> [Linienzug]), info) oder (None, info).
    cuts = {Nummer der Ansicht: (Achse, Wert, Seite)}: diese Ansicht als Schnitt."""
    if not available():
        return None, dict(why='OpenCascade fehlt')
    if not all(drawable(o) for o in objs):
        return None, dict(why='keine exakte Form')
    spec = dict(mode='hlr', objs=[_spec_draw(o) for o in objs], views=[[list(map(float, n)), list(map(float, x))] for n, x in views],
                defl=float(defl), cuts={str(k): [int(v[0]), float(v[1]), int(v[2])] for k, v in (cuts or {}).items()})
    T, info = _run(spec, timeout)
    if T is None:
        return None, info
    out = [dict((c, []) for c in HLR_CLASSES) for _v in views]
    lines = {}
    for row in np.asarray(T, dtype=np.float64).reshape(-1, 3, 3):
        vi, ci, k = int(row[2, 0]), int(row[2, 1]), int(row[2, 2])
        key = (vi, ci, k)
        if key not in lines:
            lines[key] = [(float(row[0, 0]), float(row[0, 1]))]
            out[vi][HLR_CLASSES[ci]].append(lines[key])
        lines[key].append((float(row[1, 0]), float(row[1, 1])))
    return out, info


UNFOLD_TRIES = 4           # so viele Kantenzuege je Ecke werden zum Vorab-Runden ausprobiert (der laengste zuerst)
UNFOLD_CORNERS = 6         # hoechstens so viele Ecken werden nachgebessert


def _fold_spots(pts, gap=0.5):
    """Faltenpunkte zu Stellen zusammenfassen (naeher als gap mm = eine Stelle) -> Liste der Mittelpunkte."""
    P = [np.asarray(p, dtype=np.float64) for p in pts]
    spots = []
    for p in P:
        for s in spots:
            if np.linalg.norm(s[0] / s[1] - p) < gap:
                s[0] += p
                s[1] += 1
                break
        else:
            spots.append([p.copy(), 1])
    return [s[0] / s[1] for s in spots]


def _carry(shape, eds, rad, first, res1, skip=None):
    """Zweiter Durchgang von _unfold: die scharfen Kanten des Zwischenergebnisses mit dem Radius ihrer Ausgangskante (gleiche Lage;
    geteilte Kanten liegen auf ihr). Kanten, die erst der erste Durchgang erzeugt hat, bekommen den Radius der vorab gerundeten
    Kanten. -> [(Kante, Radius)]"""
    N = _load()
    done = set(first)
    keep = [k for k in range(len(eds)) if k not in done and rad[k] > 0]
    ed2 = sharp_edges(res1)
    if skip is not None:                                    # z. B. die Kanten der Schnittflaechen einer Scheibe: bleiben scharf
        ed2 = [e for e in ed2 if not skip(e)]
    r_new = min(rad[k] for k in first) if first else max(rad)
    vals = sorted({round(rad[k], 9) for k in keep})
    if len(vals) <= 1:                                      # einheitlicher Radius (der Normalfall): jede Kante bekommt ihn
        rr = vals[0] if vals else r_new
        return [(e[0], rr) for e in ed2]
    from scipy.spatial import cKDTree                      # verschiedene Radien: Ausgangskante ueber die Lage suchen
    pts, own = [], []
    for k in keep:
        try:
            cv = N.BRepAdaptor_Curve(eds[k][0])
            f0, l0 = cv.FirstParameter(), cv.LastParameter()
            for s in np.linspace(0.0, 1.0, 9):
                p = cv.Value(f0 + (l0 - f0) * float(s))
                pts.append((p.X(), p.Y(), p.Z()))
                own.append(k)
        except Exception:  # noqa
            pass
    if not pts:
        return [(e[0], r_new) for e in ed2]
    tree = cKDTree(np.asarray(pts))
    out = []
    for e in ed2:
        q = np.asarray(e[3], dtype=np.float64)
        _d, ii = tree.query(q, k=min(16, len(pts)))
        best = None
        mv = N.BRepBuilderAPI_MakeVertex(N.gp_Pnt(float(q[0]), float(q[1]), float(q[2]))).Vertex()
        for k in {own[int(j)] for j in np.atleast_1d(ii)}:
            dd = N.BRepExtrema_DistShapeShape(mv, eds[k][0])
            if dd.IsDone() and (best is None or dd.Value() < best[0]):
                best = (dd.Value(), k)
        out.append((e[0], rad[best[1]] if best is not None and best[0] < 1e-3 else r_new))
    return out


def _unfold(shape, eds, rad, pts, skip=None):
    """An Ecken mit vier oder mehr scharfen Kanten rechnet OpenCascade die Eckflaeche manchmal in sich gefaltet (die Dokumentation
    nennt solche Ecken als Problemfall; Erfolg wird trotzdem gemeldet). Dann in zwei Durchgaengen runden: zuerst EINEN Kantenzug
    je betroffener Ecke (der laengste zuerst), danach alle uebrigen Kanten mit ihrem Radius - an der Ecke treffen sich dann nur
    noch drei Kanten. (Korb mit Waben im Projekt "test": Falte 94 Grad -> 31 Grad, nichts mehr ueber 45 Grad.)
    Liefert die gerundeten Koerper der Versuche nacheinander (der Aufrufer vernetzt und prueft)."""
    N = _load()
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    near = 3.0 * max(rad) + 0.5
    vmap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_VERTEX, N.TopAbs_EDGE, vmap)
    byh = {}
    for k, e in enumerate(eds):
        byh.setdefault(e[0].__hash__(), []).append(k)
    corners = []
    for i in range(1, vmap.Extent() + 1):
        p = N.BRep_Tool.Pnt_s(N.to_vertex(vmap.FindKey(i)))
        q = np.array([p.X(), p.Y(), p.Z()])
        d = float(np.min(np.linalg.norm(P - q, axis=1)))
        if d > near:
            continue
        ks = set()
        for e in vmap.FindFromIndex(i):
            for k in byh.get(e.__hash__(), ()):
                if eds[k][0].IsSame(e) and rad[k] > 0:
                    ks.add(k)
        if len(ks) >= 4:
            corners.append((d, sorted(ks)))
    if not corners:
        return
    corners.sort(key=lambda c: c[0])
    corners = corners[:UNFOLD_CORNERS]
    cont, _nc = _partition(shape, eds)
    clen = {}
    for k, e in enumerate(eds):
        clen[cont[k]] = clen.get(cont[k], 0.0) + float(e[2])
    opts = [sorted({cont[k] for k in ks}, key=lambda c: -clen[c]) for _d, ks in corners]
    tried = set()
    for t in range(UNFOLD_TRIES):
        pick = frozenset(o[min(t, len(o) - 1)] for o in opts if o)
        if pick in tried:
            continue
        tried.add(pick)
        first = [k for k in range(len(eds)) if cont[k] in pick and rad[k] > 0]
        if not first:
            continue
        res1, _bad = _try_fillet(shape, [(eds[k][0], rad[k]) for k in first])
        if res1 is None:
            continue
        items = _carry(shape, eds, rad, first, res1, skip)
        if not items:
            continue
        res2, _bad = _try_fillet(res1, items)
        if res2 is not None:
            yield res2


def _slab_nurbs(sl, seds, srad, ax, cuts):
    """Eine Scheibe noch einmal runden, diesmal auf Freiformflaechen (NURBS): OpenCascade rechnet die Ecken dann mit dem
    allgemeinen Verfahren. Am Korb mit Waben (0.120.0) war die Ecke hinten links oben in JEDER Scheibe gefaltet (am ganzen Koerper
    nicht - auch Reihenfolge und Radius aenderten nichts); als Freiform-Scheibe war sie glatt, die Naehte passten. -> Koerper oder None"""
    N = _load()
    sn = _nurbs(sl)
    if sn is None:
        return None
    tree, own = _edge_tree(N, [e[0] for e in seds])
    its = _match_edges(N, sharp_edges(sn), [e[0] for e in seds], tree, own, ax, cuts)
    if its is None or len(its) != len(seds):
        return None
    _NOSPLIT[0] += 1
    try:
        res, _bad = _fillet_once(sn, [(e[0], srad[k]) for k, e in its])
    finally:
        _NOSPLIT[0] -= 1
    return res


STRIP_W = 1.5              # (mm) so weit reicht der Freiform-Streifen um eine gefaltete Ecke (entlang der Schnittachse)


def _allowed_near(shape, ax, target, lo, hi, m):
    """Lage einer Schnittebene senkrecht zu ax moeglichst nahe target, im Bereich lo..hi (None = offen), mindestens m von jeder
    Ecke und von den aeussersten Stellen gewoelbter Flaechen / gekruemmter Kanten des Koerpers entfernt - oder None."""
    N = _load()
    bad = []
    ex = N.TopExp_Explorer(shape, N.TopAbs_VERTEX)
    while ex.More():
        p = N.BRep_Tool.Pnt_s(N.to_vertex(ex.Current()))
        bad.append((p.X(), p.Y(), p.Z())[ax])
        ex.Next()
    for typ, flat in ((N.TopAbs_FACE, N.GeomAbs_Plane), (N.TopAbs_EDGE, N.GeomAbs_Line)):
        ex = N.TopExp_Explorer(shape, typ)
        while ex.More():
            s_ = ex.Current()
            ex.Next()
            try:
                t = (N.BRepAdaptor_Surface(N.to_face(s_)).GetType() if typ == N.TopAbs_FACE
                     else N.BRepAdaptor_Curve(N.to_edge(s_)).GetType())
            except Exception:  # noqa
                continue
            if t != flat:
                b = _bbox(s_)
                bad.extend([b[ax], b[ax + 3]])
    if not bad:
        return None
    bad = np.unique(np.round(np.asarray(bad), 7))
    a = (float(lo) if lo is not None else float(bad.min())) + m
    b = (float(hi) if hi is not None else float(bad.max())) - m
    best = None
    for z in np.linspace(a, b, max(2, int((b - a) / 0.01) + 1)) if b > a else []:
        if float(np.min(np.abs(bad - z))) >= m and (best is None or abs(z - target) < abs(best - target)):
            best = float(z)
    return best


def _strip_nurbs(sp, i, mine):
    """Gefaltete Ecke in Scheibe i: nur ein schmaler Streifen um die Falte (STRIP_W) wird auf Freiformflaechen gerundet, der Rest
    der Scheibe exakt. Am Korb mit Waben (0.120.0): Grob so glatt wie am ganzen Koerper (groesster Knick 29 Grad); als ganze
    Freiform-Scheibe waren bei Fein einige Rundungen etwas eckiger. -> (Teile, Ergebnisse) fuer Scheibe i oder None."""
    N = _load()
    ax, cuts = sp['ax'], sp['cuts']
    sl, seds, srad = sp['parts'][i]
    bounds = [None] + list(cuts) + [None]
    lo, hi = bounds[i], bounds[i + 1]
    m = max(SPLIT_MARGIN, SPLIT_MARGIN_R * max(srad))
    zf = np.asarray(mine, dtype=np.float64)[:, ax]
    new = []
    c_lo = _allowed_near(sl, ax, float(zf.min()) - STRIP_W, lo, hi, m)
    if c_lo is not None and c_lo < float(zf.min()) - 2.0 * max(srad):
        new.append(c_lo)
    c_hi = _allowed_near(sl, ax, float(zf.max()) + STRIP_W, lo, hi, m)
    if c_hi is not None and c_hi > float(zf.max()) + 2.0 * max(srad) and all(abs(c_hi - c) > 2 * m for c in new):
        new.append(c_hi)
    if not new:
        return None
    new.sort()
    allc = sorted(list(cuts) + new)
    edges = [e[0] for e in seds]
    tree, own = _edge_tree(N, edges)
    sb = [lo] + new + [hi]
    parts, results = [], []
    _NOSPLIT[0] += 1
    try:
        for j in range(len(new) + 1):
            sub = _slab(sl, ax, sb[j], sb[j + 1])
            if sub is None:
                return None
            its = _match_edges(N, sharp_edges(sub), edges, tree, own, ax, allc)
            if its is None:
                return None
            e_ = [e for _k, e in its]
            r_ = [srad[k] for k, _e in its]
            zz = [sb[j] if sb[j] is not None else -1e18, sb[j + 1] if sb[j + 1] is not None else 1e18]
            folded = bool(np.any((zf >= zz[0]) & (zf <= zz[1])))
            if folded:
                res = _slab_nurbs(sub, e_, r_, ax, allc)
            elif e_:
                res, _b = _fillet_once(sub, [(e[0], r) for e, r in zip(e_, r_)])
            else:
                res = sub
            if res is None:
                return None
            parts.append((sub, e_, r_))
            results.append(res)
    finally:
        _NOSPLIT[0] -= 1
    return parts, results, allc


def _unfold_split(sp, pts):
    """Falten in einem in Scheiben gerundeten Koerper: nur die Scheibe mit der Falte in zwei Durchgaengen neu runden (_unfold; die
    Kanten ihrer Schnittflaechen bleiben scharf) und wieder mit den anderen vereinigen. Liefert die vereinigten Koerper der Versuche."""
    N = _load()
    ax, cuts = sp['ax'], sp['cuts']
    bounds = [-1e18] + list(cuts) + [1e18]
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)

    def skip(e):
        return _on_cut(_curve_pts(N, e[0], (0.1, 0.5, 0.9)), ax, cuts)
    for i, (sl, seds, srad) in enumerate(sp['parts']):
        mine = P[(P[:, ax] >= bounds[i]) & (P[:, ax] <= bounds[i + 1])]
        if not len(mine) or not seds:
            continue
        _progress(None, 'Ecke wird nachgebessert (Streifen als Freiform)')
        st = _strip_nurbs(sp, i, mine)                      # 1. nur ein Streifen um die Falte als Freiform, der Rest exakt
        if st is not None:
            sparts, sres, allc = st
            results = list(sp['results'][:i]) + sres + list(sp['results'][i + 1:])
            fused = _fuse_parts(results)
            if fused is not None:
                _SPLITS[id(fused)] = dict(sp, res=fused, results=results, cuts=allc,
                                          parts=list(sp['parts'][:i]) + sparts + list(sp['parts'][i + 1:]))
                yield fused
        _progress(None, 'Ecke wird nachgebessert (Scheibe %d als Freiform)' % (i + 1))
        alt = _slab_nurbs(sl, seds, srad, ax, cuts)         # 2. die ganze Scheibe als Freiform
        if alt is not None:
            results = list(sp['results'])
            results[i] = alt
            fused = _fuse_parts(results)
            if fused is not None:
                _SPLITS[id(fused)] = dict(sp, res=fused, results=results)
                yield fused
        gen = _unfold(sl, seds, srad, mine, skip)           # 3. zwei Durchgaenge (wie am ganzen Koerper, seit 0.119.0)
        while True:
            _NOSPLIT[0] += 1                                # die Scheibe selbst nicht noch einmal teilen
            try:
                alt = next(gen, None)
            finally:
                _NOSPLIT[0] -= 1
            if alt is None:
                break
            results = list(sp['results'])
            results[i] = alt
            fused = _fuse_parts(results)
            if fused is None:
                continue
            _SPLITS[id(fused)] = dict(sp, res=fused, results=results)
            yield fused


# ---------------------------------------------------------------- zweiter Weg im Nebenprozess (seit 0.120.0)
# OpenCascade rechnet Ecken, an denen sich vier und mehr Kanten treffen, je nach Zusammenhang verschieden: am Korb mit Waben war die
# Ecke hinten links oben in JEDER Scheibe gefaltet (auch mit anderer Reihenfolge, anderen Radien, 1788 von 1792 Kanten), am ganzen
# Koerper glatt. Grosse Koerper mit solchen Ecken werden darum am Stueck in einem zweiten Prozess mitgerechnet; ist das Ergebnis der
# Scheiben faltenfrei, wird er beendet, sonst gilt sein Ergebnis (die Kerne des Rechners sind frei - es kostet keine Wartezeit).
_SIDE = [None]             # laufender Nebenprozess: dict(proc, tmp, fin, fout, t0)
_PENDING = [None]          # zweiter Weg, der nach dem Auftrag weiterrechnet: dict(side, key). War die schnelle Nachbesserung bei
                           # dieser Feinheit sauber, rechnet er im Hintergrund zu Ende; kommt derselbe Koerper wieder (z. B. Wechsel
                           # auf Fein), ersetzt sein Ergebnis den Koerper im Zwischenspeicher (der Freiform-Streifen hatte bei Fein
                           # am Korb eine haarfeine Naht, am Stueck gerundet nicht)
_CUR_KEY = [None]          # Schluessel des laufenden Auftrags im Zwischenspeicher (_round_cached)
_SIDE_EXIT = [False]       # _pending_stop schon fuer das Programmende angemeldet?
_LAST_RES = [None]         # zuletzt fertig gerundeter Koerper eines Auftrags (der Nebenprozess schreibt ihn fuer den Zwischenspeicher)
SIDE_ON = True


def _fold_prone(shape, ed):
    """Gibt es Ecken mit vier und mehr scharfen Kanten, vor- und einspringend gemischt?"""
    vert, _ev = _corner_graph(shape, ed)
    return any(len(ks) >= 4 and len({bool(ed[k][4]) for k in ks}) > 1 for ks in vert)


def _side_start(spec):
    """Die Rundung am Stueck (ohne Scheiben) in einem zweiten Prozess starten."""
    import json
    import subprocess
    import time
    from . import tmpdir
    _side_stop()
    tmp = None
    try:
        tmp = tmpdir.neu('hc_side_')                        # (liegt im Ordner des Auftrags: Wird der abgebrochen, verschwindet beides)
        fin, fout = os.path.join(tmp, 'in.json'), os.path.join(tmp, 'out.npz')
        with open(fin, 'w', encoding='utf-8') as f:
            json.dump(dict(spec, nosplit=True, side=True, skip=[]), f, default=_json_plain)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if getattr(sys, 'frozen', False):
            cmd = [sys.executable, '--hc-worker', 'brep', fin, fout]
        else:
            cmd = [sys.executable, os.path.join(root, 'honeycad.py'), '--hc-worker', 'brep', fin, fout]
        kw = {}
        if os.name == 'nt':
            kw['creationflags'] = 0x08000000                # kein Konsolenfenster
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        from . import worker
        worker.binde(proc)                                  # endet mit diesem Hilfsprozess (auch, wenn der abgebrochen wird)
        if not _SIDE_EXIT[0]:
            import atexit
            atexit.register(_pending_stop)
            _SIDE_EXIT[0] = True
        _SIDE[0] = dict(proc=proc, tmp=tmp, fin=fin, fout=fout, t0=time.perf_counter())
    except Exception:  # noqa
        _SIDE[0] = None
        tmpdir.weg(tmp)


def _pending_stop():
    """Beim Beenden des Hilfsprozesses: weiterrechnenden zweiten Weg beenden und seinen Ordner entfernen."""
    pend = _PENDING[0]
    _PENDING[0] = None
    if pend is not None:
        _side_stop(pend['side'])
    _side_stop()


def _side_wait(limit=240.0, sd=None):
    """Auf das Ergebnis des zweiten Wegs warten. -> (Dreiecke, info, gerundeter Koerper oder None) oder None."""
    import json
    import time
    sd = _SIDE[0] if sd is None else sd
    if sd is None:
        return None
    t_end = time.perf_counter() + float(limit)
    done = sd['fout'] + '.done'
    while not os.path.exists(done):
        if sd['proc'].poll() is not None and not os.path.exists(done):
            return None
        if time.perf_counter() > t_end:
            return None
        _progress(None, 'Ecke wird am ganzen Körper gerechnet (%d s)' % int(time.perf_counter() - sd['t0']))
        time.sleep(0.25)
    try:
        d = _npz(sd['fout'])
        info = json.loads(str(d['info']))
        if not bool(d['ok']):
            return None
        res = None
        bp = sd['fout'] + '.brep'
        if os.path.exists(bp):
            N = _load()
            from OCP.TopoDS import TopoDS_Shape
            res = TopoDS_Shape()
            if not N.BRepTools.Read_s(res, bp, N.BRep_Builder()):
                res = None
        return np.asarray(d['tris'], dtype=np.float32), info, res
    except Exception:  # noqa
        return None


def _npz(path, **kw):
    """npz-Datei lesen und SOFORT schließen (0.143.0): np.load hält sie sonst offen, unter Windows scheitert dann das Löschen
    still und die Temp-Ordner der Hilfsprozesse bleiben liegen (beim Nutzer über 17 000 Ordner, 3,8 GB)."""
    from . import worker
    with worker.geduldig(np.load, path, **kw) as z:
        return {k: z[k] for k in z.files}


def _side_stop(sd=None):
    if sd is None:
        sd = _SIDE[0]
        _SIDE[0] = None
    if sd is None:
        return
    try:
        if sd['proc'].poll() is None:
            sd['proc'].kill()
            sd['proc'].wait(5)
    except Exception:  # noqa
        pass
    from . import tmpdir
    tmpdir.weg(sd['tmp'])


def _kinks45(T, deg=45.0):
    """Anzahl der Dreieckskanten, an denen die beiden Nachbardreiecke staerker als deg knicken. Eine Rundung knickt je Streifen nur
    um 90 / Schritte Grad; am Korb mit Waben: am Stueck gerundet 0 (groesster Knick 29 Grad bei Grob, 28 bei Fein)."""
    P = np.round(np.asarray(T, dtype=np.float64).reshape(-1, 3), 5)
    if not len(P):
        return 0
    U, inv = np.unique(P, axis=0, return_inverse=True)
    F = inv.reshape(-1, 3)
    n = np.cross(U[F[:, 1]] - U[F[:, 0]], U[F[:, 2]] - U[F[:, 0]])
    nn = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-18)
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    tri = np.concatenate([np.arange(len(F))] * 3)
    key = np.minimum(E[:, 0], E[:, 1]).astype(np.int64) * len(U) + np.maximum(E[:, 0], E[:, 1])
    o = np.argsort(key, kind='stable')
    ks, ts = key[o], tri[o]
    same = ks[1:] == ks[:-1]
    c = (nn[ts[:-1][same]] * nn[ts[1:][same]]).sum(1)
    return int((c < math.cos(math.radians(deg))).sum())


def _unfold_job(res, T, steps, info):
    """Nach dem Vernetzen: hat die eigene Vernetzung gefaltete Flaechen gemeldet (breptess.LAST['folds']), wird die Rundung an
    diesen Ecken nachgebessert - in Scheiben gerundet nur die betroffene Scheibe (_unfold_split), sonst in zwei Durchgaengen
    (_unfold) - und das sauberste Ergebnis genommen (erst wenige Falten, dann wenige Knicke ueber 45 Grad). Laeuft der zweite Weg
    mit (_side_start), zaehlt sein Ergebnis mit: ist die schnelle Nachbesserung faltenfrei und ohne Knick, wird er beendet, sonst
    wird auf ihn gewartet. info['folds'] = Stellen, die gefaltet bleiben (0 = alles sauber), info['unfolded'] = nachgebessert.
    -> (Dreiecke, Koerper)"""
    from . import breptess
    folds = list(breptess.LAST.get('folds') or ())
    if not folds:
        info['folds'] = 0
        return T, res
    spots = _fold_spots(folds)
    info['folds'] = len(spots)
    side = _SIDE[0] is not None
    sp = _SPLITS.get(id(res))
    if sp is not None and sp['res'] is res:                 # in Scheiben gerundet: nur die betroffene Scheibe nachbessern
        gen = _unfold_split(sp, folds)
    else:
        src = _RAD.get(id(res))
        if src is None or src[0] is not res:
            gen = iter(())
        else:
            _r, esh, eds, rad = src
            gen = _unfold(esh, eds, rad, folds)
    best = [(len(spots), 10 ** 9, T, res)]                  # (Falten, Knicke ueber 45 Grad, Netz, Koerper)
    _PROG.update(lo=0.90, hi=0.98)

    def repairs(first_clean):
        for k, res2 in enumerate(gen):
            _progress(None, 'Ecke wird nachgebessert (Versuch %d)' % (k + 1))
            T2 = mesh_round(res2, steps)
            if T2 is None:
                continue
            n2 = len(_fold_spots(breptess.LAST.get('folds') or ()))
            cand = (n2, _kinks45(T2) if n2 == 0 else 10 ** 9, T2, res2)
            if cand[:2] < best[0][:2]:
                best[0] = cand
            if best[0][0] == 0 and (best[0][1] == 0 or first_clean):
                break

    def from_side():
        got = _side_wait()
        _side_stop()
        if got is not None and int(got[1].get('folds', 1) or 0) == 0:
            T3, inf3, res3 = got
            k3 = _kinks45(T3)
            if (0, k3) < best[0][:2]:
                for k_ in ('rmin', 'caps', 'cap_min', 'full', 'limited', 'sharp', 'tries'):
                    if k_ in inf3:
                        info[k_] = inf3[k_]
                info['whole'] = True
                best[0] = (0, k3, T3, res3 if res3 is not None else res)

    if side and int(steps) > 4:
        # feiner als Grob: der Freiform-Streifen zeigt dort eine haarfeine Naht (Korb: 3 Knicke um 49 Grad bei Fein) - gleich das
        # Ergebnis am Stueck nehmen; nur wenn es nicht sauber ist, selbst nachbessern
        from_side()
        if best[0][:2] != (0, 0):
            repairs(False)
    elif side:
        repairs(True)
        if best[0][:2] == (0, 0):                           # schnelle Nachbesserung bei Grob sauber: sofort nehmen; der zweite Weg
            _PENDING[0] = dict(side=_SIDE[0], key=_CUR_KEY[0])     # rechnet weiter (fuer feinere Netze, _take_pending)
            _SIDE[0] = None
        else:
            from_side()
    else:
        repairs(False)
    best = best[0]
    if best[2] is not T:
        info['unfolded'] = len(spots) - best[0]
        info['folds'] = best[0]
    return best[2], best[3]


_ROUNDED = []              # [(Schluessel, gerundeter Koerper, scharfer Koerper, info)] - die zuletzt gerundeten Koerper
ROUNDED_KEEP = 2           # so viele bleiben im Hilfsprozess: wer nur die Feinheit wechselt, wartet nur noch auf das Netz


def _cache_key(spec_children, r, art):
    import json
    try:
        return (json.dumps(spec_children, sort_keys=True, default=str), round(float(r), 9), art)
    except Exception:  # noqa
        return None


def _take_pending(spec):
    """Vor einem Auftrag: rechnet noch ein zweiter Weg vom letzten Auftrag? Gleicher Koerper -> sein Ergebnis abwarten und in den
    Zwischenspeicher nehmen (dann vernetzt dieser Auftrag den am Stueck gerundeten Koerper); anderer Auftrag -> beenden."""
    pend = _PENDING[0]
    _PENDING[0] = None
    if pend is None:
        return
    key = None
    if spec.get('mode') not in ('select', 'hlr') and spec.get('children') is not None:
        key = _cache_key(spec['children'], spec.get('r', 0.0), kind_of(int(spec.get('steps', 8))))
    if key is None or key != pend['key']:
        _side_stop(pend['side'])
        return
    got = _side_wait(sd=pend['side'])
    _side_stop(pend['side'])
    if got is None or got[2] is None or int(got[1].get('folds', 1) or 0) != 0:
        return
    for i, (k, res, sh, info) in enumerate(_ROUNDED):
        if k == key:
            inf = dict(info)
            for k_ in ('rmin', 'caps', 'cap_min', 'full', 'limited', 'sharp', 'tries'):
                if k_ in got[1]:
                    inf[k_] = got[1][k_]
            inf.update(whole=True, folds=0)
            _ROUNDED[i] = (k, got[2], sh, inf)
            break


def _round_cached(spec_children, children, r, art):
    """round_members mit Gedaechtnis (seit 0.120.0): gleiche Teile, gleicher Radius, gleiche Art -> der schon gerundete Koerper
    (Grob <-> Fein vernetzt nur neu; am Korb mit Waben spart das rund 20 s). -> (Koerper, scharfer Koerper, info)."""
    key = _cache_key(spec_children, r, art)
    _CUR_KEY[0] = key
    if key is not None:
        for k, res, sh, info in _ROUNDED:
            if k == key:
                out = dict(info)
                out['cached'] = True
                return res, sh, out
    res, sh, info = round_members(children, r, art=art)
    if res is not None and key is not None:
        _ROUNDED.insert(0, (key, res, sh, dict(info)))
        del _ROUNDED[ROUNDED_KEEP:]
    return res, sh, info


def job(spec):
    """Kern des Auftrags (im Hilfsprozess): spec = dict(children=[...], r, steps) -> dict(ok, tris, info);
    mit spec['mode'] == 'select' nur gewaehlte Kanten (job_select), 'hlr' Linien der technischen Zeichnung (job_hlr).
    Die Zwischenspeicher eines Auftrags (Werkzeuge, Kanten, Grenzen, Kantenzuege) werden danach geleert; nur die gerundeten
    Koerper bleiben (_ROUNDED, fuer den Wechsel der Feinheit)."""
    for c in (_FIL, _SHARP, _GRAPH, _LIMITS, _SLABS, _SLAB_RES):
        c.clear()
    _LAST_RES[0] = None
    _take_pending(spec)
    nosplit = bool(spec.get('nosplit'))
    if nosplit:
        _NOSPLIT[0] += 1
    try:
        return _job(spec)
    finally:
        if nosplit:
            _NOSPLIT[0] -= 1
        _SHAPE_HOOK[0] = None
        _side_stop()
        for c in (_FIL, _SHARP, _GRAPH, _LIMITS, _SLABS, _SLAB_RES):
            c.clear()


def _job(spec):
    if spec.get('mode') == 'select':                        # selektiv: braucht die Flaechen je Kante (Fase / Rundung) - nicht teilen
        _NOSPLIT[0] += 1
        try:
            return job_select(spec)
        finally:
            _NOSPLIT[0] -= 1
    if spec.get('mode') == 'hlr':
        return job_hlr(spec)
    _PROG.update(frac=0.0, lo=0.12, hi=0.62)
    _progress(0.02, 'Form wird aufgebaut')
    children = [_lite(d) for d in spec['children']]
    r, steps = float(spec['r']), int(spec.get('steps', 8))
    if SIDE_ON and not spec.get('side') and kind_of(steps) == 'r':
        def hook(sh, _spec=spec):                           # grosser Koerper mit Viererecken: am Stueck mitrechnen lassen
            _SHAPE_HOOK[0] = None
            ed = sharp_edges(sh)
            if _split_wanted(len(ed)) and _fold_prone(sh, ed):
                _side_start(_spec)
        _SHAPE_HOOK[0] = hook
    res, _sh, info = _round_cached(spec['children'], children, r, kind_of(steps))     # Schritte 0 = Fase
    if res is None:
        info.setdefault('why', 'Rundung nicht moeglich')
        return dict(ok=False, info=info)
    _progress(0.64, 'Netz wird erzeugt', 0.64, 0.90)
    T = mesh_round(res, steps, new_faces(res) if info.get('chord') else None)
    if T is not None and not info.get('chord') and kind_of(steps) == 'r':
        res0 = res
        T, res = _unfold_job(res, T, steps, info)              # Falten an Ecken mit vier Kanten (seit 0.119.0)
        if res is not res0:                                 # nachgebessert: so bleibt er auch fuer den Wechsel der Feinheit
            for k_, (key_, r_, sh_, inf_) in enumerate(_ROUNDED):
                if r_ is res0:
                    _ROUNDED[k_] = (key_, res, sh_, dict(inf_, unfolded=info.get('unfolded', 0), folds=info.get('folds', 0)))
    if T is None and info.get('chord'):                     # die Sehne liess sich nicht vernetzen: echte Fase mit kleinerem Abstand
        with kind('c'):
            res, sh2, info2 = _round_members(children, r)
        if res is not None:
            info = dict(info2, chamfer=True, chord=False)
            T = mesh_round(res, steps)
    if T is None:
        info['why'] = 'Netz nicht geschlossen'
        return dict(ok=False, info=info)
    info['strips'] = strips(steps)
    _LAST_RES[0] = res
    return dict(ok=True, tris=T, info=info)


def _plain_info(info):
    out = {}
    for k, v in info.items():
        if isinstance(v, (bool, int, float, str)):
            out[k] = v
        elif isinstance(v, np.integer):
            out[k] = int(v)
        elif isinstance(v, np.floating):
            out[k] = float(v)
        elif isinstance(v, (list, tuple)) and v and all(isinstance(q, (int, float, np.integer, np.floating)) for q in v):
            out[k] = [float(q) for q in v]                 # z. B. die Huelle des HLR-Auftrags
    return out


def _cli(fin, fout):
    """Hilfsprozess: Auftrag lesen, runden, Ergebnis schreiben. fin = JSON (spec + skip), fout = .npz; daneben fout + '.log'
    (Protokoll der Versuche) und am Ende fout + '.done'."""
    import json
    global IN_WORKER, _try_fillet
    IN_WORKER = True
    with open(fin, 'r', encoding='utf-8') as f:
        spec = json.load(f)
    _SKIP.clear()
    _SKIP.update(int(k) for k in spec.get('skip', ()))
    _COUNT[0] = 0
    _LOG[0] = open(fout + '.log', 'w', encoding='utf-8')
    if not getattr(_try_fillet, '_guard', False):
        _try_fillet = _guarded(_try_fillet)
        _try_fillet._guard = True
    try:
        out = job(spec)
    except Exception as ex:  # noqa
        out = dict(ok=False, info=dict(why='Rechnung: %r' % (ex,)))
    if spec.get('side') and out.get('ok') and _LAST_RES[0] is not None:     # zweiter Weg: den Koerper fuer den Zwischenspeicher
        try:
            _load().BRepTools.Write_s(_LAST_RES[0], fout + '.brep')
        except Exception:  # noqa
            pass
    _LOG[0].close()
    _LOG[0] = None
    if out['ok']:
        prec = np.float64 if spec.get('mode') == 'hlr' else np.float32     # Linien der Zeichnung: volle Genauigkeit
        mehr = {k: out[k] for k in ('ref', 'kant') if out.get(k) is not None}
        np.savez(fout, ok=True, tris=np.asarray(out['tris'], dtype=prec), info=json.dumps(_plain_info(out['info'])), **mehr)
    else:
        np.savez(fout, ok=False, info=json.dumps(_plain_info(out['info'])))
    with open(fout + '.done', 'w') as f:
        f.write('1')


def serve():
    """Dauer-Hilfsprozess: liest je Zeile einen Auftrag 'Eingabe<TAB>Ausgabe' von der Standardeingabe, bis sie endet (das
    Programm wurde beendet). So faellt das Laden der Bibliothek (rund 0,7 s) nur beim ersten Runden an."""
    _load()
    TAB = chr(9)
    for line in sys.stdin:
        line = line.strip()
        a = line.split(TAB)
        if len(a) != 2:
            if line == 'quit':
                break
            continue
        _cli(a[0], a[1])
    return 0


class _Server:
    """Der laufende Dauer-Hilfsprozess (einer je Programm); stuerzt er ab oder haengt er, wird er beendet und beim naechsten
    Auftrag neu gestartet."""
    proc = None
    tmp = None                                              # was der Hilfsprozess selbst anlegt (seit 0.186.4)

    @classmethod
    def start(cls):
        import subprocess
        from . import tmpdir
        if cls.proc is not None and cls.proc.poll() is None:
            return True
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if getattr(sys, 'frozen', False):
            cmd = [sys.executable, '--hc-worker', 'brepd', '-', '-']
        else:
            cmd = [sys.executable, os.path.join(root, 'honeycad.py'), '--hc-worker', 'brepd', '-', '-']
        kw = {}
        if os.name == 'nt':
            kw['creationflags'] = 0x08000000                # kein Konsolenfenster
        tmpdir.weg(cls.tmp)
        cls.tmp = None
        try:
            cls.tmp = tmpdir.neu('hc_dauer_')
            cls.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        env=dict(os.environ, HC_TEMP_LAUF=cls.tmp), **kw)
            from . import worker
            worker.binde(cls.proc)
        except Exception:  # noqa
            cls.proc = None
            return False
        import atexit
        atexit.register(cls.stop)
        return True

    @classmethod
    def stop(cls):
        p, cls.proc = cls.proc, None
        if p is not None:
            try:
                p.stdin.close()
            except Exception:  # noqa
                pass
            try:
                p.kill()
            except Exception:  # noqa
                pass
        if cls.tmp:
            from . import tmpdir
            t, cls.tmp = cls.tmp, None
            tmpdir.weg(t)

    @classmethod
    def run(cls, fin, fout, timeout, neben=None):
        """-> 'ok' (Ergebnis liegt in fout), 'crash', 'timeout', 'cancel' (Nutzer hat abgebrochen) oder 'nostart'.
        neben: dauert es laenger als NEBEN_NACH, wird einmal neben() gerufen (ein anderer Weg); hat er Erfolg: 'neben'.
        Waehrend des Wartens: Fortschritt aus dem Protokoll lesen und anzeigen (hc.busy, seit 0.119.0)."""
        import time
        from . import busy
        if not cls.start():
            return 'nostart'
        try:
            cls.proc.stdin.write((fin + chr(9) + fout + chr(10)).encode('utf-8'))
            cls.proc.stdin.flush()
        except Exception:  # noqa
            cls.stop()
            return 'crash'
        t_end = time.perf_counter() + float(timeout)
        t_neb = time.perf_counter() + NEBEN_NACH
        done = fout + '.done'
        log = fout + '.log'
        pos, t_read = 0, 0.0
        while True:
            if os.path.exists(done):
                return 'ok'
            if cls.proc.poll() is not None:
                cls.proc = None
                return 'ok' if os.path.exists(done) else 'crash'
            if time.perf_counter() > t_end:
                cls.stop()
                return 'timeout'
            if neben is not None and time.perf_counter() > t_neb:
                f_, neben = neben, None
                if f_():
                    if not os.path.exists(done):
                        cls.stop()                          # die Rechnung wird nicht mehr gebraucht
                        cls.start()                         # ... der naechste Auftrag soll nicht auf den Start warten
                    return 'neben'
            if busy.active():
                now = time.perf_counter()
                frac = text = None
                if now - t_read > 0.15:                     # neue Zeilen des Protokolls: letzter Fortschritt
                    t_read = now
                    try:
                        with open(log, 'rb') as f:
                            f.seek(pos)
                            chunk = f.read()
                        cut = chunk.rfind(b'\n')
                        if cut >= 0:
                            pos += cut + 1
                            for line in chunk[:cut].decode('utf-8', 'replace').splitlines():
                                a = line.split(' ', 2)
                                if len(a) == 3 and a[0] == 'p':
                                    frac, text = float(a[1]), a[2]
                    except (OSError, ValueError):
                        pass
                if busy.tick(frac, text):
                    cls.stop()                              # die laufende Rechnung laesst sich nur so anhalten
                    return 'cancel'
                time.sleep(0.01)
            else:
                time.sleep(0.004)


def warm():
    """Dauer-Hilfsprozess schon starten (z. B. beim Oeffnen des Eigenschaften-Felds), damit das erste Runden nicht wartet."""
    if available() and not IN_PROCESS and not IN_WORKER:
        _Server.start()


def _json_plain(v):
    """numpy-Zahlen und -Felder fuer JSON."""
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return float(v)
    if isinstance(v, np.ndarray):
        return v.tolist()
    return str(v)


def _run(spec, timeout=None, neben=None):
    """Auftrag ausfuehren - im Dauer-Hilfsprozess mit Zeitgrenze und Absturzschutz (oder gleich hier, wenn IN_PROCESS).
    -> (Dreiecke (n,3,3) float64, info) oder (None, info); info['why'] nennt den Grund."""
    import json
    import time
    from . import tmpdir
    if IN_PROCESS or IN_WORKER:
        out = job(spec)
        if out['ok']:
            out['info'].update({k: out[k] for k in ('ref', 'kant') if out.get(k) is not None})
        return (np.asarray(out['tris'], dtype=np.float64), out['info']) if out['ok'] else (None, out['info'])
    timeout = float(timeout or TIMEOUT)
    tmp = tmpdir.neu('hc_brep_')
    fin, fout = os.path.join(tmp, 'in.json'), os.path.join(tmp, 'out.npz')
    skip = []
    t_end = time.perf_counter() + timeout
    try:
        for _run_ in range(RESTARTS + 1):
            spec['skip'] = skip
            with open(fin, 'w', encoding='utf-8') as f:
                json.dump(spec, f, default=_json_plain)
            for p in (fout, fout + '.log', fout + '.done'):
                if os.path.exists(p):
                    os.remove(p)
            left = t_end - time.perf_counter()
            if left <= 0.5:
                return None, dict(why='Zeitueberschreitung', timeout=True)
            st = _Server.run(fin, fout, left, neben)
            if st == 'neben':
                return None, dict(why='anderer Weg war schneller', neben=True)
            if st == 'cancel':
                from . import busy
                raise busy.Cancelled()
            if st == 'timeout':
                return None, dict(why='Zeitueberschreitung', timeout=True)
            if st == 'nostart':
                return None, dict(why='Hilfsprozess nicht startbar', worker=True)
            if st == 'ok' and os.path.exists(fout):
                d = _npz(fout)
                info = json.loads(str(d['info']))
                info['restarts'] = len(skip)
                if not bool(d['ok']):
                    return None, info
                info.update({k: d[k] for k in ('ref', 'kant') if k in d})
                return np.asarray(d['tris'], dtype=np.float64), info
            # kein Ergebnis: abgestuerzt - welcher Versuch lief gerade?
            last = None
            try:
                with open(fout + '.log', 'r', encoding='utf-8') as f:
                    for line in f:
                        a = line.split()
                        if len(a) == 2 and a[0] == 's':
                            last = int(a[1])
                        elif len(a) == 2 and a[0] == 'e' and last == int(a[1]):
                            last = None
            except Exception:  # noqa
                last = None
            if last is None or last in skip:
                return None, dict(why='Hilfsprozess ohne Ergebnis', worker=True)
            skip.append(last)
        return None, dict(why='Bibliothek stuerzt wiederholt ab', worker=True)
    finally:
        tmpdir.weg(tmp)                                     # (abgebrochen: der Hilfsprozess haelt sein Protokoll noch einen Moment fest)


def round_job(children, r, steps=8, timeout=None):
    """Zusammengefuegten Koerper (Kinder einer Gruppe) exakt rundum runden.
    -> (Dreiecke (n,3,3) im System der Kinder, info) oder (None, info); info['why'] nennt den Grund."""
    if not available():
        return None, dict(why='OpenCascade fehlt')
    if not all(can_shape(c) for c in children if not c.hidden):
        return None, dict(why='keine exakte Form')
    return _run(dict(children=[_spec(c) for c in children], r=float(r), steps=int(steps)), timeout or ROUND_TIMEOUT)


def select_job(obj, wants, steps=8, timeout=None, neben=None):
    """Nur gewaehlte Kanten eines Objekts (Grundform oder Gruppe daraus) exakt runden. wants = [(x0, y0, z0, x1, y1, z1, r), ...]
    in Weltkoordinaten (angeklickte Kantenstuecke des Netzes). -> (Dreiecke (n,3,3) Welt, info) oder (None, info).
    neben: anderer Weg, der nach NEBEN_NACH Sekunden versucht wird; hat er Erfolg: (None, info mit neben=True)."""
    if not available():
        return None, dict(why='OpenCascade fehlt')
    if not can_shape(obj):
        return None, dict(why='keine exakte Form')
    spec = dict(mode='select', obj=_spec(obj), want=[[float(v) for v in w] for w in wants], steps=int(steps))
    return _run(spec, timeout, neben)


NETZ_MAX = 12000                                            # Dreiecke, bis zu denen ein Netz als Koerper mit ebenen Flaechen versucht wird


def netz_job(T, wants, steps=8, timeout=None):
    """Wie select_job, aber fuer ein Netz ohne Bauplan (Welt, (n,3,3)): seine ebenen Flaechen werden zum Koerper (0.174.0). Loest Ecken, an
    denen verschiedene Radien oder vier und mehr Kanten zusammentreffen - der Ebenen-Weg kennt dort nur einen Teil der Faelle."""
    if not available():
        return None, dict(why='OpenCascade fehlt')
    if len(T) > NETZ_MAX:
        return None, dict(why='Netz zu gross')
    spec = dict(mode='select', netz=np.asarray(T, dtype=np.float64).tolist(), want=[[float(v) for v in w] for w in wants], steps=int(steps))
    return _run(spec, timeout)
