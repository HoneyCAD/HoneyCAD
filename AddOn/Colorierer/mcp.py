# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Werkzeuge fuer KI (MCP). Gedacht fuer den Weg, der mit wenigen Aufrufen zum Ziel fuehrt:

  paint_start   Sitzung oeffnen (der Nutzer sieht im Malmodus-Fenster live zu)
  paint_view    Bild der Figur mit NUMMERIERTEN Teilflaechen - die KI sieht, was sie anfassen kann
  paint         viele Schritte in einem Aufruf: Auswahl (Nummern, Bildpunkte, Vieleck, Kasten, Relief, Farbe) schneiden und faerben,
                auf Wunsch gespiegelt; das neue Bild kommt gleich mit zurueck
  paint_finish  ins Projekt uebernehmen

Alles laeuft im Hauptfaden ueber dieselbe Session wie das Fenster."""
import math

import numpy as np

from hc import render

from . import colors as co
from . import commit
from . import gl as pg
from . import session as ss
from .view import fit_camera

VIEWS = {'front': (-90.0, 0.0), 'back': (90.0, 0.0), 'left': (180.0, 0.0), 'right': (0.0, 0.0), 'top': (-90.0, 89.0), 'bottom': (-90.0, -89.0),
         'iso': (-50.0, 25.0), 'front_left': (-135.0, 10.0), 'front_right': (-45.0, 10.0), 'back_left': (135.0, 10.0), 'back_right': (45.0, 10.0)}
PX = {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2}
V3 = {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}
GUIDE = ('Ablauf: 1) paint_view mode="regions" aus mehreren Richtungen (front, back, left, right, top; mit focus_regions oder center+extent näher heran) – '
         'jede Nummer ist eine durch Rillen/Kanten begrenzte Teilfläche. 2) Zuerst die Grundfarbe: paint mit steps=[{color, all:true}]. 3) Dann Teile: regions, '
         'pixels, polygon (Bildpunkte der letzten Ansicht), relief="raised"/"recessed" (erhabene Muster auf vertieftem Grund), symmetric:true für die '
         'Gegenseite. Auswahlen in einem Schritt werden geschnitten. 4) return_view:true zeigt das Ergebnis sofort; prüfe aus allen Richtungen '
         '(auch hinten und unten). Ist eine Teilfläche zu grob oder zu fein: paint_regions mit anderem level (kleiner = mehr Flächen). '
         '5) paint_tidy entfernt Sprenkel und legt Farbgrenzen in die Mitte ihrer Rille; prüfe Grenzen danach aus der Nähe (extent 10–15 mm, beide Seiten). 6) paint_finish übernimmt ins Projekt – findet es vergessene kleine Stellen, nennt es sie vorher.')


class Painter:
    """Eine Sitzung fuer die KI: im Fenster des Nutzers oder unsichtbar"""

    def __init__(self, api, obj, win):
        self.api, self.app, self.win = api, api.app, win
        if win is not None:
            win._ensure()
            win.ready()
            self.s, self.gl = win.s, win.pgl
        else:
            self.s = ss.Session(obj)
            self.s.project = api.project
            self.gl = pg.PaintGL(api.app.gpu, self.s.mesh)
            self.s.segments()
        self.views = {}
        self.nview = 0
        self.base = {0}                                           # Grundfarbe(n): mit all=true gemalt - daran erkennt forgotten() Vergessenes

    @property
    def printer(self):
        if self.win is not None:
            return self.win.printer
        if not hasattr(self, '_pr'):
            self._pr = co.Printer(self.api) if co.mixer_state(self.api) == 'on' else None
        return self._pr

    def changed(self):
        if self.win is not None and not self.win.closed:
            self.win.after_change()

    def close(self):
        if self.win is None:
            self.gl.release()


_p = None            # laufende Sitzung


def _cur(api):
    from . import current_window
    global _p
    w = current_window()
    if w is not None and not w.closed:
        if _p is None or _p.win is not w:
            if _p is not None:
                _p.close()
            _p = Painter(api, w.obj, w)
        return _p
    if _p is not None and _p.win is not None:
        _p = None
        raise ValueError('Das Malmodus-Fenster wurde geschlossen. Mit paint_start neu beginnen.')
    if _p is None:
        raise ValueError('Es läuft keine Bemalung. Zuerst paint_start mit der ID des Objekts aufrufen (IDs: list_objects).')
    return _p


def stop():
    global _p
    if _p is not None:
        _p.close()
        _p = None


def _r(v, n=2):
    return [round(float(x), n) for x in v]


def _color(p, c):
    if c is None or str(c).strip().lower() in ('', 'none', 'erase', 'keine', 'unbemalt'):
        return 0
    h = co.lookup(c)
    if h is None:
        raise ValueError('Farbe „%s“ kenne ich nicht. Hex wie #d7a12c oder einen Namen aus paint_colors angeben.' % c)
    return p.s.color_index(h)


def _hexname(p, k):
    c = p.s.pal[int(k)]
    return 'none' if c is None else c


def _print_note(p):
    if p.printer:
        return 'CYMK Mischer aktiv: Farben werden beim Export aus 5 Rollen gemischt; paint_colors zeigt die Druckfarbe und Abweichung.'
    return ('Das Add-on „CYMK Mischer“ ist nicht aktiv: keine Mischfarben, keine Druckvorhersage; jede Farbe braucht beim Druck eine eigene Rolle – '
            'mit wenigen Farben auskommen oder den Nutzer bitten, es einzuschalten (Optionen > Add-On Manager).')


# ---------------------------------------------------------------------- Ansicht
def _camera(p, view, yaw, pitch, center, extent, focus_regions, width, height, level=None):
    cam = render.Camera()
    cam.ortho = True
    cam.yaw, cam.pitch = VIEWS[view or 'iso']
    if yaw is not None:
        cam.yaw = float(yaw)
    if pitch is not None:
        cam.pitch = float(pitch)
    cam.set_size(int(width), int(height))
    lo, hi = p.s.mesh.box()
    if focus_regions:
        idx = p.s.region_tris(focus_regions)
        A = p.s.mesh.tris(idx).reshape(-1, 3)
        lo, hi = A.min(0), A.max(0)
        pad = max(1.0, 0.15 * float((hi - lo).max()))
        lo, hi = lo - pad, hi + pad
    fit_camera(cam, lo, hi)
    if center is not None:
        cam.target = [float(v) for v in center]
    if extent is not None:                                        # sichtbare Hoehe in mm
        e = max(0.5, min(5000.0, float(extent)))
        cam.dist = cam.k * e / cam.h
        if cam.dist < 2.0:
            cam.dist = 2.0
    cam.update()
    _far(cam, p.s.mesh)
    return cam


def _far(cam, mesh):
    """Flache Ansicht: das Auge so weit weg, dass nichts davor liegt (Tiefe im Bild immer > 0) - der Massstab bleibt"""
    lo, hi = mesh.box()
    r = float(np.linalg.norm(hi - lo)) + float(np.linalg.norm(np.asarray(cam.target) - (lo + hi) / 2)) + 10.0
    ok = cam.ok
    e = [cam.target[i] - cam.f[i] * r for i in range(3)]
    cam.eye = tuple(e)
    cam.ok = ok


def _label_spots(lab, k_min=5.0):
    """Je Nummer im Bild die Stelle mit dem groessten Abstand zum Rand -> {Nummer: (x, y, Radius, Bildpunkte)}"""
    from scipy import ndimage as ndi
    H, W = lab.shape
    e = np.zeros((H, W), bool)
    e[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    e[1:, :] |= lab[1:, :] != lab[:-1, :]
    e[0, :] = e[-1, :] = True
    e[:, 0] = e[:, -1] = True
    d = ndi.distance_transform_edt(~e)
    ids, cnt = np.unique(lab[lab >= 0], return_counts=True)
    if not len(ids):
        return {}
    pos = ndi.maximum_position(d, lab, ids)
    return {int(i): (int(x), int(y), float(d[y, x]), int(c)) for i, c, (y, x) in zip(ids, cnt, pos)}


def _font(size):
    from PIL import ImageFont
    for f in ('segoeuib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf'):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _picture(p, cam, mode, labels, min_px):
    """-> (Bild, sichtbare Teilflaechen [(Nummer, x, y, Radius, Pixel)], Dreieck je Bildpunkt, Tiefe)"""
    from PIL import ImageDraw
    from .tools import sym_set
    s, g = p.s, p.gl
    g.sync()
    tri, z = g.ids(cam)
    lb, ar = s.segments()
    lab = np.where(tri >= 0, lb[np.maximum(tri, 0)], -1)
    keep = g.brush, g.band
    g.brush = g.band = None
    if mode == 'regions':
        g.colors(lb, (sym_set(len(ar)) * 0.55 + 110).astype(np.uint8))
    elif mode == 'relief':
        r = s.relief()
        q = np.clip(r / 0.6 + 0.5, 0, 1)
        g.colors((q * 63).astype(np.uint16), np.array([[int(40 + 215 * t), 90, int(255 - 215 * t)] for t in np.linspace(0, 1, 64)], np.uint8))
    elif mode == 'plain':
        g.colors(np.zeros(s.mesh.n, np.uint16), np.array([[170, 176, 186]], np.uint8))
    else:
        h = s.hexes()
        if mode == 'print' and p.printer:
            h = [p.printer.nearest(c)['hex'] for c in h]
        g.colors(s.ci, np.array([ss.rgb(c) for c in h], np.uint8))
    if p.win is not None:
        p.win._colkey = None                                      # das Fenster setzt seine Farben beim naechsten Bild neu
    pm = max(p.app.plane)
    img = g.render(cam, p.app.plane, 5 if pm <= 50 else 10 if pm <= 400 else 50, grid=False, bg='#20242c').convert('RGB')
    g.brush, g.band = keep
    spots = _label_spots(lab)
    seen = sorted(((i,) + v for i, v in spots.items() if v[3] >= min_px), key=lambda q: -q[4])
    if labels:
        d = ImageDraw.Draw(img)
        fonts = {n: _font(n) for n in (10, 12, 14)}
        for i, x, y, rad, _n in seen:
            f = fonts[14 if rad > 16 else 12 if rad > 9 else 10]
            if rad < 3.5:
                continue
            d.text((x, y), str(i), font=f, fill='#ffffff', stroke_width=2, stroke_fill='#000000', anchor='mm')
    return img, seen, tri, z


def _store(p, cam, tri, z):
    p.nview += 1
    vid = 'v%d' % p.nview
    p.views[vid] = dict(cam=cam, tri=tri, z=z, n=p.s.mesh.n)
    while len(p.views) > 8:
        p.views.pop(next(iter(p.views)))
    return vid


def _region_rows(p, seen, limit):
    s = p.s
    lb, ar = s.segments()
    n = len(ar)
    A = s.mesh.areas()
    rel = np.bincount(lb, weights=s.relief() * A, minlength=n) / np.maximum(ar, 1e-9)
    K = len(s.pal)
    c = np.bincount(lb.astype(np.int64) * K + s.ci, weights=A, minlength=n * K).reshape(n, K)
    col = np.argmax(c, 1)
    rows = []
    for i, x, y, rad, px in seen[:limit]:
        q = {'id': i, 'px': [x, y], 'area_mm2': round(float(ar[i]), 2), 'color': _hexname(p, col[i]), 'relief_mm': round(float(rel[i]), 2)}
        share = c[i, col[i]] / max(ar[i], 1e-9)
        if share < 0.98:
            q['color_share'] = round(float(share), 2)
        rows.append(q)
    return rows


def t_view(api, view=None, yaw=None, pitch=None, mode='regions', labels=None, width=1000, height=1000, center=None, extent=None, focus_regions=None,
           min_px=60, list_regions=None, limit=150):
    p = _cur(api)
    labels = (mode == 'regions') if labels is None else bool(labels)
    cam = _camera(p, view, yaw, pitch, center, extent, focus_regions, width, height)
    img, seen, tri, z = _picture(p, cam, mode, labels, int(min_px))
    vid = _store(p, cam, tri, z)
    out = {'__image__': img, 'view_id': vid, 'mode': mode, 'width': img.width, 'height': img.height,
           'camera': {'yaw': round(cam.yaw, 1), 'pitch': round(cam.pitch, 1), 'center': _r(cam.target), 'extent_mm': round(cam.h / cam.ok, 2)},
           'regions_visible': len(seen)}
    if list_regions if list_regions is not None else mode == 'regions':
        out['regions'] = _region_rows(p, seen, int(limit))
        if len(seen) > limit:
            out['note'] = 'Nur die %d größten im Bild; näher heran (focus_regions oder center+extent) zeigt mehr.' % limit
    return out


# ---------------------------------------------------------------------- Malen
def _view_of(p, vid):
    if not p.views:
        raise ValueError('Für Bildpunkte zuerst paint_view aufrufen (Koordinaten gelten für das zuletzt gezeigte Bild oder view_id).')
    if vid:
        if vid not in p.views:
            raise ValueError('Ansicht %s gibt es nicht mehr (vorhanden: %s).' % (vid, ', '.join(p.views)))
        return p.views[vid]
    return p.views[list(p.views)[-1]]


def _pix_tris(p, v, pts):
    """Dreieck unter jedem Bildpunkt"""
    out = []
    for q in pts:
        o, d = v['cam'].ray(float(q[0]) + 0.5, float(q[1]) + 0.5)
        h = p.s.mesh.ray(o, d)
        if h is None:
            raise ValueError('Am Bildpunkt %s ist keine Oberfläche.' % _r(q, 0))
        out.append((h[0], h[1], np.asarray(d, dtype=np.float64)))
    return out


SELECTORS = ('all', 'regions', 'pixels', 'polygon', 'stroke', 'box', 'only_color')


def _select(p, st, i):
    """Auswahl eines Schritts -> Dreiecke (alle Angaben geschnitten)"""
    s = p.s
    used = [k for k in SELECTORS if st.get(k) not in (None, False, [])]
    if not used and st.get('relief') is None and not st.get('unpainted'):
        raise ValueError('Schritt %d hat keine Auswahl. Möglich: %s, relief, unpainted.' % (i + 1, ', '.join(SELECTORS)))
    sym = st.get('symmetric')
    axis = sym if isinstance(sym, str) else 'x'
    if axis not in ('x', 'y', 'z'):
        raise ValueError('symmetric: true (links/rechts) oder die Achse "x", "y", "z".')
    sel = None

    def cut(idx):
        nonlocal sel
        if sel is None:
            sel = idx
        elif sel is not None and len(sel):
            sel = np.intersect1d(sel, idx)
    # Vieleck, Strich und Kasten teilen das Netz - zuerst, damit die Nummern danach fuer alles gelten
    geo, snapped = [], []
    if st.get('polygon'):
        v = _view_of(p, st.get('view_id'))
        poly = np.asarray(st['polygon'], dtype=np.float64)
        n0 = s.mesh.n
        if st.get('snap'):
            from .tools import snap_regions
            ids = snap_regions(s, p.gl.ids(v['cam'])[0], poly, not st.get('through'), v['cam'])
            if sym:
                ids = sorted(set(ids) | set(s.mirror_regions(ids, axis))) if ids else []
            cut(s.region_tris(ids) if ids else np.zeros(0, np.int64))
            snapped = ids
        z = None if st.get('through') else (v['z'] if v['n'] == n0 else p.gl.ids(v['cam'])[1])
        if not st.get('snap'):
            geo.append(s.polygon(v['cam'], poly, z))
    if st.get('stroke'):
        q = st['stroke']
        r = float(q.get('size', 1.0)) / 2.0
        if not 0.02 <= r <= 500:
            raise ValueError('stroke.size: Durchmesser in mm zwischen 0.04 und 1000.')
        if q.get('points3d'):
            hits = []
            for a in q['points3d']:
                h = s.mesh.closest(np.asarray(a, dtype=np.float64))
                hits.append((h[0], h[1], None))
        elif q.get('points'):
            hits = _pix_tris(p, _view_of(p, st.get('view_id')), q['points'])
        else:
            raise ValueError('stroke braucht points (Bildpunkte) oder points3d (mm).')
        parts = []
        v = _view_of(p, st.get('view_id')) if q.get('points') else None
        for k in range(max(1, len(hits) - 1)):
            a, b = hits[k], hits[min(k + 1, len(hits) - 1)]
            if v is not None and len(hits) > 1:                   # dem Verlauf auf der Oberflaeche folgen
                x0, x1 = np.asarray(q['points'][k], dtype=float), np.asarray(q['points'][k + 1], dtype=float)
                px = max(3.0, 0.7 * r * v['cam'].ok)
                m = int(min(400, max(1, math.ceil(np.linalg.norm(x1 - x0) / px))))
                last = a
                for j in range(1, m + 1):
                    o, d = v['cam'].ray(*(x0 + (x1 - x0) * j / m + 0.5))
                    h = s.mesh.ray(o, d)
                    if h is None:
                        last = None
                        continue
                    jump = last is None or np.linalg.norm(h[1] - last[1]) > 3 * px / v['cam'].ok + 1.5 * r
                    parts.append(_tri_keys(s, s.brush(h[1] if jump else last[1], h[1], r, 'sphere', None, h[0])))
                    last = (h[0], h[1], None)
            else:
                parts.append(_tri_keys(s, s.brush(a[1], b[1], r, 'sphere', None, b[0])))
        geo.append(np.unique(np.concatenate([_tri_now(s, t) for t in parts])) if parts else np.zeros(0, np.int64))
    if st.get('box'):
        b = st['box']
        lo, hi = np.asarray(b['min'], dtype=np.float64), np.asarray(b['max'], dtype=np.float64)
        blo, bhi = s.mesh.box()
        lo, hi = np.maximum(lo, blo - 1), np.minimum(hi, bhi + 1)
        geo.append(s.box_tris(lo, hi))
    if sym and geo:                                               # Spiegelbild der geometrischen Auswahl
        geo = [np.union1d(g, _mirror_tris(s, g, axis)) for g in geo]
    for g in geo:
        cut(g)
    ids = list(st.get('regions') or [])
    if st.get('pixels'):
        ids += [s.region_of(t[0]) for t in _pix_tris(p, _view_of(p, st.get('view_id')), st['pixels'])]
    if ids:
        if sym:
            ids = sorted(set(ids) | set(s.mirror_regions(ids, axis)))
        cut(s.region_tris(ids))
    if st.get('only_color') is not None:
        c = st['only_color']
        k = 0 if str(c).lower() in ('none', 'unbemalt') else None
        if k is None:
            h = co.lookup(c)
            if h is None or h not in s.pal:
                raise ValueError('only_color: %s kommt im Modell nicht vor (benutzt: %s).' % (c, ', '.join(x or 'none' for x, _a in s.usage())))
            k = s.pal.index(h)
        cut(np.nonzero(s.ci == k)[0])
    if st.get('unpainted'):
        cut(np.nonzero(s.ci == 0)[0])
    if sel is None:
        sel = np.arange(s.mesh.n)
    rel = st.get('relief')
    if rel is not None:
        if isinstance(rel, (list, tuple)):
            if len(rel) != 2:
                raise ValueError('relief: "raised", "recessed" oder [von, bis] in mm.')
            rel = (float(rel[0]), float(rel[1]))
        elif rel not in ('raised', 'recessed'):
            raise ValueError('relief: "raised", "recessed" oder [von, bis] in mm.')
        sel = s.mask(sel, relief=rel)
    return sel, ids or snapped


def _tri_keys(s, idx):
    return idx, s.mesh.n


def _tri_now(s, t):
    """Auswahl vom Stand n auf heute (Teilstuecke von ausgewaehlten Dreiecken gehoeren dazu)"""
    idx, n = t
    if n == s.mesh.n:
        return idx
    m = np.zeros(n, bool)
    m[idx] = True
    return np.nonzero(s.mesh.carry(m, n))[0]


def _mirror_tris(s, idx, axis):
    if not len(idx):
        return idx
    m = np.zeros(s.mesh.n, bool)
    m[idx] = True
    C = s.mesh.centers()
    Q = s.mirror_point(C[idx], axis)
    lo, hi = Q.min(0) - 1.0, Q.max(0) + 1.0
    cand = np.nonzero(((C >= lo) & (C <= hi)).all(1))[0]
    from scipy.spatial import cKDTree
    d, _j = cKDTree(Q).query(C[cand], distance_upper_bound=0.8, workers=-1)
    cand = cand[np.isfinite(d)]
    # nur wo auch die Flaechenrichtung passt (duenne Waende: nicht die Rueckseite)
    _d, j = cKDTree(Q).query(C[cand], workers=-1)
    N = s.mesh.N[idx[j], :3].copy()
    N[:, 'xyz'.index(axis)] *= -1.0
    return cand[(N * s.mesh.N[cand, :3]).sum(1) > 0.2]


def t_paint(api, steps, return_view=False, view_mode='paint'):
    p = _cur(api)
    s = p.s
    if not steps:
        raise ValueError('steps ist leer.')
    res, fail = [], None
    for i, st in enumerate(steps):
        bad = [k for k in st if k not in STEP_KEYS]
        if bad:
            fail = 'Schritt %d: unbekannte Angabe %s. Erlaubt: %s.' % (i + 1, ', '.join(bad), ', '.join(STEP_KEYS))
            break
        if 'color' not in st:
            fail = 'Schritt %d: color fehlt ("none" = radieren).' % (i + 1)
            break
        s.begin('KI: ' + str(st.get('name') or 'Malen')[:40])
        try:
            k = _color(p, st['color'])
            idx, ids = _select(p, st, i)
        except ValueError as ex:
            s.cancel_begin()
            fail = str(ex)
            if not fail.startswith('Schritt'):
                fail = 'Schritt %d: %s' % (i + 1, fail)
            break
        n = s.put(idx, k)
        if st.get('all') and s.ci.min() == s.ci.max():
            p.base = {0, k}
        if not n:
            s.cancel_begin()
        r = {'step': i + 1, 'color': _hexname(p, k), 'selected_mm2': round(float(s.mesh.N[idx, 3].sum()), 2), 'changed_triangles': int(n)}
        if ids and (st.get('symmetric') or st.get('pixels') or st.get('snap')):
            r['regions'] = [int(x) for x in ids]
        if not len(idx):
            r['warning'] = 'Nichts ausgewählt – Auswahl prüfen.'
        elif not n:
            r['warning'] = 'Keine Änderung – war schon in dieser Farbe.'
        res.append(r)
    p.changed()
    out = {'steps_done': len(res), 'results': res, 'colors': [{'color': c or 'none', 'area_mm2': round(a, 1)} for c, a in s.usage()]}
    if fail:
        out['error'] = fail + (' Die Schritte davor sind ausgeführt.' if res else '')
        if not res:
            raise ValueError(fail)
    if return_view:
        v = _view_of(p, None) if p.views else dict(cam=_camera(p, 'iso', None, None, None, None, None, 1000, 1000))
        img, _seen, tri, z = _picture(p, v['cam'], view_mode, view_mode == 'regions', 60)
        out['view_id'] = _store(p, v['cam'], tri, z)
        out['__image__'] = img
    return out


STEP_KEYS = ('color', 'name', 'all', 'regions', 'pixels', 'polygon', 'snap', 'through', 'stroke', 'box', 'relief', 'only_color', 'unpainted', 'symmetric', 'view_id')


# ---------------------------------------------------------------------- Rest
def t_start(api, id, show_window=True):  # noqa: A002
    from . import open_window, current_window
    global _p
    app = api.app
    o = commit.find(app, id)
    if o is None:
        raise ValueError('Objekt %s gibt es nicht (list_objects zeigt die IDs).' % id)
    if o.hole or o.kind == 'image':
        raise ValueError('Löcher und Bild-Ebenen lassen sich nicht bemalen.')
    if app.gpu is None:
        raise ValueError('Der Malmodus braucht die Grafikkarte (OpenGL 3.3).')
    w = current_window()
    if w is not None and not w.closed:
        if (w.oid, w.project) != (id, api.project):
            raise ValueError('Im Malmodus ist gerade „%s“ (ID %d) offen – zuerst paint_finish.' % (w.obj.name, w.oid))
        p = _cur(api)
    elif _p is not None and (_p.s.o.id, _p.s.project) == (id, api.project) and _p.win is None and not show_window:
        p = _p
    else:
        stop()
        if show_window:
            p = _p = Painter(api, o, open_window(o))
        else:
            p = _p = Painter(api, o, None)
    s = p.s
    lo, hi = s.mesh.box()
    lb, ar = s.segments()
    out = {'id': o.id, 'name': o.name, 'kind': o.kind, 'bounds': {'min': _r(lo), 'max': _r(hi)}, 'triangles': int(s.mesh.n),
           'regions': int(len(ar)), 'region_level_deg': s.level,
           'colors': [{'color': c or 'none', 'area_mm2': round(a, 1)} for c, a in s.usage()], 'window': p.win is not None,
           'front': 'vorn = -Y (view "front")', 'printing': _print_note(p), 'guide': GUIDE}
    if o.kind != 'mesh':
        out['note'] = 'Beim Übernehmen wird aus dem Objekt ein festes Netz (rückgängig machbar).'
    return out


def t_regions(api, level=None, gap=None, min_area=0.0, limit=100):
    p = _cur(api)
    s = p.s
    if level is not None or gap is not None:
        level = s.level if level is None else max(1.0, min(120.0, float(level)))
        gap = s.gap if gap is None else max(0.0, min(20.0, float(gap)))
        s.segments(level, gap)
        s.level, s.gap = level, gap
        if p.win is not None:
            p.win.st.update(level=level, gap=gap)
            p.win._tool_opts()
            p.win._segs_changed()
    lb, ar = s.segments()
    C, A = s.mesh.centers(), s.mesh.areas()
    n = len(ar)
    cen = np.stack([np.bincount(lb, weights=A * C[:, k], minlength=n) for k in range(3)], 1) / np.maximum(ar, 1e-9)[:, None]
    rows = _region_rows(p, [(i, 0, 0, 0, 0) for i in range(n) if ar[i] >= min_area], int(limit))
    for r in rows:
        r.pop('px')
        r['center'] = _r(cen[r['id']])
    return {'level_deg': s.level, 'gap_mm': s.gap, 'count': n, 'regions': rows,
            'note': 'Nummern gelten für dieses level/gap. Kleineres level = mehr, feinere Flächen; größeres gap schließt breitere Lücken in Rillen.'}


def t_colors(api, check=None):
    from . import current_window
    pr = None
    if current_window() is not None or _p is not None:
        pr = _cur(api).printer
    elif co.mixer_state(api) == 'on':
        pr = co.Printer(api)
    out = {'names': [{'name': de, 'english': en, 'hex': c} for de, en, c in co.NAMED], 'printing_mixes': pr is not None}
    todo = list(check or [])
    if _p is not None and not todo:
        todo = [c for c, _a in _p.s.usage() if c]
    rows = []
    for c in todo[:100]:
        h = co.lookup(c)
        if h is None:
            rows.append({'color': c, 'error': 'unbekannt'})
            continue
        q = {'color': c, 'hex': h}
        if pr:
            i = pr.nearest(h)
            q.update(printed_hex=i['hex'], recipe=i['text'], delta_e=round(i['de'], 1))
            if i['de'] > 7:
                q['printable_alternatives'] = [{'hex': a['hex'], 'recipe': a['text'], 'delta_e': round(a['de'], 1)} for a in pr.alternatives(h)]
        rows.append(q)
    out['checked'] = rows
    if pr:
        out['base_filaments'] = [{'role': x['text'], 'hex': x['hex']} for x in pr.base()]
    else:
        out['note'] = 'Ohne das Add-on „CYMK Mischer“ gibt es keine Mischfarben und keine Druckvorhersage; jede Farbe braucht eine eigene Rolle.'
    return out


def t_undo(api, steps=1, redo=False):
    p = _cur(api)
    done = []
    for _ in range(max(1, min(60, int(steps)))):
        n = p.s.redo() if redo else p.s.undo()
        if n is None:
            break
        done.append(n)
    p.changed()
    return {'done': done, 'can_undo': len(p.s.undo_stack), 'can_redo': len(p.s.redo_stack)}


def t_tidy(api, min_area=0.3, smooth=0.0, borders=True):
    p = _cur(api)
    p.s.begin('KI: Aufräumen')
    moved = p.s.settle_borders() if borders else 0.0
    n = p.s.smooth_borders(min(3.0, float(smooth))) if smooth and smooth > 0 else 0
    n += p.s.tidy(max(0.0, min(1000.0, float(min_area))))
    if not n and not moved:
        p.s.cancel_begin()
    p.changed()
    return {'changed_triangles': n, 'borders_moved_mm2': round(moved, 1)}


def _spots(p):
    """Wahrscheinlich vergessene Stellen fuer die KI beschrieben"""
    s = p.s
    out = []
    for q in s.forgotten(p.base)[:40]:
        n = s.mesh.N[q['tri'], :3]
        out.append({'area_mm2': round(q['area'], 2), 'color': q['color'] or 'none', 'center': _r(q['center']), 'region': s.region_of(q['tri']),
                    'surrounded_by': {c or 'none': round(v, 2) for c, v in q['around']}, 'why': q['why'],
                    'look': {'yaw': round(math.degrees(math.atan2(n[1], n[0])), 0), 'pitch': round(math.degrees(math.asin(max(-1.0, min(1.0, float(n[2]))))), 0),
                             'center': _r(q['center']), 'extent': 12}})
    return out


def t_finish(api, apply=True, spools=None, ignore_spots=False, borders=True):
    global _p
    p = _cur(api)
    s = p.s
    moved = 0.0
    if apply and s.dirty and borders:                             # Farbgrenzen in die Mitte ihrer Rille (seit 0.1.3)
        s.begin('KI: Grenzen in die Rillen')
        moved = s.settle_borders()
        if moved:
            p.changed()
        else:
            s.cancel_begin()
    if apply and s.dirty and not ignore_spots:
        sp = _spots(p)
        if sp:
            return {'applied': False, 'forgotten_spots': sp, 'next': 'Diese kleinen Stellen sehen vergessen aus (noch Grundfarbe oder ohne Gegenstück auf der '
                    'anderen Seite). Ansehen: paint_view mit den Werten aus look. Ausbessern: paint mit regions=[region] und der Farbe der Umgebung, '
                    'dann paint_finish wiederholen. Sind sie Absicht: paint_finish mit ignore_spots=true.'}
    if apply and s.dirty and borders:                             # Farbraender glatt schneiden (seit 0.1.4)
        s.begin('KI: Farbränder glätten')
        if s.cut_borders():
            p.changed()
        else:
            s.cancel_begin()
    if spools == 'mix5' and not p.printer:
        raise ValueError('Mischen aus 5 Rollen geht nur mit dem Add-on „CYMK Mischer“ (aus). spools="one_per_color" nehmen oder den Nutzer bitten, es '
                         'einzuschalten.')
    mix = p.printer is not None and (spools != 'one_per_color' if spools else p.win is None or p.win.st['print'] == 'mix')
    if p.win is not None and p.printer and spools:
        p.win.v_print.set('mix' if mix else 'single')
        p.win._print_changed()
    use = [{'color': c or 'none', 'area_mm2': round(a, 1)} for c, a in s.usage()]
    if not apply:
        if p.win is not None:
            p.win.close()
        else:
            p.close()
        _p = None
        return {'applied': False, 'note': 'Verworfen, das Objekt ist unverändert.'}
    if not s.dirty and not (s.o.params.get('painted') and spools and bool(s.o.params.get('cymk_mix')) != mix):
        if p.win is not None:
            p.win.close()
        else:
            p.close()
        _p = None
        return {'applied': False, 'note': 'Es wurde nichts geändert.'}
    if p.win is not None:
        o = p.win.apply()
        if o is None:
            raise ValueError('Übernehmen ist fehlgeschlagen.')
    else:
        o = commit.to_project(api, s, p.printer if mix else None)
        p.close()
    _p = None
    return {'applied': True, 'id': o.id, 'colors': use, 'borders_moved_mm2': round(moved, 1), 'mixed_for_5_spools': bool(o.params.get('cymk_mix')),
            'next': 'save_scene speichert das Projekt; der Nutzer exportiert über Datei > Export als 3MF (Bemalung für Bambu Studio). undo nimmt das '
                    'Übernehmen zurück.'}


def t_clear(api, id, confirm=False):  # noqa: A002
    from . import current_window
    o = commit.find(api.app, id)
    if o is None:
        raise ValueError('Objekt %s gibt es nicht.' % id)
    if not commit.has_paint(o):
        return {'cleared': False, 'note': 'Das Objekt trägt keine Bemalung.'}
    w = current_window()
    if w is not None and not w.closed and (w.oid, w.project) == (id, api.project):
        raise ValueError('Das Objekt ist gerade im Malmodus offen – zuerst paint_finish.')
    if not confirm:
        raise ValueError('Löscht die ganze Bemalung von „%s“. Nur auf ausdrücklichen Wunsch des Nutzers, dann mit confirm=true.' % o.name)
    r = commit.clear(api, o)
    return {'cleared': True, 'result': {'form': 'alte Form ist zurück', 'farben': 'Farben von vor dem Malen sind zurück',
                                        'entfernt': 'Farben entfernt'}[r]}


def register(api):
    def S(props, req=()):
        return {'type': 'object', 'properties': props, 'required': list(req)}

    def add(name, desc, schema, fn, write=True, title=None):
        api.add_mcp_tool(name, desc, schema, lambda **a: fn(api, **a), write, title)
    num = {'type': 'number'}
    add('paint_start', 'Colorierer: Bemalung eines Objekts beginnen (öffnet den Malmodus, der Nutzer sieht live zu). Erkennt Teilflächen an Rillen '
        'und Kanten und gibt Maße, Zahl der Teilflächen und eine Kurzanleitung zurück. Große Modelle brauchen ein paar Sekunden.',
        S({'id': {'type': 'integer', 'description': 'ID des Objekts (list_objects)'},
           'show_window': {'type': 'boolean', 'description': 'Fenster zeigen (Standard true); false = unsichtbar malen'}}, ['id']), t_start,
        title='Bemalung beginnen')
    add('paint_view', 'Colorierer: Bild der Figur. mode "regions" = Teilflächen bunt mit Nummern (Liste mit Fläche, Farbe, Relief, Bildpunkt); "paint" = '
        'Bemalung; "print" = Druckvorhersage; "relief" = Erhabenes rot, Vertieftes blau; "plain" = nur Form. Richtung per view oder yaw/pitch, näher '
        'heran mit focus_regions oder center + extent. Bildpunkte (x nach rechts, y nach unten) gelten danach für paint.',
        S({'view': {'type': 'string', 'enum': sorted(VIEWS)}, 'yaw': num, 'pitch': num,
           'mode': {'type': 'string', 'enum': ['regions', 'paint', 'print', 'relief', 'plain']},
           'labels': {'type': 'boolean', 'description': 'Nummern einzeichnen (Standard nur bei "regions")'},
           'width': {'type': 'integer', 'minimum': 200, 'maximum': 1600}, 'height': {'type': 'integer', 'minimum': 200, 'maximum': 1600},
           'center': dict(V3, description='Bildmitte in mm (Weltkoordinaten)'), 'extent': {'type': 'number', 'description': 'sichtbare Höhe in mm'},
           'focus_regions': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'auf diese Teilflächen zoomen'},
           'min_px': {'type': 'integer', 'description': 'Teilflächen mit weniger Bildpunkten weglassen (Standard 60)'},
           'list_regions': {'type': 'boolean'}, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 1000}}), t_view, write=False, title='Figur ansehen')
    step = {'type': 'object', 'properties': {
        'color': {'type': 'string', 'description': 'Hex (#d7a12c) oder Name aus paint_colors (Gold, Lapisblau …); "none" = radieren'},
        'name': {'type': 'string', 'description': 'kurzer Name für die Rückgängig-Liste'},
        'all': {'type': 'boolean', 'description': 'ganzes Objekt'},
        'regions': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'Nummern der Teilflächen'},
        'pixels': {'type': 'array', 'items': PX, 'description': 'Teilflächen unter diesen Bildpunkten'},
        'polygon': {'type': 'array', 'items': PX, 'description': 'Umriss in Bildpunkten; nur Sichtbares (through=true: ganz hindurch)'},
        'snap': {'type': 'boolean', 'description': 'polygon rastet auf ganze Teilflächen ein, die überwiegend darin liegen – grob umranden genügt'},
        'through': {'type': 'boolean'},
        'stroke': {'type': 'object', 'properties': {'points': {'type': 'array', 'items': PX}, 'points3d': {'type': 'array', 'items': V3}, 'size': num},
                   'description': 'Pinselstrich: points (Bildpunkte) oder points3d (mm), size = Durchmesser in mm'},
        'box': {'type': 'object', 'properties': {'min': V3, 'max': V3}, 'required': ['min', 'max'], 'description': 'Kasten in mm (z. B. Höhenbereich)'},
        'relief': {'description': '"raised" = Erhabenes, "recessed" = Vertieftes, oder [von, bis] in mm'},
        'only_color': {'type': 'string', 'description': 'nur über dieser vorhandenen Farbe ("none" = nicht bemalt)'},
        'unpainted': {'type': 'boolean', 'description': 'nur noch nicht Bemaltes'},
        'symmetric': {'description': 'true = auch das Spiegelbild links/rechts; oder Achse "x", "y", "z"'},
        'view_id': {'type': 'string', 'description': 'Ansicht, zu der die Bildpunkte gehören (Standard: die letzte)'}}, 'required': ['color']}
    add('paint', 'Colorierer: malen. steps werden der Reihe nach ausgeführt (später übermalt früher); innerhalb eines Schritts werden alle Auswahlen '
        'GESCHNITTEN, z. B. {color:"Gold", regions:[12,15], relief:"raised", symmetric:true} oder {color:"Lapisblau", polygon:[[x,y],…], '
        'relief:"recessed"}. Jeder Schritt ist einzeln rücknehmbar. return_view:true schickt das neue Bild (letzte Ansicht) mit.',
        S({'steps': {'type': 'array', 'items': step, 'minItems': 1, 'maxItems': 200}, 'return_view': {'type': 'boolean'},
           'view_mode': {'type': 'string', 'enum': ['regions', 'paint', 'print', 'relief', 'plain']}}, ['steps']), t_paint, title='Malen')
    add('paint_regions', 'Colorierer: Teilflächen auflisten und die Erkennung einstellen. level = Grad, ab dem eine Rille trennt (3–60, Standard 8; '
        'kleiner = mehr Flächen), gap = mm, so breite Lücken in einer Rille gelten als geschlossen (Standard 0.6). Nummern ändern sich mit level/gap.',
        S({'level': num, 'gap': num, 'min_area': {'type': 'number', 'description': 'nur Flächen ab so vielen mm²'},
           'limit': {'type': 'integer', 'minimum': 1, 'maximum': 1000}}), t_regions, title='Teilflächen')
    add('paint_colors', 'Colorierer: benannte Farben und – mit dem Add-on „CYMK Mischer“ – wie eine Farbe aus 5 Rollen gedruckt aussieht (Rezept, '
        'Abweichung dE: unter 3 sehr gut, über 14 so nicht druckbar; ab 7 mit druckbaren Alternativen). check = Farben zum Prüfen; leer = die im Modell benutzten.',
        S({'check': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 100}}), t_colors, write=False, title='Farben prüfen')
    add('paint_undo', 'Colorierer: Schritte der laufenden Bemalung zurücknehmen (redo=true: wiederholen).',
        S({'steps': {'type': 'integer', 'minimum': 1, 'maximum': 60}, 'redo': {'type': 'boolean'}}), t_undo, title='Malschritt zurücknehmen')
    add('paint_tidy', 'Colorierer: Farbflecken unter min_area mm² (Standard 0.3) an die Nachbarfarbe geben. Vorher rücken Farbgrenzen in die Mitte der '
        'Rille, in der sie liegen (borders=false: nicht); smooth = mm (z. B. 0.3) glättet dazu ausgefranste Farbränder auf ebenen Stellen.',
        S({'min_area': num, 'smooth': num, 'borders': {'type': 'boolean'}}), t_tidy,
        title='Flecken aufräumen')
    add('paint_finish', 'Colorierer: Bemalung ins Projekt übernehmen und den Malmodus schließen (apply=false: verwerfen). spools: "mix5" = Farben aus '
        '5 Rollen mischen (nur mit CYMK Mischer), "one_per_color" = jede Farbe ein eigenes Filament, das der Nutzer in Bambu Studio frei wählt '
        '(z. B. Silk Gold); ohne Angabe gilt die Wahl im Fenster. Findet es kleine, wahrscheinlich vergessene Stellen, übernimmt es noch nicht, '
        'sondern nennt sie (forgotten_spots). Farbgrenzen rücken vorher in die Mitte ihrer Rille und werden glatt geschnitten (borders=false: beides nicht).',
        S({'apply': {'type': 'boolean'}, 'borders': {'type': 'boolean'}, 'spools': {'type': 'string', 'enum': ['mix5', 'one_per_color']},
           'ignore_spots': {'type': 'boolean', 'description': 'trotz gemeldeter vergessener Stellen übernehmen'}}), t_finish, title='Bemalung übernehmen')
    add('paint_clear', 'Colorierer: die übernommene Bemalung eines Objekts ganz löschen (nur auf ausdrücklichen Wunsch; confirm=true nötig).',
        S({'id': {'type': 'integer'}, 'confirm': {'type': 'boolean'}}, ['id']), t_clear, title='Gemaltes löschen')
