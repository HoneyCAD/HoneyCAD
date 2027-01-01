# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Werkzeug „Magischer Pinsel“: ein eigener Bearbeitungsmodus. Klick oder Strich findet den Rand der Stelle darunter und markiert sie nur. Alles, was
markiert wird, gehoert zu EINEM Teil, bis es herausgetrennt ist; mit Umschalt gehoert eine Stelle nicht dazu und die Grenze wird neu gerechnet.
Zurueck und Vor gelten hier zuerst fuer die Markierung. Erst „Markiertes heraustrennen“ schneidet, danach beginnt das naechste Teil. Gerechnet wird in einem eigenen Faden, damit das Fenster bedienbar bleibt."""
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
        self._mjob = None                                         # Rechnung im Hintergrund: [Faden, Ergebnis, Fehler, was danach, Hinweis im Bild]
        self._mpoll = None
        self.magic_r = None                                       # Halbmesser in mm; None: passend zur Figur
        self.f_magic = None                                       # das Feld neben dem Menue
        self._wall_job = self._cave_job = None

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
        self._label(o, 'Anklicken oder übermalen: Jede Stelle kommt zum selben Teil dazu, mit Umschalt gehört sie nicht dazu. Erst nach dem Heraustrennen beginnt das nächste Teil.', self.mw, U.MUTED)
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
        self.b_msmall = self._btn(r, 'Kleiner', lambda: self.magic_level(-1), T('Nächster engerer Rand der zuletzt markierten Stelle') + '  [–]', side='left')
        self.b_mbig = self._btn(r, 'Größer', lambda: self.magic_level(1), T('Nächster weiterer Rand der zuletzt markierten Stelle') + '  [+]', side='left')
        r = tk.Frame(o, bg=P)
        r.pack(fill='x', pady=(2, 0))
        self.b_unmark = self._btn(r, 'Stelle entfernen', self.magic_drop, T('Nimmt die zuletzt markierte Stelle wieder weg.') + '  [' + T('Entf') + ']', side='left')
        self.b_unall = self._btn(r, 'Alles entfernen', self.clear, 'Entfernt die ganze Markierung.', side='left')
        r = tk.Frame(o, bg=P)
        r.pack(fill='x', pady=(2, 0))
        self.b_malike = self._btn(r, 'Alle gleichen Stellen markieren', self.magic_alike,
                                  'Nimmt jede andere Stelle in derselben Farbe dazu, zum Beispiel alle roten Scheiben einer Lampe, wenn eine markiert ist. Geht bei Modellen mit Farben.', side='left')
        tk.Frame(o, bg=U.LINE, height=1).pack(fill='x', pady=(8, 4))
        self._slider(o, 'Tiefe in der Figur', 0.4, 8.0, lambda: self.st['deep'], lambda v: self.st.update(deep=v), 'mm', 0.1, 1.0, 50.0)
        self._slider(o, 'Spiel rundum', 0.0, 0.6, lambda: self.st['dtol'], lambda v: self.st.update(dtol=v), 'mm', 0.01, 1.0, 2.0)
        self.b_mcut = self._btn(o, 'Markiertes heraustrennen', self.cut, T('Schneidet alles Markierte als ein Teil heraus. Es bekommt einen Fuß, der in der Figur steckt.') + '  [' + T('Eingabetaste') + ']',
                                main=True, pady=(5, 1))

        tk.Frame(o, bg=U.LINE, height=1).pack(fill='x', pady=(8, 2))
        self.v_hollow = tk.BooleanVar(value=False)
        self.c_hollow = self._check(o, 'Figur innen hohl, zum Beispiel für ein Licht', self.v_hollow, lambda: self.hollow_set(self.v_hollow.get()), width=self.mw)
        self.wall_show = self._slider(o, 'Wandstärke', 0.8, 6.0, lambda: self.st['wall'], self.hollow_wall, 'mm', 0.1, 1.0, 10.0)
        self.l_hollow = self._label(o, width=self.mw, height=3, pady=(2, 0))

    # ------------------------------------------------------------------ Innen hohl
    def hollow_set(self, on):
        """Figur hinter den Fenstern aushoehlen oder wieder massiv machen. Ist erst markiert, wird das Markierte gleich herausgetrennt"""
        u = self.s.hollow_at(self.cur) if self.s is not None else None
        if u is None and on and not self._busy and self.s is not None:
            if not self.s.marks:
                self.say('Bitte zuerst die Fenster markieren: Durch ihre Öffnung kommt man innen heran.')
            elif self.magic_cut() is not None:
                u = self.s.hollow_at(self.cur)
        if u is None or self._busy:
            self._magic_buttons()
            return
        try:
            r = self._wait(lambda: self.s.hollow(u, self.st['wall'] if on else None), 'Der Hohlraum wird gerechnet …')
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            self._magic_buttons()
            return
        self.after_change()
        self.say(T('Innen hohl, hinter jedem Fenster ist es offen. Blende ein Fenster mit dem Auge in der Liste aus, um hineinzusehen.') + self._left_text() if r is not None else 'Die Figur ist innen wieder massiv.')

    def _left_text(self):
        """Stellen, die sich eben nicht heraustrennen liessen"""
        n = self.s.mark_left if self.s.marks else 0
        return ' ' + (T('Eine Stelle ließ sich nicht herausnehmen, sie ist noch markiert.') if n == 1 else T('%d Stellen ließen sich nicht herausnehmen, sie sind noch markiert.') % n) if n else ''

    def hollow_wall(self, v):
        """Wandstaerke; ist die Figur schon hohl, wird neu gerechnet, sobald der Regler ruht"""
        self.st['wall'] = float(v)
        self._later('_wall_job', 350, self._wall_now)

    def _later(self, job, ms, fn):
        if getattr(self, job) is not None:
            self.win.after_cancel(getattr(self, job))
        setattr(self, job, self.win.after(ms, fn))

    def _wall_now(self):
        self._wall_job = None
        if self.closed or self.s is None:
            return
        u = self.s.hollow_at(self.cur)
        if u is None or self.s.piece(u).hollow in (None, self.st['wall']):
            return
        if self._busy:
            self._later('_wall_job', 200, self._wall_now)
        else:
            self.hollow_set(True)

    def _caves(self):
        """Verbindungen oder Groesse haben sich geaendert: Hohlraum nachrechnen"""
        self._cave_job = None
        if self.closed or not self.s.stale():
            return
        if self._busy or self._mjob is not None:
            self._later('_cave_job', 200, self._caves)
            return
        self._wait(self.s.caves, 'Der Hohlraum wird gerechnet …')
        self._show()
        q = self.s.cave(self.s.hollow_at(self.cur))
        if isinstance(q, str):
            self.say(q)

    def _hollow_buttons(self):
        s, u = self.s, self.s.hollow_at(self.cur)
        q = s.cave(u)
        on = u is not None and s.piece(u).hollow is not None
        if on and self._wall_job is None and s.piece(u).hollow != self.st['wall']:
            self.st['wall'] = s.piece(u).hollow
            self.wall_show()
        self.v_hollow.set(on)
        self.c_hollow.configure(state='normal' if u is not None or s.marks else 'disabled')
        if isinstance(q, dict):
            t = T('Hohlraum %s cm³. Größte Öffnung %s × %s mm: So groß darf das Licht sein.') % (('%.3g' % q['volume'],) + tuple(self._mm(x) for x in q['opening']))
            if q['closed']:
                t += ' ' + T('Hinter %d Fenstern ist kein Platz.') % q['closed']
        else:
            t = q if isinstance(q, str) else T('Hinter den Fenstern bleibt überall diese Wand stehen.') if u is not None else \
                T('Das Markierte wird dabei gleich herausgetrennt.') if s.marks else T('Geht, sobald ein Fenster markiert oder herausgetrennt ist.')
        self.l_hollow.configure(text=t, fg=self.warn_col() if isinstance(q, str) else self.U.MUTED)

    @staticmethod
    def _mm(x):
        return ('%.1f' % x).rstrip('0').rstrip('.')

    def magic_end(self):
        """Bearbeitungsmodus verlassen, die Markierung bleibt"""
        self.set_tool('part')
        if self.s is not None and self.s.marks:
            self.say('Magischer Pinsel beendet. Die Markierung bleibt und ist mit [M] wieder da.')

    def _magic_buttons(self):
        s = self.s
        if self.f_magic is None:
            return
        n, q = len(s.marks), s.marked()
        m = next((m for m in s.marks if m.id == s.active), None)
        t = T('Noch nichts markiert.') if q is None else T('Ein Teil ist markiert: %s mm²') % ('%.3g' % q[3])
        if q is not None and q[4] > 1:
            t += ' ' + T('(%d getrennte Stellen)') % q[4]
        if m is not None:
            t += '\n' + T('Rand zu %d %% gefunden') % round(100 * m.on)
        self.l_marks.configure(text=t)
        self._on(self.b_mundo, bool(s.mundo or s.undo))
        self._on(self.b_mredo, bool(s.mredo or s.redo))
        self._on(self.b_msmall, m is not None and (m.k > 0 or not m.levels))
        self._on(self.b_mbig, m is not None and (m.k < m.levels - 1 or not m.levels))
        self._on(self.b_malike, n > 0 and s.colored())
        self._on(self.b_unmark, m is not None and n > 1)
        self._on(self.b_unall, n > 0)
        bg = self.U.HONEY if n else self.U.PANEL2                 # leuchtet erst, wenn es etwas zu trennen gibt
        self.b_mcut._bg = self.b_mcut._bg0 = bg
        self.b_mcut.configure(bg=bg)
        self._on(self.b_mcut, n > 0)
        self._hollow_buttons()

    # ------------------------------------------------------------------ Bild
    def _show_marks(self):
        """Das markierte Teil in seiner Farbe mit klarem Rand"""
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
            self._banner(c, self._mjob[4])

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
        self._magic_work(lambda: s.mark_stroke(d['fi'], d['pid'], X, r, d['out'], self.st['edges'], d['N']), self._magic_put)

    def _magic_put(self, q):
        self.s.mark_set(q)
        self._show()
        if not q[0]:
            self.say('Von der Markierung ist nichts mehr übrig.')
        else:
            self._magic_tell()

    def _magic_tell(self):
        self.say('Markiert. Weitere Klicks und Striche gehören zum selben Teil, Umschalt nimmt eine Stelle weg, – und + wechseln den Rand. „Markiertes heraustrennen“ schneidet.')

    # ------------------------------------------------------------------ Rechnen im Hintergrund
    def _magic_work(self, fn, done, text='Der Rand wird gesucht …'):
        if self._mjob is not None:
            return
        job = self._mjob = [None, None, None, done, text]
        self._mtext = text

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
            if job[4] != self._mtext:                             # Fortschritt
                self._mtext = job[4]
                self.redraw()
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
        """Engeren oder weiteren Rand fuer die zuletzt markierte Stelle"""
        s = self.s
        if self._mjob is not None or s.active is None:
            return

        def put(q):
            if q is None:
                self.say('Größer geht es hier nicht.' if n > 0 else 'Kleiner geht es hier nicht.')
            else:
                self._magic_put(q)
        self._magic_work(lambda: s.mark_level(n), put)

    def magic_edges(self, kind):
        """Harte, weiche oder alle Raender suchen; gilt auch gleich fuer die zuletzt markierte Stelle"""
        self.st['edges'] = kind
        s = self.s
        if self._mjob is not None or s is None or s.active is None:
            return
        if s.mark(s.active).kind != kind:
            self._magic_work(lambda: s.mark_kind(kind), self._magic_put)

    def magic_alike(self):
        """Alle anderen Stellen in der Farbe des Markierten dazunehmen; ein Schritt"""
        s = self.s
        if self._mjob is not None or s is None or not s.marks:
            return
        text = 'Gleiche Stellen werden gesucht …'

        def tell(i, n):                                           # zwei Runden: Die Zahlen selbst sagen nichts, der Anteil schon
            if self.closed:                                       # Fenster zu: nicht zu Ende rechnen
                raise SepError('')
            if self._mjob is not None:
                self._mjob[4] = T(text) + ' %d %%' % round(100 * i / max(n, 1))

        def work():
            q, n = s.mark_alike(tell)
            s.marked(q[0])                                        # gleich hier: bei vielen Stellen dauert das laenger als ein Bild
            return q, n

        def put(r):
            if not r[1]:
                self.say('In dieser Farbe ist keine weitere Stelle mit klarem Rand zu finden.')
                self.redraw()
                return
            s.mark_set(r[0])
            self._show()
            self.say(T('Noch eine gleiche Stelle markiert.') if r[1] == 1 else T('%d gleiche Stellen dazu markiert. Umschalt + Klick nimmt eine weg, Klicks nehmen fehlende dazu.') % r[1])
        self._magic_work(work, put, text)

    def magic_drop(self):
        if self._mjob is None and self.s.active is not None:
            self.s.mark_drop(True)
            self._show()
            self.say('Stelle entfernt.' if self.s.marks else 'Markierung entfernt.')

    def magic_cut(self):
        """Alles Markierte als ein Teil heraustrennen -> seine Nummer oder None"""
        self.magic_wait()
        s = self.s
        if self._busy or self.closed:
            return None
        if not s.marks:
            self.say('Es ist noch nichts markiert.')
            return None
        whole = self.in_view()
        self._busy = True
        try:
            def tell(i, n):
                if self._work is not None:
                    self._work['text'] = T('Das Detail wird herausgetrennt …') + ' ' + T('%d von %d') % (i, n)

            def work():
                u = s.mark_cut(self.st['deep'], self.st['dtol'], tell=tell)
                s.caves()
                return u, s.verify(u)
            u, R = self._wait(work, 'Das Detail wird herausgetrennt …')
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            return None
        finally:
            self._busy = False
        self.select(u)
        self.after_change()
        if whole:
            self.fit_if_needed()
        t = T('Das Teil ist herausgetrennt. Die nächste Markierung wird ein neues Teil.')
        weak = [r for r in R if r['trouble']]
        if weak:
            t += ' ' + self.trouble_text(weak[0])
        elif s.hints(u):
            t += ' ' + self.note_text(s.hints(u)[0])
        self.say(t + self._left_text())
        return u
