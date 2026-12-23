# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bedienung fuer "Gefaelle in der Laenge" und "Zulaufen in der Laenge" (seit 0.100.0): zwei Abschnitte im Eigenschaften-Feld und
zwei Punkte am Objekt (oben am tiefen Ende: Hoehe am Ende; an der Seite des schmalen Endes: Breite am Ende).
Die Rechnung steht in hc.alongdeform; AlongMixin haengt die Bedienung an die App (ui.App)."""
import math
import tkinter as tk
from tkinter import ttk

from . import alongdeform as ad
from .render import closest_on_line

KEYS = ('sl_end', 'sl_ang', 'sl_cur', 'sl_sd', 'sl_sc', 'na_end', 'na_st', 'na_cur')
DOT = '#f5a623'


class AlongMixin:
    # ---------------------------------------------------------------- Felder
    def _along_build(self, frow):
        from . import ui as U
        self.along_cb = {}

        def crow(sec, key, label, values, cmd, tip):
            row = tk.Frame(self.sec[sec].body, bg=U.PANEL)
            row.pack(fill='x', pady=(0, 4))
            lb = tk.Label(row, text=label, bg=U.PANEL, fg=U.MUTED, font=U.FONT, anchor='w')
            lb.pack(side='left')
            cb = ttk.Combobox(row, state='readonly', values=[U.T(v) for v in values], font=U.FONT, width=22)
            cb.pack(side='right')
            cb.bind('<<ComboboxSelected>>', lambda e: cmd(cb.current()))
            cb.bind('<MouseWheel>', lambda e: 'break')
            lb.bind('<Enter>', lambda e, t=tip: self.hint(t))
            lb.bind('<Leave>', lambda e: self.hint(''))
            self.along_cb[key] = cb

        sides = [ad.SIDE_LABEL[s] for s in ad.SIDES]
        crow('slope', 'sl_side', 'Tieferes Ende', sides, lambda i: self._along_choice('sl_side', i),
             'An diesem Ende ist die Oberseite niedriger; das andere Ende behält die Höhe des Körpers')
        frow('slope', 'Höhe am Ende (mm)', 'sl_end', 'Höhe am tieferen Ende. Auch am Objekt: den Punkt oben am tieferen Ende ziehen', (0.0, 20.0))
        frow('slope', 'Gefälle (°)', 'sl_ang', 'Dasselbe als Winkel: Höhenunterschied über die Länge', (0.0, 60.0))
        frow('slope', 'Wölbung (%)', 'sl_cur', '0 = gerade Oberseite; über 0 wölbt sie sich nach oben, unter 0 hängt sie durch', (-100.0, 100.0))
        crow('slope', 'sl_from', 'Bogen beginnt bei', [ad.FROM_LABEL[f] for f in ad.FROMS], lambda i: self._along_choice('sl_from', i),
             'Einem Ende: ein Ende hoch, das andere tief. Mitte: beide Enden fallen gleich ab. Gewölbt aus der Mitte: die Neigung bleibt, die Wölbung biegt sie um ihre Mitte')
        frow('slope', 'Seiten abgesenkt (mm)', 'sl_sd', 'Senkt beide längeren Seiten gleichmäßig ab; die Mitte behält die volle Höhe', (0.0, 20.0))
        frow('slope', 'Seitenbogen (%)', 'sl_sc', '0 = gerade Linie von der Mitte zu den Rändern; über 0 wie eine Kuppel, unter 0 hängt sie durch', (-100.0, 100.0))
        U.Btn(self.sec['slope'].body, 'Zurücksetzen', lambda: self.cmd_form_reset('slope'),
              'Gefälle und abgesenkte Seiten entfernen', self, padx=7, pady=2).pack(anchor='w')
        crow('narrow', 'na_side', 'Schmales Ende', sides, lambda i: self._along_choice('na_side', i),
             'Von oben gesehen laufen beide langen Seiten gleichmäßig zu diesem Ende zusammen')
        frow('narrow', 'Breite am Ende (mm)', 'na_end', 'Breite am schmalen Ende; 0 ergibt eine Spitze. Auch am Objekt: den Punkt an der Seite des schmalen Endes ziehen', (0.0, 20.0))
        frow('narrow', 'Beginnt bei (%)', 'na_st', 'Wo in der Länge das Zulaufen beginnt: 0 % am breiten Ende, 50 % in der Mitte', (0.0, 95.0))
        frow('narrow', 'Wölbung (%)', 'na_cur', '0 = gerade Seiten; über 0 wölben sie sich nach außen wie ein Bootsbug, unter 0 ziehen sie sich ein', (-100.0, 100.0))
        U.Btn(self.sec['narrow'].body, 'Zurücksetzen', lambda: self.cmd_form_reset('narrow'),
              'Zulaufen entfernen (wieder überall gleich breit)', self, padx=7, pady=2).pack(anchor='w')

    def _along_sync(self, o, can):
        """Felder, Auswahlfelder und Regler-Bereiche auf das gewaehlte Objekt stellen."""
        from . import ui as U
        self.sec['slope'].show(can)
        self.sec['narrow'].show(can)
        if not can:
            return
        bs = self._form_base(o)
        H = bs[2]
        side, e, cur, frm = ad.slope_raw(o.params)
        sd, sc_ = ad.sdrop_raw(o.params)
        nside, ne, nst, ncur = ad.narrow_raw(o.params)
        W = bs[1] if ad.along_x(nside) else bs[0]
        f3 = lambda v: U.fmt(round(v, 3))   # noqa: E731
        self._setvar('sl_end', f3(ad.end_mm(e, H, ad.MIN_END) if e < 1.0 else H))
        self._setvar('sl_ang', U.fmt(round(ad.slope_angle(o.params, bs), 2)))
        self._setvar('sl_cur', f3(cur * 100.0))
        self._setvar('sl_sd', f3(min(max(0.0, H - min(ad.MIN_END, H)), sd * H)))
        self._setvar('sl_sc', f3(sc_ * 100.0))
        self._setvar('na_end', f3(ad.end_mm(ne, W, ad.NARROW_MIN) if ne < 1.0 else W))
        self._setvar('na_st', f3(nst * 100.0))
        self._setvar('na_cur', f3(ncur * 100.0))
        for key, val in (('sl_side', ad.SIDES.index(side)), ('sl_from', ad.FROMS.index(frm)), ('na_side', ad.SIDES.index(nside))):
            try:
                self.along_cb[key].current(val)
            except tk.TclError:
                pass
        run = max(1e-6, ad.slope_run(side, frm, bs))
        for key, top in (('sl_end', H), ('sl_sd', H), ('na_end', W), ('sl_ang', max(1.0, math.degrees(math.atan2(H, run))))):
            self.scales[key].configure(to=max(0.5, top))

    # ---------------------------------------------------------------- Aenderungen
    def _along_ok(self):
        from . import formdeform as _fd
        return len(self.sel) == 1 and not self.sel[0].locked and _fd.supports(self.sel[0])

    def _along_set(self, o, slope=None, sdrop=None, narrow=None):
        """Werte setzen (ein Rueckgaengig-Schritt, wenn sich etwas aendert). -> True, wenn geaendert"""
        before = tuple(o.params.get(k) for k in ad.KEYS)
        cur = dict(o.params)
        probe = type('P', (), {'params': cur, 'touch': lambda self_: None})()
        ad.set_params(probe, slope=slope, sdrop=sdrop, narrow=narrow)
        if tuple(cur.get(k) for k in ad.KEYS) == before:
            return False
        self.push_undo()
        old = o.base_polys()
        ad.set_params(o, slope=slope, sdrop=sdrop, narrow=narrow)
        if hasattr(self, '_gpu_forget'):
            self._gpu_forget(old)
        return True

    def _along_choice(self, key, i):
        if not self._along_ok():
            return
        o = self.sel[0]
        if key == 'sl_side':
            s = ad.slope_raw(o.params)
            ch = self._along_set(o, slope=(ad.SIDES[i], s[1], s[2], s[3]))
        elif key == 'sl_from':
            s = ad.slope_raw(o.params)
            ch = self._along_set(o, slope=(s[0], s[1], s[2], ad.FROMS[i]))
        else:
            s = ad.narrow_raw(o.params)
            # die Breite am Ende bleibt in mm gleich, auch wenn jetzt die andere Richtung quer liegt
            bs = self._form_base(o)
            w_old = bs[1] if ad.along_x(s[0]) else bs[0]
            w_new = bs[1] if ad.along_x(ad.SIDES[i]) else bs[0]
            e = s[1] if s[1] >= 1.0 else min(1.0, s[1] * w_old / max(1e-9, w_new))
            ch = self._along_set(o, narrow=(ad.SIDES[i], e, s[2], s[3]))
        self._sync_panel()
        if ch:
            self.request_redraw()
        self.canvas.focus_set()

    def _along_commit(self, key, val):
        """Feld uebernehmen (aus ui._commit_field)."""
        if not self._along_ok():
            self._sync_panel()
            return
        o = self.sel[0]
        bs = self._form_base(o)
        H = max(1e-9, bs[2])
        side, e, cur, frm = ad.slope_raw(o.params)
        sd, sc_ = ad.sdrop_raw(o.params)
        nside, ne, nst, ncur = ad.narrow_raw(o.params)
        W = max(1e-9, bs[1] if ad.along_x(nside) else bs[0])
        pc = lambda v: max(-100.0, min(100.0, v)) / 100.0   # noqa: E731
        if key == 'sl_end':
            ch = self._along_set(o, slope=(side, max(0.0, min(H, val)) / H, cur, frm))
        elif key == 'sl_ang':
            ch = self._along_set(o, slope=(side, ad.end_for_angle(val, side, frm, bs), cur, frm))
        elif key == 'sl_cur':
            ch = self._along_set(o, slope=(side, e, pc(val), frm))
        elif key == 'sl_sd':
            ch = self._along_set(o, sdrop=(max(0.0, min(H, val)) / H, sc_))
        elif key == 'sl_sc':
            ch = self._along_set(o, sdrop=(sd, pc(val)))
        elif key == 'na_end':
            ch = self._along_set(o, narrow=(nside, max(0.0, min(W, val)) / W, nst, ncur))
        elif key == 'na_st':
            ch = self._along_set(o, narrow=(nside, ne, max(0.0, min(95.0, val)) / 100.0, ncur))
        else:
            ch = self._along_set(o, narrow=(nside, ne, nst, pc(val)))
        self._sync_panel()
        if ch:
            self.request_redraw()

    def _along_reset(self, which):
        """'slope' (mit abgesenkten Seiten) oder 'narrow' entfernen. -> True, wenn etwas entfernt wurde"""
        o = self.sel[0]
        if which == 'slope':
            if not (o.params.get('slope') or o.params.get('sdrop')):
                return False
            return self._along_set(o, slope=('back', 1.0, 0.0, 'end'), sdrop=(0.0, 0.0))
        if not o.params.get('narrow'):
            return False
        return self._along_set(o, narrow=('back', 1.0, 0.0, 0.0))

    # ---------------------------------------------------------------- Punkte am Objekt
    def _along_world(self, o, L):
        R = o.rot_mat()
        v = [L[i] * o.flip[i] for i in range(3)]
        return tuple(o.pos[i] + R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2] for i in range(3))

    def _along_dots(self, o):
        """[(Name, Weltpunkt)] der Punkte, die gerade gezeigt werden: wenn das Merkmal gesetzt oder sein Abschnitt offen ist."""
        from . import formdeform as _fd
        if not _fd.supports(o) or _fd._bent(o) or _fd.generic(o):
            return []
        out = []
        if ad.slope_of(o.params) is not None or self.sec['slope'].is_open:
            out.append(('sle', self._along_world(o, ad.slope_handle(o.params, o.size))))
        if ad.narrow_of(o.params) is not None or self.sec['narrow'].is_open:
            out.append(('nae', self._along_world(o, ad.narrow_handle(o.params, o.size)[0])))
        return out

    def _draw_along_dots(self, o):
        c, cam = self.canvas, self.cam
        for name, P in self._along_dots(o):
            pr = cam.project(P)
            if pr:
                c.create_oval(pr[0] - 6, pr[1] - 6, pr[0] + 6, pr[1] + 6, fill=DOT, outline='#1a1a1a', width=2, tags=('h', 'h:' + name))

    def _along_handle_start(self, name, e):
        o = self.sel[0]
        R = o.rot_mat()
        if name == 'sle':
            L = ad.slope_handle(o.params, o.size)
            ax, sign = 2, 1.0
            v0 = L[2] + o.size[2] / 2.0                                   # Hoehe am Ende (mm)
        else:
            L, ax = ad.narrow_handle(o.params, o.size)
            sign = 1.0
            v0 = L[ax]                                                    # halbe Breite am Ende (mm)
        d3 = [R[i][ax] * o.flip[ax] * sign for i in range(3)]
        P0 = self._along_world(o, L)
        ro, rd = self.cam.ray(e.x, e.y)
        s = closest_on_line(P0, tuple(d3), ro, rd)
        self.drag = dict(mode='handle', name=name, along=True, o=o, P0=P0, dir=tuple(d3), s0=s or 0.0, v0=v0, pushed=False, x=e.x, y=e.y,
                         st=dict(pos=tuple(o.pos), size=tuple(o.size), rot=tuple(o.rot)))
        self._begin_interact()

    def _along_handle_drag(self, e):
        from . import ui as U
        d = self.drag
        o = d['o']
        if not d['pushed'] and math.hypot(e.x - d['x'], e.y - d['y']) < 2:
            return
        ro, rd = self.cam.ray(e.x, e.y)
        s = closest_on_line(d['P0'], d['dir'], ro, rd)
        if s is None:
            return
        v = d['v0'] + (s - d['s0'])
        g = self.snap
        self._no_undo = d['pushed']
        try:
            if d['name'] == 'sle':
                H = max(1e-9, float(o.size[2]))
                if g:
                    v = round(v / g) * g
                v = max(0.0, min(H, v))
                side, _e, cur, frm = ad.slope_raw(o.params)
                ch = self._along_set(o, slope=(side, v / H, cur, frm))
                self.hint('Höhe am Ende: %s mm' % U.fmt(round(ad.end_mm(v / H, H, ad.MIN_END), 3)))
            else:
                nside, _e, nst, ncur = ad.narrow_raw(o.params)
                W = max(1e-9, float(o.size[1] if ad.along_x(nside) else o.size[0]))
                w = 2.0 * v
                if g:
                    w = round(w / g) * g
                w = max(0.0, min(W, w))
                ch = self._along_set(o, narrow=(nside, w / W, nst, ncur))
                self.hint('Breite am Ende: %s mm' % U.fmt(round(ad.end_mm(w / W, W, ad.NARROW_MIN), 3)))
        finally:
            self._no_undo = False
        if ch:
            d['pushed'] = True
            self._sync_panel()
            self.request_redraw()
