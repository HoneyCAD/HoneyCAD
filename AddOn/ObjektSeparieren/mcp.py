# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Werkzeuge fuer eine KI (MCP-Server von HoneyCAD): ansehen, Vorschlaege, auswaehlen, trennen, Verbinder, Groesse,
pruefen, uebernehmen. Arbeitet im Fenster des Nutzers (er sieht zu) oder unsichtbar mit derselben Sitzung (session.Session)."""
import numpy as np
from scipy.spatial import cKDTree

from hc import render

from . import body as bd
from . import cavity, commit
from . import path as pt
from . import session as ss
from .body import SepError
from .gl import SepGL
from .seamtool import far
from .tools import brush, lay_pose, line_choice
from .view import fit_camera

VIEWS = {'front': (-90.0, 0.0), 'back': (90.0, 0.0), 'left': (180.0, 0.0), 'right': (0.0, 0.0), 'top': (-90.0, 89.0), 'bottom': (-90.0, -89.0),
         'iso': (-50.0, 25.0), 'front_left': (-135.0, 10.0), 'front_right': (-45.0, 10.0), 'back_left': (135.0, 10.0), 'back_right': (45.0, 10.0)}
KINDS = {'peg_on_part': 'part', 'peg_on_body': 'body', 'loose_pin': 'pin', 'filament': 'fil', 'none': 'none'}
NAMES = {v: k for k, v in KINDS.items()}
NOTES = {'thin': 'zu schmal für einen gedruckten Zapfen: Loch für 1.75-mm-Filament als Stift', 'small': 'Zapfen passt, Wand aber unter 1 mm',
         'flip': 'Zapfen sitzt auf der anderen Seite, weil dort kein Platz für das Loch ist', 'none': 'kein Platz für einen Verbinder: kleben',
         'stuck': 'könnte beim Zusammenstecken anstoßen', 'tiny': 'sehr feines Detail, mit einer 0.4-mm-Düse kaum sauber zu drucken',
         'flat': 'Detail liegt nur glatt auf, tiefer geht es hier nicht: kleben', 'shallow': 'Detail reicht nicht so tief hinein wie gewünscht (Figur dünn oder stark gewölbt)',
         'behind': 'Was hinter anderen Stellen der Figur liegt, blieb an ihr, damit sich das Detail gerade herausziehen lässt'}
TROUBLE = {'open': 'nicht geschlossen', 'fit': 'überschneidet sich zusammengesteckt mit dem Nachbarn', 'pull': 'lässt sich nicht gerade herausziehen',
           'scrap': 'an der Naht hängt nach der Farbe noch ein Rest der anderen Seite (seam.scraps)', 'bare': 'dicht und steckbar, aber die Naht läuft fast nur über glatte Fläche (seam.bare_at) und kann sichtbar bleiben: gibt es dort eine Falte, mit split_seam selbst ziehen'}
GUIDE = ('Ablauf: 1) split_view mode="candidates" zeigt nummerierte natürliche Körperteile (Naht liegt in Falten, Rillen, Stoffkanten); aus mehreren '
         'Richtungen ansehen. 2) Entweder split_auto (trennt die empfohlenen; mit candidates=[…] nur bestimmte) oder einzeln: split_select '
         '(candidate, pixel, point, polygon, brush, box) → split_grow für kleiner/größer → split_cut. Gerade Schnitte: split_line oder split_plane. '
         'Findet das nichts Passendes: split_seam mit Punkten entlang der gewünschten Naht, dazwischen rastet sie in Falten und auf Farbgrenzen ein. '
         'Kleine Details (Auge, Emblem, Schnalle, Schnürsenkel): split_mark markiert sie nur, der Rand wird gefunden; mit split_view mode="marks" nah ansehen, mit not_part=true oder steps bessern, '
         'dann split_mark_cut – immer ein Teil nach dem anderen. Sie bekommen keinen Verbinder, sondern einen Fuß, der in einer passenden Tasche steckt. '
         '3) split_view mode="parts" zeigt die Teile auseinandergezogen mit ihren Nummern. 4) split_connector ändert Zapfen/Loch, split_size vergrößert '
         'die GANZE Figur, wenn es an Verbindern eng ist (Vorschläge für 1 mm und 2 mm Wand). 5) split_rename: sinnvolle Namen (Kopf, linker Arm …). '
         '6) split_check prüft jede Trennung ein zweites Mal: dicht, passt zusammen, lässt sich herausziehen, Naht in Falten oder auf Farbgrenzen, keine Reste der anderen Seite. 7) split_orient dreht jedes Teil für den Druck: '
         'Verbinder zur Platte, wenig sichtbare Stützen, nie eine im Gesicht (split_view mode="print" zeigt es, rosa = Gesicht; stimmt es nicht: split_face). '
         '8) split_finish übernimmt ins Projekt, layout="print" genau so ausgerichtet. '
         'Weniger ist mehr: nur trennen, was den Druck oder das Bemalen leichter macht; nie mitten durch glatte Flächen, wenn eine Falte in der Nähe ist.')
_p = None                    # laufende Sitzung


class Worker:
    def __init__(self, api, obj, win):
        self.api, self.app, self.win, self.obj = api, api.app, win, obj
        if win is None:
            self.s = ss.Session(obj)
            self.s.plate = tuple(api.app.plane)
            self.s.start()
            self.gl = SepGL(api.app.gpu, self.s)
        else:
            while win.s is None and not win.closed:               # das Fenster liest das Modell noch
                self.pump()
            if win.closed:
                raise ValueError('Das Modell lässt sich nicht zerlegen.')
            self.s, self.gl = win.s, win.pgl
        self.views, self.nview = {}, 0
        self.cands = None                                         # feste Nummern der Vorschlaege: [(Figur, Part)]
        self.laid = False                                         # fuer den Druck ausgerichtet (ohne Fenster; sonst gilt win.laid)
        self.at = None                                            # (Figur, Teil, [Part], Stelle) fuer split_grow

    def pump(self):
        import time
        if self.win is not None and not self.win.closed:
            self.win.win.update()
        time.sleep(0.005)

    def pump_tick(self, _f):
        self.pump()

    def oriented(self):
        return self.win.laid if self.win is not None and not self.win.closed else self.laid

    def ready(self):
        if not self.s.wait(self.pump, 240.0):
            raise ValueError('Das Modell wird noch vorbereitet – bitte gleich noch einmal versuchen (split_status zeigt den Fortschritt).')
        self.gl.sync()
        if self.cands is None:
            L, n = self.s.auto_list(False)                        # Paare stehen dahinter, die Nummern bleiben gleich
            seen = {id(p) for _i, p in L}
            rest = [(i, p) for i, g in enumerate(self.s.figs) if g.state == 'ready' for p in g.body.parts if id(p) not in seen and p.q <= 2.6]
            self.cands, self.sure = L + sorted(rest, key=lambda t: t[1].q), n
        return self.s

    def changed(self):
        w = self.win
        if w is not None and not w.closed:
            w.cand = self.at
            w.after_change()

    def shown(self):
        w = self.win
        if w is not None and not w.closed:
            w.cand, w.hot = self.at, None
            w.set_preview(False, False)
            w._show()

    def close(self):
        if self.win is None:
            self.s.close()
            self.gl.release()


def _cur():
    from . import _api, current_window
    global _p
    w = current_window()
    if w is not None:
        if _p is None or _p.win is not w:
            stop()
            _p = Worker(_api, w.obj, w)
        return _p
    if _p is not None and _p.win is not None:
        _p = None
        raise ValueError('Das Fenster „Objekt separieren“ wurde geschlossen. Mit split_start neu beginnen.')
    if _p is None:
        raise ValueError('Es ist kein Objekt in Arbeit. Zuerst split_start mit der ID des Objekts aufrufen (IDs: list_objects).')
    return _p


def stop():
    global _p
    if _p is not None:
        _p.close()
        _p = None


def _r(v, n=2):
    return [round(float(x), n) for x in v]


def _uid(p, part):
    """Teil-Nummer pruefen (oder Name)"""
    ids = {u: p.s.title(u) for u, _g, q in p.s.pieces() if q is not None}
    if isinstance(part, str) and not part.strip().lstrip('-').isdigit():
        hit = [u for u, n in ids.items() if n.lower() == part.strip().lower()]
        if len(hit) == 1:
            return hit[0]
    else:
        if int(part) in ids:
            return int(part)
    raise ValueError('Teil %s gibt es nicht. Vorhanden: %s.' % (part, ', '.join('%d (%s)' % t for t in ids.items())))


def _to_model(p, X):
    """Projekt-mm (zusammengesetzt, jetzige Groesse) -> Modell"""
    return (np.asarray(X, float) - p.gl.mid) / p.s.scale + p.gl.mid


def _to_world(p, X):
    return (np.asarray(X, float) - p.gl.mid) * p.s.scale + p.gl.mid


def _cand(p, nr):
    p.ready()
    n = int(nr)
    if not 1 <= n <= len(p.cands):
        raise ValueError('Vorschlag %s gibt es nicht (1 bis %d, siehe split_candidates).' % (nr, len(p.cands)))
    return p.cands[n - 1]


def _pairs(p):
    """Nachbarglieder mit gemeinsamer Naht (beide Beine)"""
    return [{'candidate': _nr(p, c), 'instead_of': [_nr(p, q) for q in mine]} for i, g in enumerate(p.s.figs) if g.state == 'ready' for c, mine in p.s.pairs(i)]


def _nr(p, part):
    return next((i + 1 for i, (_f, q) in enumerate(p.cands) if q is part), None)


def _err(fn, *a, **k):
    """Rechenfehler als klare Meldung an die KI"""
    try:
        return fn(*a, **k)
    except SepError as ex:
        raise ValueError(str(ex)) from None


# ---------------------------------------------------------------------- Auskunft
def _plug(p, u):
    j = p.s.joint(u)
    if j is None:
        return None
    q = j.plug
    out = {'type': NAMES[q.kind], 'attached_to': u // ss.STEP * ss.STEP + j.b}
    if j.detail:
        out.update(type='foot' if j.move is not None else 'flat', depth_mm=round(q.depth, 2) if j.move is not None else 0.0, wanted_depth_mm=round(j.want, 2), play_mm=round(q.tol, 3))
    if q.kind != 'none':
        out.update(shape={'square': 'square', 'round': 'round', 'hex': 'hex'}[q.shape], thickness_mm=round(2 * q.a, 2), length_mm=round(q.depth, 2), wall_mm=round(q.wall, 2),
                   tolerance_mm=q.tol)
    out['pull_direction'] = _r(q.d, 3)
    out['at'] = _r(p.gl.mid + (np.asarray(q.c) / p.s.scale - p.gl.mid) * p.s.scale)
    if not j.detail and NAMES[j.opt['kind']] != out['type']:
        out['wanted_type'] = NAMES[j.opt['kind']]
    h = p.s.hints(u)
    if h:
        out['warning'] = NOTES[h[0][0]] + ('; ab %d %% Figurgröße passt es' % h[0][1] if h[0][1] else '')
    return out


def _part_row(p, u, full=False):
    s = p.s
    g = s.figs[u // ss.STEP]
    q = g.body.pieces[u % ss.STEP] if g.body else None
    V = g.V if g.body is None else g.body.V[g.body.F[g.body.lab == u % ss.STEP]].reshape(-1, 3)
    W = _to_world(p, V)
    lo, hi = W.min(0), W.max(0)
    row = {'id': u, 'name': s.title(u), 'color': ss.hexc(q.color) if q is not None and q.color is not None else s.color, 'size_mm': _r(hi - lo, 1), 'is_body': u % ss.STEP == 0}
    c = _plug(p, u)
    if c:
        row['connector'] = c
    if full and g.body is not None:
        VV, F = g.body.mesh(u % ss.STEP)
        from .voxel import volume
        row.update(bounds={'min': _r(lo), 'max': _r(hi)}, volume_cm3=round(volume(VV, F) * s.scale ** 3 / 1000, 2), triangles=len(F),
                   connected_to=sorted({u // ss.STEP * ss.STEP + (j.b if j.a == u % ss.STEP else j.a) for j in g.body.joints if u % ss.STEP in (j.a, j.b)}),
                   candidates_inside=[i + 1 for i, (f, c) in enumerate(p.cands or []) if f == u // ss.STEP and s._home(g, s._nodes(g), c) == u % ss.STEP][:40])
    return row


def _parts(p):
    home = p.s.small_home()
    return [_part_row(p, u) for u, g, q in p.s.pieces() if q is not None or (g.state != 'small' and u // ss.STEP not in home)]


def _size(p):
    out = {'percent': round(100 * p.s.scale, 2), 'size_mm': _r(p.s.size(), 1)}
    H = p.s.grow_hint()
    if H:
        out['suggestions'] = [{'wall_mm': h['wall'], 'percent': round(100 * h['scale']), 'size_mm': _r(h['size'], 1), 'tight_connectors': h['tight'],
                               'solved': h['solved'], 'too_big_for_plate': p.s.too_big(h['scale'])} for h in H]
        out['hint'] = 'An manchen Verbindern ist es eng. split_size mit percent aus suggestions vergrößert die ganze Figur – vorher den Nutzer fragen.'
    return out


def _status(p):
    s = p.s
    g = s.busy()
    out = {'object': p.obj.name, 'object_id': p.obj.id, 'ready': s.loaded and g is None, 'window': p.win is not None}
    if g is not None:
        out['progress_percent'] = round(100 * g.progress)
    bad = [q.error for q in s.figs if q.state == 'bad']
    if bad:
        out['errors'] = bad
    if s.note:
        out['note'] = s.note
    if s.colored():
        out['use_colors'] = s.hues
    out['parts'] = _parts(p)
    out['figure'] = _size(p)
    if p.cands is not None:
        L, n = s.auto_list()
        out['recommended_open'] = [k for k in (_nr(p, c) for _f, c in L[:n]) if k]
        out['candidates_total'] = len(p.cands)
        q = _pairs(p)
        if q:
            out['pairs'] = q
    out['selection'] = _sel_info(p) if s.choice is not None else None
    if s.marks:
        out['marked'] = _marks(p)
    s.caves()
    H = [q for q in (_hollow(p, u) for u, _g, r in s.pieces() if r is not None) if q]
    if H:
        out['hollow'] = H
    out['undo_steps'], out['redo_steps'] = len(s.undo), len(s.redo)
    return out


def _marks(p):
    """Das markierte Teil (Magischer Pinsel) oder None"""
    s, q = p.s, p.s.marked()
    if q is None:
        return None
    b, m = s.figs[q[0]].body, s.mark(s.active)
    X = _to_world(p, b.V[b.F[(q[1][b.F] > 0).sum(1) >= 2]].reshape(-1, 3))
    return {'part': q[0] * ss.STEP + q[2], 'area_mm2': round(q[3], 2), 'separate_spots': q[4], 'bounds': {'min': _r(X.min(0)), 'max': _r(X.max(0))},
            'last_spot': {'area_mm2': round(m.area(b), 2), 'edge_found_percent': round(100 * m.on), 'size_step': '%d of %d' % (m.k + 1, m.levels), 'edges': m.kind}}


def _sel_info(p):
    s, c = p.s, p.s.choice
    b = s.figs[c.fi].body
    f = (b.lab == c.pid) & ((c.psi[b.F] > 0).sum(1) >= 2)
    X = _to_world(p, b.V[b.F[f]].reshape(-1, 3))
    out = {'part': c.uid, 'share_of_part_percent': round(100 * s.share(c), 1), 'bounds': {'min': _r(X.min(0)), 'max': _r(X.max(0))}, 'straight_cut': c.flat}
    if c.part is not None:
        out['candidate'] = _nr(p, c.part)
    if p.at is not None:
        out['smaller_available'], out['bigger_available'] = p.at[3] > 0, p.at[3] < len(p.at[2]) - 1
    return out


# ---------------------------------------------------------------------- Bild
def _font(size):
    from PIL import ImageFont
    for f in ('segoeuib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf'):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _spots(lab):
    """Je Nummer im Bild die Stelle mit dem groessten Abstand zum Rand -> {Nummer: (x, y, Radius, Bildpunkte)}"""
    from scipy import ndimage as ndi
    e = np.zeros(lab.shape, bool)
    e[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    e[1:, :] |= lab[1:, :] != lab[:-1, :]
    e[0, :] = e[-1, :] = e[:, 0] = e[:, -1] = True
    d = ndi.distance_transform_edt(~e)
    ids, cnt = np.unique(lab[lab >= 0], return_counts=True)
    if not len(ids):
        return {}
    pos = ndi.maximum_position(d, lab, ids)
    return {int(i): (int(x), int(y), float(d[y, x]), int(c)) for i, c, (y, x) in zip(ids, cnt, pos)}


def _view(p, view=None, yaw=None, pitch=None, mode='parts', explode=None, part=None, candidates=None, center=None, extent=None, width=1000, height=1000, labels=True,
          cam=None):
    from PIL import ImageDraw
    s, g = p.s, p.gl
    s_ = p.ready()
    keep = dict(off=g.off, hidden=g.hidden, sel=g.sel, pre=g.pre, glow=g.glow, rot=g.rot, under=g.under, faces=g.faces, extra=g.extra, own=g.own, marks=g.marks)
    away = (1.0 if mode == 'parts' else 0.0) if explode is None else max(0.0, float(explode))
    try:
        g.off = {i * ss.STEP + k: v for i, q in enumerate(s_.figs) if q.body is not None for k, v in q.body.offsets(away).items()}
        g.glow, g.sel, g.pre, g.own, g.marks = None, None, 0.0, 1.0 if mode in ('colors', 'marks') else 0.0, {}
        g.rot, g.under, g.faces, g.extra = {}, False, {}, None
        if mode == 'print':
            s.lay(p.pump_tick)
            g.sync()
            g.off, g.rot, pins = lay_pose(s, g, commit.home(p.app, s))
            g.under, g.faces = True, s.faces if s.guard else {}
            g.set_extra(pins)
        if part is not None:
            u = _uid(p, part)
            g.hidden = {q for q, _g, _p2 in s.pieces()} - {u}
        rows, label, cols = [], None, bd.COLORS
        if mode == 'candidates':
            nrs = [int(n) for n in candidates] if candidates else [k for k in (_nr(p, c) for _f, c in s.auto_list()[0][:max(p.sure, 1) if not s.undo else s.auto_list()[1]]) if k]
            own = []
            for i, q in enumerate(s.figs):
                own.append(np.full(len(q.body.V) if q.body is not None else len(q.V), -1))
            for n in sorted(nrs, key=lambda n: -_cand(p, n)[1].share):
                fi, c = _cand(p, n)
                own[fi][s.rough(fi, c) > 0] = n
            pal = {n: cols[k % len(cols)] for k, n in enumerate(nrs)}
            for fi, o in enumerate(own):
                rgba = np.zeros((len(o), 4), np.uint8)
                for n in np.unique(o[o > 0]):
                    rgba[o == n] = [*(int(255 * v) for v in pal[int(n)]), 255]
                g.set_pre(fi, rgba)
            g.pre, label = 0.8, own
        elif mode == 'selection' and s.choice is not None:
            c = s.choice
            g.sel = (c.fi, c.pid, 0.85, s.next_color()) if g.set_psi(c.fi, c.psi) else None
        elif mode == 'marks':
            g.sync()
            s.paint_marks(g)
        elif mode in ('plain', 'face', 'colors'):
            g.off = {}
            g.faces = s.faces if mode == 'face' else {}
        if cam is None:
            cam = render.Camera()
            cam.ortho = True
            cam.yaw, cam.pitch = VIEWS[view or 'iso']
            if yaw is not None:
                cam.yaw = float(yaw)
            if pitch is not None:
                cam.pitch = float(pitch)
            cam.set_size(int(width), int(height))
            cam.update()
            g.sync()
            fit_camera(cam, g.points(), 0.92)
            if center is not None:
                cam.target = [float(v) for v in center]
            if extent is not None:                                # sichtbare Hoehe in mm
                cam.dist = max(0.01, cam.k * max(0.5, min(5000.0, float(extent))) / cam.h)
            cam.update()
        lo, hi = g.box()                                          # flache Ansicht: Auge so weit weg, dass nichts davor liegt
        r = float(np.linalg.norm(hi - lo)) + float(np.linalg.norm(np.asarray(cam.target) - (lo + hi) / 2)) + 10.0
        ok = cam.ok
        cam.eye = tuple(cam.target[i] - cam.f[i] * r for i in range(3))
        cam.ok = ok
        img = g.render(cam, p.app.plane, 50, grid=False, bg='#20242c').convert('RGB')
        U, Tr, _z = g.image_ids(cam)
        if mode == 'candidates':
            lab = np.full(U.shape, -1)
            for fi, q in enumerate(s.figs):
                if q.body is not None:
                    m = (U >= 0) & (U // ss.STEP == fi) & (Tr >= 0)
                    lab[m] = label[fi][q.body.F[Tr[m]][:, 0]]
        elif mode == 'marks':
            lab = np.full(U.shape, -1)
            mk = s.marked()
            if mk is not None:
                b = s.figs[mk[0]].body
                m = (U >= 0) & (U // ss.STEP == mk[0]) & (Tr >= 0)
                on = (mk[1][b.F] > 0).sum(1) >= 2
                lab[m] = np.where(on[Tr[m]], 1, -1)
        else:
            lab = U
        spots = _spots(lab)
        if labels and mode not in ('plain', 'face', 'colors'):
            d = ImageDraw.Draw(img)
            for i, (x, y, rad, _n) in spots.items():
                if rad >= 3.5:
                    d.text((x, y), str(i), font=_font(22 if rad > 22 else 16 if rad > 10 else 12), fill='#ffffff', stroke_width=2, stroke_fill='#000000', anchor='mm')
        for i, (x, y, _r2, n) in sorted(spots.items(), key=lambda t: -t[1][3]):
            rows.append({('candidate' if mode == 'candidates' else 'mark' if mode == 'marks' else 'part'): i, 'px': [x, y], 'pixels': n})
        p.nview += 1
        vid = 'v%d' % p.nview
        p.views[vid] = dict(cam=cam, off=g.off, rot=g.rot, hidden=g.hidden, version=s.version, w=img.width, h=img.height)
        while len(p.views) > 8:
            p.views.pop(next(iter(p.views)))
        return img, vid, cam, rows
    finally:
        if g.extra is not keep['extra']:
            g.set_extra(None)
        for k, v in keep.items():
            setattr(g, k, v)
        if p.win is not None and not p.win.closed:
            p.win._show()


def _pic(p, out, mode, **k):
    """Bild an eine Antwort haengen"""
    v = p.views[list(p.views)[-1]] if p.views and mode in ('selection', 'marks') else None
    if v is not None and mode == 'marks' and not k:               # derselbe Ausschnitt: Details sind klein
        k = dict(cam=v['cam'])
    img, vid, _c, _rows = _view(p, mode=mode, **k) if k or v is None else _view(p, mode=mode, yaw=v['cam'].yaw, pitch=v['cam'].pitch, width=v['w'], height=v['h'])
    out.update({'__image__': img, 'view_id': vid})
    return out


def _use_view(p, vid):
    """Ansicht fuer Bildpunkte -> (Kamera, Teil je Bildpunkt, Dreieck je Bildpunkt, Rueckstellung)"""
    if not p.views:
        raise ValueError('Für Bildpunkte zuerst split_view aufrufen (sie gelten für das zuletzt gezeigte Bild oder view_id).')
    if vid and vid not in p.views:
        raise ValueError('Ansicht %s gibt es nicht mehr (vorhanden: %s).' % (vid, ', '.join(p.views)))
    v = p.views[vid or list(p.views)[-1]]
    if v['version'] != p.s.version:
        raise ValueError('Seit dieser Ansicht haben sich die Teile geändert. Bitte split_view neu aufrufen und die Bildpunkte daraus nehmen.')
    return v


class _At:
    """Grafik voruebergehend auf eine gespeicherte Ansicht stellen"""

    def __init__(self, p, v):
        self.g, self.v = p.gl, v

    def __enter__(self):
        self.old = self.g.off, self.g.hidden, self.g.rot
        self.g.off, self.g.hidden, self.g.rot = self.v['off'], self.v['hidden'], self.v['rot']
        return self.v['cam']

    def __exit__(self, *_a):
        self.g.off, self.g.hidden, self.g.rot = self.old


def t_start(api, id, show_window=True, use_colors=None):  # noqa: A002
    from . import current_window, open_window, usable
    global _p
    o = next((q for q in api.app.objs if q.id == id), None)
    if o is None:
        raise ValueError('Objekt %s gibt es nicht (list_objects zeigt die IDs).' % id)
    if usable(o):
        raise ValueError(usable(o))
    if api.app.gpu is None:
        raise ValueError('Objekt separieren braucht die Grafikkarte (OpenGL 3.3).')
    w = current_window()
    if w is not None:
        if w.oid != id:
            raise ValueError('Gerade ist „%s“ (ID %d) in Arbeit – zuerst split_finish.' % (w.obj.name, w.oid))
        p = _cur()
    elif _p is not None and _p.win is None and _p.obj.id == id:
        p = _p
    else:
        if _p is not None and _p.win is None and _p.s.undo:
            raise ValueError('Gerade ist „%s“ (ID %d) in Arbeit – zuerst split_finish.' % (_p.obj.name, _p.obj.id))
        stop()
        p = _p = _err(Worker, api, o, open_window(o) if show_window else None)
    if use_colors is not None and bool(use_colors) != p.s.hues:   # neu suchen: nur solange nichts getrennt ist
        if p.win is not None:
            p.win.v_hues.set(bool(use_colors))
            p.win.set_hues(bool(use_colors))
        else:
            p.s.set_hues(bool(use_colors))
        if p.s.hues != bool(use_colors):
            raise ValueError('use_colors lässt sich nur ändern, solange nichts getrennt ist (split_undo oder split_join).')
        p.cands = p.at = None
    _err(p.ready)
    out = _status(p)
    out.update(front='vorn = -Y (view "front")', guide=GUIDE)
    return out


def t_status(_a):
    return _status(_cur())


def t_view(_a, mode='parts', **k):
    p = _cur()
    img, vid, cam, rows = _view(p, mode=mode, **k)
    return {'__image__': img, 'view_id': vid, 'mode': mode, 'width': img.width, 'height': img.height, 'visible': rows,
            'camera': {'yaw': round(cam.yaw, 1), 'pitch': round(cam.pitch, 1), 'center': _r(cam.target), 'extent_mm': round(cam.h / cam.ok, 2)}}


def t_candidates(_a, part=None, only_recommended=False, min_share=0.0, limit=40):
    p = _cur()
    s = p.ready()
    want = _uid(p, part) if part is not None else None
    L, n = s.auto_list()
    good = {id(c) for _f, c in L[:n]}
    pq = {id(p.cands[q['candidate'] - 1][1]): q['instead_of'] for q in _pairs(p)}
    rows = []
    for i, (fi, c) in enumerate(p.cands):
        g = s.figs[fi]
        pid = s._home(g, s._nodes(g), c)
        if pid is None or want is not None and fi * ss.STEP + pid != want or only_recommended and id(c) not in good or c.share < min_share / 100.0:
            continue
        rows.append({'candidate': i + 1, 'recommended': id(c) in good, **({'pair_of': pq[id(c)]} if id(c) in pq else {}), 'in_part': fi * ss.STEP + pid, 'share_percent': round(100 * c.share, 1),
                     'seam_quality': 'sehr gut' if c.q < 0.6 else 'gut' if c.q <= 0.85 else 'brauchbar' if c.q < 1.5 else 'schwach', 'seam_value': round(float(c.q), 2),
                     'center': _r(_to_world(p, c.center), 1),
                     'thickness_at_seam_mm': round(2 * float(c.r) * s.scale, 1),
                     'contains': [k + 1 for k, (f, q) in enumerate(p.cands) if f == fi and q is not c and q.share < c.share and k < 60 and (q.m & c.m).sum() > 0.95 * q.m.sum()][:12]})
    return {'candidates': rows[:int(limit)], 'total': len(rows), 'note': 'seam_value: kleiner = schärfere Falte rundherum. contains: diese kleineren Vorschläge liegen darin.'}


# ---------------------------------------------------------------------- Auswaehlen
def _faces_mask(p, U, T, inside):
    """Sichtbare Dreiecke unter den Bildpunkten inside -> (Figur, Teil, bool je Punkt) des haeufigsten Teils"""
    m = inside & (U >= 0) & (T >= 0)
    if not m.any():
        raise ValueError('An diesen Bildpunkten ist keine Oberfläche.')
    u = int(np.bincount(U[m]).argmax())
    b = p.s.figs[u // ss.STEP].body
    x = np.zeros(len(b.V), bool)
    x[b.F[np.unique(T[m & (U == u)])].ravel()] = True
    return u, x


def _inside(poly, W, H):
    from PIL import Image, ImageDraw
    im = Image.new('1', (W, H))
    ImageDraw.Draw(im).polygon([(float(a), float(b)) for a, b in poly], fill=1)
    return np.asarray(im, bool)


def t_select(_a, candidate=None, pixel=None, point=None, polygon=None, brush_points=None, brush_radius=3.0, box=None, part=None, through=False, combine='new', snap=True, view_id=None,
             return_view=True):
    p = _cur()
    s = p.ready()
    given = [k for k, v in dict(candidate=candidate, pixel=pixel, point=point, polygon=polygon, brush_points=brush_points, box=box).items() if v is not None]
    if len(given) != 1:
        raise ValueError('Bitte genau eine Auswahl angeben: candidate, pixel, point, polygon, brush_points oder box.')
    old = s.choice
    if candidate is not None:
        fi, c = _cand(p, candidate)
        g = s.figs[fi]
        pid = s._home(g, s._nodes(g), c)
        if pid is None:
            raise ValueError('Vorschlag %d ist schon abgetrennt.' % candidate)
        _err(s.pick, fi, pid, c)
        node = int(np.flatnonzero(c.m & (s._nodes(g) == pid))[0])
        ps, _i = s.options_at(fi, pid, node)
        p.at = (fi, pid, ps, ps.index(c)) if any(q is c for q in ps) else (fi, pid, [c], 0)
    elif pixel is not None or point is not None:
        if pixel is not None:
            v = _use_view(p, view_id)
            with _At(p, v) as cam:
                h = p.gl.pick(cam, pixel[0], pixel[1], 4)
            if h is None or h.tri < 0:
                raise ValueError('Am Bildpunkt %s ist keine Oberfläche einer Figur.' % list(pixel))
            u, b = h.uid, s.figs[h.uid // ss.STEP].body
            node = int(b.lb[b.F[h.tri][0]])
        else:
            u, _k, node = _nearest(p, point, part)
        ps, i = s.options_at(u // ss.STEP, u % ss.STEP, node)
        if not ps:
            raise ValueError('Hier ist kein natürlicher Übergang. Mit polygon, brush_points, split_line oder split_plane frei trennen.')
        p.at = (u // ss.STEP, u % ss.STEP, ps, i)
        _err(s.pick, u // ss.STEP, u % ss.STEP, ps[i])
    else:
        if polygon is not None:
            v = _use_view(p, view_id)
            with _At(p, v) as cam:
                U, T, _z = p.gl.image_ids(cam)
                ins = _inside(polygon, v['w'], v['h'])
                u, x = _faces_mask(p, U, T, ins)
                if part is not None and u != _uid(p, part):
                    u, x = _faces_mask(p, np.where(U == _uid(p, part), U, -1), T, ins)
                if through:                                       # ganz hindurch: alle Punkte des Teils im Umriss
                    b = s.figs[u // ss.STEP].body
                    q, _d = p.gl.project(cam, p.gl.to_world(b.V, u))
                    k = ((q >= 0) & (q < [v['w'], v['h']])).all(1)
                    x[k] |= ins[q[k, 1].astype(int), q[k, 0].astype(int)]
        elif box is not None:
            lo, hi = _to_model(p, box['min']), _to_model(p, box['max'])
            if part is None:
                n = {q: int(((s.figs[q // ss.STEP].body.V >= lo) & (s.figs[q // ss.STEP].body.V <= hi)).all(1)[np.unique(s.figs[q // ss.STEP].body.F[
                    s.figs[q // ss.STEP].body.lab == q % ss.STEP])].sum()) for q, _g, r in s.pieces() if r is not None}
                u = max(n, key=n.get)
                if not n[u]:
                    raise ValueError('In diesem Kasten liegt nichts von der Figur.')
            else:
                u = _uid(p, part)
            b = s.figs[u // ss.STEP].body
            x = ((b.V >= lo) & (b.V <= hi)).all(1)
        else:
            u = None
            for q in brush_points:
                u2, tri, _n = _nearest(p, q, part if part is not None else u)
                u = u2 if u is None else u
                b = s.figs[u // ss.STEP].body
                k = brush(b, u % ss.STEP, tri, _to_model(p, q), max(0.05, float(brush_radius)) / s.scale)
                if q is brush_points[0]:
                    x = np.zeros(len(b.V), bool)
                x[k] = True
        if combine != 'new':
            if old is None or old.uid != u:
                raise ValueError('combine="%s" braucht eine vorhandene Auswahl im selben Teil.' % combine)
            x = (old.psi > 0) | x if combine == 'add' else (old.psi > 0) & ~x if combine == 'subtract' else (old.psi > 0) & x
        p.at = None
        _err(s.pick_mask, u // ss.STEP, u % ss.STEP, x, bool(snap))
    p.shown()
    out = {'selected': _sel_info(p), 'next': 'split_cut trennt die Auswahl ab; split_grow macht sie kleiner oder größer.'}
    return _pic(p, out, 'selection') if return_view else out


def _nearest(p, point, part=None):
    """Naechste Stelle der Oberflaeche -> (Teil, Dreieck, Knoten)"""
    X, s = _to_model(p, point), p.s
    want = _uid(p, part) if part is not None else None
    best = None
    for i, g in enumerate(s.figs):
        if g.body is None or want is not None and want // ss.STEP != i:
            continue
        b = g.body
        f = np.arange(len(b.F)) if want is None else np.flatnonzero(b.lab == want % ss.STEP)
        d = ((b.V[b.F[f]].mean(1) - X) ** 2).sum(1)
        k = int(np.argmin(d))
        if best is None or d[k] < best[0]:
            best = (float(d[k]), i * ss.STEP + int(b.lab[f[k]]), int(f[k]), int(b.lb[b.F[f[k]][0]]))
    if best is None:
        raise ValueError('Keine Figur vorhanden.')
    return best[1:]


def t_grow(_a, steps=1, return_view=True):
    p = _cur()
    if p.s.choice is None or p.at is None:
        raise ValueError('Das geht nur nach split_select mit candidate, pixel oder point.')
    fi, pid, ps, i = p.at
    k = min(len(ps) - 1, max(0, i + int(steps)))
    if k == i:
        raise ValueError('%s geht es an dieser Stelle nicht.' % ('Größer' if steps > 0 else 'Kleiner'))
    p.at = (fi, pid, ps, k)
    _err(p.s.pick, fi, pid, ps[k])
    p.shown()
    out = {'selected': _sel_info(p)}
    return _pic(p, out, 'selection') if return_view else out


def t_deselect(_a):
    p = _cur()
    p.s.choice = p.at = None
    p.shown()
    return {'selected': None}


def t_line(_a, start, end, snap=False, view_id=None, return_view=True):
    p = _cur()
    p.ready()
    v = _use_view(p, view_id)
    with _At(p, v) as cam:
        _err(line_choice, p.s, p.gl, cam, start, end, bool(snap))
    p.at = None
    p.shown()
    out = {'selected': _sel_info(p), 'next': 'split_cut trennt die Auswahl ab.'}
    return _pic(p, out, 'selection') if return_view else out


def t_seam(_a, points=None, pixels=None, ring=None, part=None, snap=True, view_id=None, return_view=True):
    p = _cur()
    s = p.ready()
    if (points is None) == (pixels is None):
        raise ValueError('Bitte entweder points (mm) oder pixels (Bildpunkte) angeben.')
    v = _use_view(p, view_id) if pixels is not None else None
    N = []
    if pixels is not None:
        want = _uid(p, part) if part is not None else None
        with _At(p, v) as cam:
            for q in pixels:
                h = p.gl.pick(cam, q[0], q[1], 4)
                if h is None or h.tri < 0:
                    raise ValueError('Am Bildpunkt %s ist keine Oberfläche einer Figur.' % list(q))
                want = h.uid if want is None else want
                if h.uid != want:
                    raise ValueError('Der Bildpunkt %s liegt auf einem anderen Teil.' % list(q))
                b = s.figs[want // ss.STEP].body
                N.append(int(b.lb[b.F[h.tri][0]]))
        u = want
    else:
        u = _uid(p, part) if part is not None else None
        for q in points:
            k, _t, n = _nearest(p, q, part if u is None else u)
            u = k if u is None else u
            N.append(n)
    fi, pid = u // ss.STEP, u % ss.STEP
    g = s.figs[fi]
    b, nodes = g.body, s._nodes(g)
    w = pt.Path(b, pid, nodes, bool(snap))
    for n in N:
        _err(w.add, pt.near_fold(b, n, 0.01 * b.skin.size, nodes == pid) if snap else n)

    def back():
        if v is not None:
            with _At(p, v) as cam:
                return far(p.gl, cam, s, fi, w)
        X = w.middle()                                            # ohne Bild: von dort gerade durch das Teil hindurch
        n = b.skin.nq[int(np.argmin(np.where(nodes == pid, ((b.skin.P - X) ** 2).sum(1), np.inf)))]
        return pt.behind(b, pid, X + n * b.skin.size, -n, X)
    _err(s.pick_path, fi, w, bool(ring), back)
    p.at = None
    p.shown()
    out = {'selected': _sel_info(p), 'next': 'split_cut trennt die Auswahl ab. Verläuft die Naht hinten falsch: mehr Punkte rund um das Teil angeben und ring=true.'}
    return _pic(p, out, 'selection') if return_view else out


def t_plane(_a, point, normal=None, axis=None, part=None, radius=None, snap=False, return_view=True):
    p = _cur()
    s = p.ready()
    n = normal if normal is not None else {'x': (1, 0, 0), 'y': (0, 1, 0), 'z': (0, 0, 1)}.get(str(axis or '').lower())
    if n is None or np.linalg.norm(n) < 1e-9:
        raise ValueError('Bitte axis ("x", "y", "z") oder normal [x, y, z] angeben.')
    u = _uid(p, part) if part is not None else _nearest(p, point)[0]
    o = _to_model(p, point)
    only = None if radius is None else lambda C: ((C - o) ** 2).sum(1) <= (float(radius) / s.scale) ** 2
    _err(s.pick_plane, u // ss.STEP, u % ss.STEP, o, n, only, bool(snap))
    p.at = None
    p.shown()
    out = {'selected': _sel_info(p), 'next': 'split_cut trennt die Auswahl ab. Trifft die Ebene mehr als gewollt: radius (mm um point) angeben.'}
    return _pic(p, out, 'selection') if return_view else out


# ---------------------------------------------------------------------- Trennen
def _options(k):
    """Angaben der KI -> Verbinder-Einstellungen"""
    out = {}
    if k.get('type') is not None:
        out['kind'] = KINDS[k['type']]
    if k.get('shape') is not None:
        out['shape'] = k['shape']
    for a, b, lo, hi, f in (('tolerance', 'tol', 0.0, 2.0, 1.0), ('thickness_percent', 'size', 20.0, 200.0, 0.01), ('length_percent', 'depth', 20.0, 250.0, 0.01), ('inner_gap', 'gap', 0.0, 1.0, 1.0)):
        if k.get(a) is not None:
            v = float(k[a])
            if not lo <= v <= hi:
                raise ValueError('%s muss zwischen %g und %g liegen.' % (a, lo, hi))
            out[b] = v * f
    return out


def t_cut(_a, candidate=None, name=None, color=None, return_view=True, **conn):
    p = _cur()
    s = p.ready()
    if candidate is not None:
        t_select(None, candidate=candidate, return_view=False)
    if s.choice is None:
        raise ValueError('Es ist nichts ausgewählt: zuerst split_select, split_line oder split_plane – oder candidate angeben.')
    u = _err(s.cut, None, _options(conn), (name or '').strip() or None)
    if color:
        s.recolor(u, _color(color))
        s.bundle(2)
    p.at = None
    p.changed()
    out = {'new_part': _part_row(p, u), 'figure': _size(p)}
    return _pic(p, out, 'parts', view='iso') if return_view else out


def _color(c):
    import re
    if not re.fullmatch(r'#?[0-9a-fA-F]{6}', str(c).strip()):
        raise ValueError('Farbe bitte als Hex angeben, zum Beispiel #d7a12c.')
    return ss.rgb(str(c).strip())


def t_auto(_a, count=None, candidates=None, pairs=None, preview=False, return_view=True, **conn):
    p = _cur()
    s = p.ready()
    if pairs is not None:
        s.together = pairs == 'together'
        if p.win is not None:
            p.win.v_pairs.set(s.together)
            p.win.st['pairs'] = s.together
    L, n = s.auto_list()
    if candidates:
        items = [_cand(p, c) for c in candidates]
    else:
        items = L[:n if count is None else max(1, min(len(L), int(count)))]
    if not items:
        return {'cut': [], 'note': 'Es gibt keine weiteren empfohlenen Trennungen. split_candidates zeigt alle Möglichkeiten.'}
    if preview:
        nrs = [_nr(p, c) for _f, c in items]
        out = {'would_cut': nrs}
        return _pic(p, out, 'candidates', candidates=nrs) if return_view else out
    n0 = len(s.undo)

    def tick(_f):
        if p.win is not None and not p.win.closed:
            p.win.spread()
            p.pump()
    done, bad = s.auto(items, _options(conn), tick)
    if len(s.undo) - n0 > 1:
        s.bundle(len(s.undo) - n0)
    p.at = None
    p.changed()
    out = {'cut': [_part_row(p, u) for u in done], 'failed': bad, 'figure': _size(p), 'next': 'split_rename gibt den Teilen sinnvolle Namen, split_check prüft alles.'}
    return _pic(p, out, 'parts', view='iso') if return_view else out


def t_connector(_a, part=None, all_parts=False, depth_mm=None, return_view=False, **conn):
    p = _cur()
    s = p.ready()
    kw = _options(conn)
    if depth_mm is not None and not all_parts:
        if not 0.2 <= float(depth_mm) <= 50:
            raise ValueError('depth_mm muss zwischen 0.2 und 50 liegen.')
        kw['deep'] = float(depth_mm)
    if not kw:
        raise ValueError('Bitte mindestens eine Einstellung angeben: type, shape, tolerance, thickness_percent, length_percent, inner_gap.')
    if all_parts:
        s.opt.update(kw)
        _err(s.connector_all, **kw)
        if p.win is not None:
            p.win.st.update(kw)
        out = {'connectors': [{'id': u, 'name': s.title(u), **(_plug(p, u) or {})} for u, _g, q in s.pieces() if q is not None and s.joint(u) is not None], 'applies_to_new_parts': True}
    else:
        if part is None:
            raise ValueError('Bitte part (Nummer oder Name) angeben – oder all_parts=true.')
        u = _uid(p, part)
        _err(s.connector, u, **kw)
        out = {'id': u, 'name': s.title(u), 'connector': _plug(p, u)}
    out['figure'] = _size(p)
    p.changed()
    return _pic(p, out, 'parts', view='iso') if return_view else out


def t_size(_a, percent=None, height_mm=None, longest_mm=None, wall_mm=None, return_view=False):
    p = _cur()
    s = p.ready()
    given = [v for v in (percent, height_mm, longest_mm, wall_mm) if v is not None]
    if len(given) > 1:
        raise ValueError('Bitte nur eine Angabe: percent, height_mm, longest_mm oder wall_mm.')
    if given:
        base = s.size() / s.scale
        if percent is not None:
            z = float(percent) / 100
        elif height_mm is not None:
            z = float(height_mm) / float(base[2])
        elif longest_mm is not None:
            z = float(longest_mm) / float(base.max())
        else:
            h = next((h for h in s.grow_hint() if h['wall'] >= float(wall_mm) - 1e-6), None)
            if h is None:
                return dict(_size(p), note='Rings um die Verbinder ist schon genug Wand; die Figur bleibt, wie sie ist.')
            z = h['scale']
        _err(s.resize, z)
        p.changed()
    out = _size(p)
    if given:
        out['connectors'] = [{'id': u, 'name': s.title(u), **(_plug(p, u) or {})} for u, _g, q in s.pieces() if q is not None and s.joint(u) is not None]
    return _pic(p, out, 'parts', view='iso') if return_view else out


def t_join(_a, part):
    p = _cur()
    u = _uid(p, part)
    _err(p.s.join, u)
    p.at = None
    p.changed()
    return {'joined': u, 'parts': _parts(p)}


def t_rename(_a, parts):
    p = _cur()
    s = p.s
    todo = []
    for q in parts:                                               # erst alles pruefen, dann aendern
        if not q.get('name') and not q.get('color'):
            raise ValueError('Bitte je Teil name und/oder color angeben.')
        todo.append((_uid(p, q['part']), (q.get('name') or '').strip(), _color(q['color']) if q.get('color') else None))
    n0 = len(s.undo)
    for u, name, col in todo:
        if name:
            s.rename(u, name)
        if col:
            s.recolor(u, col)
    if len(s.undo) - n0 > 1:
        s.bundle(len(s.undo) - n0)
    p.changed()
    return {'parts': [{'id': r['id'], 'name': r['name'], 'color': r['color']} for r in _parts(p)]}


def t_part(_a, part):
    p = _cur()
    p.ready()
    return _part_row(p, _uid(p, part), True)


def t_check(_a, part=None):
    p = _cur()
    s = p.ready()
    rows = [dict(r) for r in s.verify(_uid(p, part) if part is not None else None)]
    for r in rows:
        q, t = r.pop('seam'), r.pop('trouble')
        if q is not None:
            r['seam'] = {'length_mm': round(q['length'], 1), 'in_crease_or_color_edge_percent': round(100 * q['on']), 'longest_bare_mm': round(q['bare'], 1)}
            if q['place'] is not None:
                r['seam']['bare_at'] = _r(_to_world(p, np.asarray(q['place'])[None])[0])
            if q['scraps']:
                r['seam']['scraps'] = [{'area_mm2': round(a, 1), 'at': _r(_to_world(p, np.asarray(c)[None])[0])} for a, c in q['scraps'][:5]]
        if t:
            r['problem'] = TROUBLE[t]
        r['name'] = s.title(r['id'])
        c = _plug(p, r['id'])
        r['connector'] = c['type'] if c else None
        if c and 'wall_mm' in c:
            r['wall_mm'] = c['wall_mm']
        if c and 'warning' in c:
            r['warning'] = c['warning']
    bad = [r['name'] for r in rows if 'problem' in r]
    if p.win is not None and not p.win.closed:
        p.win.refresh()
    return {'all_ok': not bad, 'problems': bad, 'parts': rows, 'figure': _size(p),
            'legend': 'closed = druckbar geschlossen; fits = zusammengesteckt keine Überschneidung; pulls_out = lässt sich gerade herausziehen (mm³ = größte Überschneidung); seam = Lage der Naht. Farben können Fehler haben: '
                      'scraps und bare_at mit split_view ansehen, bevor du etwas änderst.'}


def t_mark(_a, points=None, pixels=None, brush_mm=None, not_part=False, edges=None, steps=None, delete=False, part=None, view_id=None, return_view=True):
    p = _cur()
    s = p.ready()
    if points is not None and pixels is not None:
        raise ValueError('Bitte entweder points (mm) oder pixels (Bildpunkte) angeben.')
    if delete:
        s.mark_drop()
    elif points is not None or pixels is not None:
        r = float(brush_mm) if brush_mm is not None else 0.012 * float(max(s.size()))
        if not 0.05 <= r <= 50:
            raise ValueError('brush_mm muss zwischen 0.05 und 50 liegen.')
        want, X, N = _uid(p, part) if part is not None else None, [], []
        if pixels is not None:
            v = _use_view(p, view_id)
            with _At(p, v) as cam:
                Q = [np.asarray(pixels[0], float)]
                for a, b in zip(pixels, pixels[1:]):              # Strich ohne Luecken
                    a, b = np.asarray(a, float), np.asarray(b, float)
                    n = max(1, int(np.ceil(np.linalg.norm(b - a) / 5)))
                    Q += [a + (b - a) * i / n for i in range(1, n + 1)]
                for q in Q:
                    h = p.gl.pick(cam, q[0], q[1], 3)
                    if h is None or h.tri < 0 or want is not None and h.uid != want:
                        continue
                    want = h.uid
                    X.append(np.asarray(h.model, float))
                    N.append(int(s.figs[want // ss.STEP].body.F[h.tri][0]))
            if not X:
                raise ValueError('An diesen Bildpunkten ist keine Oberfläche einer Figur.')
        else:
            k0, _t, _n = _nearest(p, points[0], want)
            want = k0
            b = s.figs[want // ss.STEP].body
            f = np.flatnonzero(b.lab == want % ss.STEP)
            t, Q = cKDTree(b.V[b.F[f]].mean(1)), [_to_model(p, points[0])]
            for a, c in zip(points, points[1:]):
                a, c = _to_model(p, a), _to_model(p, c)
                n = max(1, int(np.ceil(np.linalg.norm(c - a) * s.scale / (0.4 * r))))
                Q += [a + (c - a) * i / n for i in range(1, min(n, 400) + 1)]
            for i in t.query(np.array(Q))[1]:
                X.append(b.V[b.F[f[i]]].mean(0))
                N.append(int(b.F[f[i]][0]))
        fi = want // ss.STEP
        s.mark_set(_err(s.mark_stroke, fi, want % ss.STEP, np.array(X), r / s.scale, bool(not_part), edges or 'auto', N))
    elif edges is not None and s.active is not None:
        s.mark_set(_err(s.mark_kind, edges))
    elif steps is None or s.active is None:
        raise ValueError('Bitte points oder pixels angeben – oder zu dem, was markiert ist, steps, edges oder delete.')
    if steps and s.active is not None and not delete:
        for i in range(min(20, abs(int(steps)))):
            q = _err(s.mark_level, 1 if steps > 0 else -1)
            if q is None:
                if not i:
                    raise ValueError('%s geht es an dieser Stelle nicht.' % ('Größer' if steps > 0 else 'Kleiner'))
                break
            s.mark_set(q)
    if p.win is not None and not p.win.closed and not p.win.magic_on():      # der Nutzer sieht, was markiert ist
        p.win.set_tool('magic')
    p.at = None
    p.shown()
    out = {'marked': _marks(p), 'next': 'Noch ist nichts getrennt. Weitere Striche gehören zum selben Teil. Übergelaufen: not_part=true auf die falsche Stelle; zu klein oder zu groß: steps. '
           'split_mark_cut trennt es heraus, erst danach beginnt das nächste Teil.'}
    return _pic(p, out, 'marks') if return_view and s.marks else out


def t_mark_cut(_a, depth_mm=None, play_mm=None, name=None, return_view=True):
    p = _cur()
    s = p.ready()
    for a, v, lo, hi in (('depth_mm', depth_mm, 0.2, 50), ('play_mm', play_mm, 0.0, 2.0)):
        if v is not None and not lo <= float(v) <= hi:
            raise ValueError('%s muss zwischen %g und %g liegen.' % (a, lo, hi))
    u = _err(s.mark_cut, float(depth_mm if depth_mm is not None else 2.0), float(play_mm if play_mm is not None else 0.15))
    if str(name or '').strip():
        s.rename(u, str(name).strip())
    p.at = None
    p.changed()
    t = next((r['trouble'] for r in s.verify(u)), None)
    out = {'new_part': dict(_part_row(p, u), **({'problem': TROUBLE[t]} if t else {})), 'next': 'Der nächste Strich mit split_mark beginnt ein neues Teil.'}
    return _pic(p, out, 'parts', view='iso') if return_view else out


def _hollow(p, u):
    """Angaben zum Hohlraum eines Teils oder None"""
    q = p.s.cave(u)
    if q is None:
        return None
    if isinstance(q, str):
        return {'problem': q}
    out = {'part': u, 'wall_mm': q['wall'], 'cavity_cm3': round(q['volume'], 2), 'cavity_size_mm': list(q['size']), 'open_windows': q['openings'],
           'largest_opening_mm': [float(x) for x in q['opening']]}
    if q['closed']:
        out['windows_without_room_behind'] = q['closed']
    return out


def t_hollow(_a, on=True, wall_mm=None, part=None, return_view=False):
    p = _cur()
    s = p.ready()
    lo, hi = cavity.WALL
    if wall_mm is not None and not lo <= float(wall_mm) <= hi:
        raise ValueError('wall_mm muss zwischen %g und %g liegen.' % (lo, hi))
    u = s.hollow_at(_uid(p, part) if part is not None else None)
    if u is None and on and s.marks:                              # nur markiert: gleich heraustrennen
        _err(s.mark_cut)
        u = s.hollow_at()
    if u is None:
        raise ValueError('Dafür muss zuerst ein Fenster markiert oder herausgetrennt sein (split_mark, split_mark_cut): Durch seine Öffnung kommt man innen heran.')
    _err(s.hollow, u, (float(wall_mm) if wall_mm is not None else s.piece(u).hollow or 2.0) if on else None)
    p.at = None
    p.changed()
    out = {'hollow': _hollow(p, u)}
    return _pic(p, out, 'parts', view='iso') if return_view else out


def t_undo(_a, steps=1, redo=False, marks=False):
    p = _cur()
    n = 0
    if marks:                                                     # nur Schritte des Magischen Pinsels
        while n < max(1, min(60, int(steps))) and p.s.mark_step(not redo):
            n += 1
        p.shown()
        return {'steps_done': n, 'marked': _marks(p), 'undo_steps': len(p.s.mundo), 'redo_steps': len(p.s.mredo)}
    for _ in range(max(1, min(60, int(steps)))):
        if not p.s.step(not redo):
            break
        n += 1
    p.at = None
    p.changed()
    return {'steps_done': n, 'parts': _parts(p), 'undo_steps': len(p.s.undo), 'redo_steps': len(p.s.redo)}


def _orient(p):
    """Wie liegen die Teile? (nach s.lay())"""
    s, rows = p.s, []
    for u in s.laid:
        L, n = s.lay_list(u)
        rows.append({'part': u, 'name': T_('Stift') if isinstance(u, str) else s.title(u), 'choice': n + 1, 'choices': [
            {'choice': i + 1, 'joint_tilt_deg': round(r['tilt']), 'visible_support_mm2': round(r['seen']), 'hidden_support_mm2': round(r['hidden']), 'face_overhang_mm2': round(r['face'], 1),
             'visible_on_plate_mm2': round(r['flat'], 1), 'support_cm3': round(r['volume'] / 1000, 1), 'height_mm': round(r['height'], 1), 'direction': _r(r['down'], 3)} for i, r in enumerate(L)]})
    q = s.lay_sum()
    out = {'oriented': True, 'parts': rows, 'total': {'visible_support_mm2': round(q['seen']), 'visible_before_mm2': round(q['seen_before']), 'hidden_support_mm2': round(q['hidden']),
                                                     'support_cm3': round(q['volume'] / 1000, 1), 'support_before_cm3': round(q['before'] / 1000, 1), 'face_overhang_mm2': round(q['face'], 1), 'face_overhang_before_mm2': round(q['face_before'], 1)},
           'fits_on_plate': q['fits'], 'faces': _face_info(p)}
    if any(not v for v in s.sure.values()) and s.guard:
        out['warning'] = 'Das Gesicht wurde nicht sicher erkannt. Bild ansehen (rosa Fläche) und mit split_face auf die Nase zeigen.'
    return out


def T_(t):
    from hc.i18n import T
    return T(t)


def _face_info(p):
    s = p.s
    return {'protected': s.guard, 'list': [{'figure': i, 'center': _r(_to_world(p, c)), 'direction': _r(f, 3), 'radius_mm': round(float(r) * s.scale, 1), 'sure': bool(s.sure.get(i))}
                                           for i, F in s.faces.items() for c, f, r, _m in F]}


def t_orient(_a, on=True, part=None, choice=None, direction=None, return_view=True):
    p = _cur()
    s = p.ready()
    w = p.win if p.win is not None and not p.win.closed else None
    if not on:
        p.laid = False
        if w is not None:
            w.lay(False)
        return {'oriented': False}
    if w is not None and not w.laid:
        w.lay(True)
        if not w.laid:
            raise ValueError('Ausrichten ist gerade nicht möglich, bitte gleich noch einmal versuchen.')
    else:
        _err(s.lay, p.pump_tick)
    p.laid = True
    if choice is not None or direction is not None:
        if part is None:
            raise ValueError('choice und direction gelten für ein Teil: bitte part angeben.')
        u = _uid(p, part)
        if direction is not None:
            _err(s.lay_dir, u, direction)
        else:
            n = len(s.lay_list(u)[0])
            if not 1 <= int(choice) <= n:
                raise ValueError('Lage %s gibt es nicht (1 bis %d).' % (choice, n))
            s.lay_pick(u, int(choice) - 1)
        if w is not None:
            w.refresh()
            w.spread()
    out = _orient(p)
    return _pic(p, out, 'print') if return_view else out


def t_face(_a, pixel=None, point=None, radius=None, direction=None, add=False, protect=True, view_id=None, return_view=True):
    p = _cur()
    s = p.ready()
    s.guard = bool(protect)
    if pixel is not None or point is not None:
        if pixel is not None:
            v = _use_view(p, view_id)
            with _At(p, v) as cam:
                h = p.gl.pick(cam, pixel[0], pixel[1], 4)
            if h is None or h.tri < 0:
                raise ValueError('Am Bildpunkt %s ist keine Oberfläche einer Figur.' % list(pixel))
            fi, x = h.uid // ss.STEP, h.model
        else:
            u, tri, _k = _nearest(p, point)
            fi, b = u // ss.STEP, s.figs[u // ss.STEP].body
            x = b.V[b.F[tri]].mean(0)
        _err(s.set_face, fi, x, None if radius is None else float(radius) / s.scale, direction, bool(add))
    else:
        s.find_faces()
    if p.win is not None and not p.win.closed:
        p.win.point_face(False)
        p.win.after_change()
    out = _face_info(p)
    if return_view and out['list']:
        f = out['list'][-1]['direction']
        return _pic(p, out, 'print' if p.oriented() else 'face', **({} if p.oriented() else dict(yaw=float(np.degrees(np.arctan2(f[1], f[0]))), pitch=5.0)))
    return out


def t_finish(api, apply=True, layout=None, colors=None):
    global _p
    p = _cur()
    s = p.s
    if apply and not s.undo:
        apply = False
        note = 'Es wurde nichts getrennt oder geändert, das Objekt ist unverändert.'
    else:
        note = 'Verworfen, das Objekt ist unverändert.'
    if not apply:
        if p.win is not None:
            p.win.close()
        else:
            p.close()
        _p = None
        return {'applied': False, 'note': note}
    layout = layout or ('print' if p.oriented() else 'assembled')
    spread, keep = layout == 'on_plate', s.colorful if colors is None else colors == 'original'
    if layout == 'print':
        t_orient(api, return_view=False)
    if p.win is not None:
        p.win.st.update(spread=spread)
        if colors is not None:
            p.win.set_keep(keep)
        p.win.laid = layout == 'print'
        new = p.win.apply()
        if new is None:
            raise ValueError('Übernehmen ist fehlgeschlagen.')
    else:
        new = commit.to_project(api, s, spread, keep, layout == 'print')
        p.close()
    _p = None
    return {'applied': True, 'objects': [{'id': o.id, 'name': o.name, 'color': o.color, 'size_mm': _r(o.size, 1)} for o in new],
            'next': 'Jedes Teil ist jetzt ein eigenes Objekt. undo holt das ganze Objekt zurück, save_scene speichert.'}


def register(api):
    def S(props=None, req=()):
        return {'type': 'object', 'properties': props or {}, 'required': list(req)}

    def add(name, desc, schema, fn, write=True, title=None):
        api.add_mcp_tool(name, 'Objekt separieren: ' + desc, schema, lambda **a: fn(api, **a), write, title)
    num, yes, whole = {'type': 'number'}, {'type': 'boolean'}, {'type': 'integer'}
    px = {'type': 'array', 'items': num, 'minItems': 2, 'maxItems': 2}
    v3 = {'type': 'array', 'items': num, 'minItems': 3, 'maxItems': 3}
    part = {'type': ['integer', 'string'], 'description': 'Nummer oder Name des Teils (split_status)'}
    ret = {'type': 'boolean', 'description': 'Bild mitschicken'}
    vid = {'type': 'string', 'description': 'Ansicht, zu der die Bildpunkte gehören (Standard: die letzte)'}
    conn = {'type': {'type': 'string', 'enum': list(KINDS), 'description': 'peg_on_part = Zapfen am Teil, Loch im Körper (Standard); peg_on_body = umgekehrt; loose_pin = loser Stift; '
                     'filament = Loch für 1.75-mm-Filament; none = nur kleben'},
            'shape': {'type': 'string', 'enum': list(bd.SHAPES)},
            'tolerance': {'type': 'number', 'description': 'Spiel rundum in mm (Standard 0.2; beliebig genau)'},
            'thickness_percent': {'type': 'number', 'description': 'Dicke des Zapfens, 100 = passend gewählt'},
            'length_percent': {'type': 'number', 'description': 'Länge des Zapfens, 100 = passend gewählt'},
            'inner_gap': {'type': 'number', 'description': 'Spiel zwischen den Schnittflächen in mm (Standard 0.15; gilt ab 0.4 mm hinter der Naht, außen liegt der schmale Rand an)'}}
    add('split_start', 'beginnen: Figur in Körperteile zerlegen, die sich drucken und zusammenstecken lassen. Öffnet das Fenster (der Nutzer sieht zu), sucht natürliche Übergänge '
        '(5–30 s) und gibt Teile, Empfehlungen und eine Kurzanleitung zurück.',
        S({'id': dict(whole, description='ID des Objekts (list_objects)'), 'show_window': dict(yes, description='Fenster zeigen (Standard true)'),
           'use_colors': dict(yes, description='Farben des Modells beim Suchen als Hilfe nutzen (Standard true; false bei fehlerhafter Textur: nur die Form)')}, ['id']), t_start, title='Separieren beginnen')
    add('split_status', 'Stand: alle Teile mit Größe, Farbe, Verbinder und Warnungen, offene Empfehlungen, Auswahl, Größe der Figur mit Vorschlägen.', S(), t_status, False, 'Stand')
    add('split_view', 'Bild ansehen. mode "candidates" = nummerierte Vorschläge auf der Figur, "colors" = Figur in ihren eigenen Farben, "parts" = Teile auseinandergezogen mit Nummern, "selection" = jetzige Auswahl mit Nahtlinie, '
        '"print" = für den Druck ausgerichtet auf der Platte (schraffiert = braucht Stützen, rosa = Gesicht), "marks" = markierte Details mit Nummern (split_mark), "plain" = nur Form. Bildpunkte (x nach rechts, y nach unten) gelten danach für split_select und split_line.',
        S({'mode': {'type': 'string', 'enum': ['candidates', 'parts', 'selection', 'print', 'plain', 'colors', 'marks']}, 'view': {'type': 'string', 'enum': sorted(VIEWS)}, 'yaw': num, 'pitch': num,
           'explode': {'type': 'number', 'description': 'Auseinanderziehen, 0 = zusammengesteckt, 1 = normal'}, 'part': dict(part, description='nur dieses Teil zeigen'),
           'candidates': {'type': 'array', 'items': whole, 'description': 'nur diese Vorschläge zeigen (Standard: die empfohlenen)'},
           'center': dict(v3, description='Bildmitte in mm'), 'extent': {'type': 'number', 'description': 'sichtbare Höhe in mm'}, 'labels': yes,
           'width': {'type': 'integer', 'minimum': 200, 'maximum': 1600}, 'height': {'type': 'integer', 'minimum': 200, 'maximum': 1600}}), t_view, False, 'Ansehen')
    add('split_candidates', 'alle gefundenen natürlichen Körperteile auflisten (Arm, Hand, Kopf …): Anteil, Güte der Naht, Dicke an der Naht, was darin liegt.',
        S({'part': part, 'only_recommended': yes, 'min_share': {'type': 'number', 'description': 'nur ab so viel Prozent der Oberfläche'},
           'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200}}), t_candidates, False, 'Vorschläge')
    add('split_select', 'einen Bereich auswählen (noch ohne Schnitt). Genau eins von: candidate; pixel oder point (findet das natürliche Körperteil dort); polygon (Umriss in Bildpunkten); '
        'brush_points + brush_radius (mm); box. combine "add"/"subtract"/"intersect" verrechnet mit der vorhandenen Auswahl. snap legt die Naht in die nächste Falte.',
        S({'candidate': whole, 'pixel': px, 'point': dict(v3, description='Punkt in mm (Projekt)'), 'polygon': {'type': 'array', 'items': px, 'minItems': 3},
           'brush_points': {'type': 'array', 'items': v3, 'minItems': 1, 'maxItems': 500}, 'brush_radius': num,
           'box': {'type': 'object', 'properties': {'min': v3, 'max': v3}, 'required': ['min', 'max']}, 'part': part,
           'through': dict(yes, description='polygon: ganz hindurch statt nur Sichtbares'), 'combine': {'type': 'string', 'enum': ['new', 'add', 'subtract', 'intersect']},
           'snap': dict(yes, description='Naht in die nächste Falte legen (Standard true)'), 'view_id': vid, 'return_view': ret}), t_select, title='Auswählen')
    add('split_grow', 'Auswahl auf den nächstgrößeren (steps > 0) oder kleineren (steps < 0) natürlichen Teil an derselben Stelle ändern, z. B. Hand → Unterarm → ganzer Arm.',
        S({'steps': whole, 'return_view': ret}), t_grow, title='Auswahl größer/kleiner')
    add('split_deselect', 'Auswahl aufheben.', S(), t_deselect, title='Auswahl aufheben')
    add('split_line', 'gerader Schnitt entlang einer Linie im letzten Bild (quer über das Teil ziehen, beide Enden im Leeren). Wählt die kleinere Seite aus.',
        S({'start': px, 'end': px, 'snap': dict(yes, description='Naht danach in die nächste Falte legen'), 'view_id': vid, 'return_view': ret}, ['start', 'end']), t_line, title='Schnittlinie')
    add('split_seam', 'Naht selbst zeichnen: Punkte entlang der gewünschten Naht, dazwischen rastet sie in Falten und auf Farbgrenzen ein. Reichen die Punkte nicht ringsum, läuft sie hinten '
        'herum von selbst weiter. Wählt die kleinere Seite aus.',
        S({'points': {'type': 'array', 'items': v3, 'minItems': 2, 'maxItems': 200, 'description': 'Punkte in mm (Projekt), der Reihe nach'},
           'pixels': {'type': 'array', 'items': px, 'minItems': 2, 'maxItems': 200, 'description': 'oder Bildpunkte der letzten Ansicht'},
           'ring': dict(yes, description='die Punkte liegen schon rings um das Teil'), 'part': part, 'snap': dict(yes, description='einrasten (Standard true), sonst kürzester Weg'),
           'view_id': vid, 'return_view': ret}), t_seam, title='Naht zeichnen')
    add('split_mark', 'Magischer Pinsel: ein kleines Detail (Auge, Emblem, Schnalle, Schnürsenkel) kurz antippen oder übermalen – der Rand wird aus der Form gefunden, Farben helfen nur. '
        'Es wird nur markiert, noch nichts getrennt. Es gibt immer nur EIN markiertes Teil: Weitere Striche (auch daneben) kommen dazu, not_part=true nimmt eine übergelaufene Stelle weg '
        'und rechnet die Grenze neu. Erst nach split_mark_cut beginnt das nächste Teil. '
        'Vorher mit split_view (center, extent) nah heranholen.',
        S({'pixels': {'type': 'array', 'items': px, 'minItems': 1, 'maxItems': 200, 'description': 'Punkt oder Strich in Bildpunkten der letzten Ansicht'},
           'points': {'type': 'array', 'items': v3, 'minItems': 1, 'maxItems': 200, 'description': 'oder in mm (Projekt)'},
           'brush_mm': {'type': 'number', 'description': 'Halbmesser des Pinsels: etwa halb so breit wie das Detail (Standard 1.2 % der Figur)'},
           'not_part': dict(yes, description='diese Stelle gehört nicht dazu'),
           'steps': dict(whole, description='nächster weiterer (> 0) oder engerer (< 0) Rand der zuletzt markierten Stelle'),
           'edges': {'type': 'string', 'enum': ['auto', 'hard', 'soft'], 'description': 'auto (Standard), hard = nur scharfe Kanten, soft = nur weiche Übergänge'},
           'delete': dict(yes, description='alles Markierte entfernen'), 'part': part, 'view_id': vid, 'return_view': ret}), t_mark, title='Detail markieren')
    add('split_mark_cut', 'alles Markierte als EIN Teil heraustrennen. Es reicht depth_mm in die Figur hinein (ebener Boden, wo es geht) und steckt mit play_mm Spiel in einer passenden Tasche. '
        'Was hinter anderen Stellen der Figur liegt, bleibt an ihr, damit es sich gerade herausziehen lässt.',
        S({'depth_mm': {'type': 'number', 'description': 'Standard 2'}, 'play_mm': {'type': 'number', 'description': 'Spiel rundum, Standard 0.15; beliebig genau'},
           'name': {'type': 'string'}, 'return_view': ret}), t_mark_cut, title='Markiertes heraustrennen')
    add('split_hollow', 'Figur innen aushöhlen, zum Beispiel für ein Licht (Lampe, Laterne, Haus). Vorher die Fenster mit split_mark markieren (oder schon mit split_mark_cut heraustrennen): Hinter jedem ist der '
        'Hohlraum offen, eine schmale Leiste hält die Scheibe. Überall bleibt wall_mm Wand, die Decke ist schräg und druckt sich ohne Stützen. on=false macht die Figur wieder massiv.',
        S({'on': yes, 'wall_mm': {'type': 'number', 'description': 'Wandstärke, Standard 2'}, 'part': dict(part, description='Teil mit den Fenstern (Standard: das mit den meisten)'),
           'return_view': ret}), t_hollow, title='Innen aushöhlen')
    add('split_plane', 'gerader Schnitt durch eine Ebene: point (mm) und axis oder normal. radius begrenzt ihn auf die Stelle um point (z. B. nur ein Bein).',
        S({'point': v3, 'axis': {'type': 'string', 'enum': ['x', 'y', 'z']}, 'normal': v3, 'part': part, 'radius': num, 'snap': yes, 'return_view': ret}, ['point']), t_plane, title='Schnittebene')
    add('split_cut', 'Auswahl abtrennen (oder gleich candidate) und den Verbinder setzen. Die Naht folgt genau der Falte, beide Seiten passen spaltfrei aneinander.',
        S(dict({'candidate': whole, 'name': {'type': 'string'}, 'color': {'type': 'string', 'description': 'Hex, z. B. #d7a12c'}, 'return_view': ret}, **conn)), t_cut, title='Trennen')
    add('split_auto', 'automatisch trennen: die empfohlenen Teile, die ersten count oder bestimmte candidates. preview=true zeigt nur, was getrennt würde.',
        S(dict({'count': whole, 'candidates': {'type': 'array', 'items': whole}, 'preview': yes, 'return_view': ret,
                'pairs': {'type': 'string', 'enum': ['together', 'separate'], 'description': 'Nachbarglieder mit gemeinsamer Naht (beide Beine unter einem Rock): zusammen mit einem '
                          'Verbinder (Standard) oder einzeln; siehe pairs in split_status'}}, **conn)), t_auto, title='Automatisch trennen')
    add('split_connector', 'Verbinder eines Teils (part) oder aller Teile (all_parts) ändern: Art, Form, Toleranz, Dicke, Länge.',
        S(dict({'part': part, 'all_parts': yes, 'depth_mm': {'type': 'number', 'description': 'nur Details: Tiefe in der Figur (dazu tolerance = Spiel)'}, 'return_view': ret}, **conn)), t_connector, title='Verbinder')
    add('split_size', 'Größe der GANZEN Figur ansehen oder ändern (ohne Angabe: nur ansehen, mit Vorschlägen für 1 mm und 2 mm Wand um die Verbinder). Verbinder behalten ihre mm.',
        S({'percent': num, 'height_mm': num, 'longest_mm': num, 'wall_mm': {'type': 'number', 'enum': [1, 2], 'description': 'so groß, dass überall diese Wand bleibt'}, 'return_view': ret}),
        t_size, title='Figurgröße')
    add('split_join', 'ein abgetrenntes Teil wieder fest mit seinem Nachbarn verbinden.', S({'part': part}, ['part']), t_join, title='Wieder verbinden')
    add('split_rename', 'Teile benennen und färben.',
        S({'parts': {'type': 'array', 'minItems': 1, 'items': {'type': 'object', 'properties': {'part': part, 'name': {'type': 'string'}, 'color': {'type': 'string'}}, 'required': ['part']}}}, ['parts']),
        t_rename, title='Benennen')
    add('split_part', 'ein Teil genau: Maße, Volumen, Nachbarn, Verbinder, weitere Vorschläge darin.', S({'part': part}, ['part']), t_part, False, 'Teil ansehen')
    add('split_check', 'zweite Prüfung jeder Trennung: geschlossen, passt zusammengesteckt, lässt sich herausziehen, Wandstärke um den Verbinder, Lage der Naht, Reste der anderen Seite.', S({'part': part}), t_check, False, 'Prüfen')
    add('split_orient', 'Teile für den Druck ausrichten: Verbinder zur Platte (dort sieht man die Stützen später nicht), möglichst wenig sichtbare Stützstellen, nie eine im Gesicht. Je Teil '
        'mehrere Lagen zur Wahl mit Messwerten. part + choice nimmt eine andere, part + direction legt eine eigene fest, on=false setzt die Figur wieder zusammen.',
        S({'on': yes, 'part': part, 'choice': dict(whole, description='Nummer aus choices'), 'direction': dict(v3, description='diese Seite des Teils (an der Figur gesehen) kommt zur Platte'),
           'return_view': ret}), t_orient, title='Für den Druck ausrichten')
    add('split_face', 'Gesicht festlegen, damit dort nie eine Stütze hinkommt: pixel oder point = Nase, radius in mm. Ohne Angabe: zeigen, was erkannt wurde. In der 3MF-Datei ist die Stelle '
        'für Stützen gesperrt.', S({'pixel': px, 'point': dict(v3, description='Punkt in mm (Projekt)'), 'radius': num, 'direction': dict(v3, description='Blickrichtung (Standard: aus der Oberfläche)'),
                                    'add': dict(yes, description='weiteres Gesicht statt ersetzen'), 'protect': dict(yes, description='false = Schutz abschalten'), 'view_id': vid, 'return_view': ret}),
        t_face, title='Gesicht')
    add('split_undo', 'Schritte zurücknehmen (redo=true: wiederholen).', S({'steps': {'type': 'integer', 'minimum': 1, 'maximum': 60}, 'redo': yes, 'marks': dict(yes, description='nur Schritte von split_mark')}), t_undo, title='Schritt zurück')
    add('split_finish', 'fertig: Teile als eigene Objekte ins Projekt übernehmen (apply=false: verwerfen). layout "assembled" = zusammengesetzt am alten Platz, "on_plate" = nebeneinander auf der '
        'Platte, "print" = für den Druck ausgerichtet wie split_orient (Standard, wenn schon ausgerichtet); colors "parts" = jedes Teil seine Farbe, "original" = wie vorher (Standard bei Figuren mit eigenen Farben, sonst "parts").',
        S({'apply': yes, 'layout': {'type': 'string', 'enum': ['assembled', 'on_plate', 'print']}, 'colors': {'type': 'string', 'enum': ['parts', 'original']}}), t_finish, title='Übernehmen')
