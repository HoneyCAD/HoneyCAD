# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biege-Modus fuer die Roehre (Mixin fuer die App).

Ablauf: Roehre waehlen > Eigenschaften "Biegen" (oder Taste B). Die Roehre ist in 1-mm-Schichten geteilt: die Maus faehrt an der
Roehre entlang und markiert die Schicht (Ring + Hoehe) - auch an schon gebogenen Roehren (nur gerade Teile, die Schicht wird
automatisch dem passenden Abschnitt zugeordnet). Klick = Anker setzen; Pfeil hoch/runter verschiebt die Schicht um 1 mm. Am Anker
erscheinen zwei schwarze Dreh-Pfeile (Drehen um die lokale X- bzw. Y-Achse des Querschnitts): ziehen biegt alles oberhalb des
Ankers (Kreisbogen mit unveraendertem Innen-/Aussenradius), alles darunter bleibt unberuehrt. Raster wie beim Drehen:
nah am Drehpunkt grobe Stufen, weiter weg feiner, Shift = frei. Die Biegung steckt in den Parametern der Roehre
(hc/tubebend.py): Seiten, Durchmesser, Biegeradius bleiben aenderbar.

Verdrehen (Taste T, gleicher Ablauf): am Anker erscheint ein Dreh-Pfeil um die Roehrenachse. Ziehen verdreht den Querschnitt oberhalb
des Ankers weich (Smoothstep) ueber eine Zone (Standard: 2 Durchmesser); der Pfeil am Zonenende veraendert die Zonenlaenge. Darueber
bleibt die Roehre um den gesamten Winkel verdreht. Mit wenigen Seiten (z. B. 6) ergeben sich so Spiral-/Schraubformen."""
import math

from . import pick
from .render import closest_on_line
from . import scene as sc
from . import tubebend as tb

BEND_COL = '#f5a623'
LAYER = 1.0            # mm: Dicke einer Schicht (Raster des Ankers)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


class BendMixin:
    # ------------------------------------------------------------------ Zustand
    def _bend_init(self):
        self.bend = None

    def _bend_params(self, o):
        """Parameter der Roehre, auch fuer die gerade (noch ungebogene) Roehre: d0 = Groesse."""
        p = dict(o.params)
        p['_k'] = o.kind
        if not tb.is_bent(p):
            p['d0'] = tuple(o.size)
            p['bends'] = ()
            p['twists'] = ()
        return p

    def _bend_xf(self, o):
        """(L -> Welt) fuer Punkte, (Richtung L -> Welt) fuer Vektoren."""
        R = o.rot_mat()
        mn, mx = ((0, 0, 0), tuple(o.size))
        p = self._bend_params(o)
        if p.get('bends'):
            mn, mx = tb.bbox(p)
            c = tuple((mn[i] + mx[i]) / 2.0 for i in range(3))
        else:
            c = (0.0, 0.0, o.size[2] / 2.0)
        fl = o.flip

        def pt(L):
            v = ((L[0] - c[0]) * fl[0], (L[1] - c[1]) * fl[1], (L[2] - c[2]) * fl[2])
            return (o.pos[0] + R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2],
                    o.pos[1] + R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2],
                    o.pos[2] + R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2])

        def vec(L):
            v = (L[0] * fl[0], L[1] * fl[1], L[2] * fl[2])
            return (R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2],
                    R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2],
                    R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2])

        def inv(W):
            v = _sub(W, o.pos)
            q = (R[0][0] * v[0] + R[1][0] * v[1] + R[2][0] * v[2],
                 R[0][1] * v[0] + R[1][1] * v[1] + R[2][1] * v[2],
                 R[0][2] * v[0] + R[1][2] * v[1] + R[2][2] * v[2])
            return (q[0] * fl[0] + c[0], q[1] * fl[1] + c[1], q[2] * fl[2] + c[2])
        return pt, vec, inv

    # ------------------------------------------------------------------ Ein/Aus
    def cmd_bend_toggle(self):
        self._bend_start('bend')

    def cmd_twist_toggle(self):
        self._bend_start('twist')

    def _bend_start(self, mode):
        """Biege- bzw. Verdreh-Modus ein/aus; ist der andere Modus an, wird nur umgeschaltet (Anker bleibt)."""
        if self.bend is not None:
            if self.bend.get('mode', 'bend') != mode:
                self.bend['mode'] = mode
                self.canvas.delete('bendhover')
                self._bend_btn()
                self.hint(self._bend_start_hint(mode))
                self.request_redraw()
            else:
                self._bend_off()
            return
        if len(self.sel) != 1 or self.sel[0].kind not in sc.BENDABLE:
            self.nein('Biegen: erst genau eine Röhre, einen Zylinder oder Quader auswählen' if mode == 'bend'
                      else 'Verdrehen: erst genau eine Röhre, einen Zylinder oder Quader auswählen')
            return
        if self.sel[0].locked:
            self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)')
            return
        for off in ('selr', 'align'):
            if getattr(self, off, None):
                getattr(self, '_selr_exit' if off == 'selr' else '_align_exit')()
        self.bend = dict(o=self.sel[0], h=None, cand=None, drag=None, mode=mode)
        self._bend_btn()
        self.hint(self._bend_start_hint(mode))
        self.request_redraw()

    @staticmethod
    def _bend_start_hint(mode):
        if mode == 'twist':
            return ('Verdrehen AN: Maus an der Röhre entlang fahren, Klick setzt den Anker, Pfeil hoch/runter = Schicht verschieben, '
                    'dann den Dreh-Pfeil um die Röhre ziehen (Pfeil am Zonenende = Länge). Esc/T = aus, B = Biegen')
        return ('Biegen AN: Maus an der Röhre entlang fahren (1-mm-Schichten), Klick setzt den Anker, '
                'Pfeil hoch/runter = Schicht verschieben, dann einen schwarzen Pfeil ziehen. Esc/B = aus, T = Verdrehen')

    def _bend_off(self):
        self.bend = None
        self.canvas.delete('bendhover')
        self._bend_btn()
        self.hint('Biegen ausgeschaltet')
        self.request_redraw()

    def _bend_btn(self):
        mode = self.bend.get('mode', 'bend') if self.bend is not None else None
        for name, key, on, off in (('b_bend', 'bend', 'Biegemodus beenden', 'Biegen (B)'),
                                   ('b_twist', 'twist', 'Verdrehmodus beenden', 'Verdrehen (T)')):
            b = getattr(self, name, None)
            if b is not None:
                try:
                    b.set_active(mode == key)
                    b.configure(text=on if mode == key else off)
                except Exception:   # noqa
                    pass

    def _bend_alive(self):
        s = self.bend
        if s is None:
            return False
        if not any(q is s['o'] for q in self.objs) or len(self.sel) != 1 or self.sel[0] is not s['o']:
            self.bend = None
            self.canvas.delete('bendhover')
            self._bend_btn()
            return False
        return True

    def cmd_bend_clear(self):
        o = self.sel[0] if len(self.sel) == 1 else None
        if o is None or o.kind not in sc.BENDABLE or not (o.params.get('bends') or o.params.get('twists')):
            self.nein('Keine Biegung oder Verdrehung vorhanden')
            return
        self.push_undo()
        sc.tube_set_mods(o, bends=[], twists=[])
        if self.bend:
            self.bend['h'] = None
        self._sync_panel()
        self.request_redraw()
        self.hint('Biegungen und Verdrehungen entfernt')

    # ------------------------------------------------------------------ Anker / Rahmen
    def _bend_layer_at(self, o, hit_world):
        """Schicht (Hoehe h in der geraden Roehre, 1-mm-Raster) zum Trefferpunkt; nur gerade Abschnitte."""
        p = self._bend_params(o)
        pt, vec, inv = self._bend_xf(o)
        L = inv(hit_world)
        best = None
        for seg in tb.path(p):
            if seg[0] == 'line':
                _, h0, h1, P0, P1, F = seg[:6]
                d = _sub(P1, P0)
                ln = math.sqrt(_dot(d, d))
                if ln < 1e-9:
                    continue
                t = max(0.0, min(1.0, _dot(_sub(L, P0), d) / (ln * ln)))
                Q = _add(P0, d, t)
                dist = math.sqrt(_dot(_sub(L, Q), _sub(L, Q)))
                if best is None or dist < best[0]:
                    best = (dist, 'line', h0 + t * (h1 - h0), h0, h1)
            else:
                _, hb, P0, P1, Fa, Fb, C, axis, th, rb = seg
                for k in range(0, 13):
                    R = tb.rodrigues(axis, th * k / 12.0)
                    dd = tb.mv(R, _sub(P0, C))
                    Q = _add(C, dd)
                    dist = math.sqrt(_dot(_sub(L, Q), _sub(L, Q)))
                    if best is None or dist < best[0]:
                        best = (dist, 'arc', hb, hb, hb)
        if best is None:
            return None
        if best[1] == 'arc':                    # Klick auf eine vorhandene Biegung = diese Biegung zum Nachbearbeiten waehlen
            return best[2]
        H = p['d0'][2]
        h = round(best[2] / LAYER) * LAYER
        h = max(best[3], min(best[4], h))
        h = max(LAYER, min(H - LAYER, h)) if H > 2 * LAYER else H / 2.0
        twist = bool(self.bend and self.bend.get('mode') == 'twist')
        for b in (p.get('twists') if twist else p.get('bends')) or ():     # nahe an einer vorhandenen Biegung/Verdrehung: einrasten
            if abs(b[0] - h) <= 1.5 * LAYER:
                return b[0]
        return h

    def _bend_anchor(self, o, h):
        """Weltpunkt und Rahmen (Welt-Vektoren x, y, t) der Schicht h; None, wenn h in einer Biegung liegt."""
        p = self._bend_params(o)
        pt, vec, inv = self._bend_xf(o)
        for seg in tb.path(p):
            if seg[0] == 'line':
                _, h0, h1 = seg[:3]
                if h0 - 1e-6 <= h <= h1 + 1e-6 and h1 > h0:
                    P, F = tb.line_frame(p, seg, h)
                    return pt(P), (vec(tb.col(F, 0)), vec(tb.col(F, 1)), vec(tb.col(F, 2))), p
            elif abs(seg[1] - h) < 1e-6:
                P0, Fa = seg[2], seg[4]
                return pt(P0), (vec(tb.col(Fa, 0)), vec(tb.col(Fa, 1)), vec(tb.col(Fa, 2))), p
        return None

    def _bend_ring_pts(self, o, h, grow=1.08, n=48):
        a = self._bend_anchor(o, h)
        if a is None:
            return None
        P, (ex, ey, t), p = a
        outer, _inner = tb.profile(p)                       # Umriss der Form (Kreis, Sechskant, Dreieck, Rechteck ...)
        pts = [_add(_add(P, ex, x * grow), ey, y * grow) for x, y in outer]
        return pts + pts[:1]

    def _bend_end(self, o):
        """(Weltpunkt, Weltrichtung) am oberen Ende der Roehre (Mitte der Deckflaeche, Roehrenrichtung)."""
        p = self._bend_params(o)
        pt, vec, inv = self._bend_xf(o)
        segs = tb.path(p)
        if not segs:
            return None
        s = segs[-1]
        if s[0] == 'line':
            P, F = s[4], s[5]
        else:
            P, F = s[3], s[5]
        return pt(P), vec(tb.col(F, 2))

    # ------------------------------------------------------------------ Maus
    def _bend_cand(self, e):
        s = self.bend
        o = s['o']
        ro, rd = self.cam.ray(e.x, e.y)
        hit = pick.raycast(ro, rd, [o])
        if hit is None:
            return None
        return self._bend_layer_at(o, hit[2])

    def _bend_hover(self, e):
        if not self._bend_alive():
            return
        s = self.bend
        h = None
        if not self._pick_handle(e.x, e.y):
            h = self._bend_cand(e)
        s['cand'] = h
        c = self.canvas
        c.delete('bendhover')
        self.canvas.configure(cursor='hand2' if h is not None else 'arrow')
        if h is None:
            return
        self._bend_draw_layer(h, '#1a1a1a', 3, 'bendhover', label=True)

    def _bend_draw_layer(self, h, col, width, tag, label=False):
        o = self.bend['o']
        c = self.canvas
        cam = self.cam
        pts = self._bend_ring_pts(o, h)
        if not pts:
            return
        a = self._bend_anchor(o, h)
        # zweiter Ring 1 mm hoeher = Schicht
        P, (ex, ey, t), p = a
        for k, (dz, w, colr) in enumerate(((0.0, width, col), (LAYER, width, col))):
            ring = [_add(q, t, dz) for q in pts]
            flat = []
            for q in ring:
                pr = cam.project(q)
                if pr is None:
                    flat = []
                    break
                flat.extend((pr[0], pr[1]))
            if len(flat) >= 4:
                c.create_line(flat, fill='#ffffff', width=w + 2, tags=tag)
                c.create_line(flat, fill=colr, width=w, tags=tag)
        if label:
            pr = cam.project(P)
            if pr:
                txt = 'h = %s mm' % ('%g' % round(h, 3))
                c.create_text(pr[0] + 1, pr[1] - 17, text=txt, fill='#ffffff', font=('Segoe UI', 9, 'bold'), tags=tag)
                c.create_text(pr[0], pr[1] - 18, text=txt, fill='#1a1a1a', font=('Segoe UI', 9, 'bold'), tags=tag)

    def _bend_press(self, e):
        """True, wenn der Klick vom Biege-Modus verbraucht wurde."""
        if not self._bend_alive():
            return False
        s = self.bend
        h = self._pick_handle(e.x, e.y)
        twist = s.get('mode') == 'twist'
        if h == 'bl' and not twist:
            self._bend_len_start(e)
            return True
        if h in ('bx', 'by') and s['h'] is not None and not twist:
            self._bend_drag_start(e, 0 if h == 'bx' else 1)
            return True
        if h in ('tw', 'tz') and s['h'] is not None and twist:
            self._twist_drag_start(e, h)
            return True
        o = s['o']
        ro, rd = self.cam.ray(e.x, e.y)
        hit = pick.raycast(ro, rd, [q for q in self.objs if not q.hidden])
        if hit is None or hit[1] is not o:
            return False
        lay = self._bend_layer_at(o, hit[2])
        if lay is None:
            return True
        s['h'] = lay
        s['cand'] = None
        self.canvas.delete('bendhover')
        self.hint(('Anker bei h = %g mm - den Dreh-Pfeil um die Röhre ziehen (Pfeil hoch/runter = Schicht verschieben)' if twist else
                   'Anker bei h = %g mm - einen schwarzen Pfeil ziehen (Pfeil hoch/runter = Schicht verschieben)') % lay)
        self.request_redraw()
        return True

    def _bend_cur(self, o, h):
        for (hb, bx, by) in o.params.get('bends') or ():
            if abs(hb - h) < 0.5 * LAYER:
                return bx, by
        return 0.0, 0.0

    def _bend_drag_start(self, e, j):
        s = self.bend
        o, h = s['o'], s['h']
        a = self._bend_anchor(o, h)
        if a is None:
            return
        P, (ex, ey, t), p = a
        axis = (ex, ey)[j]
        ang = self._bend_mouse_angle(P, axis, t, e.x, e.y)
        if ang is None:
            return
        bx, by = self._bend_cur(o, h)
        cp = self.cam.project(P)
        cpx = (cp[0], cp[1]) if cp else (e.x, e.y)
        d = dict(mode='bend', x=e.x, y=e.y, j=j, P=P, axis=axis, t=t, last=ang, acc=0.0,
                 start=(bx, by)[j], other=(bx, by)[1 - j], cpx=cpx, pushed=False,
                 Rpx=max(25.0, math.hypot(e.x - cpx[0], e.y - cpx[1])), h=h, rinfo='')
        s['drag'] = d
        self.drag = d
        self._begin_interact()

    def _bend_len_start(self, e):
        s = self.bend
        o = s['o']
        end = self._bend_end(o)
        if end is None:
            return
        P, t = end
        ro, rd = self.cam.ray(e.x, e.y)
        s0 = closest_on_line(P, t, ro, rd)
        if s0 is None:
            return
        H0 = self._bend_params(o)['d0'][2]
        d = dict(mode='bend', kind='len', x=e.x, y=e.y, P=P, t=t, s0=s0, H0=H0, pushed=False, rinfo='',
                 cpx=(e.x, e.y))
        s['drag'] = d
        self.drag = d
        self._begin_interact()

    def _bend_len_motion(self, e):
        d = self.drag
        o = self.bend['o']
        ro, rd = self.cam.ray(e.x, e.y)
        sv = closest_on_line(d['P'], d['t'], ro, rd)
        if sv is None:
            return
        delta = sv - d['s0']
        shift = bool(e.state & 0x1)
        step = 0.1 if shift else (self.snap or 1.0)
        delta = round(delta / step) * step
        p = o.params
        hmin = (max(b[0] for b in p['bends']) + 1.0) if tb.is_bent(p) else 1.0     # kuerzer geht nicht (siehe tube_set_length)
        H = max(hmin, d['H0'] + delta)
        d['rinfo'] = 'Länge %s mm (%+g)' % ('%g' % round(H, 3), round(H - d['H0'], 3))
        if not d['pushed']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                return
            self.push_undo()
            d['pushed'] = True
        sc.tube_set_length(o, H)
        self.hint(d['rinfo'])
        self._sync_panel()
        self.request_redraw()

    def _bend_mouse_angle(self, P, axis, t, x, y):
        ro, rd = self.cam.ray(x, y)
        den = _dot(rd, axis)
        if abs(den) < 1e-6:
            return None
        k = _dot(_sub(P, ro), axis) / den
        if k < 0:
            return None
        X = _add(ro, rd, k)
        v = _sub(X, P)
        n = (axis[1] * t[2] - axis[2] * t[1], axis[2] * t[0] - axis[0] * t[2], axis[0] * t[1] - axis[1] * t[0])
        return math.atan2(_dot(v, n), _dot(v, t))

    def _bend_motion(self, e):
        d = self.drag
        s = self.bend
        if not s or not d:
            return
        o = s['o']
        if d.get('kind') == 'len':
            self._bend_len_motion(e)
            return
        if d.get('kind') == 'tw':
            self._twist_motion(e)
            return
        if d.get('kind') == 'tz':
            self._twist_zone_motion(e)
            return
        ang = self._bend_mouse_angle(d['P'], d['axis'], d['t'], e.x, e.y)
        if ang is None:
            return
        da = (ang - d['last'] + math.pi) % (2 * math.pi) - math.pi
        d['acc'] += da
        d['last'] = ang
        val = d['start'] + math.degrees(d['acc'])
        shift = bool(e.state & 0x1)
        step = 0.0
        if not shift:
            m = math.hypot(e.x - d['cpx'][0], e.y - d['cpx'][1]) / d['Rpx']
            from .ui import ROT_STEPS
            for lim, stp in ROT_STEPS:
                if m <= lim:
                    step = stp
                    break
            val = round(val / step) * step
        val = max(-tb.BEND_MAX, min(tb.BEND_MAX, val))
        d['rinfo'] = ('%+g°   (Raster %g° - weiter weg = feiner)' % (round(val, 2), step) if step else '%+.1f° (frei)' % val)
        if not d['pushed']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                return
            self.push_undo()
            d['pushed'] = True
        self._bend_apply(o, d['h'], d['j'], val, d['other'])
        self.hint('Biegen %s: %s' % ('um X' if d['j'] == 0 else 'um Y', d['rinfo']))
        self._sync_panel()
        self.request_redraw()

    # ------------------------------------------------------------------ Verdrehen
    def _twist_cur(self, o, h):
        """(Grad, Zonenlaenge) der Verdrehung am Anker h; Standard: 0 Grad, 2 Durchmesser (hoechstens bis zum Ende)."""
        for (hb, deg, ln) in o.params.get('twists') or ():
            if abs(hb - h) < 0.5 * LAYER:
                return deg, ln
        dx, dy, H = self._bend_params(o)['d0']
        return 0.0, max(1.0, min(H - h, max(4.0, 2.0 * max(dx, dy))))

    def _twist_apply(self, o, h, deg, ln):
        tw = [t for t in (o.params.get('twists') or ()) if abs(t[0] - h) >= 0.5 * LAYER]
        if abs(deg) > 1e-6:
            tw.append((h, deg, ln))
        sc.tube_set_twists(o, tw)

    def _twist_drag_start(self, e, which):
        s = self.bend
        o, h = s['o'], s['h']
        a = self._bend_anchor(o, h)
        if a is None:
            return
        P, (ex, ey, t), p = a
        deg, ln = self._twist_cur(o, h)
        cp = self.cam.project(P)
        cpx = (cp[0], cp[1]) if cp else (e.x, e.y)
        d = dict(mode='bend', kind=which, x=e.x, y=e.y, P=P, axis=t, tref=ex, start=deg, len=ln, h=h, cpx=cpx, pushed=False,
                 rinfo='', acc=0.0, Rpx=max(25.0, math.hypot(e.x - cpx[0], e.y - cpx[1])))
        if which == 'tw':
            d['last'] = self._bend_mouse_angle(P, t, ex, e.x, e.y)
            if d['last'] is None:
                return
        else:
            H = self._bend_params(o)['d0'][2]
            z = self._bend_anchor(o, min(H, h + ln))
            if z is None:
                return
            Pz, (zx, zy, zt), _p = z
            ro, rd = self.cam.ray(e.x, e.y)
            s0 = closest_on_line(Pz, zt, ro, rd)
            if s0 is None:
                return
            d.update(Pz=Pz, tz=zt, s0=s0, H=H)
        s['drag'] = d
        self.drag = d
        self._begin_interact()

    def _twist_motion(self, e):
        d = self.drag
        o = self.bend['o']
        ang = self._bend_mouse_angle(d['P'], d['axis'], d['tref'], e.x, e.y)
        if ang is None:
            return
        da = (ang - d['last'] + math.pi) % (2 * math.pi) - math.pi
        d['acc'] += da
        d['last'] = ang
        val = d['start'] + math.degrees(d['acc'])
        step = 0.0
        if not (e.state & 0x1):
            m = math.hypot(e.x - d['cpx'][0], e.y - d['cpx'][1]) / d['Rpx']
            from .ui import ROT_STEPS
            for lim, stp in ROT_STEPS:
                if m <= lim:
                    step = stp
                    break
            val = round(val / step) * step
        val = max(-tb.TWIST_MAX, min(tb.TWIST_MAX, val))
        n = max(3, int(o.params.get('sides', 32)))
        per = 360.0 / n
        same = abs(val / per - round(val / per)) < 1e-6 and abs(val) > 1e-6
        d['rinfo'] = ('%+g°   (Raster %g° - weiter weg = feiner)' % (round(val, 2), step) if step else '%+.1f° (frei)' % val)
        if same:
            d['rinfo'] += '   = %g x Seitenwinkel (%g°)' % (round(val / per, 3), round(per, 3))
        if not d['pushed']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                return
            self.push_undo()
            d['pushed'] = True
        self._twist_apply(o, d['h'], val, d['len'])
        self.hint('Verdrehen: %s (Zone %g mm)' % (d['rinfo'], round(d['len'], 2)))
        self._sync_panel()
        self.request_redraw()

    def _twist_zone_motion(self, e):
        d = self.drag
        o = self.bend['o']
        ro, rd = self.cam.ray(e.x, e.y)
        sv = closest_on_line(d['Pz'], d['tz'], ro, rd)
        if sv is None:
            return
        delta = sv - d['s0']
        step = 0.1 if (e.state & 0x1) else (self.snap or 1.0)
        ln = d['len'] + round(delta / step) * step
        ln = max(1.0, min(d['H'] - d['h'], ln))
        deg = self._twist_cur(o, d['h'])[0]
        d['rinfo'] = 'Zone %s mm' % ('%g' % round(ln, 3))
        if not d['pushed']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                return
            self.push_undo()
            d['pushed'] = True
        if abs(deg) > 1e-6:
            self._twist_apply(o, d['h'], deg, ln)
        self.hint('Verdrehzone: %s' % d['rinfo'])
        self._sync_panel()
        self.request_redraw()

    def _bend_apply(self, o, h, j, val, other):
        bx, by = (val, other) if j == 0 else (other, val)
        bends = [b for b in (o.params.get('bends') or ()) if abs(b[0] - h) >= 0.5 * LAYER]
        if abs(bx) > 1e-6 or abs(by) > 1e-6:
            bends.append((h, bx, by))
        sc.tube_set_bends(o, bends)

    # ------------------------------------------------------------------ Tasten
    def _bend_key(self, e):
        k = e.keysym
        if k == 'Escape':
            self._bend_off()
            return True
        if k in ('b', 'B'):
            self.cmd_bend_toggle()
            return True
        if k in ('t', 'T'):
            self.cmd_twist_toggle()
            return True
        s = self.bend
        if k in ('Up', 'Down') and s and s['h'] is not None:
            o = s['o']
            H = self._bend_params(o)['d0'][2]
            nh = s['h'] + (LAYER if k == 'Up' else -LAYER) * (10 if (e.state & 0x1) else 1)
            nh = max(LAYER, min(H - LAYER, nh))
            if self._bend_anchor(o, nh) is not None:
                s['h'] = nh
                self.hint('Anker bei h = %g mm' % nh)
                self.request_redraw()
            return True
        return False

    # ------------------------------------------------------------------ Zeichnen
    def _draw_bend_end(self, o):
        """Schwarzer Pfeil am Ende der Roehre: ziehen verlaengert/verkuerzt das Ende (entlang der Roehrenrichtung)."""
        end = self._bend_end(o)
        if end is None:
            return
        P, t = end
        cam, c = self.cam, self.canvas
        p0 = cam.project(P)
        p1 = cam.project(_add(P, t, 5.0))
        if p0 is None or p1 is None:
            return
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            dx, dy, ln = 0.0, -1.0, 1.0
        ux, uy = dx / ln, dy / ln
        nx, ny = -uy, ux
        b0, b1 = 16.0, 32.0
        pts = [p0[0] + ux * b0 + nx * 8, p0[1] + uy * b0 + ny * 8, p0[0] + ux * b0 - nx * 8, p0[1] + uy * b0 - ny * 8,
               p0[0] + ux * b1, p0[1] + uy * b1]
        c.create_polygon(pts, fill='#101010', outline='#ffffff', width=1, tags=('h', 'h:bl'))

    def _draw_bend(self):
        s = self.bend
        if not self._bend_alive():
            return
        o = s['o']
        c, cam = self.canvas, self.cam
        c.delete('bendhover')
        twist = s.get('mode') == 'twist'
        if not twist:
            self._draw_bend_end(o)
        h = s['h']
        if h is None:
            return
        a = self._bend_anchor(o, h)
        if a is None:
            s['h'] = None
            return
        P, (ex, ey, t), p = a
        self._bend_draw_layer(h, BEND_COL, 3, 'bendring', label=True)
        pp = cam.project(P)
        if pp is None:
            return
        if twist:
            self._draw_twist(o, h, P, ex, ey, t, p, pp)
            return
        rx, ry = p['d0'][0] / 2.0, p['d0'][1] / 2.0
        dr = self.drag
        for j, (axis, side0, rad) in enumerate(((ex, ey, ry), (ey, ex, rx))):
            rr = rad * 1.35 + 3.0
            best = None
            for sg in (1, -1):
                q = cam.project(_add(P, side0, rr * sg))
                if q and (best is None or q[2] < best[0]):
                    best = (q[2], sg)
            if best is None:
                continue
            sg = best[1]
            q0 = cam.project(_add(P, side0, rr * sg))
            rpx = max(8.0, math.hypot(q0[0] - pp[0], q0[1] - pp[1]))
            half = max(0.18, min(0.7, 15.0 / rpx))
            flat = []
            for k in range(13):
                al = math.pi / 2 - half + 2 * half * k / 12.0
                q = cam.project(_add(_add(P, t, rr * math.cos(al)), side0, rr * math.sin(al) * sg))
                if q is None:
                    flat = []
                    break
                flat.extend((q[0], q[1]))
            if len(flat) < 4:
                continue
            tg = ('h', 'h:' + ('bx', 'by')[j])
            c.create_line(flat, fill='#ffffff', width=7, capstyle='round', joinstyle='round', arrow='both',
                          arrowshape=(12, 14, 6), tags=tg)
            c.create_line(flat, fill='#101010', width=4, capstyle='round', joinstyle='round', arrow='both',
                          arrowshape=(10, 12, 5), tags=tg)
        if dr and dr.get('mode') == 'bend' and dr.get('rinfo'):
            x, y = dr['cpx']
            c.create_text(x + 1, y - 39, text=dr['rinfo'], fill='#ffffff', font=('Segoe UI', 9, 'bold'))
            c.create_text(x, y - 40, text=dr['rinfo'], fill='#1a1a1a', font=('Segoe UI', 9, 'bold'))

    def _draw_twist(self, o, h, P, ex, ey, t, p, pp):
        """Verdreh-Anker: Dreh-Pfeil um die Roehrenachse, Zonenende (Ring + Pfeil) und die aktuelle Verdrehung."""
        c, cam = self.canvas, self.cam
        deg, ln = self._twist_cur(o, h)
        H = p['d0'][2]
        rad = max(p['d0'][0], p['d0'][1]) / 2.0
        rr = rad * 1.35 + 3.0
        # Bogen auf der dem Betrachter zugewandten Seite, 100 Grad lang, Spitzen in beide Richtungen
        eye = cam.eye
        v = _sub(eye, P)
        a_c = math.atan2(_dot(v, ey), _dot(v, ex))
        flat = []
        for k in range(21):
            al = a_c - math.radians(50) + math.radians(100) * k / 20.0
            q = cam.project(_add(_add(P, ex, rr * math.cos(al)), ey, rr * math.sin(al)))
            if q is None:
                flat = []
                break
            flat.extend((q[0], q[1]))
        if len(flat) >= 4:
            c.create_line(flat, fill='#ffffff', width=7, capstyle='round', joinstyle='round', arrow='both',
                          arrowshape=(12, 14, 6), tags=('h', 'h:tw'))
            c.create_line(flat, fill='#101010', width=4, capstyle='round', joinstyle='round', arrow='both',
                          arrowshape=(10, 12, 5), tags=('h', 'h:tw'))
        # Zonenende
        hz = min(H, h + ln)
        z = self._bend_anchor(o, hz)
        if z is not None and (abs(deg) > 1e-6 or (self.drag and self.drag.get('kind') in ('tw', 'tz'))):
            Pz, (zx, zy, zt), _p = z
            self._bend_draw_layer(hz, '#8a8a8a', 2, 'bendring')
            p0 = cam.project(Pz)
            p1 = cam.project(_add(Pz, zt, 5.0))
            if p0 is not None and p1 is not None:
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                L = math.hypot(dx, dy)
                if L < 1e-6:
                    dx, dy, L = 0.0, -1.0, 1.0
                ux, uy = dx / L, dy / L
                nx, ny = -uy, ux
                b0, b1 = 16.0, 32.0
                pts = [p0[0] + ux * b0 + nx * 8, p0[1] + uy * b0 + ny * 8, p0[0] + ux * b0 - nx * 8, p0[1] + uy * b0 - ny * 8,
                       p0[0] + ux * b1, p0[1] + uy * b1]
                c.create_polygon(pts, fill='#101010', outline='#ffffff', width=1, tags=('h', 'h:tz'))
        txt = '%+g°' % round(deg, 2) if abs(deg) > 1e-6 else ''
        dr = self.drag
        if dr and dr.get('mode') == 'bend' and dr.get('rinfo'):
            x, y = dr['cpx']
            c.create_text(x + 1, y - 39, text=dr['rinfo'], fill='#ffffff', font=('Segoe UI', 9, 'bold'))
            c.create_text(x, y - 40, text=dr['rinfo'], fill='#1a1a1a', font=('Segoe UI', 9, 'bold'))
        elif txt:
            c.create_text(pp[0] + 1, pp[1] + 29, text=txt + '  (Zone %g mm)' % round(ln, 2), fill='#ffffff', font=('Segoe UI', 9, 'bold'))
            c.create_text(pp[0], pp[1] + 28, text=txt + '  (Zone %g mm)' % round(ln, 2), fill='#1a1a1a', font=('Segoe UI', 9, 'bold'))
