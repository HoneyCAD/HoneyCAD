# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Text-Schild" (Vorbild: layerlings Namensschild; eigener Code, Rechnung in hc.textsign).

Die Kachel "Text-Schild" bei den Basis-Formen legt ein Schild mit dem Text "Honey" ab und oeffnet dieses Fenster. Jede Aenderung
baut das Schild im Entwurf sofort neu (ein Rueckgaengig-Schritt fuer alle Aenderungen eines Fensters); "Abbrechen" stellt den
Zustand vom Oeffnen wieder her. Ein vorhandenes Schild oeffnet der Knopf "Text-Schild bearbeiten" bei den Eigenschaften."""
import math
import tkinter as tk

from . import hollow as hw
from . import textsign as ts
from .hollowmode import _ToolWin, _num

PV_VIEWS = {'iso': (-28.0, 38.0), 'top': (0.0, 89.0)}


class SignMixin:
    def _sign_init(self):
        self._sign_win = None
        self._sign_id = None
        self._sign_job = None

    def _sign_obj(self):
        return next((o for o in self.objs if o.id == self._sign_id), None)

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_sign(self, o=None):
        """Fenster fuer das gewaehlte (oder uebergebene) Text-Schild oeffnen."""
        if o is None:
            o = self.sel[0] if len(self.sel) == 1 else None
        if not ts.is_sign(o):
            self.nein('Text-Schild: zuerst ein Text-Schild wählen (Kachel „Text-Schild“ bei den Basis-Formen legt eins ab)')
            return
        if self._sign_win is not None:
            self._sign_close(keep=True)
        for closer in ('_hollow_close', '_lid_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        self._sign_id = o.id
        self._sign_def = ts.get(o)[0]
        self._sign_orig = ts.get(o)[0]
        self._sign_changed = False
        t = self._sign_win = _ToolWin(self, 'Text-Schild', 'Buchstaben auf farbigen Schichten', 'Fertig',
                                      lambda: self._sign_close(keep=True), lambda: self._sign_close(keep=False))
        t.name.configure(text=o.name)
        t.profile_setup('Text-Schild', 'Text-Schild', lambda: dict(self._sign_def), self._sign_profile_apply,
                        lambda: ts.norm({}))                     # Profile (seit 0.133.0)
        t.help.configure(text='Oben die Buchstaben, jede Zeile darunter ist eine Schicht in eigener Farbe. '
                              'Jede Änderung siehst du sofort.')
        t.preview_setup([('iso', 'Schräg'), ('top', 'Von oben')], self._sign_scene)
        t.pv['yaw'], t.pv['pitch'] = PV_VIEWS['iso']
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self._sign_view(k))
        t.on_rebuild = self._sign_build
        self._sign_build()
        self._sign_poll()

    def _sign_view(self, key):
        t = self._sign_win
        if t is None:
            return
        t.pv['yaw'], t.pv['pitch'] = PV_VIEWS[key]
        t.preview_mode(key)

    def _sign_poll(self):
        if self._sign_win is None:
            return
        if self._sign_obj() is None:                             # Schild geloescht oder durch Rueckgaengig verschwunden
            self._sign_close(keep=True)
            return
        self.after(500, self._sign_poll)

    def _sign_close(self, keep=True):
        t = self._sign_win
        if t is None:
            return
        if self._sign_job is not None:
            try:
                self.after_cancel(self._sign_job)
            except Exception:   # noqa
                pass
            self._sign_job = None
            if keep:
                self._sign_apply()
        if self._sign_changed and self._sign_obj() is not None:      # Verlauf und Datei bekommen das Ergebnis (startmenu._auto_flush)
            self._set_dirty(True)
        if not keep and self._sign_changed and self._sign_obj() is not None:
            self._sign_def = self._sign_orig
            self._sign_apply(undo=False)
            if self.undo_stack:
                self.undo_stack.pop()
            self.hint('Text-Schild: Änderungen verworfen')
        self._sign_win = None
        t.win.destroy()

    # ------------------------------------------------------------ rechnen
    def _sign_scene(self):
        try:
            res = ts.build(self._sign_def)
        except ts.SignError as ex:
            raise hw.HollowError(str(ex))
        pairs = [(m, c) for _i, c, m in res['parts']]
        w, d, h = res['size']
        return dict(build=lambda mode, side: pairs, edges=False,
                    info='%s × %s × %s mm' % (_num(w, 1), _num(d, 1), _num(h, 1)))

    def _sign_touch(self, rebuild=False, delay=260):
        """Nach einer Aenderung: Vorschau und Entwurf kurz verzoegert neu aufbauen."""
        t = self._sign_win
        if t is None:
            return
        if rebuild:
            y = t.canvas.yview()[0]
            self._sign_build()
            t.canvas.yview_moveto(y)
        t.preview_request(delay)
        if self._sign_job is not None:
            try:
                self.after_cancel(self._sign_job)
            except Exception:   # noqa
                pass
        self._sign_job = self.after(delay + 40, lambda: self._gen_spaeter('_sign_job', self._sign_apply))

    def _sign_apply(self, undo=True):
        """Das Schild im Entwurf aus self._sign_def neu aufbauen (gleiche Stelle, gleiche Drehung). -> neues Objekt oder None"""
        if self._sign_job is not None:                           # ein noch wartender Aufbau waere sonst spaeter ein zweiter
            try:
                self.after_cancel(self._sign_job)
            except Exception:   # noqa
                pass
        self._sign_job = None
        o = self._sign_obj()
        t = self._sign_win
        if o is None:
            return None
        try:
            g, res = ts.make_obj(self._sign_def, o.name)
        except (ts.SignError, hw.HollowError) as ex:
            if t is not None:
                t.error(str(ex))
            return None
        except Exception as ex:   # noqa
            if t is not None:
                t.error('Das Schild ließ sich nicht aufbauen (%s).' % repr(ex)[:100])
            return None
        if undo and not self._sign_changed:
            self.push_undo()
            self._sign_changed = True
        # die Mitte der Buchstaben bleibt, wo sie war; die Unterseite bleibt auf ihrer Hoehe; Drehung um z bleibt
        a = math.radians(o.rot[2])
        ca, sa = math.cos(a), math.sin(a)
        oo = ts.get(o)[1]
        cx, cy = o.pos[0] + ca * oo[0] - sa * oo[1], o.pos[1] + sa * oo[0] + ca * oo[1]
        no = ts.get(g)[1]
        g.pos = [cx - (ca * no[0] - sa * no[1]), cy - (sa * no[0] + ca * no[1]), o.pos[2] - o.size[2] / 2.0 + g.size[2] / 2.0]
        g.rot = [0.0, 0.0, o.rot[2]]
        g.hidden, g.locked = o.hidden, o.locked
        if o.params.get('offs'):                      # Toleranz (hc.offset) bleibt beim Bearbeiten erhalten
            g.params['offs'] = o.params['offs']
        g.touch()
        old = o.base_polys()
        was_sel = o in self.sel
        self.objs[self.objs.index(o)] = g
        if hasattr(self, '_gpu_forget'):
            self._gpu_forget(old)
        self._sign_id = g.id
        self._live_changed()                                     # auch die zweite, dritte ... Aenderung ist ungespeichert
        if was_sel:
            self.sel = [g if q is o else q for q in self.sel]
        self._selection_changed()
        self.request_redraw()
        if t is not None and res['notes']:
            t.pv_info.configure(text=' '.join(res['notes']))
        return g

    # ------------------------------------------------------------ Fenster
    def _sign_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0)"""
        self._sign_def = ts.norm(d)
        self._sign_touch(True)

    def _sign_set(self, key, value, rebuild=False):
        self._sign_def[key] = value
        self._sign_def = ts.norm(self._sign_def)
        self._sign_touch(rebuild)

    def _sign_layer(self, i, key, value, rebuild=False):
        layers = [dict(la) for la in self._sign_def['layers']]
        if not (0 <= i < len(layers)):
            return
        layers[i][key] = value
        self._sign_set('layers', layers, rebuild)

    def _sign_layers(self, delta):
        la = self._sign_def['layers']
        self._sign_set('layers', ts.add_layer(la) if delta > 0 else ts.remove_layer(la), True)

    def _sign_color(self, i):
        from tkinter import colorchooser
        cur = self._sign_def['layers'][i]['color']
        c = colorchooser.askcolor(color=cur, parent=self._sign_win.win, title='Farbe der Schicht %d' % (i + 1))[1]
        if c:
            self._sign_layer(i, 'color', c.lower(), True)

    def _sign_font(self):
        from . import textgen
        from .fontpicker import FontPicker
        d = self._sign_def
        FontPicker(self, d['text'], textgen.display_name(d['font']), lambda name: self._sign_set('font', name, True))

    def _sign_entry(self, parent, value, cmd, width=6, nd=2):
        """Zahlenfeld: cmd(Wert) bei Eingabe/Verlassen."""
        from . import ui
        var = tk.StringVar(value=_num(value, nd))
        e = tk.Entry(parent, textvariable=var, width=width, justify='right', bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG,
                     relief='flat', font=('Segoe UI', 10, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)

        def go(_e=None):
            try:
                v = float(var.get().replace(',', '.'))
            except ValueError:
                var.set(_num(value, nd))
                return
            cmd(v)
        e.bind('<Return>', go)
        e.bind('<FocusOut>', go)
        e.var = var
        return e

    def _sign_build(self):
        from . import textgen, ui
        t, d = self._sign_win, self._sign_def
        if t is None:
            return
        P = ui.PANEL
        t.clear()
        # ---- Text
        t.head('Text')
        tv = tk.StringVar(value=d['text'])
        te = tk.Entry(t.body, textvariable=tv, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat',
                      font=('Segoe UI', 12, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        te.pack(fill='x', padx=14, pady=(0, 4), ipady=4)

        def text_changed(_e=None):
            v = tv.get()
            if v.strip() and v != self._sign_def['text']:
                self._sign_set('text', v)
        te.bind('<KeyRelease>', text_changed)
        te.bind('<Return>', text_changed)
        t.w_text, t.w_text_var = te, tv
        row = tk.Frame(t.body, bg=P)
        row.pack(fill='x', padx=14, pady=(4, 0))
        tk.Label(row, text='Schriftart', bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')
        t.w_font = ui.Btn(row, textgen.display_name(d['font']) + '  ▾', self._sign_font, 'Schriftart wählen (alle Schriften des Systems)',
                          self, padx=10, pady=4, font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        t.w_font.pack(side='right')
        t.w_size = t.slider('Buchstabengröße', ts.MIN_SIZE, 60.0, d['size'], lambda v: self._sign_set('size', v), step=0.5, nd=1)
        t.hint('Wie hoch die Großbuchstaben auf der Platte sind, von oben gesehen.')
        t.w_vert = t.check('Buchstaben untereinander', d['vertical'], lambda v: self._sign_set('vertical', v))
        # ---- Schichten
        hr = tk.Frame(t.body, bg=P)
        hr.pack(fill='x', padx=14, pady=(10, 2))
        tk.Label(hr, text='Schichten', bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')
        n = len(d['layers'])
        t.w_plus = ui.Btn(hr, '+', lambda: self._sign_layers(1), 'Unten eine Schicht anfügen', self, padx=9, pady=2,
                          font=('Segoe UI', 11, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        t.w_plus.pack(side='right')
        tk.Label(hr, text=str(n), bg=P, fg=ui.FG, font=('Segoe UI', 10, 'bold'), width=3).pack(side='right')
        t.w_minus = ui.Btn(hr, '–', lambda: self._sign_layers(-1), 'Unterste Schicht entfernen', self, padx=9, pady=2,
                           font=('Segoe UI', 11, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        t.w_minus.pack(side='right')
        grid = tk.Frame(t.body, bg=P)
        grid.pack(fill='x', padx=14, pady=(2, 2))
        for c, txt in enumerate(('Farbe', 'Breiter um\n(mm)', 'Ecken', 'Höhe\n(mm)', 'Ohne\nLöcher')):
            tk.Label(grid, text=txt, bg=P, fg=ui.MUTED, font=('Segoe UI', 8), justify='left').grid(row=0, column=c, sticky='w', padx=2)
        t.w_layers = []
        jn = dict(ts.JOINS)
        nxt = {'round': 'bevel', 'bevel': 'miter', 'miter': 'round'}
        for i, la in enumerate(d['layers']):
            sw = tk.Label(grid, bg=la['color'], width=4, height=1, cursor='hand2', highlightthickness=1, highlightbackground=ui.LINE)
            sw.grid(row=i + 1, column=0, padx=2, pady=3, sticky='w')
            sw.bind('<Button-1>', lambda e, k=i: self._sign_color(k))
            w = dict(color=sw)
            if i == 0:
                tk.Label(grid, text='Buchstaben', bg=P, fg=ui.MUTED, font=ui.FONT).grid(row=1, column=1, columnspan=2, sticky='w', padx=2)
            else:
                w['grow'] = self._sign_entry(grid, la['grow'], lambda v, k=i: self._sign_layer(k, 'grow', v))
                w['grow'].grid(row=i + 1, column=1, padx=2, sticky='w')
                w['join'] = ui.Btn(grid, jn[la['join']], lambda k=i, j=la['join']: self._sign_layer(k, 'join', nxt[j], True),
                                   'Ecken dieser Schicht: Rund, Schräg oder Spitz (anklicken wechselt)', self, padx=7, pady=3,
                                   font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
                w['join'].grid(row=i + 1, column=2, padx=2, sticky='w')
            w['height'] = self._sign_entry(grid, la['height'], lambda v, k=i: self._sign_layer(k, 'height', v))
            w['height'].grid(row=i + 1, column=3, padx=2, sticky='w')
            if i > 0:
                bv = tk.BooleanVar(value=la['solid'])
                cb = tk.Checkbutton(grid, variable=bv, command=lambda k=i, v=bv: self._sign_layer(k, 'solid', v.get()), bg=P,
                                    selectcolor=ui.PANEL2, activebackground=P)
                cb.grid(row=i + 1, column=4, padx=2)
                w['solid'] = bv
            t.w_layers.append(w)
        # ---- Buchstabenkante
        t.head('Buchstabenkante')
        t.w_edge = t.chips(list(ts.EDGES), 3, {d['edge']}, lambda k: self._sign_set('edge', k, True))
        if d['edge'] != 'none':
            t.w_edge_size = t.slider('Größe der Kante', ts.MIN_EDGE, 2.0, d['edge_size'], lambda v: self._sign_set('edge_size', v), step=0.05)
        # ---- Schluesselring
        t.w_ring = t.check('Loch für den Schlüsselring', d['ring'], lambda v: self._sign_set('ring', v, True))
        if d['ring']:
            t.w_ring_d = t.slider('Lochdurchmesser', ts.RING_MIN, ts.RING_MAX, d['ring_d'], lambda v: self._sign_set('ring_d', v), step=0.5, nd=1)
            t.head('Seite')
            t.w_ring_side = t.chips(list(ts.RING_SIDES), 3, {d['ring_side']}, lambda k: self._sign_set('ring_side', k, True))
            t.w_ring_along = t.slider('Lage an der Seite', -40.0, 40.0, d['ring_along'], lambda v: self._sign_set('ring_along', v), step=0.5, nd=1)
            t.hint('Schiebt die Lasche oben nach links oder rechts. 0 ist die Mitte.' if d['ring_side'] == 'top' else
                   'Schiebt die Lasche an ihrer Seite nach oben oder unten, zum Beispiel an einen Buchstaben, der weiter hinausreicht. '
                   '0 ist die Mitte.')
        t.hint('Jede Schicht ist ein eigener Körper in eigener Farbe; das Schild ist ihre Gruppe (Gruppierung aufheben trennt sie). '
               'Für den mehrfarbigen Druck: Farbwechsel an den Höhen der Schichten.')
        t.error('')
        t.fit()
        t.preview_request(60)
