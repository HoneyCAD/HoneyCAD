# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - das Fenster, Teil 2: Maus, Tasten, Auswahl, Trennen, Automatik, Auseinanderziehen, Uebernehmen (Basisklasse von
window.SepWin). Gerechnet wird in session.Session - dieselbe Sitzung benutzt die KI (mcp.py)."""
import sys
import threading
import time
import tkinter as tk

import numpy as np

from hc import bigmesh
from hc.i18n import T

from . import session as ss
from .body import SepError
from .gl import SepGL
from .view import View3D

SHIFT, CTRL = 0x1, 0x4


class SepTools:
    def _init_tools(self):
        self.s = self.view = self.pgl = self._loading = None      # _loading: Sitzung, solange das Modell gelesen wird
        self.cur = None                                           # gewaehltes Teil in der Liste (Nummer) oder None
        self.cand = None                                          # (Figur, Teil, [Vorschlaege], Stelle in der Liste)
        self.hot = None                                           # (Figur, Teil, Vorschlag) unter der Maus
        self._node = None
        self._mouse = None
        self._stroke = None
        self._line = None
        self._mask = None                                         # (Figur, Teil, bool je Punkt) des Pinsels
        self._busy = False
        self._gap = None
        self._then_cut = False                                    # Doppelklick kam, waehrend die Naht noch gerechnet wurde
        self._work = None                                         # laufende Rechnung im Hintergrund: dict(t, ask, text, since), siehe _wait
        self._poll_id = self._anim_id = self._prep_job = None
        self._seen = None
        self.nauto = None                                         # Zahl der Teile der Automatik (None: Empfehlung)
        self.preview = False
        self._no_grow = None                                      # abgelehnter Groessenvorschlag
        self.laid = False                                         # Teile liegen fuer den Druck ausgerichtet auf der Platte
        self.facing = False                                       # der naechste Klick zeigt das Gesicht
        self._want, self._wantr = {}, {}
        self._init_seam()
        self._init_magic()

    # ------------------------------------------------------------------ Vorbereiten
    def prepare(self):
        self._prep_job = None
        if self.closed or self.s is not None:
            return
        app = self.app
        s = self._loading
        if s is None:
            s = self._loading = ss.Session(self.obj, {k: self.st[k] for k in ('kind', 'shape', 'tol', 'size', 'depth', 'gap')}, later=True)
            s.hues, s.project = bool(self.st['hues']), self.project
            s.start()
        if s.error:
            self.fail(s.error)
            return
        if not s.loaded:                                          # grosse Modelle brauchen Sekunden: das Fenster bleibt bedienbar
            self._prep_job = self.win.after(40, self.prepare)
            return
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            self.pgl = SepGL(app.gpu, s)
            self.view = v = View3D(app, self.mid, self.pgl, app.plane)
        except SepError as ex:
            self.fail(str(ex))
            return
        finally:
            if not self.closed:
                self.win.configure(cursor='')
        self._gap = sys.getswitchinterval()
        sys.setswitchinterval(0.0005)                             # solange das Fenster offen ist: es kommt sofort dran, wenn im Hintergrund gerechnet wird
        self.s = s
        s.plate = tuple(app.plane)
        self._magic_panel()
        self._paint_show()
        s.together = bool(self.st['pairs'])
        self.show_own(self.st['own'])
        v.on_hint = self.say
        v.overlay = self._overlay
        c = v.canvas
        c.pack(fill='both', expand=True, padx=1, pady=1)
        c.bind('<ButtonPress-1>', self._press)
        c.bind('<B1-Motion>', self._drag)
        c.bind('<ButtonRelease-1>', self._release)
        c.bind('<Double-Button-1>', self._double)
        c.bind('<Motion>', self._hover)
        c.bind('<Leave>', self._leave, add='+')
        self.win.update_idletasks()
        v.cam.set_size(max(2, c.winfo_width()), max(2, c.winfo_height()))
        self.pgl.sync()
        v.fit(app.cam.yaw, app.cam.pitch)
        c.focus_set()
        self.refresh()
        self._poll()

    def fail(self, text):
        from tkinter import messagebox
        messagebox.showerror(T('Objekt separieren'), T(text), parent=self.win)
        self.close()

    def _poll(self):
        """Fortschritt der Vorbereitung zeigen, neue Figuren freigeben"""
        self._poll_id = None
        if self.closed:
            return
        if self._busy:                                            # die Teile aendern sich gerade
            self._poll_id = self.win.after(80, self._poll)
            return
        now = tuple((g.state, int(g.progress * 50)) for g in self.s.figs)
        if now != self._seen:
            fresh = self._seen is None or [k[0] for k in now] != [k[0] for k in self._seen]
            self._seen = now
            if fresh:
                self.refresh()
                if self.s.busy() is None:
                    self._welcome()
            self.redraw()
        self._poll_id = self.win.after(80, self._poll)

    def _welcome(self):
        bad = [g for g in self.s.figs if g.state == 'bad']
        if bad:
            self.say(bad[0].error)
        else:
            self.say(self.s.note or 'Mit der Maus über ein Körperteil fahren und klicken, dann „Trennen“. Strg + Mausrad macht die Auswahl kleiner oder größer.')

    def redraw(self):
        if self.view is not None:
            self.view.request_redraw()

    # ------------------------------------------------------------------ Auswahl zeigen
    def _show(self):
        """Auswahl oder Vorschlag unter der Maus an die Grafik geben"""
        if self.closed:
            return
        g, s, c = self.pgl, self.s, self.s.choice
        g.sync()
        if self._mask is not None and self._stroke is not None:
            fi, pid, x = self._mask
            ok = g.set_psi(fi, np.where(x, 1.0, -1.0))
            g.sel = (fi, pid, 0.8, s.next_color()) if ok else None
        elif c is not None:
            g.sel = (c.fi, c.pid, 0.8, s.next_color()) if g.set_psi(c.fi, c.psi) else None
        elif self.hot is not None:
            fi, pid, p = self.hot
            g.sel = (fi, pid, 0.5, s.next_color()) if g.set_psi(fi, s.rough(fi, p)) else None
        else:
            g.sel = None
        self._show_marks()
        self._buttons()
        if self.s.stale() and self._cave_job is None:
            self._later('_cave_job', 250, self._caves)
        self.redraw()

    def _at(self, x, y):
        """-> (Hit, Figur, Teil) unter der Maus; Figur None, wenn sie noch nicht vorbereitet ist"""
        h = self.pgl.pick(self.view.cam, x, y, 3) if self.view is not None else None
        if h is None:
            return None, None, None
        fi, pid = h.uid // ss.STEP, h.uid % ss.STEP
        return (h, fi, pid) if self.s.figs[fi].state == 'ready' else (h, None, None)

    def _hover(self, e):
        self._mouse = (e.x, e.y)
        if self.s is None or self._busy or self.view.drag or self.view._vc_hover(e):
            return
        if self.st['tool'] in ('brush', 'magic'):
            self.redraw()                                         # Kreis folgt der Maus
            return
        if self.st['tool'] == 'seam' and not self.preview and not self.facing:
            self._seam_hover(e)
            return
        if self.st['tool'] != 'part' or self.s.choice is not None or self.preview or self.facing:
            return
        h, fi, pid = self._at(e.x, e.y)
        b = self.s.figs[fi].body if fi is not None else None
        node = int(b.lb[b.F[h.tri][0]]) if b is not None and h.tri >= 0 else None
        if (fi, pid, node) == self._node:
            return
        self._node = (fi, pid, node)
        old, self.hot, self.cand = self.hot, None, None
        if node is not None:
            ps, i = self.s.options_at(fi, pid, node)
            if ps:
                self.cand, self.hot = (fi, pid, ps, i), (fi, pid, ps[i])
        if (old and old[2]) is not (self.hot and self.hot[2]) or (old and old[:2]) != (self.hot and self.hot[:2]):
            self._show()

    def _leave(self, _e):
        self._mouse = None
        if self.hot is not None and self.s.choice is None:
            self.hot = self._node = None
            self._show()
        elif self.st['tool'] in ('brush', 'magic'):
            self.redraw()

    def clear(self):
        """Auswahl aufheben"""
        if self.magic_on() and self.s.marks and self._mjob is None:
            self.s.mark_drop()
            self.say('Markierung entfernt.')
        self.s.choice = None
        self.hot = self.cand = self._node = self._mask = self._line = None
        self.drop_path()
        self.set_preview(False, False)
        self._show()

    def bigger(self, n=1):
        """Naechster groesserer (n = 1) oder kleinerer (-1) Vorschlag an derselben Stelle"""
        if self.cand is None or self._busy:
            return
        fi, pid, ps, i = self.cand
        k = min(len(ps) - 1, max(0, i + n))
        if k == i:
            self.say('Größer geht es hier nicht.' if n > 0 else 'Kleiner geht es hier nicht.')
            return
        self.cand = (fi, pid, ps, k)
        if self.s.choice is not None:
            self._take(fi, pid, ps[k])
        else:
            self.hot = (fi, pid, ps[k])
            self._show()

    def _take(self, fi, pid, part):
        self._then_cut = False
        try:
            c = self._wait(lambda: self.s.pick(fi, pid, part), 'Die Naht wird gesucht …')
        except SepError as ex:
            self.say(str(ex))
            return None
        self.hot = None
        self._tell(c)
        self._show()
        return c

    def _tell(self, c):
        if self.cand is not None and len(self.cand[2]) > 1:
            self.say(T('Ausgewählt: %d %% der Oberfläche. „Trennen“ oder Doppelklick schneidet ab, Strg + Mausrad ändert die Größe.') % max(1, round(100 * self.s.share(c))))
        else:
            self.say(T('Ausgewählt: %d %% der Oberfläche. „Trennen“ oder Doppelklick schneidet ab.') % max(1, round(100 * self.s.share(c))))

    # ------------------------------------------------------------------ Maus
    def _press(self, e):
        c = self.view.canvas
        c.focus_set()
        if self.view._vc_press(e):
            return
        if self.s is None or self._busy:
            return
        if self.preview:
            self.set_preview(False)
        t = self.st['tool']
        h, fi, pid = self._at(e.x, e.y)
        if h is not None and fi is None:
            self.say('Diese Figur wird noch vorbereitet …')
            return
        if self.facing:
            if h is not None:
                self._face_at(h, fi, bool(e.state & SHIFT))
            return
        if t == 'line':
            self._line = [e.x, e.y, e.x, e.y]
            self._stroke = 'line'
            return
        if t == 'seam':
            self._seam_press(e, h, fi, pid)
            return
        if t == 'magic':
            self._magic_press(e, h, fi, pid)
            return
        if h is None:
            if t == 'part':
                self.select(None)
                self.clear()
            return
        if h.tri < 0:                                             # Schnittflaeche oder Verbinder: Teil in der Liste waehlen
            self.select(h.uid)
            return
        if t == 'part':
            b = self.s.figs[fi].body
            c = self.s.choice
            if c is not None and c.uid == h.uid and c.psi[b.F[h.tri]].max() > 0:
                return                                            # auf die Auswahl geklickt: sie bleibt (Doppelklick trennt)
            ps, i = self.s.options_at(fi, pid, int(b.lb[b.F[h.tri][0]]))
            if ps:
                self.cand = (fi, pid, ps, i)
                if self._take(fi, pid, ps[i]) is not None and self._then_cut:
                    self.cut()
            else:
                self.clear()
                self.select(h.uid)
                self.say('Hier ist kein natürlicher Übergang. Mit „Pinsel“ oder „Linie“ lässt sich trotzdem frei trennen.')
        elif t == 'brush':
            b = self.s.figs[fi].body
            c = self.s.choice
            x = np.zeros(len(b.V), bool)
            if c is not None and c.uid == h.uid:
                x = c.psi > 0
            elif self._sub(e):
                self.say('Zum Wegnehmen bitte bei der Auswahl beginnen.')
                return
            self.cand = None
            self._mask = (fi, pid, x.copy())
            self._stroke = 'sub' if self._sub(e) else 'add'
            self._dab(h)
            self._show()

    def _sub(self, e):
        return bool(e.state & SHIFT) != (self.st['brush_mode'] == 'sub')

    def _dab(self, h):
        fi, pid, x = self._mask
        if h is None or h.uid != fi * ss.STEP + pid or h.tri < 0:
            return
        b = self.s.figs[fi].body
        near = brush(b, pid, h.tri, h.model, self.st['brush'] / self.s.scale)
        x[near] = self._stroke == 'add'

    def _drag(self, e):
        if self.view._vc_motion(e) or self._stroke is None or self._busy:
            return
        a = self._mouse
        self._mouse = (e.x, e.y)
        if self._stroke == 'line':
            self._line[2:] = [e.x, e.y]
            if e.state & SHIFT:                                   # waagerecht oder senkrecht
                k = 3 if abs(e.x - self._line[0]) >= abs(e.y - self._line[1]) else 2
                self._line[k] = self._line[k - 2]
            self.redraw()
            return
        if self._stroke == 'seam':
            self._seam_drag(e)
            return
        if self._stroke == 'magic':
            self._magic_drag(e)
            return
        n = max(1, int(np.hypot(e.x - a[0], e.y - a[1]) / 12)) if a else 1      # schnelle Striche ohne Luecken
        for i in range(1, min(n, 12) + 1):
            f = i / min(n, 12)
            q = (a[0] + (e.x - a[0]) * f, a[1] + (e.y - a[1]) * f) if a else (e.x, e.y)
            self._dab(self.pgl.pick(self.view.cam, *q))
        self._show()

    def _release(self, e):
        if self.view._vc_release(e):
            return
        st, self._stroke = self._stroke, None
        if st is None:
            return
        if st == 'line':
            self.cut_line(*self._line)
            return
        if st == 'seam':
            self._seam_release()
            return
        if st == 'magic':
            self._magic_release()
            return
        fi, pid, x = self._mask
        self._mask = None
        try:
            self._wait(lambda: self.s.pick_mask(fi, pid, x, self.st['snap']))
            self._tell(self.s.choice)
        except SepError as ex:
            self.s.choice = None
            self.say(str(ex))
        self._show()

    def cut_line(self, x0, y0, x1, y1):
        """Gerade Linie im Bild -> Auswahl dessen, was sie abschneidet"""
        self._line = None
        self.redraw()
        if np.hypot(x1 - x0, y1 - y0) < 8:
            self.say('Mit gedrückter linker Taste eine Linie quer über das Teil ziehen.')
            return None
        try:
            c = self._wait(line_plan(self.s, self.pgl, self.view.cam, (x0, y0), (x1, y1), self.st['snap_line']))
            self.cand = None
            self._tell(c)
        except SepError as ex:
            self.say(str(ex))
            c = None
        self._show()
        return c

    def _double(self, _e):
        if self.magic_on():                                       # zwei schnelle Klicks sind zwei Klicks
            self._press(_e)
            return
        if self.st['tool'] == 'seam' and self.path is not None and not self._busy:
            if self.path[1].back is None:
                self.close_path()
                return
            if self._seam_point(_e.x, _e.y) is not None or self._seam_line(_e.x, _e.y) is not None:      # zwei schnelle Klicks auf die Linie sind kein Trennen
                self._press(_e)
                return
        if self.st['tool'] == 'part' and self._work is not None:
            self._then_cut = True
        elif self.st['tool'] == 'part' and self.s is not None and self.s.choice is not None:
            self.cut()

    def _wait(self, fn, text='Es wird gerechnet …'):
        """fn in einem eigenen Faden rechnen und auf das Ergebnis warten (seit 0.190.0). Das Fenster steht dabei nicht still: Die Figur laesst sich
        weiter drehen und heranholen, alles andere wartet. Fehler von fn kommen hier an. Was fn von der Grafik oder Tk braucht, holt es mit _here"""
        if self.view is None or self._work is not None or threading.current_thread() is not threading.main_thread():
            return fn()
        out = {}

        def run():
            try:
                out['r'] = fn()
            except BaseException as ex:   # noqa
                out['ex'] = ex
        w = dict(t=threading.Thread(target=run, daemon=True), ask=[], text=text, since=time.perf_counter())
        was, c = self._busy, self.view.canvas
        self.pgl.sync()
        self._work, self._busy, self.pgl.hold = w, True, True      # gezeigt wird der Stand von eben, bis alles fertig ist
        try:
            self.win.configure(cursor='watch')
            c.configure(cursor='watch')
            c.grab_set()                                          # Knoepfe und das Hauptfenster warten solange
        except tk.TclError:                                       # Fenster nicht zu sehen
            pass
        w['t'].start()
        try:
            shown = None                                          # der Text, der gerade im Bild steht
            while w['t'].is_alive():
                while w['ask']:
                    self._answer(w['ask'].pop(0))
                if shown != w['text'] and time.perf_counter() - w['since'] > 0.25:
                    shown = w['text']
                    self.redraw()
                self.win.update()
                w['t'].join(0.004)
        except tk.TclError:                                       # HoneyCAD wurde beendet
            pass
        finally:
            for q in w['ask']:
                q['done'].set()
            self._work, self._busy = None, was
            if not self.closed:
                self.pgl.hold = False
                try:
                    c.grab_release()
                    self.win.configure(cursor='')
                    c.configure(cursor=self._cursor())
                    self.redraw()
                except tk.TclError:
                    pass
        if self.closed:
            raise SepError('Das Fenster ist geschlossen.')
        if 'ex' in out:
            raise out['ex']
        return out.get('r')

    def _cursor(self):
        return 'target' if self.facing else 'crosshair' if self.st['tool'] in ('line', 'seam', 'magic') else 'arrow'

    def _here(self, fn):
        """Aus der Rechnung von _wait heraus: fn im Faden des Fensters ausfuehren (Grafik, Tk) -> Ergebnis"""
        w = self._work
        if w is None or threading.current_thread() is not w['t']:
            return fn()
        q = dict(fn=fn, done=threading.Event())
        w['ask'].append(q)
        q['done'].wait()
        if 'ex' in q:
            raise q['ex']
        return q.get('r')

    @staticmethod
    def _answer(q):
        try:
            q['r'] = q['fn']()
        except Exception as ex:   # noqa
            q['ex'] = ex
        finally:
            q['done'].set()

    # ------------------------------------------------------------------ Trennen
    def cut(self):
        """Auswahl abtrennen"""
        s = self.s
        if s is None or self._busy:
            return None
        if self.magic_on():
            return self.magic_cut()
        if s.choice is None and self.hot is not None:             # Enter: was gerade hervorgehoben ist
            self._take(*self.hot)
        if s.choice is None and self.path is not None:            # gezeichnete Naht: erst schliessen, dann schaut man sie an
            self.close_path()
            return None
        if s.choice is None:
            self.say('Bitte zuerst ein Körperteil anklicken.')
            return None
        whole = self.in_view()                                    # ganze Figur im Bild: das soll nach dem Auseinanderruecken so bleiben
        self._busy = True
        try:
            u = self._wait(lambda: self._proved(s.cut()), 'Das Teil wird abgetrennt …')
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            return None
        finally:
            self._busy = False
        self.hot = self.cand = self._node = None
        self.drop_path()
        self.select(u)
        self.after_change()
        if whole:                                                 # nah herangeholt: der Ausschnitt gehoert dem Nutzer
            self.fit_if_needed()
        h, r = s.hints(u), s.proved(u)
        self.say(self.note_text(h[0]) if h else self.trouble_text(r) if r and r['trouble'] else T('„%s“ ist abgetrennt.') % s.title(u))
        return u

    def _proved(self, u):
        """Zweite Pruefung gleich nach dem Schnitt"""
        self.s.verify(u)
        return u

    def verify(self):
        """Knopf „Trennung prüfen“: alle Teile noch einmal pruefen"""
        s = self.s
        if s is None or self._busy:
            return []
        self.conn_now()
        R = self._wait(s.verify, 'Die Trennung wird geprüft …')
        self.refresh()
        if not R:
            self.say('Es ist noch nichts abgetrennt.')
            return R
        bad = [r['id'] for r in R if r['trouble']]
        if bad and self.cur not in bad:
            self.select(bad[0])
        self.say(self._sum_text(len(R), bad))
        self.redraw()
        return R

    def _sum_text(self, n, bad):
        """Ergebnis der Pruefung in einem Satz"""
        if bad:
            return T('Bitte ansehen: %s.') % ', '.join('„%s“' % self.s.title(u) for u in bad[:4]) + ' ' + self.trouble_text(self.s.proved(bad[0]))
        return T('Geprüft: Alle %d Teile sind geschlossen, passen zusammen und lassen sich herausziehen.') % n if n != 1 else \
            T('Geprüft: Das Teil ist geschlossen, passt und lässt sich herausziehen.')

    def after_change(self):
        """Teile haben sich geaendert: Liste, Knoepfe, Lage, Vorschau"""
        if self.closed:
            return
        live = {u for u, _g, _p in self.s.pieces()}
        if self.cur not in live:
            self.cur = None
        self.pgl.hidden &= live
        self._node = self.hot = None
        if self.preview:
            self._fill_preview()
        self._show()
        if self.laid and not self._lay_now():
            self.laid = False
        self.refresh()
        self.spread()

    def undo(self):
        self._step(True)

    def redo(self):
        self._step(False)

    def _step(self, back):
        if self.s is None or self._busy:
            return
        if back and self.path is not None:                        # waehrend des Zeichnens: Punkt fuer Punkt
            self.path_back()
            return
        if self.magic_on():
            if self._mjob is not None:
                return
            if self.s.mark_step(back):
                self._show()
                self.say('Schritt zurückgenommen.' if back else 'Schritt wiederholt.')
                return
        if back and self.s.choice is not None and not self.s.undo:
            self.clear()
            return
        if self.s.step(back):
            self.cand = None
            self.after_change()
            self.say('Schritt zurückgenommen.' if back else 'Schritt wiederholt.')

    def join(self):
        """Gewaehltes Teil wieder anfuegen"""
        if self.cur is None or self._busy:
            return
        try:
            self._wait(lambda: self.s.join(self.cur))
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            return
        self.cand = None
        self.after_change()
        self.say('Das Teil ist wieder fest verbunden.')

    # ------------------------------------------------------------------ Automatik
    def auto_count(self):
        """(Zahl der Teile, empfohlene Zahl, hoechste Zahl)"""
        if self.s is None:
            return 0, 0, 0
        L, n = self.s.auto_list()
        k = n if self.nauto is None else min(len(L), max(1, self.nauto))
        return k, n, len(L)

    def set_auto(self, n):
        k, _r, m = self.auto_count()
        if m:
            self.nauto = min(m, max(1, k + n))
            self.set_preview(True)

    def set_preview(self, on, show=True):
        """Vorschau der Automatik: jedes Teil in seiner Farbe auf der Figur"""
        if on == self.preview and not on:
            return
        self.preview = bool(on)
        if on:
            self.s.choice = None
            self.hot = self.cand = None
            self._fill_preview()
        self.pgl.pre = 0.75 if on else 0.0
        if show:
            self._show()
        self._auto_label()

    def _fill_preview(self):
        from .body import COLORS
        L, _n = self.s.auto_list()
        k = self.auto_count()[0]
        used = {tuple(p.color) for _u, _g, p in self.s.pieces() if p is not None and p.color is not None}
        cols = [c for c in COLORS if tuple(c) not in used] or list(COLORS)
        for fi, g in enumerate(self.s.figs):
            if g.state != 'ready':
                continue
            rgba = np.zeros((len(g.body.V), 4), np.uint8)
            mine = [(i, p) for i, (f, p) in enumerate(L[:k]) if f == fi]
            for i, p in sorted(mine, key=lambda t: -t[1].share):  # kleine zuletzt: sie liegen in den grossen
                rgba[self.s.rough(fi, p) > 0] = [*(int(255 * v) for v in cols[i % len(cols)]), 255]
            self.pgl.sync()
            self.pgl.set_pre(fi, rgba)

    def auto(self):
        """Alle vorgeschlagenen Teile nacheinander abtrennen"""
        s = self.s
        if s is None or self._busy:
            return []
        if s.busy() is not None:
            self.say('Bitte noch einen Moment: Die Übergänge werden gerade gesucht.')
            return []
        L, _n = s.auto_list()
        k = self.auto_count()[0]
        if not k:
            self.say('Es wurden keine natürlichen Übergänge gefunden. Mit „Pinsel“ oder „Linie“ lässt sich frei trennen.')
            return []
        self.set_preview(False)
        s.choice = None

        def step(f):                                              # jedes Teil rueckt sichtbar ab
            if self.closed:
                raise SepError('Das Fenster ist geschlossen.')
            self.say(T('Es wird getrennt … %d %%') % round(100 * f))
            self.pgl.hold = False
            self.pgl.sync()
            self.spread()
            self.pgl.hold = True

        def work():
            done, bad = s.auto(L[:k], tick=lambda f: self._here(lambda: step(f)))
            if done:
                self._here(lambda: self.say('Die Trennung wird geprüft …'))
                s.verify()
            return done, bad
        n0 = len(s.undo)
        laid, self.laid = self.laid, False
        try:
            done, bad = self._wait(work, 'Die Teile werden abgetrennt …')
        except SepError:
            if self.closed:
                return []
            raise
        finally:
            self.laid = laid
        if len(s.undo) - n0 > 1:                                  # ein Strg+Z fuer die ganze Automatik
            s.bundle(len(s.undo) - n0)
        self.nauto = None
        self.after_change()
        self.fit_if_needed()
        text = T('%d Teile abgetrennt.') % len(done)
        if bad:
            text += ' ' + T('%d ließen sich nicht trennen: %s') % (len(bad), T(bad[0]))
        self.say(text + ' ' + self._sum_text(len(done), [u for u in done if (s.proved(u) or {}).get('trouble')]))
        return done

    # ------------------------------------------------------------------ Auseinanderziehen
    def spread(self, now=False):
        """Teile an ihren Platz gleiten lassen (Regler „Auseinanderziehen“)"""
        if self.pgl is None:
            return
        want, rot, pins = {}, {}, None
        self.pgl.sync()
        if self.laid:
            want, rot, pins = lay_pose(self.s, self.pgl, self._home())
        else:
            for i, g in enumerate(self.s.figs):
                if g.body is not None:
                    for p, v in g.body.offsets(float(self.st['far'])).items():
                        want[i * ss.STEP + p] = v
        self._want, self._wantr = want, rot
        self.pgl.set_extra(pins)
        self.pgl.under = self.laid
        self.pgl.faces = self.s.faces if self.s.guard and (self.laid or self.facing) else {}
        self.pgl.thin = self.s.thin_marks() if self.laid else {}
        off, cur = self.pgl.off, self.pgl.rot
        for u in list(off):
            if u not in want:
                del off[u]
                cur.pop(u, None)
        for u, v in want.items():
            if now:
                off[u] = np.array(v, float)
            elif u not in off:                                    # neues Teil: es loest sich dort, wo es eben noch fest war
                off[u] = np.zeros(3)
                j = self.s.joint(u)
                k = None if j is None else u // ss.STEP * ss.STEP + j.b
                if k in cur:
                    R, a, b = cur[k], self.pgl.pivot(k), self.pgl.pivot(u)
                    cur[u], off[u] = R, a + off[k] - R @ a + R @ b - b
        if now:
            self.pgl.rot = dict(rot)
        if now:
            self.redraw()
        elif self._anim_id is None and not self.closed:
            self._anim_id = self.win.after(1, self._slide)

    def _slide(self):
        self._anim_id = None
        if self.closed:
            return
        off, far, eps = self.pgl.off, 0.0, 1e-3 * self._size()
        for u, v in self._want.items():
            d = v - off.get(u, np.zeros(3))
            n = float(np.linalg.norm(d))
            off[u] = v.copy() if n < eps else off[u] + 0.28 * d
            far = max(far, 0.0 if n < eps else n)
            far = max(far, self._swing(u))
        self.redraw()
        if far > 0:
            self._anim_id = self.win.after(16, self._slide)

    def _swing(self, u):
        """Teil u ein Stueck weiter in seine Lage drehen -> 0, wenn es schon richtig liegt"""
        from scipy.spatial.transform import Rotation
        cur, end = self.pgl.rot.get(u), self._wantr.get(u)
        if cur is None and end is None:
            return 0.0
        cur, to = np.eye(3) if cur is None else cur, np.eye(3) if end is None else end
        w = Rotation.from_matrix(to @ cur.T).as_rotvec()
        if np.linalg.norm(w) > 0.004:
            self.pgl.rot[u] = Rotation.from_rotvec(0.28 * w).as_matrix() @ cur
            return 1.0
        if end is None:
            self.pgl.rot.pop(u, None)
        else:
            self.pgl.rot[u] = end
        return 0.0

    def _size(self):
        lo = np.min([g.V.min(0) for g in self.s.figs], 0)
        hi = np.max([g.V.max(0) for g in self.s.figs], 0)
        return float(np.linalg.norm(hi - lo))

    def in_view(self):
        """Ist jetzt die ganze Figur im Bild?"""
        if self.closed or self.view is None or self.pgl is None:
            return False
        q, _z = self.pgl.project(self.view.cam, self.pgl.points())
        cam = self.view.cam
        return not ((q < 0).any() or (q[:, 0] > cam.w).any() or (q[:, 1] > cam.h).any())

    def fit_if_needed(self, always=False):
        """Ansicht einpassen, wenn Teile aus dem Bild ragen (nach dem Auseinanderruecken)"""
        if self.closed or self.view is None:
            return
        keep = {u: v.copy() for u, v in self.pgl.off.items()}
        turn, self.pgl.rot = self.pgl.rot, dict(self._wantr)
        self.pgl.off = {u: v.copy() for u, v in self._want.items()}
        if always or not self.in_view():
            self.view.fit()
        self.pgl.off, self.pgl.rot = keep, turn

    # ------------------------------------------------------------------ Fuer den Druck ausrichten
    def _home(self):
        from . import commit
        return commit.home(self.app, self.s)

    def _lay_now(self):
        """Lagen suchen (kurze Rechnung auf allen Kernen, das Fenster bleibt bedient) -> geschafft?"""
        if self._busy or self.s.busy() is not None:
            return False
        text = T('Die beste Lage für den Druck wird gesucht … %d %%')

        def tick(f):
            if self._work is not None:
                self._work['text'] = text % round(100 * f)
        try:
            self._wait(lambda: self.s.lay(tick), text % 0)
        except SepError:
            if not self.closed:
                raise
        return not self.closed

    def lay(self, on=None):
        """Teile fuer den Druck ausrichten oder wieder an der Figur zeigen"""
        if self.s is None or self._busy:
            return
        if self.s.busy() is not None:
            self.say('Bitte noch einen Moment: Die Übergänge werden gerade gesucht.')
            return
        on = not self.laid if on is None else bool(on)
        self.set_preview(False)
        self.clear()
        if on and not self._lay_now():
            return
        self.laid = on
        self.refresh()
        self.spread()
        self.fit_if_needed(True)
        if not on:
            self.say('Die Teile sind wieder an der Figur.')
        elif self.s.guard and any(not v for v in self.s.sure.values()):
            self.say('Ist das rosa markierte Gesicht richtig? Sonst „Gesicht zeigen“ anklicken und dann auf die Nase klicken.')
        elif self.s.guard:
            self.say('Ausgerichtet. Schraffierte Stellen werden gestützt, das rosa markierte Gesicht bleibt frei. „Übernehmen“ legt die Teile genau so auf die Platte.')
        else:
            self.say('Ausgerichtet. Schraffierte Stellen werden gestützt. „Übernehmen“ legt die Teile genau so auf die Platte.')

    def other_lay(self):
        """Naechste gute Lage fuer das gewaehlte Teil"""
        if not self.laid or self.cur is None or self.cur not in self.s.laid:
            self.say('Zuerst „Teile ausrichten“, dann rechts in der Liste ein Teil wählen.')
            return
        L, n = self.s.lay_list(self.cur)
        n = (n + 1) % len(L)
        self.s.lay_pick(self.cur, n)
        self.refresh()
        self.spread()
        self.fit_if_needed()
        q = self.s.thin(self.cur)
        self.say(T('„%s“: Lage %d von %d, Stützen etwa %s cm³.') % (self.s.title(self.cur), n + 1, len(L), num1(L[n]['volume'] / 1000)) +
                 ('' if q is None else ' ' + T('Achtung: Die orange Stelle ist nur %s mm dünn und trägt %s mm allein.') % (num1(q['thick']), num1(q['height']))))

    def set_guard(self, on):
        """Goldene Regel an oder aus: nie eine Stuetze ins Gesicht"""
        self.s.guard = bool(on)
        self.point_face(False)
        self.after_change()

    def point_face(self, on=None):
        """Das Gesicht zeigen: der naechste Klick auf die Figur legt es fest"""
        if self.s is None or self.s.busy() is not None:
            return
        self.facing = (not self.facing if on is None else bool(on))
        if self.facing:
            self.s.guard = True
            self.set_preview(False)
            self.clear()
            try:
                self._wait(self.s.find_faces, 'Das Gesicht wird gesucht …')
            except SepError:                                      # Fenster inzwischen geschlossen
                return
            self.say('Jetzt auf die Nase klicken. Umschalt = weiteres Gesicht, Strg + Mausrad = Größe der rosa Fläche.')
        self.view.canvas.configure(cursor='target' if self.facing else 'crosshair' if self.st['tool'] in ('line', 'seam') else 'arrow')
        self.refresh()
        self.spread()

    def _face_at(self, h, fi, add):
        self.s.set_face(fi, h.model, add=add)
        if not add:
            self.facing = False
            self.view.canvas.configure(cursor='crosshair' if self.st['tool'] in ('line', 'seam') else 'arrow')
        self.after_change()
        self.say('Das Gesicht ist gemerkt: Dort kommt keine Stütze hin.')

    def _face_size(self, n):
        for i, L in self.s.faces.items():
            self.s.faces[i] = [(c, f, r * 1.08 ** n, *m) for c, f, r, *m in L]
            self.s.sure[i] = 'user'
        self.pgl.faces = self.s.faces
        self.redraw()

    # ------------------------------------------------------------------ Bild ueber der Ansicht
    _rings = ()

    def _ring(self, c):
        """Stelle einkreisen, die an der Naht des gewaehlten Teils auffaellt"""
        if self._work is None:                                    # waehrend gerechnet wird, gilt der Stand von eben
            r = self.s.proved(self.cur) if self.s is not None and self.cur is not None and not self.laid else None
            q = r['seam'] if r else None
            self._rings = [] if q is None or r['trouble'] not in ('scrap', 'bare') else [x for _a, x in q['scraps'][:3]] if r['trouble'] == 'scrap' else [q['place']]
        for X in self._rings:
            (x, y), = self.pgl.project(self.view.cam, self.pgl.to_world(np.asarray(X, float)[None], self.cur))[0]
            k = 16 * self.k
            c.create_oval(x - k, y - k, x + k, y + k, outline='#101010', width=5)
            c.create_oval(x - k, y - k, x + k, y + k, outline='#ffffff', width=2)

    def set_hues(self, on):
        """Farben des Modells beim Suchen beachten oder nur die Form (sucht neu)"""
        self.st['hues'] = bool(on)
        if self.s is None or self._busy or not self._wait(lambda: self.s.set_hues(bool(on))):
            return
        self.cand = self.hot = self._node = self._mask = self._line = self.nauto = self._seen = None
        self.drop_path()
        self.set_preview(False, False)
        self.after_change()
        self.say('Die Übergänge werden neu gesucht …')

    def show_own(self, on):
        """Farben des Modells zeigen"""
        self.st['own'] = bool(on)
        if self.pgl is not None:
            self.pgl.own = 1.0 if on and self.s.colored() else 0.0
            self.redraw()

    def _banner(self, c, text):
        """Kurzer Hinweis oben im Bild, waehrend gerechnet wird"""
        U = self.U
        t = c.create_text(self.view.cam.w // 2, 14 + int(17 * self.k), text=T(text), fill=U.FG, font=U.FONT)
        x0, y0, x1, y1 = c.bbox(t)
        c.create_rectangle(x0 - int(14 * self.k), y0 - int(8 * self.k), x1 + int(14 * self.k), y1 + int(8 * self.k), fill=U.PANEL, outline=U.HONEY)
        c.tag_raise(t)

    def _overlay(self, c):
        cam = self.view.cam
        self._seam_over(c)
        self._ring(c)
        self._magic_over(c)
        w = self._work
        if w is not None and time.perf_counter() - w['since'] > 0.2:
            self._banner(c, w['text'])
        if self._line is not None:
            c.create_line(*self._line, fill='#101010', width=4)
            c.create_line(*self._line, fill='#ffffff', width=2, dash=(8, 4))
        elif self.st['tool'] in ('brush', 'magic') and self._mouse and not self._busy and self.s is not None and not self.view.drag:
            h = self.pgl.pick(cam, *self._mouse)
            if h is not None:
                z = float((h.pos - np.asarray(cam.eye)) @ np.asarray(cam.f))
                r = (self.radius() if self.magic_on() else self.st['brush']) * (cam.ok if cam.ortho else cam.k / max(z, 1e-6))
                x, y = self._mouse
                c.create_oval(x - r, y - r, x + r, y + r, outline='#101010', width=3)
                c.create_oval(x - r, y - r, x + r, y + r, outline='#ffffff', width=1)
        g = self.s.busy() if self.s is not None else None
        if g is not None:
            w, y, b = cam.w, 14, int(300 * self.k)
            x = (w - b) // 2
            t = {'wait': 'Das Modell wird vorbereitet …', 'build': 'Das Modell wird vorbereitet …', 'find': 'Die Übergänge werden gesucht …'}[g.state]
            U = self.U
            h = int(40 * self.k)
            c.create_rectangle(x, y, x + b, y + h, fill=U.PANEL, outline=U.LINE)
            c.create_text(x + 10, y + h * 0.36, text=T(t), anchor='w', fill=U.FG, font=U.FONT)
            c.create_text(x + b - 10, y + h * 0.36, text='%d %%' % round(100 * g.progress), anchor='e', fill=U.FG, font=U.FONT)
            c.create_rectangle(x + 10, y + h - 9, x + b - 10, y + h - 5, fill=U.PANEL2, outline='')
            c.create_rectangle(x + 10, y + h - 9, x + 10 + (b - 20) * g.progress, y + h - 5, fill=U.HONEY, outline='')

    # ------------------------------------------------------------------ Tasten
    def _typing(self, e):
        try:
            return e.widget.winfo_class() in ('Entry', 'TEntry', 'Spinbox', 'TSpinbox', 'TCombobox', 'Text')
        except (AttributeError, tk.TclError):
            return False

    def _key(self, e):
        k = (e.keysym or '').lower()
        if self._typing(e) or self.s is None:
            return None
        if self._work is not None and k not in ('home', 'space'):  # es wird gerechnet: nur die Ansicht laesst sich aendern
            return 'break'
        if e.state & CTRL:
            if k == 'z' and not (e.state & SHIFT):
                self.undo()
            elif k in ('y', 'z'):
                self.redo()
            elif k == 's':
                self.say('Zum Speichern zuerst „Übernehmen“, dann im Hauptfenster speichern.')
            return 'break'
        from .window import TOOLS
        for t in TOOLS:
            if k == t[2]:
                self.set_tool(t[0])
                return 'break'
        if k in ('return', 'kp_enter'):
            self.cut()
        elif k == 'escape' and self.facing:
            self.point_face(False)
        elif k == 'escape' and self.magic_on():                   # Bearbeitungsmodus verlassen, die Markierung bleibt
            self.magic_end()
        elif k == 'escape':                                       # Esc schliesst nicht: zu leicht ginge die Arbeit verloren
            self.clear()
            self.select(None)
        elif k in ('plus', 'kp_add', 'minus', 'kp_subtract') and self.magic_on():
            self.magic_level(1 if 'plus' in k or 'add' in k else -1)
        elif k in ('plus', 'kp_add', 'minus', 'kp_subtract'):
            self._grow(1 if 'plus' in k or 'add' in k else -1)
        elif k in ('home', 'space'):
            self.view.fit()
        elif k == 'delete' and self.magic_on() and self.s.marks:
            self.magic_drop()
        elif k == 'delete' and self.path is None:
            self.join()
        elif k in ('backspace', 'delete'):
            self.path_back()
        return 'break'

    def _grow(self, n):
        if self.facing:
            self._face_size(n)
        elif self.magic_on():
            self.set_radius(self.radius() * 1.12 ** n)
        elif self.st['tool'] == 'brush':
            self.set_brush(self.st['brush'] * 1.12 ** n)
        else:
            self.bigger(n)

    def _wheel(self, e):
        w = self.win.winfo_containing(e.x_root, e.y_root)
        if w is None or w.winfo_toplevel() is not self.win:       # ein anderes Fenster liegt darueber: es zaehlt, wer den Dreh bekam
            w = e.widget
        if self.view is not None and w is self.view.canvas:
            if e.state & CTRL:
                self._grow(1 if e.delta > 0 else -1)
            else:
                self.view.wheel(e)
        else:
            for c, inner in ((self.lc, self.left), (self.rc, self.right)):
                if w is not None and str(w).startswith(str(c.master)) and inner.winfo_reqheight() > c.winfo_height():
                    from hc import aero as _aero
                    _aero.scroll_units(c, -1 if e.delta > 0 else 1)
        return 'break'

    # ------------------------------------------------------------------ Schluss
    def changed(self):
        return self.s is not None and bool(self.s.undo)

    def apply(self):
        """Teile ins Projekt -> Liste der Objekte"""
        from . import commit
        if self.s is None or self._busy:
            return None
        self.magic_wait()
        if self.s.marks:
            from tkinter import messagebox
            if not messagebox.askyesno(T('Objekt separieren'), T('Das markierte Teil ist noch nicht herausgetrennt. Trotzdem ohne es übernehmen?'), default='no',
                                       icon='warning', parent=self.win):
                self.set_tool('magic')
                return None
        if not self.changed():
            self.close()
            return None
        try:
            keep = self.keep_colors()
            new = self._wait(lambda: commit.make(self.api, self.s, self.st['spread'], keep, self.laid), 'Die Teile kommen ins Projekt …')
            out = commit.put(self.api, self.s, new)
        except Exception as ex:   # noqa
            from tkinter import messagebox
            import traceback
            traceback.print_exc()
            messagebox.showerror(T('Objekt separieren'), T('Übernehmen fehlgeschlagen:\n%s') % ex, parent=self.win)
            return None
        self.result = out
        self.close()
        self.api.message(T('%d Teile übernommen. Strg+Z holt das ganze Objekt zurück.') % len(out))
        return out

    def cancel(self):
        if self._work is not None:                                # erst zu Ende rechnen
            self.say('Bitte noch einen Moment, es wird gerade gerechnet.')
            return False
        if self.changed():
            from tkinter import messagebox
            if not messagebox.askyesno(T('Objekt separieren'), T('Die getrennten Teile sind noch nicht übernommen. Fenster trotzdem schließen und sie verwerfen?'),
                                       default='no', icon='warning', parent=self.win):
                return False
        self.close()
        return True

    def close(self):
        if self.closed:
            return
        if self._work is not None:                                # HoneyCAD wird beendet: die Rechnung darf nicht ins Leere laufen
            for q in self._work['ask']:
                q['done'].set()
            self._work['t'].join(60.0)
        self.closed = True
        if self._gap is not None:
            sys.setswitchinterval(self._gap)
        for j in (self._poll_id, self._prep_job, self._anim_id, self._conn_job, self._mpoll, self._wall_job, self._cave_job):
            if j is not None:
                try:
                    self.win.after_cancel(j)
                except tk.TclError:
                    pass
        if self._loading is not None:
            self._loading.close()
        if self.view is not None:
            self.view.close()
        if self.pgl is not None:
            self.pgl.release()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.on_close(self)
        try:
            self.app.request_redraw()
            self.app.focus_force()
        except Exception:   # noqa
            pass

    @staticmethod
    def on_close(_w):
        pass


def num1(v):
    """Kleine Zahl mit hoechstens einer Stelle, deutsch oder englisch"""
    from .window import fmt
    return fmt(v, 1 if v < 9.95 else 0)


def lay_pose(s, pgl, at=(0.0, 0.0, 0.0)):
    """Lagen fuer den Druck, wie die Grafik sie braucht -> (Verschiebung je Teil, Drehung je Teil, Dreiecke der losen Stifte)"""
    off, rot, pins = {}, {}, []
    S = s._solids()
    for k, (R, t) in s.lay_place(at).items():
        if isinstance(k, str):
            pins.append(S[k]()[0] @ R.T + t)
        else:
            off[k], rot[k] = pgl.shift_for(k, R, t), R
    return off, rot, np.concatenate(pins) if pins else None


def brush(b, pid, tri, X, r):
    """Punkte des Teils pid um X, die auf der Oberflaeche mit dem Dreieck tri zusammenhaengen (nicht die Rueckseite duenner Stellen)"""
    q = bigmesh.dab(b.V, b.F, b.lab, pid, tri, X, r)
    if q is not None:
        return q
    import scipy.sparse as sp
    from scipy.sparse import csgraph as cg
    near = np.flatnonzero(((b.V - X) ** 2).sum(1) <= r * r)
    own = np.zeros(len(b.V), bool)
    own[near] = True
    f = np.flatnonzero(own[b.F].any(1) & (b.lab == pid))
    F = b.F[f]
    k = own[F]
    ix = np.full(len(b.V), -1, np.int64)
    ix[near] = np.arange(len(near))
    u, v = [], []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        m = k[:, i] & k[:, j]
        u.append(ix[F[m, i]])
        v.append(ix[F[m, j]])
    u, v = np.concatenate(u), np.concatenate(v)
    start = [int(ix[q]) for q in b.F[tri] if ix[q] >= 0]
    if not start:                                                 # Pinsel kleiner als das Dreieck: seine naechste Ecke
        q = b.F[tri]
        return q[[int(np.argmin(((b.V[q] - X) ** 2).sum(1)))]]
    _n, cc = cg.connected_components(sp.coo_matrix((np.ones(len(u), np.int8), (u, v)), shape=(len(near),) * 2), directed=False)
    return near[np.isin(cc, cc[start])]


def line_choice(s, pgl, cam, a, b, snap=False):
    """Linie a-b im Bild -> Auswahl: gerader Schnitt durch das Teil, ueber dem sie liegt"""
    return line_plan(s, pgl, cam, a, b, snap)()


def line_plan(s, pgl, cam, a, b, snap=False):
    """Teil unter der Linie a-b finden -> Funktion, die den Schnitt rechnet (braucht die Grafikkarte nicht mehr)"""
    from copy import copy
    cam = copy(cam)                                               # die Kamera darf sich inzwischen weiter drehen
    a, b = np.asarray(a, float), np.asarray(b, float)
    U, _t, _z = pgl.image_ids(cam)
    P = a + (b - a) * np.linspace(0, 1, 200)[:, None]
    ok = (P[:, 0] >= 0) & (P[:, 0] < U.shape[1]) & (P[:, 1] >= 0) & (P[:, 1] < U.shape[0])
    q = U[P[ok, 1].astype(int), P[ok, 0].astype(int)]
    q = q[q >= 0]
    if not len(q):
        raise SepError('Bitte die Linie quer über das Teil ziehen, das ab soll.')
    uid = int(np.bincount(q).argmax())
    fi, pid = uid // ss.STEP, uid % ss.STEP
    if s.figs[fi].state != 'ready':
        raise SepError('Diese Figur wird noch vorbereitet …')
    (o1, d1), (o2, d2) = cam.ray(*a), cam.ray(*b)
    o1, d1, o2, d2 = (np.asarray(v, float) for v in (o1, d1, o2, d2))
    n = np.cross(d1, o2 + d2 * 100.0 - o1)
    ln = float(((b - a) ** 2).sum())

    def only(C):
        q, _z = pgl.project(cam, pgl.to_world(C, uid))
        t = (q - a) @ (b - a) / ln
        return (t > -0.03) & (t < 1.03)
    R = pgl.rot.get(uid)
    return lambda: s.pick_plane(fi, pid, pgl.to_model(o1, uid), n if R is None else R.T @ n, only, snap)
