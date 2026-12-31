# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Text-Baustein: Biege-Modus (Taste B) und Auto-Anpassung an Objektflaechen (Mixin fuer die App).

Biegen: Text waehlen > Eigenschaften "Biegen (B)" oder Taste B. An der Textmitte erscheinen drei schwarze Dreh-Pfeile (X, Y, Z);
ziehen biegt den Text um diese Achse, die Mitte bleibt an ihrem Ort (kein Anker noetig). Raster wie beim Drehen: nah grob, weiter
weg feiner, Shift = frei. Geometrie: hc/textbend.py, Parameter params['tbend'] / ['d0'] (scene.text_set_bend).

Auto-Anpassung: Knopf "Auto Anpassung" in den Eigenschaften. In der Textmitte erscheint ein runder Griff; zieht man ihn ueber ein
anderes Objekt, schmiegt sich der Text an dessen Oberflaeche (Bogenlaenge bleibt erhalten, auch um Kanten). Geometrie: hc/textfit.py;
das Ergebnis liegt als Netz in obj.wrap (scene.text_wrap), "Anpassung lösen" stellt den normalen Text wieder her."""
import math

import numpy as np

from . import scene as sc

KNOB = 9


def _add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


class TextModeMixin:
    def _text_init(self):
        self.tbend = None            # dict(o=Obj) im Biege-Modus
        self.tfit = None             # dict(o=Obj) bei aktiver Auto-Anpassung
        self._tf_surf = None
        self._tf_job = None
        self._tf_pending = None

    # ------------------------------------------------------------------ gemeinsam
    def _text_sel(self):
        o = self.sel[0] if len(self.sel) == 1 else None
        return o if (o is not None and o.kind == 'text') else None

    def _text_alive(self):
        for name in ('tbend', 'tfit'):
            s = getattr(self, name)
            if s is not None and (not any(q is s['o'] for q in self.objs) or len(self.sel) != 1 or self.sel[0] is not s['o']):
                setattr(self, name, None)
        self._text_btn()
        return self.tbend is not None or self.tfit is not None

    def _text_btn(self):
        for name, on, key, t_on, t_off in (('b_tbend', self.tbend is not None, 'tbend', 'Biegemodus beenden', 'Biegen (B)'),
                                           ('b_tfit', self.tfit is not None, 'tfit', 'Auto Anpassung beenden', 'Auto Anpassung')):
            b = getattr(self, name, None)
            if b is not None:
                try:
                    b.set_active(on)
                    b.configure(text=t_on if on else t_off)
                except Exception:   # noqa
                    pass

    def _gpu_forget(self, base):
        """Ein Netz, das nicht mehr gezeigt wird (alter Stand beim Aendern): Grafikspeicher und Netz-Zwischenspeicher sofort hergeben"""
        from . import npmesh
        npmesh.forget(base)
        g = getattr(self, 'gpu', None)
        if g is not None and base is not None:
            try:
                g.forget(base)
            except Exception:   # noqa
                pass

    def _text_axes(self, o):
        """Weltachsen (x = Leserichtung, y = Buchstaben-Oben, z = Dicke) des Textes."""
        R = o.rot_mat()
        return tuple(tuple(R[i][j] * o.flip[j] for i in range(3)) for j in range(3))

    # ------------------------------------------------------------------ Biegen
    def cmd_textbend_toggle(self):
        if self.tbend is not None:
            self._textbend_off()
            return
        o = self._text_sel()
        if o is None:
            self.nein('Text biegen: erst genau einen Text auswählen')
            return
        if o.locked:
            self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)')
            return
        if o.wrap is not None:
            self.nein('Der Text ist an ein Objekt angepasst - erst "Anpassung lösen", dann biegen')
            return
        for off in ('selr', 'align'):
            if getattr(self, off, None):
                getattr(self, '_selr_exit' if off == 'selr' else '_align_exit')()
        self.tfit = None
        self.tbend = dict(o=o)
        self._text_btn()
        self.hint('Text biegen AN: einen der drei schwarzen Pfeile an der Textmitte ziehen (X, Y oder Z). Shift = frei. Esc/B = aus')
        self.request_redraw()

    def _textbend_off(self):
        self.tbend = None
        self._text_btn()
        self.hint('Text biegen ausgeschaltet')
        self.request_redraw()

    def cmd_textbend_clear(self):
        o = self._text_sel()
        if o is None or not o.params.get('tbend'):
            self.nein('Keine Biegung vorhanden')
            return
        self.push_undo()
        old = o.base_polys()
        sc.text_set_bend(o, (0.0, 0.0, 0.0))
        self._gpu_forget(old)
        self._sync_panel()
        self.request_redraw()
        self.hint('Biegung entfernt')

    def _tb_handles(self, o):
        """[(Name, Index, Mittelpunkt C, u, v, Radius, Achse, Bezug)] der drei Bogen-Pfeile (Weltkoordinaten)."""
        M = sc.text_mid(o)
        ex, ey, ez = self._text_axes(o)
        w, h, t = sc.text_dims(o)
        px = max(0.05, self._ruler_pxmm(M))
        off = 24.0 / px
        eye = self.cam.eye
        tw = lambda v: v if _dot((eye[0] - M[0], eye[1] - M[1], eye[2] - M[2]), v) >= 0 else (-v[0], -v[1], -v[2])   # noqa: E731
        vz = tw(ez)
        sx = tw(ex)
        return [('tbz', 2, M, ex, tw(ey), h / 2.0 + off, ez, ex),
                ('tby', 1, M, ex, vz, t / 2.0 + off, ey, ez),
                ('tbx', 0, _add(M, sx, w / 2.0 + off * 0.6), ey, vz, t / 2.0 + off, ex, ey)]

    def _textbend_start(self, e, name):
        o = self.tbend['o']
        hd = next((q for q in self._tb_handles(o) if q[0] == name), None)
        if hd is None:
            return
        _n, j, C, _u, _v, _r, axis, tref = hd
        ang = self._bend_mouse_angle(C, axis, tref, e.x, e.y)
        if ang is None:
            return
        cp = self.cam.project(C)
        cpx = (cp[0], cp[1]) if cp else (e.x, e.y)
        tb = tuple(o.params.get('tbend') or (0.0, 0.0, 0.0))
        self.drag = dict(mode='tbend', x=e.x, y=e.y, j=j, P=C, axis=axis, t=tref, last=ang, acc=0.0, start=tb[j], tb=tb,
                         sgn=1.0 if j == 1 else -1.0, cpx=cpx, pushed=False, rinfo='',
                         Rpx=max(25.0, math.hypot(e.x - cpx[0], e.y - cpx[1])))
        self._begin_interact()

    def _textbend_motion(self, e):
        d = self.drag
        s = self.tbend
        if not s or not d:
            return
        o = s['o']
        ang = self._bend_mouse_angle(d['P'], d['axis'], d['t'], e.x, e.y)
        if ang is None:
            return
        da = (ang - d['last'] + math.pi) % (2 * math.pi) - math.pi
        d['acc'] += da
        d['last'] = ang
        val = d['start'] + d['sgn'] * 2.0 * math.degrees(d['acc'])
        step = 0.0
        if not (e.state & 0x1):
            m = math.hypot(e.x - d['cpx'][0], e.y - d['cpx'][1]) / d['Rpx']
            from .ui import ROT_STEPS
            for lim, stp in ROT_STEPS:
                if m <= lim:
                    step = stp
                    break
            val = round(val / step) * step
        val = max(-360.0, min(360.0, val))
        d['rinfo'] = ('%+g°   (Raster %g° - weiter weg = feiner)' % (round(val, 2), step) if step else '%+.1f° (frei)' % val)
        if not d['pushed']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                return
            self.push_undo()
            d['pushed'] = True
        tb = list(d['tb'])
        tb[d['j']] = val
        if tuple(tb) != tuple(o.params.get('tbend') or (0.0, 0.0, 0.0)):
            old = o.base_polys()
            sc.text_set_bend(o, tb)
            self._gpu_forget(old)
        self.hint('Text biegen um %s: %s' % ('XYZ'[d['j']], d['rinfo']))
        self._sync_panel()
        self.request_redraw()

    # ------------------------------------------------------------------ Auto-Anpassung
    def cmd_textfit_toggle(self):
        if self.tfit is not None:
            self.tfit = None
            self._text_btn()
            self.hint('Auto Anpassung beendet (der Text bleibt angepasst; "Anpassung lösen" macht ihn wieder gerade)')
            self.request_redraw()
            return
        o = self._text_sel()
        if o is None:
            self.nein('Auto Anpassung: erst genau einen Text auswählen')
            return
        if o.locked:
            self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)')
            return
        self.tbend = None
        self.tfit = dict(o=o)
        self._text_btn()
        done = False
        if o.wrap is None:                       # liegt/steht der Text schon an einem Objekt? dann gleich anpassen
            done = self._textfit_auto(o)
        self.hint('Auto Anpassung AN: Text an das Objekt darunter angepasst - den runden Griff in der Textmitte über die Fläche ziehen' if done else
                  'Auto Anpassung AN: den runden Griff in der Textmitte auf ein Objekt ziehen - der Text schmiegt sich an die Fläche. Esc = aus')
        self._sync_panel()
        self.request_redraw()

    def cmd_textfit_release(self):
        o = self._text_sel()
        if o is None or o.wrap is None:
            self.nein('Der Text ist nicht angepasst')
            return
        self.push_undo()
        old = o.base_polys()
        sc.text_unwrap(o)
        self._gpu_forget(old)
        self.tfit = None
        self._text_btn()
        self._sync_panel()
        self.request_redraw()
        self.hint('Anpassung gelöst - wieder ein normaler Text')

    def _textfit_surface(self, o):
        from . import textfit
        tg = [q for q in self.objs if q is not o and not q.hidden]
        key = tuple((q.id, q.version) for q in tg)
        if self._tf_surf is None or self._tf_surf[0] != key:
            self._tf_surf = (key, textfit.Surface(tg))
        return self._tf_surf[1]

    def _textfit_apply(self, o, P, N):
        old = o.base_polys()
        ok = sc.text_wrap(o, self._textfit_surface(o), P, N)
        if ok:
            self._gpu_forget(old)
        return ok

    def _textfit_auto(self, o):
        """Beim Einschalten: nächste Fläche hinter dem Text (entlang seiner Rückseite) bzw. senkrecht darunter suchen."""
        from . import textfit
        surf = self._textfit_surface(o)
        if not surf.count:
            return False
        M = np.asarray(sc.text_mid(o))
        ez = np.asarray(self._text_axes(o)[2])
        reach = max(sc.text_dims(o)) * 1.5 + 20.0
        best = None
        for dvec in (-ez, np.asarray((0.0, 0.0, -1.0))):
            O = M - dvec * 2.0
            t, n = surf.cast([O], [dvec], reach)
            if t[0] < textfit.INF and (best is None or t[0] < best[0]):
                best = (t[0], O + dvec * t[0], n[0])
        if best is None:
            return False
        self.push_undo()
        if not self._textfit_apply(o, best[1], best[2]):
            self.undo_stack.pop()
            return False
        return True

    def _textfit_at(self, x, y):
        """Text an die Fläche unter dem Mauszeiger legen. -> True bei Erfolg."""
        from . import textfit
        s = self.tfit
        if not s:
            return False
        o = s['o']
        surf = self._textfit_surface(o)
        ro, rd = self.cam.ray(x, y)
        t, n = surf.cast([ro], [rd], 1e9)
        if t[0] >= textfit.INF:
            return False
        P = _add(ro, rd, float(t[0]))
        d = self.drag
        if d and d.get('mode') == 'tfit' and not d['pushed']:
            self.push_undo()
            d['pushed'] = True
        return self._textfit_apply(o, P, n[0])

    def _textfit_refit(self, o):
        """Nach Aenderung von Text, Schrift, Tiefe oder Drehung: an derselben Stelle neu anpassen."""
        from . import textfit
        if o.wrap is None:
            return False
        w = o.wrap
        P = np.asarray(w['P']) + (np.asarray(o.pos) - np.asarray(w['c0']))
        N = np.asarray(w['N'])
        surf = self._textfit_surface(o)
        t, n = surf.cast([P + N * 10.0], [-N], 40.0)
        if t[0] < textfit.INF:
            P, N = P + N * 10.0 - N * t[0], n[0]
        if not self._textfit_apply(o, tuple(P), tuple(N)):
            self.hint('Kein Objekt mehr unter dem Text - Anpassung unverändert')
            return False
        return True

    def _tf_knob(self, o):
        """Weltpunkt des Griffs: Textmitte bzw. Ankerpunkt auf der Fläche (leicht über dem Text)."""
        if o.wrap is None:
            return sc.text_mid(o)
        w = o.wrap
        t = w['straight']['size'][2]
        lift = max(0.0, t - float(o.params.get('fit_depth', 0.3)))
        P = [w['P'][i] + (o.pos[i] - w['c0'][i]) for i in range(3)]
        return _add(P, w['N'], lift)

    def _textfit_motion(self, e):
        self._tf_pending = (e.x, e.y)                 # Mausereignisse zusammenfassen: nur die neueste Position rechnen
        if self._tf_job is None:
            self._tf_job = self.after(1, self._textfit_run)

    def _textfit_run(self):
        self._tf_job = None
        pend, self._tf_pending = self._tf_pending, None
        if pend is None or self.tfit is None:
            return
        if self._textfit_at(*pend):
            self.hint('Auto Anpassung: Text folgt der Fläche - loslassen zum Ablegen')
        else:
            self.hint('Auto Anpassung: kein Objekt unter dem Mauszeiger')
        self.request_redraw()

    # ------------------------------------------------------------------ Maus / Tasten
    def _text_press(self, e):
        """True, wenn der Klick vom Text-Modus verbraucht wurde."""
        if not self._text_alive():
            return False
        h = self._pick_handle(e.x, e.y)
        if self.tbend is not None and h in ('tbx', 'tby', 'tbz'):
            self._textbend_start(e, h)
            return True
        if self.tfit is not None and h == 'tf':
            self.drag = dict(mode='tfit', x=e.x, y=e.y, pushed=False)
            self.canvas.configure(cursor='fleur')
            self._begin_interact()
            return True
        return False

    def _text_motion(self, e):
        d = self.drag
        if not d:
            return
        if d['mode'] == 'tbend':
            self._textbend_motion(e)
        elif d['mode'] == 'tfit':
            if math.hypot(e.x - d['x'], e.y - d['y']) >= 3 or d['pushed']:
                self._textfit_motion(e)

    def _text_release(self, d):
        if d['mode'] == 'tfit' and self._tf_pending is not None:
            if self._tf_job is not None:
                try:
                    self.after_cancel(self._tf_job)
                except Exception:   # noqa
                    pass
            self.drag = d                          # letzte Position noch fertig rechnen
            self._textfit_run()
            self.drag = None
        self._sync_panel()
        self.request_redraw()

    def _text_hover(self, e):
        h = self._pick_handle(e.x, e.y)
        self.canvas.configure(cursor='exchange' if h in ('tbx', 'tby', 'tbz') else 'fleur' if h == 'tf' else 'arrow')

    def _text_key(self, e):
        k = e.keysym
        if k == 'Escape':
            if self.tbend is not None:
                self._textbend_off()
            elif self.tfit is not None:
                self.cmd_textfit_toggle()
            return True
        if k in ('b', 'B') and self.tbend is not None:
            self._textbend_off()
            return True
        return False

    # ------------------------------------------------------------------ Zeichnen
    def _draw_text_mode(self):
        """Zeichnet die Griffe des aktiven Text-Modus. -> True, wenn ein Modus aktiv ist (sonst normale Griffe zeichnen)."""
        if not self._text_alive():
            return False
        c, cam = self.canvas, self.cam
        if self.tbend is not None:
            o = self.tbend['o']
            for name, j, C, u, v, r, _axis, _tref in self._tb_handles(o):
                pc = cam.project(C)
                q0 = cam.project(_add(C, v, r))
                if pc is None or q0 is None:
                    continue
                rpx = max(8.0, math.hypot(q0[0] - pc[0], q0[1] - pc[1]))
                half = max(0.18, min(0.75, 17.0 / rpx))
                flat = []
                for k in range(13):
                    al = math.pi / 2 - half + 2 * half * k / 12.0
                    q = cam.project(_add(_add(C, u, r * math.cos(al)), v, r * math.sin(al)))
                    if q is None:
                        flat = []
                        break
                    flat.extend((q[0], q[1]))
                if len(flat) < 4:
                    continue
                tg = ('h', 'h:' + name)
                c.create_line(flat, fill='#ffffff', width=7, capstyle='round', joinstyle='round', arrow='both',
                              arrowshape=(12, 14, 6), tags=tg)
                c.create_line(flat, fill='#101010', width=4, capstyle='round', joinstyle='round', arrow='both',
                              arrowshape=(10, 12, 5), tags=tg)
                lx, ly = q0[0] + (q0[0] - pc[0]) / rpx * 13, q0[1] + (q0[1] - pc[1]) / rpx * 13
                c.create_text(lx + 1, ly + 1, text='XYZ'[j], fill='#ffffff', font=('Segoe UI', 9, 'bold'))
                c.create_text(lx, ly, text='XYZ'[j], fill=('#e0584f', '#2fb35a', '#3b82f0')[j], font=('Segoe UI', 9, 'bold'))
            dr = self.drag
            if dr and dr.get('mode') == 'tbend' and dr.get('rinfo'):
                x, y = dr['cpx']
                c.create_text(x + 1, y - 39, text=dr['rinfo'], fill='#ffffff', font=('Segoe UI', 9, 'bold'))
                c.create_text(x, y - 40, text=dr['rinfo'], fill='#1a1a1a', font=('Segoe UI', 9, 'bold'))
            return True
        o = self.tfit['o']
        pk = cam.project(self._tf_knob(o))
        if pk is not None:
            x, y = pk[0], pk[1]
            tg = ('h', 'h:tf')
            c.create_oval(x - KNOB - 2, y - KNOB - 2, x + KNOB + 2, y + KNOB + 2, fill='#ffffff', outline='', tags=tg)
            c.create_oval(x - KNOB, y - KNOB, x + KNOB, y + KNOB, fill='#f5a623', outline='#1a1a1a', width=2, tags=tg)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                c.create_line(x, y, x + dx * (KNOB - 3), y + dy * (KNOB - 3), fill='#1a1a1a', width=2, arrow='last',
                              arrowshape=(4, 5, 2), tags=tg)
        return True
