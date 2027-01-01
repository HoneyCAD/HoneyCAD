# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""3MF-Export (seit 0.135.0).

Nutzer (2026-12-12): "Nun möchte ich es ja exportieren und in bambu studio die teile einzeln dem filament zuordnen damit es in der
entsprechenden farbe gedruckt wird ... Hier wäre wohl "Export als 3MF..." unter "Datei" noch sehr wichtig hinzuzufügen."

Aufbau (Bauplan aus dem Quellcode von Bambu Studio 02.07.01.62, siehe WISSEN/3MF_Export.md):
- Jedes Teil wird ein Netz-Objekt mit Weltkoordinaten; je exportiertem Objekt gibt es EINE Baugruppe (<components>) und genau
  EIN <item>. So zeigt der Slicer ein Objekt mit einzeln wählbaren Teilen, die ihre Lage zueinander behalten (eigene <item>
  würde Bambu Studio jedes einzeln auf die Platte fallen lassen).
- Eine Gruppe wird in ihre (farbigen) Teile zerlegt. Objekte, die sich berühren oder überlappen (Hüllquader bis TOUCH mm),
  werden zusammen EIN Objekt - sonst fiele z. B. ein aufgesetzter Hut einzeln auf die Platte.
- Metadata/model_settings.config gibt Objekt- und Teilnamen und je Teil die Filamentnummer (extruder). Gleiche oder fast
  gleiche Farben (CIELAB-Abstand bis DE_SAME) teilen sich ein Filament.
- Mehrfarbige Körper (Farbe je Dreieck: farbig importierte Modelle, gerundete mehrfarbige Gruppen) sind EIN Teil, dessen
  Dreiecke bemalt sind (paint_color); dann stehen auch die Filamentfarben in der Datei (project_settings.config, seit 0.186.1).
- KEINE Farbdaten (kein basematerials/colorgroup): Bambu Studio 2.7/2.8 liest sie nicht bzw. bemalt mit colorgroup jede
  Fläche; ab 2.9.1 löschen Dateifarben alle extruder-Werte. Die Farben stellt der Nutzer in Bambu Studio ein - HoneyCAD zeigt
  nach dem Export, welches Filament welche Farbe und welche Teile hat.
- Application "HoneyCAD-<Version>": nicht "BambuStudio-" (sonst gilt die Datei als Bambu-Projekt) und nirgends "PrusaSlicer"
  (sonst nimmt Bambu den Prusa-Lader und macht aus den Teilen Einzelobjekte).
