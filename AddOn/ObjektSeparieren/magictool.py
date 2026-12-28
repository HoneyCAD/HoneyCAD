# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Werkzeug „Magischer Pinsel“: ein eigener Bearbeitungsmodus. Klick oder Strich findet den Rand des Details darunter und markiert es nur;
mit Umschalt gehoert die Stelle nicht dazu und die Grenze wird neu gerechnet. Zurueck und Vor gelten hier zuerst fuer die Markierungen.
Erst „Markiertes heraustrennen“ schneidet. Gerechnet wird in einem eigenen Faden, damit das Fenster bedienbar bleibt."""
import threading
import tkinter as tk

import numpy as np

from hc.i18n import T

from . import session as ss
from .body import SepError

SHIFT = 0x1
EDGES = (('auto', 'automatisch'), ('hard', 'harte'), ('soft', 'weiche'))


class MagicTool:
    def _init_magic(self):
        self._mdraw = None                                        # Strich, der gerade gemalt wird: dict(fi, pid, X, px, out)
        self._mjob = None                                         # Rechnung im Hintergrund: [Faden, Ergebnis, Fehler, was danach]
        self._mpoll = None
        self.magic_r = None                                       # Halbmesser in mm; None: passend zur Figur
        self.f_magic = None                                       # das Feld neben dem Menue

    def magic_on(self):
        return self.st['tool'] == 'magic'

    def radius(self):
        """Pinselhalbmesser in mm (echte Groesse)"""
        if self.magic_r is None and self.s is not None:
            self.magic_r = float('%.2g' % max(0.05, 0.012 * float(max(self.s.size()))))
        return self.magic_r or 1.0

    def set_radius(self, v, show=True):
        self.magic_r = min(50.0, max(0.05, float(v)))
        if show and self.f_magic is not None:
            self.magic_show()
        self.redraw()

    # ------------------------------------------------------------------ Eigenes Feld neben dem Menue
    def _magic_panel(self):
        """Feld zeigen oder verstecken: Alles, was zum Magischen Pinsel gehoert, steht zusammen neben seinem Knopf im Menue"""
        if not self.magic_on() or self.s is None:
            if self.f_magic is not None:
                self.f_magic.place_forget()
            return
        if self.f_magic is None:
            self._build_magic()
            self.mid.bind('<Configure>', lambda _e: self._place_magic(), add='+')
        self.f_magic.place(x=int(6 * self.k), y=0)
        self.f_magic.lift()
        self._place_magic()

    def _place_magic(self):
        f = self.f_magic
        if f is None or not f.winfo_manager() or self.closed:
            return
        f.update_idletasks()
        room, h, b = self.mid.winfo_height(), f.winfo_reqheight(), self.tbtn['magic']
        y = b.winfo_rooty() - self.mid.winfo_rooty()              # auf Hoehe des Knopfs, der Wuerfel unten links bleibt frei
        f.place_configure(y=max(4, min(y, room - h - int(125 * self.k))))

    def _build_magic(self):
        U, P, k = self.U, self.U.PANEL, self.k
        self.mw = int(236 * k)
        self.f_magic = tk.Frame(self.mid, bg=U.HONEY)
        r = tk.Frame(self.f_magic, bg=U.HONEY)
        r.pack(fill='x')
        tk.Label(r, text=T('Magischer Pinsel'), bg=U.HONEY, fg='#1b1b1b', font=U.FONT_B, anchor='w').pack(side='left', padx=(int(8 * k), 4), pady=int(4 * k))
        self.b_mclose = tk.Label(r, text='✕', bg=U.HONEY, fg='#1b1b1b', font=U.FONT_B, cursor='hand2')
        self.b_mclose.pack(side='right', padx=int(8 * k))
        self.b_mclose.bind('<Button-1>', lambda _e: self.magic_end())
        o = tk.Frame(self.f_magic, bg=P, padx=int(7 * k), pady=int(5 * k))
        o.pack(fill='both', expand=True, padx=2, pady=(0, 2))
        self._label(o, 'Detail anklicken oder kurz übermalen: Es wird nur markiert. Mit Umschalt gehört die Stelle nicht dazu.', self.mw, U.MUTED)
        r = tk.Frame(o, bg=P)
        r.pack(fill='x', pady=(4, 0))
        self.b_mundo = self._btn(r, 'Zurück', self.undo, T('Letzten Schritt zurücknehmen') + '  [Strg+Z]', side='left')
        self.b_mredo = self._btn(r, 'Vor', self.redo, T('Zurückgenommenen Schritt wiederholen') + '  [Strg+Y]', side='left')
        self.magic_show = self._slider(o, 'Pinselgröße', 0.1, max(5.0, round(4 * self.radius())), self.radius, lambda v: self.set_radius(v, False), 'mm', 0.05, 1.0, 50.0)
        r = tk.Frame(o, bg=P)
        r.pack(fill='x')
        tk.Label(r, text=T('Ränder'), bg=P, fg=U.FG, font=U.FONT).pack(side='left', padx=(0, 6))
        self.v_edges = tk.StringVar(value=self.st['edges'])
        for val, text in EDGES:
            self._radio(r, text, self.v_edges, val, lambda: self.magic_edges(self.v_edges.get()))
        self.l_marks = self._label(o, width=self.mw, height=2, pady=(5, 2))
        r = tk.Frame(o, bg=P)
        r.pack(fill='x')
        self.b_msmall = self._btn(r, 'Kleiner', lambda: self.magic_level(-1), T('Nächster engerer Rand der gewählten Markierung') + '  [–]', side='left')
        self.b_mbig = self._btn(r, 'Größer', lambda: self.magic_level(1), T('Nächster weiterer Rand der gewählten Markierung') + '  [+]', side='left')
        r = tk.Frame(o, bg=P)
        r.pack(fill='x', pady=(2, 0))
        self.b_unmark = self._btn(r, 'Entfernen', self.magic_drop, T('Entfernt die gewählte Markierung.') + '  [' + T('Entf') + ']', side='left')
        self.b_unall = self._btn(r, 'Alle entfernen', self.clear, 'Entfernt alle Markierungen.', side='left')
        tk.Frame(o, bg=U.LINE, height=1).pack(fill='x', pady=(8, 4))
        self._slider(o, 'Tiefe in der Figur', 0.4, 8.0, lambda: self.st['deep'], lambda v: self.st.update(deep=v), 'mm', 0.1, 1.0, 50.0)
        self._slider(o, 'Spiel rundum', 0.0, 0.6, lambda: self.st['dtol'], lambda v: self.st.update(dtol=v), 'mm', 0.01, 1.0, 2.0)
        self.b_mcut = self._btn(o, 'Markiertes heraustrennen', self.cut, T('Schneidet alle markierten Details heraus. Sie bekommen einen Fuß, der in der Figur steckt.') + '  [' + T('Eingabetaste') + ']',
                                main=True, pady=(5, 1))

    def magic_end(self):
        """Bearbeitungsmodus verlassen, die Markierungen bleiben"""
        self.set_tool('part')
        if self.s is not None and self.s.marks:
            self.say('Magischer Pinsel beendet. Die Markierungen bleiben und sind mit [M] wieder da.')

    def _magic_buttons(self):
        s = self.s
        if self.f_magic is None:
            return
        n = len(s.marks)
        m = next((m for m in s.marks if m.id == s.active), None)
        t = T('Noch nichts markiert.') if not n else T('Ein Detail ist markiert.') if n == 1 else T('%d Details sind markiert.') % n
        if m is not None:
            t += '\n' + T('Gewählt: %s mm², Rand zu %d %% gefunden') % (('%.3g' % m.area(s.figs[m.fi].body)), round(100 * m.on))
        self.l_marks.configure(text=t)
        self._on(self.b_mundo, bool(s.mundo or s.undo))
        self._on(self.b_mredo, bool(s.mredo or s.redo))
        self._on(self.b_msmall, m is not None and m.k > 0)
        self._on(self.b_mbig, m is not None and m.k < m.levels - 1)
        self._on(self.b_unmark, m is not None)
        self._on(self.b_unall, n > 0)
        bg = self.U.HONEY if n else self.U.PANEL2                 # leuchtet erst, wenn es etwas zu trennen gibt
        self.b_mcut._bg = self.b_mcut._bg0 = bg
        self.b_mcut.configure(bg=bg)
        self._on(self.b_mcut, n > 0)

    # ------------------------------------------------------------------ Bild
    def _show_marks(self):
        """Alle Markierungen in ihren Farben, die gewaehlte kraeftiger; jede mit klarem Rand"""
        g, s = self.pgl, self.s
        g.marks = {}
        if self.magic_on() and not self.preview:
            s.paint_marks(g)

    def _magic_over(self, c):
        """Strich beim Malen und Kreis des Pinsels"""
        d = self._mdraw
        if d is not None and d['px']:
            q = [v for p in d['px'] for v in p]
            if len(q) == 2:
                q += [q[0] + 1, q[1]]
            c.create_line(*q, fill='#101010', width=7, capstyle='round', joinstyle='round')
            c.create_line(*q, fill='#ff5040' if d['out'] else '#ffd21f', width=4, capstyle='round', joinstyle='round')
        if self._mjob is not None:
            U, w, k = self.U, int(230 * self.k), int(34 * self.k)
            x, y = (self.view.cam.w - w) // 2, 14
            c.create_rectangle(x, y, x + w, y + k, fill=U.PANEL, outline=U.HONEY)
            c.create_text(x + w // 2, y + k // 2, text=T('Der Rand wird gesucht …'), fill=U.FG, font=U.FONT)

    # ------------------------------------------------------------------ Maus
    def _magic_press(self, e, h, fi, pid):
        if self._mjob is not None or h is None:
            return
        if h.tri < 0:                                             # Schnittflaeche: Teil in der Liste waehlen
            self.select(h.uid)
            return
        self._mdraw = dict(fi=fi, pid=pid, X=[np.asarray(h.model, float)], N=[int(self.s.figs[fi].body.F[h.tri][0])], px=[(e.x, e.y)], out=bool(e.state & SHIFT))
        self._stroke = 'magic'
        self._mouse = (e.x, e.y)
        self.redraw()

    def _magic_drag(self, e):
        d = self._mdraw
        if d is None:
            return
        a = d['px'][-1]
        n = max(1, int(np.hypot(e.x - a[0], e.y - a[1]) / 6))
        for i in range(1, n + 1):
            q = (a[0] + (e.x - a[0]) * i / n, a[1] + (e.y - a[1]) * i / n)
            h = self.pgl.pick(self.view.cam, *q)
            if h is not None and h.tri >= 0 and h.uid == d['fi'] * ss.STEP + d['pid']:
                d['X'].append(np.asarray(h.model, float))
                d['N'].append(int(self.s.figs[d['fi']].body.F[h.tri][0]))
        d['px'].append((e.x, e.y))
        self.redraw()

    def _magic_release(self):
        d, self._mdraw = self._mdraw, None
        if d is None:
            return
        s, r = self.s, self.radius() / self.s.scale
        X = np.array(d['X'])
        keep = [0]
        for i in range(1, len(X)):                                # dicht genug, damit der Strich zusammenhaengt
            if np.linalg.norm(X[i] - X[keep[-1]]) > 0.25 * r:
                keep.append(i)
        X = X[keep]
        to = s.mark_for(d['fi'], d['N'], d['out'])
        if d['out']:
            if not to:
                self.say('Umschalt nimmt etwas von einer Markierung weg. Bitte zuerst ein Detail markieren.')
                self.redraw()
                return
        elif len(to) == 1 and len(X) < 3 and s.active not in to:  # nur angeklickt: diese Markierung waehlen
            s.active = to.pop()
            self._show()
            self._magic_tell()
            return
        self._magic_work(lambda: s.mark_find(d['fi'], d['pid'], X, r, d['out'], self.st['edges'], to), self._magic_put)

    def _magic_put(self, q):
        m, gone = q
        self.s.mark_put(m, gone)
        self._show()
        if m is None:
            self.say('Von der Markierung ist nichts mehr übrig.')
        else:
            self._magic_tell()

    def _magic_tell(self):
        self.say('Markiert. Umschalt + Klick auf eine übergelaufene Stelle nimmt sie weg, – und + wechseln den Rand. „Markiertes heraustrennen“ schneidet.')

    # ------------------------------------------------------------------ Rechnen im Hintergrund
    def _magic_work(self, fn, done):
        if self._mjob is not None:
            return
        job = self._mjob = [None, None, None, done]

        def run():
            try:
                job[1] = fn()
            except (SepError, ValueError) as ex:
                job[2] = str(ex)
            except Exception:   # noqa
                import traceback
                traceback.print_exc()
                job[2] = T('Hier ist kein Rand zu finden. Bitte etwas mehr oder mit anderem Pinsel markieren.')
        job[0] = threading.Thread(target=run, daemon=True)
        job[0].start()
        self.view.canvas.configure(cursor='watch')
        self.redraw()
        self._mpoll = self.win.after(20, self._magic_poll)

    def _magic_poll(self):
        self._mpoll = None
        job = self._mjob
        if self.closed or job is None:
            return
        if job[0].is_alive():
            self._mpoll = self.win.after(20, self._magic_poll)
            return
        self._mjob = None
        self.view.canvas.configure(cursor='crosshair' if self.magic_on() else 'arrow')
        if job[2] is not None:
            self.say(job[2])
            self.redraw()
        else:
            job[3](job[1])

    def magic_wait(self):
        """Laufende Rechnung abwarten (Schneiden, Tests)"""
        while self._mjob is not None and not self.closed:
            self._mjob[0].join(0.01)
            self.win.update()

    # ------------------------------------------------------------------ Knoepfe
    def magic_level(self, n):
        """Engeren oder weiteren Rand fuer die gewaehlte Markierung"""
        s = self.s
        if self._mjob is not None or s.active is None:
            return
        i = s.active

        def put(m):
            if m is None:
                self.say('Größer geht es hier nicht.' if n > 0 else 'Kleiner geht es hier nicht.')
                return
            s.mark_put(m)
            self._show()
            self._magic_tell()
        self._magic_work(lambda: s.mark_level(i, n), put)

    def magic_edges(self, kind):
        """Harte, weiche oder alle Raender suchen; gilt auch gleich fuer die gewaehlte Markierung"""
        self.st['edges'] = kind
        s = self.s
        if self._mjob is not None or s is None or s.active is None:
            return
        m = s.mark(s.active)
        if m.kind == kind:
            return
        b = s.figs[m.fi].body
        self._magic_work(lambda: s.mark_find(m.fi, m.part(b), m.at, m.r, False, kind, {m.id}, like=False), self._magic_put)

    def magic_drop(self):
        if self._mjob is None and self.s.active is not None:
            self.s.mark_drop(self.s.active)
            self._show()
            self.say('Markierung entfernt.')

    def magic_cut(self):
        """Alle Markierungen heraustrennen -> Nummern der neuen Teile"""
        self.magic_wait()
        s = self.s
        if self._busy or self.closed:
            return []
        if not s.marks:
            self.say('Es ist noch nichts markiert.')
            return []
        whole = self.in_view()
        self._busy = True
        try:
            got, bad = self._wait(lambda: s.mark_cut(self.st['deep'], self.st['dtol']))
            R = self._wait(lambda: [r for u in got for r in s.verify(u)])
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            return []
        finally:
            self._busy = False
        self.select(got[-1])
        self.after_change()
        if whole:
            self.fit_if_needed()
        t = T('Ein Detail ist herausgetrennt.') if len(got) == 1 else T('%d Details sind herausgetrennt.') % len(got)
        weak = [r for r in R if r['trouble']]
        if bad:
            t += ' ' + T('Bei %d ging es nicht, sie bleiben markiert: %s') % (len(bad), T(bad[0][1]))
        elif weak:
            t += ' ' + self.trouble_text(weak[0])
        elif len(got) == 1 and s.hints(got[0]):
            t += ' ' + self.note_text(s.hints(got[0])[0])
        self.say(t)
        return got