Ohne Tk, ohne fremde 3MF-Bibliothek: ZIP + XML werden hier geschrieben.
"""
import re
import zipfile
from xml.sax.saxutils import escape

import numpy as np

from . import bigmesh, busy, csg, meshio
from . import hollow as hw
from . import scene as sc

DE_SAME = 10.0          # Farben mit kleinerem CIELAB-Abstand teilen sich ein Filament (z. B. #000000 und #1a1818)
PAINT_MAX = 32          # so viele Rollen höchstens bei bemalten Modellen (Bambu Studio)
TOUCH = 0.05            # mm: Objekte, deren Hüllquader sich so nahe kommen, werden in Bambu Studio EIN Objekt
SKIN = 1e-3             # mm: so dünn ist keine Überschneidung zweier Teile, sie berühren sich nur
CRUMB = 1e-3            # mm³: auch kein so kleines Stück (ein Würfel von 0.1 mm)
GROSS = 20000           # Dreiecke: ab hier geht ein sauberes Netz ohne Umweg über manifold3d in die Datei
NS_CORE = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'
ZIP_TIME = (1980, 1, 1, 0, 0, 0)    # feste Zeit: gleicher Inhalt -> gleiche Datei

CONTENT_TYPES = HEAD + (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
    ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
    ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
    '</Types>\n')
RELS = HEAD + (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
    ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
    '</Relationships>\n')


class ExportError(Exception):
    pass


# ------------------------------------------------------------------ Teile sammeln
def _leaves(o, col=None):
    """Teile eines Objekts als (Objekt, Farbe, Körper oder None, einfarbig, Versatz, Löcher): eine Gruppe wird in ihre Teile zerlegt
    (verschachtelte Gruppen auch), alles andere bleibt ganz (ein zusammengefügter oder gerundeter Körper ist bewusst ein Körper). Eine umgefärbte
    Gruppe zeigt HoneyCAD einfarbig - dann bekommen alle ihre Teile diese Farbe (die äußerste Gruppe gilt, einfarbig = True).
    Löcher = je Gruppenebene die Liste der Loch-Objekte: ein Loch schneidet nur seine eigene Gruppe (seit 0.186.3, vorher das ganze
    Objekt - ein Rahmen mit Loch nahm das Motiv darin mit weg); eine Gruppe als Loch bleibt EIN Loch und wird nicht zerlegt."""
    if o.kind == 'group':
        col = col or o.recolor
        out = []
        parts = sc.split_parts(o, raw=True) or []         # (Lage wie in der Gruppe; Toleranz: _offset_leaves)
        for p in parts:
            if not p.hole:
                out.extend(_leaves(p, col))
        if out:
            from . import offset
            holes = [p for p in parts if p.hole and not p.hidden]
            if abs(offset.offs(o)) > 1e-12:
                out = _offset_leaves(o, out, offset.clean(o.params.get('offs')))
            elif holes:
                out = [q[:5] + (q[5] + (holes,),) for q in out]
            return out
    return [(o, col or o.color, None, col is not None, 0.0, ())]


def _hole_body(holes, where):
    """Loch-Objekte einer Gruppenebene -> ein Körper"""
    ms = []
    for h in holes:
        try:
            ms.append(hw.manifold_of(h))
        except hw.HollowError as ex:
            raise ExportError('„%s“ in „%s“: %s' % (h.name, where, ex))
    return _union(ms)


def _offset_leaves(g, leaves, d):
    """Gruppe mit Toleranz (hc.offset, Merkmal offs): ihre Teile so, dass sie zusammen genau den versetzten Koerper ergeben.
    Kleiner (d < 0): jedes Teil am versetzten Ganzen abgeschnitten - die Grenzen der Teile zueinander bleiben, es entsteht kein
    Spalt. Groesser: jedes Teil selbst versetzt und am Ganzen abgeschnitten (Ueberschneidungen loest collect wie immer). Die Loecher
    der Gruppe stecken schon im versetzten Ganzen (dort um d kleiner bzw. groesser), die ihrer Untergruppen schneiden vorher."""
    from . import offset
    O = hw.manifold_of(g)
    if isinstance(d, tuple):                              # je Achse verschieden: entlang der eigenen Achsen der Gruppe
        R = np.asarray(g.rot_mat(), dtype=np.float64)
        up = tuple(max(v, 0.0) for v in d)
        z = np.zeros((3, 1))

        def grow(M):
            return offset.offset_manifold(M.transform(np.hstack([R.T, z])), up).transform(np.hstack([R, z]))
    else:
        up = (max(d, 0.0),)

        def grow(M):
            return offset.offset_manifold(M, d)
    out, reach = [], max(abs(v) for v in (d if isinstance(d, tuple) else (d,)))
    for p, c, M, mono, far, holes in leaves:
        Mp = M if M is not None else hw.manifold_of(p)
        for h in holes:
            Mp = Mp - _hole_body(h, g.name)
        if any(up):
            Mp = grow(Mp)
        out.append((p, c, Mp ^ O, mono, far + reach, ()))
    return out


class _Netz:
    """Ein großes Teil, von dem nichts abzuziehen ist: Sein Netz ist sauber und geht so, wie es ist, in die Datei. Der Rechenkörper
    (manifold3d) entsteht erst, wenn ihn jemand braucht - bis 0.190.1 wurde er immer gebaut und gleich wieder ausgelesen, bei der
    Gothic-Lampe auf vier Kernen 1.6 s und 0.7 GB für nichts."""

    def __init__(self, V, T, paint, masse):
        self.V, self.T, self.paint, self.masse, self.fertig = V, T, paint, masse, None

    def volume(self):
        return self.masse.raum

    def is_empty(self):
        return False

    def bounding_box(self):
        return tuple(self.masse.unten) + tuple(self.masse.oben)

    def koerper(self):
        if self.fertig is None:
            try:
                self.fertig = hw.manifold_from_tris(self.V[self.T]) if self.paint is None else _bunt(self.V[self.T], self.paint)
            except hw.HollowError as ex:
                raise ExportError(str(ex))
        return self.fertig


def _echt(M):
    """Körper zum Rechnen"""
    return M.koerper() if isinstance(M, _Netz) else M


def _netz(o, c, mono):
    """Großes Objekt, dessen Netz sauber ist (jede Kante genau zwei Dreiecke) -> wie _part_colors mit _Netz als Körper, sonst None"""
    from . import biti
    if not hasattr(bigmesh.R, 'sauber') or not sc.big_field(o) or len(o.base_polys()) < GROSS:
        return None
    U, lage = meshio.unit(o)
    if U.dtype != np.float32:
        return None
    V, T = bigmesh.R.punkte(np.ascontiguousarray(U).reshape(-1, 3) + np.float32(0))       # -0.0 und 0.0 sind derselbe Ort
    weg = bigmesh.R.sauber(T, len(V))
    if weg is None:
        return None
    masse = biti.kern('netz_masse')(ecken=U, lage=lage)
    if not 1e-6 <= masse.raum < np.inf:                   # (auch NaN)
        return None
    T, paint = T.astype(np.int64), None
    fc = None if mono else sc.field_colors(o, len(U))
    if fc is not None:
        farben = [_hex(h) for h in fc[1]]
        da = sorted({farben[i] for i in np.nonzero(np.bincount(fc[0], minlength=len(farben)))[0].tolist()})
        if len(da) < 2:
            c = da[0]
        else:
            pal = [_hex(c)]
            pal += [h for h in da if h != pal[0]]
            paint = dict(pal=pal, id=None, A=None, ci=np.array([pal.index(h) if h in pal else 0 for h in farben], dtype=np.int64)[fc[0]], r=0.05)
    if len(weg):
        T = np.delete(T, weg, axis=0)
        if paint is not None:
            paint['ci'] = np.delete(paint['ci'], weg)
    return _Netz(V.astype(np.float64) @ lage[:, :3].T + lage[:, 3], T, paint, masse), c, paint


def _bunt(A, paint):
    """Dreiecke mit den Nummern paint['ci'] -> Körper, der sich die Nummern merkt"""
    M = csg.manifold_from_arrays(A, paint['ci'])
    if M is None:
        paint['A'] = A
        return hw.manifold_from_tris(A)
    paint['id'] = set(np.asarray(M.to_mesh().run_original_id).tolist())
    return M


def _part_colors(p, c, M0, mono, far=0.0):
    """Körper und Farben eines Teils -> (Körper, Farbe, Bemalung oder None). Bemalung (seit 0.186.1) nur bei mehreren Farben:
    dict(pal = Farben (Nummer 0 = Farbe des Teils, auch für Schnittflächen), id = Kennungen der eigenen Dreiecke im Körper oder None,
    A, ci = Dreiecke und Nummern der Quelle, r = Suchradius dazu). Die Nummer steckt als Eigenschaft in den Punkten des Körpers und
    überlebt so das Abziehen von Löchern und Nachbarteilen."""
    r = _netz(p, c, mono) if M0 is None else None
    if r is not None:
        return r
    A, cols = sc.world_tri_array(p)
    A = np.asarray(A, dtype=np.float64)
    if mono:
        cols = None
    if isinstance(cols, str):
        c, cols = cols, None
    if cols is not None:
        used = {h: _hex(h or c) for h in set(cols)}
        if len(set(used.values())) < 2:
            c, cols = next(iter(used.values()), c), None
    if cols is None:
        return (M0 if M0 is not None else hw.manifold_from_tris(A)), c, None
    pal = [_hex(c)]
    pal += sorted(set(used.values()) - set(pal))
    num = {h: pal.index(x) for h, x in used.items()}
    ci = np.fromiter((num[h] for h in cols), dtype=np.int64, count=len(cols))
    paint = dict(pal=pal, id=None, A=A, ci=ci, r=0.05)
    if M0 is not None:                                    # Gruppe mit Toleranz: die Flächen sind neu - Farbe des nächsten alten Dreiecks
        paint['r'] += 3.0 * far
        return M0, c, paint
    return _bunt(A, paint), c, paint


def _union(ms):
    import manifold3d as mf
    ms = [_echt(m) for m in ms if m is not None]
    if not ms:
        return None
    return ms[0] if len(ms) == 1 else mf.Manifold.batch_boolean(ms, mf.OpType.Add)


def _box(M):
    return np.asarray(M.bounding_box(), dtype=np.float64)


def _box_hit(a, b, tol=1e-6):
    return not (np.any(a[:3] > b[3:] + tol) or np.any(b[:3] > a[3:] + tol))


def _overlaps(a, b):
    """Überschneiden sich zwei Körper wirklich? Liegen sie nur Wand an Wand (die Farblagen eines Bildes), bleibt vom Runden der Zahlen eine
    hauchdünne Haut übrig. Sie abzuziehen änderte nichts Sichtbares, machte aber Splitter und kostete bis 0.190.1 bei 58 Farblagen 35 s."""
    p, q = _box(a), _box(b)
    e = np.minimum(p[3:], q[3:]) - np.maximum(p[:3], q[:3])
    if e.min() <= 0.0 or e.prod() <= CRUMB:               # schon der gemeinsame Quader ist nichts
        return False
    X = _echt(a) ^ _echt(b)
    v = X.volume()
    if v <= CRUMB or 2.0 * v >= SKIN * X.surface_area():
        return v > CRUMB
    from . import bigmesh                                 # viel Haut kann ein kleines echtes Stück verdecken: jedes Stück für sich
    m = X.to_mesh64()
    P = np.asarray(m.vert_properties)[:, :3]
    eins = np.arange(len(P))                              # an Farbgrenzen gibt es einen Punkt mehrfach
    eins[np.asarray(m.merge_from_vert, np.int64)] = np.asarray(m.merge_to_vert, np.int64)
    T = eins[np.asarray(m.tri_verts, np.int64)]
    n, lab = bigmesh.tri_comps(T, len(P))
    A, k = P[T], lab[T[:, 0]]
    N = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    V = np.bincount(k, np.einsum('ij,ij->i', A[:, 0] - A[0, 0], N), n) / 6.0
    return bool(np.any((V > CRUMB) & (2.0 * V >= SKIN * 0.5 * np.bincount(k, np.linalg.norm(N, axis=1), n))))


def _getrennt(o, summe):
    """Überschneiden sich die Teile einer Gruppe nirgends? Dann ist ihr Rauminhalt die Summe ihrer Teile, und vereinigt ist sie schon
    (sie steht ja in der Ansicht): ein Vergleich statt hunderter Paare"""
    from . import biti
    U, M = meshio.unit(o)
    return abs(summe - biti.kern('netz_masse')(ecken=U, lage=M).raum) <= 0.01 + 2e-7 * summe


def _hex(c):
    c = str(c or '').strip().lower()
    if re.fullmatch(r'#[0-9a-f]{3}', c):
        c = '#' + ''.join(ch * 2 for ch in c[1:])
    return c if re.fullmatch(r'#[0-9a-f]{6}', c) else '#808080'


def _clusters(obs, tol=TOUCH):
    """Objekte, deren Hüllquader sich berühren (auch über andere hinweg), zusammenfassen; Reihenfolge wie in der Szene"""
    root = list(range(len(obs)))

    def f(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    for i in range(len(obs)):
        for j in range(i + 1, len(obs)):
            if _box_hit(obs[i]['box'], obs[j]['box'], tol):
                root[f(j)] = f(i)
    out = {}
    for i, ob in enumerate(obs):
        out.setdefault(f(i), []).append(ob)
    return list(out.values())


def collect(objs, apply_holes=True, roh=False):
    """Objekte -> [dict(name, parts=[dict(name, color, M)])], je Eintrag ein Objekt in Bambu Studio. Löcher abgezogen (in der
    Gruppe immer, frei liegende nach apply_holes wie beim STL-Export); die Teile eines Objekts überschneiden sich nicht (ein
    späteres Teil verliert, was ein früheres schon belegt - die sichtbare Oberfläche bleibt dabei gleich). M = Körper von manifold3d;
    roh = große Teile, an denen nichts abzuziehen war, bleiben ein _Netz (nur zum Schreiben)."""
    objs = [o for o in objs if not o.hidden and o.kind != 'image']
    top_holes = [o for o in objs if o.hole]
    H_top = _union([hw.manifold_of(h) for h in top_holes]) if apply_holes and top_holes else None
    singles = []
    for o in objs:
        if o.hole:
            continue
        leaves = [q for q in _leaves(o) if not q[0].hidden]
        cuts = {}
        for q in leaves:
            for h in q[5]:
                if id(h) not in cuts:
                    cuts[id(h)] = _hole_body(h, o.name)
        parts, summe = [], 0.0
        for p, c, M0, mono, far, holes in leaves:
            try:
                M, c, paint = _part_colors(p, c, M0, mono, far)
            except hw.HollowError as ex:
                raise ExportError('„%s“ in „%s“: %s' % (p.name, o.name, ex))
            for h in holes:
                if _box_hit(_box(M), _box(cuts[id(h)])):
                    M = _echt(M) - cuts[id(h)]
            summe += M.volume()
            if H_top is not None and _box_hit(_box(M), _box(H_top)):
                M = _echt(M) - H_top
            if M.is_empty() or M.volume() < 1e-6:
                continue
            parts.append(dict(name=p.name or '', color=_hex(c), M=M, box=_box(M), slot=0 if paint else _slot(p, c), free=no_support(p),
                              paint=paint))
        if parts:
            B = np.array([p['box'] for p in parts])
            singles.append(dict(name=o.name or '', parts=parts, einzeln=len(parts) > 2 and _getrennt(o, summe), box=np.r_[B[:, :3].min(0), B[:, 3:].max(0)]))
    out = []
    for cl in _clusters(singles):
        kept = []
        for ob in cl:
            davor = len(kept)
            for p in ob['parts']:
                hit = [q['M'] for q in (kept[:davor] if ob['einzeln'] else kept) if _box_hit(q['box'], p['box']) and _overlaps(p['M'], q['M'])]
                if hit:
                    M = _echt(p['M']) - _union(hit)
                    if M.is_empty() or M.volume() < 1e-6:
                        continue
                    p = dict(p, M=M, box=_box(M))
                kept.append(p if roh else dict(p, M=_echt(p['M'])))
        if kept:
            names = [ob['name'] for ob in cl if ob['name']]
            name = ' + '.join(names)
            if len(name) > 100:
                name = name[:99] + '…'
            out.append(dict(name=name, parts=kept))
    if not out:
        raise ExportError('Nichts zu exportieren - kein sichtbarer Körper.')
    return out


def _lab(col):
    from .svggen import rgb_to_lab
    c = col.lstrip('#')
    return np.asarray(rgb_to_lab(tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))), dtype=np.float64)


FREE_SLOT = '#808080'    # Farbe eines Steckplatzes, den kein Teil belegt (Nummern bleiben trotzdem fest)


def _slot(p, col):
    """Feste Filamentnummer eines Teils (seit 0.138.0): params 'ams' = AMS-Steckplatz 1..32 (z. B. vom CYMK Mischer), gilt
    nur, solange das Teil die Farbe von damals hat ('ams_hex', CIELAB bis DE_SAME) - umgefaerbt zaehlt wieder die Farbe."""
    try:
        s = int((getattr(p, 'params', None) or {}).get('ams') or 0)
    except (TypeError, ValueError):
        return 0
    if not 1 <= s <= 32:
        return 0
    hx = p.params.get('ams_hex')
    if hx and float(np.linalg.norm(_lab(_hex(col)) - _lab(_hex(hx)))) > DE_SAME:
        return 0
    return s


def _tri_ids(M, paint):
    """Nummer der Farbe je Dreieck (Reihenfolge wie _mesh); Schnittflächen bekommen 0 = die Farbe des Teils"""
    if isinstance(M, _Netz):
        return paint['ci']
    m = M.to_mesh()
    T = np.asarray(m.tri_verts, dtype=np.int64).reshape(-1, 3)
    P = np.asarray(m.vert_properties, dtype=np.float64)
    n = len(paint['pal'])
    if paint['id'] is not None:
        ci = np.rint(P[T[:, 0], 3]).astype(np.int64) if P.shape[1] > 3 else np.zeros(len(T), dtype=np.int64)
        own = np.zeros(len(T), dtype=bool)
        at = np.asarray(m.run_index, dtype=np.int64) // 3
        for k, i in enumerate(np.asarray(m.run_original_id).tolist()):
            if i in paint['id']:
                own[at[k]:at[k + 1]] = True
        return np.where(own & (ci >= 0) & (ci < n), ci, 0)
    from . import offset
    if offset.KERN is None:                                  # ohne das Rust-Modul
        return np.zeros(len(T), dtype=np.int64)
    A = paint['A']
    keep = np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1) > 1e-12
    V0, T0 = A[keep].reshape(-1, 3), np.arange(3 * int(keep.sum()), dtype=np.int64).reshape(-1, 3)
    _d, near = offset.nearest(P[:, :3][T].mean(1), V0, T0, paint['r'])
    return np.where(near >= 0, paint['ci'][keep][np.maximum(near, 0)], 0)


def _paint_filaments(p, fil, labs, de_same):
    """Filamente für ein mehrfarbiges Teil: größte Fläche zuerst, ähnliche Farben teilen sich eines (höchstens PAINT_MAX, dann zählt
    die ähnlichste). Setzt p['nums'] = Filament je Dreieck und p['filament'] = das mit der meisten Fläche."""
    ci, pal = _tri_ids(p['M'], p['paint']), p['paint']['pal']
    V, T = _mesh(p['M'])
    ar = np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
    area = np.bincount(ci, weights=ar, minlength=len(pal))
    used = np.bincount(ci, minlength=len(pal)) > 0
    num = np.zeros(len(pal), dtype=np.int64)
    for j in np.argsort(-area, kind='stable').tolist():
        if not used[j]:
            continue
        L = _lab(pal[j])
        dist = [float(np.linalg.norm(L - l2)) if l2 is not None else 1e9 for l2 in labs]
        k = int(np.argmin(dist)) if dist else -1
        if k < 0 or (dist[k] > de_same and len(fil) < PAINT_MAX):
            fil.append(pal[j])
            labs.append(L)
            k = len(fil) - 1
        num[j] = k + 1
    p['nums'] = num[ci]
    p['filament'] = int(np.argmax(np.bincount(p['nums'], weights=ar)))


def assign_filaments(objects, de_same=DE_SAME):
    """Jedem Teil ein Filament (1, 2, ...) nach seiner Farbe, vergeben in der Reihenfolge des ersten Auftretens; fast gleiche
    Farben teilen sich eines. Teile mit festem Steckplatz (slot, seit 0.138.0) bekommen genau diese Nummer; die anderen
    teilen sich bei gleicher Farbe einen Steckplatz oder kommen hinten dazu. Mehrfarbige Teile (paint, seit 0.186.1) bekommen ihre
    Nummern je Dreieck (nums). -> Liste der Filamentfarben"""
    fil, labs = [], []
    slots = {}
    for ob in objects:
        for p in ob['parts']:
            s = p.get('slot') or 0
            if s and s not in slots:
                slots[s] = p['color']
    if slots:
        fil = [slots.get(k + 1, FREE_SLOT) for k in range(max(slots))]
        labs = [_lab(c) if (k + 1) in slots else None for k, c in enumerate(fil)]
    for ob in objects:
        for p in ob['parts']:
            if p.get('slot'):
                p['filament'] = int(p['slot'])
                continue
            if p.get('paint'):
                _paint_filaments(p, fil, labs, de_same)
                continue
            L = _lab(p['color'])
            k = next((i for i, l2 in enumerate(labs) if l2 is not None and float(np.linalg.norm(L - l2)) <= de_same), None)
            if k is None:
                fil.append(p['color'])
                labs.append(L)
                k = len(fil) - 1
            p['filament'] = k + 1
    return fil


# ------------------------------------------------------------------ Schreiben
def _mesh(M):
    """Indiziertes Netz (Eckpunkte, Dreiecke) wie manifold3d es liefert - NICHT nach gerundeter Lage verschweißen (Berührstellen
    sind absichtlich doppelte Punkte). Bei Zusatz-Eigenschaften die Nähte über die merge-Listen schließen."""
    if isinstance(M, _Netz):
        return M.V, M.T
    m = M.to_mesh()
    P = np.asarray(m.vert_properties, dtype=np.float64)
    T = np.asarray(m.tri_verts, dtype=np.int64).reshape(-1, 3)
    if P.ndim == 2 and P.shape[1] > 3:
        fr = np.asarray(m.merge_from_vert, dtype=np.int64)
        if len(fr):
            mp = np.arange(len(P))
            mp[fr] = np.asarray(m.merge_to_vert, dtype=np.int64)
            T = mp[T]
        used, T = bigmesh.compact(T, len(P))
        P = P[used]
    V = P.reshape(len(P), -1)[:, :3]
    if not np.all(np.isfinite(V)):
        raise ExportError('Ungültige Koordinaten (NaN) im Netz.')
    return V, T


def set_no_support(o, zones):
    """Stellen eines Objekts merken, an denen der Slicer keine Stützen setzen darf (Gesicht einer Figur): zones = [(Mitte, Richtung
    nach außen, Radius, Grenze[, oben])] in Welt-mm - alles im Umkreis, dessen Fläche in diese Richtung zeigt (Kosinus über der Grenze).
    oben: wo an der Figur oben ist - unter dem Kinn und an der Kehle bleiben Stützen dann erlaubt, sonst druckt der Drucker dort in die Luft.
    Gespeichert in Einheitskoordinaten: Verschieben, Drehen und Vergrößern nehmen die Stellen mit."""
    s = np.array([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
    R, pos = np.asarray(o.rot_mat(), dtype=np.float64), np.asarray(o.pos, dtype=np.float64)
    unit = lambda p: ['%.6g' % v for v in (R.T @ (np.asarray(p, dtype=np.float64) - pos)) / s]
    to = lambda c, d, r: unit(np.asarray(c, dtype=np.float64) + np.asarray(d, dtype=np.float64) * r)
    o.params['no_support'] = ';'.join(' '.join(sum([to(c, u, r) for u in up], unit(c) + to(c, f, r) + ['%.4g' % lim]))
                                      for c, f, r, lim, *up in zones)      # als Text: params müssen als Schlüssel für Zwischenspeicher taugen


def no_support(o):
    """Stützensperren eines Objekts (auch der Teile einer Gruppe) in Welt-mm: [(Mitte, Richtung, Radius, Grenze[, oben])]"""
    out = []
    for p in ([q[0] for q in _leaves(o)] if o.kind == 'group' else [o]):
        zones = (p.params or {}).get('no_support')
        if zones:
            s = np.array([p.size[i] * p.flip[i] for i in range(3)], dtype=np.float64)
            R, pos = np.asarray(p.rot_mat(), dtype=np.float64), np.asarray(p.pos, dtype=np.float64)
            for z in ([float(v) for v in q.split()] for q in zones.split(';')):
                c, e = R @ (np.array(z[:3]) * s) + pos, R @ (np.array(z[3:6]) * s) + pos
                r = float(np.linalg.norm(e - c))
                if r > 1e-6:
                    up = [R @ (np.array(z[7:10]) * s) + pos - c] if len(z) > 9 else []
                    out.append((c, (e - c) / r, r, float(z[6]), *(u / max(float(np.linalg.norm(u)), 1e-9) for u in up)))
    return out


def _shield(V, F, zones):
    """Welche Dreiecke liegen in einer Stützensperre? -> bool je Dreieck"""
    m = np.zeros(len(F), dtype=bool)
    if zones and len(F):
        A = V[F]
        P, N = A.mean(1), np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-30)
        for c, f, r, lim, *up in zones:
            k = (((P - c) ** 2).sum(1) < r * r) & (N @ f > lim)
            for u in up:                                          # unter dem Kinn sieht man eine Stütze nicht
                k &= ~(((P - c) @ u < -0.22 * r) & (N @ u < -0.45))
            m |= k
    return m


# Stützen-Bemalung wie paint_color: Bambu Studio liest paint_supports, 8 = hier keine Stütze (4 = hier immer)
NO_SUP = ' paint_supports="8"'


def _write_mesh(f, V, T, num, tags, zones=(), short=True):
    """Netz als XML in die Datei f, in Stücken. num = Nummer des Zusatzes in tags je Dreieck (oder None), zones: Stützensperren"""
    if zones:                                                     # zweite Hälfte der Zusätze: dasselbe mit Stützensperre
        num = (0 if num is None else num) + len(tags) * _shield(V, T, zones)
        tags = tags + [t + NO_SUP for t in tags]
    step = 1 << 18
    f.write(b'<mesh>\n<vertices>\n')
    for a in range(0, len(V), step):
        busy.check()
        f.write(meshio.verts_xml(V[a:a + step], short))
    f.write(b'</vertices>\n<triangles>\n')
    for a in range(0, len(T), step):
        busy.check()
        f.write(meshio.tris_xml(T[a:a + step], None if num is None else num[a:a + step], tags))
    f.write(b'</triangles>\n</mesh>')


def _part_xml(f, M, zones=(), nums=None, base=0):
    """Körper als XML in die Datei f; nums = Filament je Dreieck (mehrfarbiges Teil): alles außer base wird bemalt -> Dreiecke"""
    V, T = _mesh(M)
    n = 0 if nums is None else int(nums.max())
    _write_mesh(f, V, T, nums, [''] + ['' if k == base else ' paint_color="%s"' % paint_code(k) for k in range(1, n + 1)], zones)
    return len(T)


_BAD = str.maketrans({ch: '_' for ch in '<>:/|?*\\"'})


def _clean(s, fallback):
    """Name für die Datei: ohne Steuerzeichen, ohne Zeichen, die Bambu Studio in Namen ablehnen soll"""
    s = ''.join(ch for ch in str(s or '') if ch >= ' ').translate(_BAD).replace('PrusaSlicer', 'Prusa-Slicer').strip()
    return s or fallback


def _attr(s):
    return '"%s"' % escape(s, {'"': '&quot;'})


def _zinfo(name):
    zi = zipfile.ZipInfo(name, date_time=ZIP_TIME)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    return zi


# ------------------------------------------------------------------ gemischte Filamente (seit 0.151.0, CYMK Mischer fuer Modelle)
# Bambu Studio ab 2.9.2 uebernimmt aus einer 3MF-Datei, die NICHT von Bambu ist, Filamentfarben, Material und Mischungen, wenn sie als
# PROJEKT geoeffnet wird (Metadata/project_settings.config mit filament_colour, filament_type, mixed_filament_definitions; je Mischung
# "a,b,1,1,Anteil b,gNummern,wAnteile,m0"). Filament-Nummern: erst die Rollen, dann die Mischungen in dieser Reihenfolge. Die Dreiecke
# tragen ihre Nummer als Bemalung (paint_color). Am Quellcode nachgelesen und im Programm geprueft (2026-12-18).
def paint_code(n):
    """Bemalung eines ganzen Dreiecks mit Filament n (1-basiert) in der Schreibweise der Slicer"""
    if n < 3:
        return '%X' % (n << 2)
    k, s = n - 3, 'C'
    while k >= 15:
        s, k = 'F' + s, k - 15
    return '%X' % k + s


def mix_text(fils, mixes, colors, lh=None, paint=None):
    """Mischtabelle als Text fuer params['cymk_mix'] (params-Werte muessen hashbar sein). fils = [(hex, Material, Name)], mixes =
    [(Anteil je Rolle in %)], colors = Anzeigefarbe je Filament-Nummer (Rollen, dann Mischungen) - daran erkennt der Export die Nummer.
    paint (seit 0.152.0, Colorierer) = {Farbe des Netzes: Filament-Nummer}: das Objekt behaelt die gemalten Farben"""
    import json
    d = dict(v=1, f=[list(f) for f in fils], m=[list(m) for m in mixes], c=list(colors), h=lh)
    if paint:
        d['p'] = dict(paint)
    return json.dumps(d, separators=(',', ':'))


def find_mix(o):
    """Mischtabelle eines Objekts (auch in einer Gruppe) oder None"""
    import json
    t = (o.params or {}).get('cymk_mix')
    if t:
        try:
            return json.loads(t)
        except ValueError:
            return None
    for c in o.children or []:
        m = find_mix(c)
        if m is not None:
            return m
    return None


def is_painted(o):
    """Im Malmodus des Add-ons Colorierer bemalt (auch ein Teil einer Gruppe)? -> Farben je Dreieck werden als Bemalung exportiert"""
    return bool((o.params or {}).get('painted')) or any(is_painted(c) for c in o.children or [])


def _colored_meshes(objs, apply_holes=True):
    """Sichtbare Koerper als (Name, Dreiecke in Welt-mm, Farbe je Dreieck, Objekt oder None). Freie Loecher werden abgezogen (dann
    wird alles zusammen EIN Koerper - seit 0.152.0, vorher blieben sie bei bemalten Modellen unbeachtet)."""
    body = [o for o in objs if not o.hidden and o.kind != 'image']
    if apply_holes and any(o.hole for o in body) and any(not o.hole for o in body):
        r = sc.evaluate_arrays(body)
        if r is not None and not r[3]:
            A, ci, colors = r[0], r[1], r[2]
            names = [o.name for o in body if not o.hole and o.name]
            pal = [colors[i] for i in range(len(colors))]
            return [(' + '.join(names)[:100], np.asarray(A, dtype=np.float64).reshape(-1, 3, 3), [pal[i] for i in np.asarray(ci).tolist()], None)]
    out = []
    for o in body:
        if o.hole:
            continue
        A, cols = sc.world_tri_array(o)
        A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
        if len(A):
            out.append((o.name, A, [cols or o.color] * len(A) if isinstance(cols, str) or cols is None else cols, o))
    return out


def _free(o, objs):
    """Stützensperren zu einem Eintrag aus _colored_meshes (o None: alles zusammen ein Körper)"""
    return no_support(o) if o is not None else [z for q in objs if not q.hidden and not q.hole and q.kind != 'image' for z in no_support(q)]


def _painted_parts(objs, apply_holes=True):
    """Bemalte Objekte (Colorierer) ohne Mischtabelle: je Farbe eine Rolle -> (Tabelle, Teile) wie _mixed_parts. Mehr als PAINT_MAX
    Farben: die aehnlichsten werden zusammengelegt."""
    meshes = _colored_meshes(objs, apply_holes)
    if not meshes:
        raise ExportError('Nichts zu exportieren - kein sichtbarer Körper.')
    area, where = {}, {}
    for name, A, cols, o in meshes:
        ar = np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1) * 0.5
        num = {}
        ci = np.fromiter((num.setdefault(c, len(num)) for c in cols), dtype=np.int64, count=len(cols))
        sa = np.bincount(ci, weights=ar, minlength=len(num))
        for c, i in num.items():
            h = _hex(c or (o.color if o is not None else None))
            area[h] = area.get(h, 0.0) + float(sa[i])
            where.setdefault(h, [])
            if name and name not in where[h]:
                where[h].append(name)
    keep = sorted(area, key=lambda h: -area[h])
    to = {h: h for h in keep}
    if len(keep) > PAINT_MAX:
        L = {h: _lab(h) for h in keep}
        while len(keep) > PAINT_MAX:                              # die Farbe, die am wenigsten auffaellt, geht in ihre aehnlichste ueber
            M = np.array([L[h] for h in keep])
            D = np.sqrt(((M[:, None] - M[None]) ** 2).sum(2)) + np.eye(len(keep)) * 1e9
            w = np.sqrt(np.array([area[h] for h in keep]))
            i = int(np.argmin(D.min(1) * w))
            a, b = keep[i], keep[int(np.argmin(D[i]))]
            area[b] += area[a]
            for h, t in to.items():
                if t == a:
                    to[h] = b
            keep.pop(i)
    num = {h: i + 1 for i, h in enumerate(keep)}
    parts = []
    for name, A, cols, o in meshes:
        m = {c: num[to[_hex(c or (o.color if o is not None else None))]] for c in set(cols)}
        parts.append((name, A, np.fromiter((m[c] for c in cols), dtype=np.int64, count=len(cols)), _free(o, objs)))
    return dict(f=[(h, 'PLA', ', '.join(where[h]) or h) for h in keep], m=[], c=list(keep), h=None), parts


def _mixed_parts(objs, apply_holes=True):
    """Objekte mit Mischtabelle -> (Tabelle, [(Name, Dreiecke, Filament-Nummer je Dreieck)]); Dreiecke ohne Farbe der Tabelle bekommen
    die aehnlichste"""
    from .i18n import T
    tab, parts = None, []
    for o in objs:
        m = find_mix(o)
        if m is None:
            continue
        if tab is None:
            tab = dict(f=m['f'], m=list(m['m']), c=list(m['c']), h=m.get('h'))
        elif [f[0] for f in m['f']] != [f[0] for f in tab['f']]:
            raise ExportError(T('Die gewählten Modelle sind für verschiedene Rollen gemischt - bitte einzeln exportieren.'))
        else:                                                    # weitere Mischungen anhaengen
            n = len(tab['f'])
            for w, c in zip(m['m'], m['c'][n:]):
                if c not in tab['c']:
                    tab['m'].append(w)
                    tab['c'].append(c)
    num = {c: i + 1 for i, c in enumerate(tab['c'])}
    for o in objs:                                               # gemalte Farben (Colorierer): Zuordnung aus der Tabelle des Objekts
        m = find_mix(o) or {}
        for h, k in (m.get('p') or {}).items():
            if 1 <= int(k) <= len(m['c']) and m['c'][int(k) - 1] in num:
                num.setdefault(h, num[m['c'][int(k) - 1]])
    labs = np.array([_lab(c) for c in tab['c']])
    for name, A, cols, o in _colored_meshes(objs, apply_holes):
        for c in set(cols):
            if c not in num:
                h = _hex(c or (o.color if o is not None else None))
                num[c] = num[h] if h in num else int(np.argmin(((labs - np.array(_lab(h))) ** 2).sum(1))) + 1
        parts.append((name, A, np.fromiter((num[c] for c in cols), dtype=np.int64, count=len(cols)), _free(o, objs)))
    if not parts:
        raise ExportError('Nichts zu exportieren - kein sichtbarer Körper.')
    return tab, parts


def _painted_xml(f, A, nums, base, zones=()):
    """Netz mit Bemalung als XML in die Datei f (Dreiecke mit Filament base bleiben unbemalt; zones: Stützensperren) -> Dreiecke"""
    from .texcolor import weld_ids
    ids, nv = weld_ids(A)
    V = np.zeros((nv, 3))
    V[ids.ravel()] = A.reshape(-1, 3)
    ok = (ids[:, 0] != ids[:, 1]) & (ids[:, 1] != ids[:, 2]) & (ids[:, 0] != ids[:, 2])
    F, N = ids[ok], nums[ok]
    tag = [''] + [' paint_color="%s"' % paint_code(n) for n in range(1, int(N.max()) + 1)] if len(N) else ['']
    tag[min(base, len(tag) - 1)] = ''
    _write_mesh(f, V, F, N, tag, zones, short=False)
    return len(F)


def mix_rows(tab):
    """mixed_filament_definitions: je Mischung eine Zeile"""
    rows = []
    for w in tab['m']:
        ids = [i + 1 for i, v in enumerate(w) if v]
        sh = [int(v) for v in w if v]
        rows.append('%d,%d,1,1,%d,g%s,w%s,m0' % (ids[0], ids[1], round(100.0 * sh[1] / (sh[0] + sh[1])),
                                                 ''.join(map(str, ids)) if max(ids) < 10 else '/'.join(map(str, ids)),
                                                 '/'.join(map(str, sh))))
    return ';'.join(rows)


def _project_json(tab):
    """Metadata/project_settings.config: Farben, Material und Mischungen der Filamente (Bambu Studio ab 2.9.2)"""
    import json
    ps = dict(filament_colour=[f[0].upper() for f in tab['f']], filament_type=[f[1] for f in tab['f']])
    if tab['m']:
        ps['mixed_filament_definitions'] = mix_rows(tab)
    elif len(tab['f']) > 1:
        # Bambu Studio (2.9.2, Plater::apply_external_mixed_filaments) uebernimmt die Farben der Rollen aus fremden Dateien NUR,
        # wenn mindestens eine Mischung drinsteht - sonst zeigt es die zuletzt benutzten Filamente. Diese hier benutzt niemand.
        ps['mixed_filament_definitions'] = mix_rows(dict(m=[[50, 50] + [0] * (len(tab['f']) - 2)]))
    return json.dumps(ps, indent=1).encode('utf-8')


def export_mixed(path, tab, parts):
    """3MF mit Bemalung und Mischtabelle -> (Dreiecke, Übersicht wie export, dazu mixed=True). parts = [(Name, Dreiecke (Welt-mm),
    Filament-Nummer je Dreieck[, Stützensperren])], tab = dict(f=[(hex, Material, Name)], m=[Anteile in %], c=Anzeigefarben)"""
    from .version import VERSION
    from .i18n import T
    ntri, nid, items, cfg = 0, 0, [], []
    n0 = len(tab['f'])
    over = [dict(n=k + 1, color=f[0], parts=[f[2] if len(f) > 2 else T('Filament %d') % (k + 1)]) for k, f in enumerate(tab['f'])]
    for k, w in enumerate(tab['m']):
        over.append(dict(n=n0 + k + 1, color=tab['c'][n0 + k], mix=True, parts=[' + '.join(
            '%d %% %s' % (v, T(tab['f'][i][2]) if len(tab['f'][i]) > 2 else i + 1) for i, v in enumerate(w) if v)]))
    zmin = min(float(A[:, :, 2].min()) for _n, A, *_k in parts)
    with meshio._File(path) as roh:
        with zipfile.ZipFile(roh, 'w', zipfile.ZIP_DEFLATED, compresslevel=4) as z:
            z.writestr(_zinfo('[Content_Types].xml'), CONTENT_TYPES.encode('utf-8'))
            z.writestr(_zinfo('_rels/.rels'), RELS.encode('utf-8'))
            with meshio.zip_write(z, _zinfo('3D/3dmodel.model'), 4) as f:
                f.write((HEAD + '<model unit="millimeter" xml:lang="en-US" xmlns="%s">\n'
                         ' <metadata name="Application">HoneyCAD-%s</metadata>\n <resources>\n'
                         % (NS_CORE, escape(VERSION))).encode('utf-8'))
                for name, A, nums, *free in parts:
                    low = np.array([0.0, 0.0, zmin])
                    zones = [(c - low, d, r, lim) for c, d, r, lim in (free[0] if free else ())]
                    nid += 2
                    nm = _attr(_clean(name, T('Objekt')))
                    base = int(np.bincount(nums).argmax())
                    f.write(('<object id="%d" type="model" name=%s>\n' % (nid - 1, nm)).encode('utf-8'))
                    ntri += _painted_xml(f, A - low, nums, base, zones)
                    f.write(('\n</object>\n<object id="%d" type="model" name=%s>\n<components>\n<component objectid="%d"/>\n</components>\n'
                             '</object>\n' % (nid, nm, nid - 1)).encode('utf-8'))
                    items.append('  <item objectid="%d"/>' % nid)
                    cfg.append('  <object id="%d">\n    <metadata key="name" value=%s/>\n    <metadata key="extruder" value="%d"/>\n'
                               '    <part id="%d" subtype="normal_part">\n      <metadata key="name" value=%s/>\n'
                               '      <metadata key="extruder" value="%d"/>\n    </part>\n  </object>\n' % (nid, nm, base, nid - 1, nm, base))
                f.write((' </resources>\n <build>\n%s\n </build>\n</model>\n' % '\n'.join(items)).encode('utf-8'))
            z.writestr(_zinfo('Metadata/model_settings.config'), (HEAD + '<config>\n%s</config>\n' % ''.join(cfg)).encode('utf-8'))
            z.writestr(_zinfo('Metadata/project_settings.config'), _project_json(tab))
    return ntri, dict(objects=len(parts), parts=len(parts), filaments=over, mixed=bool(tab['m']), painted=True, lh=tab.get('h'))


def export(path, objs, apply_holes=True):
    """3MF schreiben -> (Dreiecke, Übersicht dict(objects, parts, filaments=[dict(n, color, parts=[Namen])], painted))"""
    from .version import VERSION
    from .i18n import T
    if any(find_mix(o) is not None for o in objs if not o.hidden):     # Modelle aus dem CYMK Mischer (0.151.0)
        return export_mixed(path, *_mixed_parts(objs, apply_holes))
    if any(is_painted(o) for o in objs if not o.hidden and not o.hole):                  # bemalte Modelle (Add-on Colorierer, 0.152.0)
        return export_mixed(path, *_painted_parts(objs, apply_holes))
    obs = collect(objs, apply_holes, roh=True)
    fil = assign_filaments(obs)
    for p in (p for ob in obs for p in ob['parts'] if p.get('nums') is not None):
        if int(p['nums'].min()) == int(p['nums'].max()):                                 # nur ähnliche Farben: ein Filament genügt
            p['nums'] = None
    painted = any(p.get('nums') is not None for ob in obs for p in ob['parts'])
    ntri, nid, items, cfg = 0, 0, [], []
    over = [dict(n=k + 1, color=c, parts=[]) for k, c in enumerate(fil)]
    with meshio._File(path) as roh:
        with zipfile.ZipFile(roh, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(_zinfo('[Content_Types].xml'), CONTENT_TYPES.encode('utf-8'))
            z.writestr(_zinfo('_rels/.rels'), RELS.encode('utf-8'))
            with meshio.zip_write(z, _zinfo('3D/3dmodel.model')) as f:
                f.write((HEAD + '<model unit="millimeter" xml:lang="en-US" xmlns="%s">\n'
                         ' <metadata name="Application">HoneyCAD-%s</metadata>\n <resources>\n'
                         % (NS_CORE, escape(VERSION))).encode('utf-8'))
                for ob in obs:
                    comps, pcfg = [], []
                    oname = _clean(ob['name'], T('Objekt'))
                    for i, p in enumerate(ob['parts']):
                        nid += 1
                        pname = _clean(p['name'], T('Teil %d') % (i + 1))
                        f.write(('<object id="%d" type="model" name=%s>\n' % (nid, _attr(pname))).encode('utf-8'))
                        ntri += _part_xml(f, p['M'], p.get('free') or (), p.get('nums'), p['filament'])
                        f.write(b'\n</object>\n')
                        comps.append('<component objectid="%d"/>' % nid)
                        pcfg.append('    <part id="%d" subtype="normal_part">\n'
                                    '      <metadata key="name" value=%s/>\n'
                                    '      <metadata key="extruder" value="%d"/>\n    </part>\n'
                                    % (nid, _attr(pname), p['filament']))
                        for k in (np.unique(p['nums']).tolist() if p.get('nums') is not None else [p['filament']]):
                            over[k - 1]['parts'].append(pname)
                    nid += 1
                    f.write(('<object id="%d" type="model" name=%s>\n<components>\n%s\n</components>\n</object>\n'
                             % (nid, _attr(oname), '\n'.join(comps))).encode('utf-8'))
                    items.append('  <item objectid="%d"/>' % nid)
                    cfg.append('  <object id="%d">\n    <metadata key="name" value=%s/>\n'
                               '    <metadata key="extruder" value="%d"/>\n%s  </object>\n'
                               % (nid, _attr(oname), ob['parts'][0]['filament'], ''.join(pcfg)))
                f.write((' </resources>\n <build>\n%s\n </build>\n</model>\n' % '\n'.join(items)).encode('utf-8'))
            z.writestr(_zinfo('Metadata/model_settings.config'),
                       (HEAD + '<config>\n%s</config>\n' % ''.join(cfg)).encode('utf-8'))
            if painted:
                z.writestr(_zinfo('Metadata/project_settings.config'), _project_json(dict(f=[(c, 'PLA') for c in fil], m=[])))
    return ntri, dict(objects=len(obs), parts=sum(len(ob['parts']) for ob in obs), filaments=over, painted=painted)
