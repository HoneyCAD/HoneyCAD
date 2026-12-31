# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Kettengeflecht" (Generator; Rechnung in hc.chainmail).

Die Kacheln im Ordner "Kettengeflecht" (Reiter Generator) legen ein Geflecht ab und oeffnen dieses Fenster. Jede Aenderung
baut das Geflecht im Entwurf sofort neu (ein Rueckgaengig-Schritt fuer alle Aenderungen eines Fensters); "Abbrechen" stellt
den Zustand vom Oeffnen wieder her. Ein vorhandenes Geflecht oeffnet der Knopf "Kettengeflecht bearbeiten" bei den
Eigenschaften. Der Knopf "Material-Info" zeigt, womit bei welchem Druckmaterial zu rechnen ist.

Die Glieder, das kleinste Rastermass und die dickste Schuppe rechnet ein Hilfsprozess (hc.rechner, seit 0.191.0); vorher stand das Fenster
bei jedem Schritt eines Reglers bis zu 4 s. Der Regler zeigt sofort, was eingestellt ist (_chain_def), die Folgen kommen kurz danach."""
import tkinter as tk

from . import chainmail as cm
from . import profiles as pr
from . import hollow as hw
from . import i18n
from . import rechner
from .hollowmode import _ToolWin, _num

PV_VIEWS = {'iso': (-32.0, 40.0), 'top': (0.0, 89.0), 'under': (-32.0, 40.0)}
COUNT_MAX = 40


class ChainMixin:
    def _chain_init(self):
        self._chain_win = None
        self._chain_id = None
        self._chain_job = None
        self._chain_info = None
        self._chain_want = None                                  # gewuenschtes Rastermass (siehe chainmail.folgen)
        self._chain_ruhe = None                                  # zuletzt mit allen Folgen gerechnet: (Einstellungen, Wunsch)
        self._chain_offen = []                                   # Aenderungen seither: [(Schluessel, Wert)]
        self._chain_blind = False                                # die Grenzen der Regler sind noch nicht bekannt
        self._chain_due = False                                  # der Entwurf wartet auf das neue Geflecht
        self._chain_rech = None                                  # Hilfsprozess, solange das Fenster offen ist

    def _chain_obj(self):
        return next((o for o in self.objs if o.id == self._chain_id), None)

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_chain(self, o=None):
        """Fenster fuer das gewaehlte (oder uebergebene) Kettengeflecht oeffnen."""
        if o is None:
            o = self.sel[0] if len(self.sel) == 1 else None
        if not cm.is_chain(o):
            self.nein('Kettengeflecht: zuerst ein Kettengeflecht wählen (Reiter „Generator“, Ordner „Kettengeflecht“ legt eins ab)')
            return
        if self._chain_win is not None:
            self._chain_close(keep=True)
        for closer in ('_hollow_close', '_lid_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        if getattr(self, '_sign_win', None) is not None:
            self._sign_close(keep=True)
        self._chain_id = o.id
        self._chain_orig = cm.get(o)
        self._chain_beginn(cm.get(o))
        self._chain_changed = self._chain_due = False
        self._chain_rech = rechner.Rechner('chainmail')
        t = self._chain_win = _ToolWin(self, 'Kettengeflecht', 'Bewegliche Fläche aus verketteten Gliedern - in einem Stück druckbar',
                                       'Fertig', lambda: self._chain_close(keep=True), lambda: self._chain_close(keep=False))
        t.name.configure(text=o.name)
        st0 = self._chain_def['style']                           # Profile (seit 0.133.0): je Art ein Ordner wie die Kacheln
        t.profile_setup(*pr.chain_gen(st0), lambda: dict(self._chain_def), self._chain_profile_apply,
                        lambda: pr.chain_defaults(st0))
        t.preview_setup([('iso', 'Schräg'), ('top', 'Von oben'), ('under', 'Sichtseite')], None, job=self._chain_jobs)
        t.pv['yaw'], t.pv['pitch'] = PV_VIEWS['iso']
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self._chain_view(k))
        t.on_rebuild = self._chain_build
        self._chain_build()
        self._chain_poll()

    def _chain_view(self, key):
        t = self._chain_win
        if t is None:
            return
        t.pv['yaw'], t.pv['pitch'] = PV_VIEWS[key]
        t.preview_mode(key)

    def _chain_poll(self):
        if self._chain_win is None:
            return
        if self._chain_obj() is None:                            # geloescht oder durch Rueckgaengig verschwunden
            self._chain_close(keep=True)
            return
        self.after(500, self._chain_poll)

    def _chain_close(self, keep=True):
        t = self._chain_win
        if t is None:
            return
        if self._chain_job is not None:
            try:
                self.after_cancel(self._chain_job)
            except Exception:   # noqa
                pass
            self._chain_job = None
            self._chain_due = True
        if self._chain_due and keep:                             # (rechnet es noch, wird darauf gewartet: _chain_ruhen)
            self._chain_apply()
        if self._chain_changed and self._chain_obj() is not None:      # Verlauf und Datei bekommen das Ergebnis (startmenu._auto_flush)
            self._set_dirty(True)
        if not keep and self._chain_changed and self._chain_obj() is not None:
            self._chain_beginn(self._chain_orig)
            self._chain_apply(undo=False)
            if self.undo_stack:
                self.undo_stack.pop()
            self.hint('Kettengeflecht: Änderungen verworfen')
        self._chain_win = None
        self._chain_offen, self._chain_due = [], False
        self._chain_rech.zu()
        self._chain_rech = None
        self._chain_info_close()
        t.win.destroy()

    # ------------------------------------------------------------ rechnen
    def _chain_text(self, res):
        w, d, h = res['size']
        s = i18n.T('%d Glieder · %s × %s × %s mm') % (res['count'], _num(w, 1), _num(d, 1), _num(h, 1))
        if res.get('gap') is not None:
            s += i18n.T(' · engste Stelle %s mm') % _num(res['gap'], 2)
        if res.get('notes'):                                     # z. B. Feinheit von selbst gesenkt
            s += chr(10) + ' '.join(res['notes']) + chr(10)
        return s

    def _chain_beginn(self, d):
        """Mit diesen Einstellungen anfangen: ihr Rastermass ist das gewuenschte"""
        self._chain_def, self._chain_want = d, d['size']
        self._chain_ruhe, self._chain_offen = (d, d['size']), []

    def _chain_setzen(self, s, regler=True):
        """Die Folgen der offenen Aenderungen (chainmail.folgen) uebernehmen; regler: auch im Fenster nachfuehren"""
        keys = {k for k, _v in self._chain_offen}
        self._chain_def, self._chain_want = self._chain_ruhe = s['d'], s['want']
        self._chain_offen = []
        if regler:
            if self._chain_blind:                                # im Hilfsprozess gerechnet: auch die Grenze des Rastermasses kann neu sein
                keys.add('grenze')
            self._chain_blind = False
            self._chain_sync(keys, s['need'], s['top'])

    def _chain_bekannt(self, regler=True):
        """Stehen die Folgen der offenen Aenderungen schon fest? Dann sofort uebernehmen. -> True"""
        if self._chain_offen:
            try:
                with cm.nur_gemerktes():
                    s = cm.folgen(*self._chain_ruhe, self._chain_offen)
            except cm.Fehlt:
                return False
            self._chain_setzen(s, regler)
        return True

    def _chain_ruhen(self):
        """Offene Aenderungen jetzt zu Ende rechnen (Fertig): so lange wartet das Fenster"""
        t = self._chain_win
        if self._chain_offen and not self._chain_bekannt():
            self.configure(cursor='watch')
            try:
                while self._chain_offen:
                    th = t.preview_thread() if t is not None else None
                    if th is not None:                           # laeuft schon: das Ergebnis abholen (_chain_jobs)
                        th.join()
                        t._pv_poll()
                    else:
                        self._chain_setzen(cm.folgen(*self._chain_ruhe, self._chain_offen))
            finally:
                self.configure(cursor='')

    def _chain_jobs(self):
        """Vorschau (hollowmode.preview_setup): Sind die Glieder schon gerechnet, entsteht das Geflecht gleich hier; sonst rechnet sie der
        Hilfsprozess, und das Fenster bleibt bedienbar."""
        frage, rech = self._chain_ruhe + (list(self._chain_offen),), self._chain_rech

        def zeige(liste):
            if liste:
                cm.uebernimm(liste)
            s = cm.folgen(*frage)
            if frage == self._chain_ruhe + (self._chain_offen,):       # (sonst wurde inzwischen weitergezogen: gleich noch einmal)
                if self._chain_offen or self._chain_blind:
                    self._chain_setzen(s)
                if self._chain_due:
                    self._chain_due = False
                    self._chain_job = self.after(30, lambda: self._gen_spaeter('_chain_job', self._chain_apply))
            return self._chain_scene(s['d'])
        try:
            with cm.nur_gemerktes():
                cm.build(cm.folgen(*frage)['d'])
            return None, zeige
        except cm.Fehlt:
            pass
        except cm.ChainError:                                    # (zeige meldet es)
            return None, zeige

        def work():
            try:
                return rech.rechne(*frage)
            except rechner.Keiner:                               # dann rechnet das Fenster selbst (zeige)
                return None
        return work, zeige

    def _chain_scene(self, d):
        try:
            res = cm.build(d)
        except cm.ChainError as ex:
            raise hw.HollowError(i18n.T(str(ex)))
        V, F = res['netz']

        def build(mode, side):                                   # (gewendet: Blick auf die Seite, die beim Druck unten liegt - Platten)
            return [((V * (1.0, -1.0, -1.0), F) if mode == 'under' else (V, F), res['defn']['color'])]
        return dict(build=build, edges=len(F) < 20000, info=self._chain_text(res))

    def _chain_touch(self, rebuild=False, delay=260):
        """Nach einer Aenderung: Vorschau und Entwurf (_chain_jobs) kurz verzoegert neu aufbauen."""
        t = self._chain_win
        if t is None:
            return
        if self._chain_job is not None:
            try:
                self.after_cancel(self._chain_job)
            except Exception:   # noqa
                pass
            self._chain_job = None
        self._chain_due = True
        if rebuild:
            y = t.canvas.yview()[0]
            self._chain_build()
            t.canvas.yview_moveto(y)
        t.preview_request(delay)

    def _chain_apply(self, undo=True):
        """Das Geflecht im Entwurf aus self._chain_def neu aufbauen (gleiche Stelle, gleiche Drehung). -> neues Objekt oder None"""
        self._chain_ruhen()
        if self._chain_job is not None:
            try:
                self.after_cancel(self._chain_job)
            except Exception:   # noqa
                pass
        self._chain_job = None
        self._chain_due = False
        o = self._chain_obj()
        t = self._chain_win
        if o is None:
            return None
        try:
            g, res = cm.make_obj(self._chain_def, o.name)
        except cm.ChainError as ex:
            if t is not None:
                t.error(i18n.T(str(ex)))
            return None
        except Exception as ex:   # noqa
            if t is not None:
                t.error(i18n.T('Das Geflecht ließ sich nicht aufbauen (%s).') % repr(ex)[:100])
            return None
        if undo and not self._chain_changed:
            self.push_undo()
            self._chain_changed = True
        g.pos = [o.pos[0], o.pos[1], o.pos[2] - o.size[2] / 2.0 + g.size[2] / 2.0]
        g.rot = [0.0, 0.0, o.rot[2]]
        g.hidden, g.locked = o.hidden, o.locked
        if o.params.get('offs'):                      # Toleranz (hc.offset) bleibt beim Bearbeiten erhalten
            g.params['offs'] = o.params['offs']
        g.touch()
        old = o.base_polys() if hasattr(o, 'base_polys') else None
        was_sel = o in self.sel
        self.objs[self.objs.index(o)] = g
        if old is not None and hasattr(self, '_gpu_forget'):
            try:
                self._gpu_forget(old)
            except Exception:   # noqa
                pass
        self._chain_id = g.id
        self._live_changed()                                     # auch die zweite, dritte ... Aenderung ist ungespeichert
        if was_sel:
            self.sel = [g if q is o else q for q in self.sel]
        self._selection_changed()
        self.request_redraw()
        if t is not None:
            t.error(' '.join(i18n.T(n) for n in res['notes']))
        return g

    # ------------------------------------------------------------ Fenster
    def _chain_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0); sein Rastermass gilt als eben eingestellt: passt es nicht, waechst es"""
        self._chain_beginn(cm.norm(d))
        self._chain_offen = [('size', self._chain_def['size'])]
        self._chain_bekannt(False)
        self._chain_retarget()
        self._chain_touch(True)

    def _chain_retarget(self):
        """Art gewechselt: "Profil wählen" zeigt die Profile dieser Art"""
        t = self._chain_win
        if t is not None and t.profile is not None:
            st = self._chain_def['style']
            gen, title = pr.chain_gen(st)
            t.profile.retarget(gen, title, lambda st=st: pr.chain_defaults(st))

    def _chain_set(self, key, value, rebuild=False):
        """Eine Einstellung aendern. Was sie fuer Rastermass, Grenzen und Glieder bedeutet, kommt gleich mit, wenn es schon gerechnet
        ist, sonst kurz danach (_chain_jobs)."""
        q = self._chain_offen
        if q and q[-1][0] == key:                                # am selben Regler weitergezogen: nur die letzte Stellung zaehlt
            q.pop()
        q.append((key, value))
        self._chain_def = cm.aendern(self._chain_def, key, value)
        if key == 'style':
            self._chain_retarget()
        self._chain_touch(rebuild, 260 if self._chain_bekannt(not rebuild) else 20)

    def _chain_size_hint(self, need):
        d, want = self._chain_def, self._chain_want
        s = i18n.T('Seitenlänge eines Dreiecks. ') if d['style'] == 'tri' else i18n.T('Abstand von Glied zu Glied. ')
        s += i18n.T('Kleinstes Maß mit dieser Dicke und Toleranz: %s mm.') % ('…' if need is None else _num(need, 2))
        if need is not None and d['size'] > want + 1e-9:
            s += chr(10) + i18n.T('Rastermaß von %s auf %s mm vergrößert, sonst passen die Glieder nicht ineinander.') % (_num(want, 2), _num(d['size'], 2))
        return s

    def _chain_plate_hint(self, top):
        return i18n.T('Bei diesem Rastermaß und dieser Neigung höchstens %s mm: dickere Schuppen stoßen an die nächste Reihe.') \
            % ('…' if top is None else _num(top, 2))

    def _chain_sync(self, keys, need, top):
        """Rastermass, seine Grenze und die Hinweise nachfuehren, ohne das Fenster neu aufzubauen (der Regler bleibt in der Hand)."""
        t, d = self._chain_win, self._chain_def
        if t is None or need is None:
            return
        if keys != {'size'} or abs(d['size'] - self._chain_want) > 1e-9:
            t.w_size(d['size'], lo=need)
        t.w_size_hint.configure(text=self._chain_size_hint(need))
        if d['style'] == 'dragon':
            t.w_plate(d['plate'], hi=top)
            t.w_plate_hint.configure(text=self._chain_plate_hint(top))

    def _chain_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self._chain_def['color'], parent=self._chain_win.win, title=i18n.T('Farbe des Geflechts'))[1]
        if c:
            self._chain_set('color', c.lower(), True)

    def _chain_build(self):
        from . import ui
        t, d = self._chain_win, self._chain_def
        if t is None:
            return
        P = ui.PANEL
        t.clear()
        st = d['style']
        ring = st in cm.RINGLIKE
        t.help.configure(text=cm.STYLE_HELP[st])
        # ---- Art
        t.head('Art')
        t.w_style = t.chips(list(cm.STYLES), 2, {st}, lambda k: self._chain_set('style', k, True), hints=cm.STYLE_HELP)
        # ---- Form und Anzahl
        t.head('Form')
        t.w_shape = t.chips(list(cm.SHAPES), 3, {d['shape']}, lambda k: self._chain_set('shape', k, True))
        if d['shape'] == 'rect':
            t.w_nx = t.slider('Glieder nebeneinander', 1, COUNT_MAX, d['nx'], lambda v: self._chain_set('nx', v), step=1, unit='', nd=0)
            t.w_ny = t.slider('Reihen', 1, COUNT_MAX, d['ny'], lambda v: self._chain_set('ny', v), step=1, unit='', nd=0)
        else:
            t.w_nx = t.slider('Glieder quer durch die Form', 1, COUNT_MAX, d['nx'], lambda v: self._chain_set('nx', v), step=1, unit='', nd=0)
            if d['shape'] != 'square':
                t.hint('Die Form entsteht aus ganzen Gliedern; wie viele es genau sind, steht unter der Vorschau.')
        # ---- Glieder
        t.head('Glieder')
        try:
            with cm.nur_gemerktes():
                need, top = cm.min_size(d), cm.max_plate(d)
        except cm.Fehlt:                                         # die Grenzen kommen nach (_chain_jobs)
            need = top = None
        self._chain_blind = need is None
        t.w_size = t.slider('Seitenlänge' if st == 'tri' else 'Rastermaß', need or cm.SIZE_MIN, cm.SIZE_MAX,
                            d['size'], lambda v: self._chain_set('size', v), step=0.25, nd=2)
        t.w_size_hint = t.hint(self._chain_size_hint(need))
        t.w_tol = t.slider('Toleranz (Spiel)', cm.TOL_MIN, cm.TOL_MAX, d['tol'], lambda v: self._chain_set('tol', v), step=0.01)
        t.hint('So viel Luft bleibt mindestens zwischen zwei Gliedern (am gebauten Glied gemessen). Die Vorgabe passt für '
               'gut eingestellte Drucker; mehr, wenn Glieder verkleben oder das Material Fäden zieht (PETG, TPU). Mehr Toleranz macht die Glieder größer.')
        t.w_bar = t.slider('Rohrdicke' if st in cm.PLATED else 'Stegbreite der Ringe',
                           0.8, 4.0, d['bar'], lambda v: self._chain_set('bar', v), step=0.05, nd=2)
        t.hint('Dickere Rohre brauchen mehr Platz: reicht das Rastermaß nicht, wächst es mit - und geht beim Zurückstellen wieder zurück.')
        if st != 'rings':
            t.w_plate = t.slider('Dicke der Schuppe (Mitte)' if st == 'dragon' else 'Plattendicke', cm.PLATE_MIN, top or cm.PLATE_MAX, d['plate'],
                                 lambda v: self._chain_set('plate', v), step=0.05, nd=2)
            t.w_plate_hint = t.hint(self._chain_plate_hint(top) if st == 'dragon' else
                                    'Macht nur die Platten dicker oder dünner. Raster, Bögen und Spiel bleiben gleich, das Geflecht wird nur höher oder flacher.')
        if st == 'dragon':
            t.w_tilt = t.slider('Neigung der Schuppen', 12.0, 35.0, d['tilt'], lambda v: self._chain_set('tilt', v), step=1, unit='°', nd=0)
            t.hint('Üblich sind 20°. Steiler: die Schuppen stehen weiter ab und überdecken sich deutlicher.')
        if not ring:
            t.w_chamfer = t.check('Erste Schicht zurücksetzen (gegen Verkleben)', d['chamfer'], lambda v: self._chain_set('chamfer', v))
        if st in cm.PLATED:
            t.head('Feinheit der Rohre')
            t.w_fine = t.chips(list(cm.FINES), 4, {d['fine']}, lambda k: self._chain_set('fine', k, True))
            t.hint('Grob: 8 Seiten, für sehr große Stücke (eine volle Platte). Entwurf: 14 Seiten. Fein: 24 Seiten. Sehr fein: 36 Seiten. '
                   'Jede Stufe hat etwa doppelt so viele Dreiecke; wird ein Stück zu groß, senkt HoneyCAD die Feinheit '
                   'von selbst und sagt es.')
        # ---- Verbinder
        if st in cm.PLATED:
            t.head('Verbinder')
            t.w_conn = t.chips(list(cm.CONNS), 2, {d['conn']}, lambda k: self._chain_set('conn', k, True))
            if d['conn'] == 'eye':
                t.w_conn_d = t.slider('Lochdurchmesser', 1.0, 8.0, d['conn_d'], lambda v: self._chain_set('conn_d', v), step=0.5, nd=1)
                t.w_conn_n = t.slider('Jedes wievielte Randglied', 1, 10, d['conn_every'], lambda v: self._chain_set('conn_every', v),
                                      step=1, unit='', nd=0)
            t.hint('Ösen an den freien Kanten: mehrere gedruckte Stücke lassen sich dort mit Faden, Schnur, Draht oder kleinen '
                   'Ringen verbinden. Ein Faden lässt sich auch direkt durch die Bögen am Rand ziehen.')
        else:
            t.hint('Verbinder braucht es hier nicht: Faden oder Schnur läuft einfach durch die Ringe am Rand.')
        # ---- Farbe, Material
        row = tk.Frame(t.body, bg=P)
        row.pack(fill='x', padx=14, pady=(10, 2))
        tk.Label(row, text='Farbe', bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')
        sw = tk.Label(row, bg=d['color'], width=5, height=1, cursor='hand2', highlightthickness=1, highlightbackground=ui.LINE)
        sw.pack(side='left', padx=10)
        sw.bind('<Button-1>', lambda e: self._chain_color())
        t.w_color = sw
        t.w_info = ui.Btn(row, 'ⓘ  Material-Info', self.cmd_chain_info,
                          'Womit ist bei PLA, PETG, ABS, TPU, Nylon und Harz zu rechnen: Druck, Verformung, Belastbarkeit', self,
                          padx=10, pady=4, font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        t.w_info.pack(side='right')
        t.hint({'hex': 'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bügel und Stern nach oben, ohne Stützen. '
                       'Schichthöhe 0.2 mm oder feiner.',
                'tri': 'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bögen nach oben, ohne Stützen. '
                       'Schichthöhe 0.2 mm oder feiner.',
                'bogen': 'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bögen nach oben, ohne Stützen. '
                         'Schichthöhe 0.2 mm oder feiner.',
                'dragon': 'So wie es hier liegt, wird es gedruckt, ohne Stützen: die Ringe auf dem Druckbett, die Schuppen wachsen schräg '
                          'nach oben. Feine Schichten (0.12 bis 0.16 mm) machen die Unterseite der Schuppen sauberer.',
                'rings': 'So wie es hier liegt, wird es gedruckt, ohne Stützen: die unteren Stege auf dem Druckbett, die oberen als kurze Brücken.'}[st])
        t.error('')
        t.fit()
        t.preview_request(60)

    # ------------------------------------------------------------ Material-Info
    def _chain_info_close(self):
        w = self._chain_info
        self._chain_info = None
        if w is not None:
            try:
                w.destroy()
            except Exception:   # noqa
                pass

    def cmd_chain_info(self):
        """Fenster mit den Material-Hinweisen (Druck, Verformung, Belastbarkeit, Waerme)."""
        from . import ui
        if self._chain_info is not None:
            try:
                self._chain_info.lift()
                return self._chain_info
            except Exception:   # noqa
                self._chain_info = None
        P = ui.PANEL
        par = self._chain_win.win if self._chain_win is not None else self
        w = self._chain_info = tk.Toplevel(par)
        w.title(i18n.T('Kettengeflecht: Material-Info'))
        w.configure(bg=P)
        w.transient(par)
        w.protocol('WM_DELETE_WINDOW', self._chain_info_close)
        w.bind('<Escape>', lambda e: self._chain_info_close())
        tk.Label(w, text='Welches Material für das Kettengeflecht?', bg=P, fg=ui.FG, font=('Segoe UI', 13, 'bold'),
                 anchor='w').pack(fill='x', padx=16, pady=(12, 0))
        tk.Label(w, text='Womit du rechnen kannst: Druck, Verformung, Belastbarkeit, Wärme', bg=P, fg=ui.MUTED, font=ui.FONT,
                 anchor='w').pack(fill='x', padx=16, pady=(0, 8))
        grid = tk.Frame(w, bg=ui.LINE)
        grid.pack(fill='both', expand=True, padx=16)
        widths = (11, 30, 24, 34, 26)
        wraps = [ui.px(self, n) for n in (90, 232, 186, 262, 202)]
        for c, txt in enumerate(cm.MATERIAL_HEAD):
            tk.Label(grid, text=txt, bg=ui.HONEY, fg='#1b1d23', font=ui.FONT_B, anchor='w', width=widths[c], padx=6,
                     pady=4).grid(row=0, column=c, sticky='nsew', padx=(0, 1), pady=(0, 1))
        w.cells = []
        for r, rowd in enumerate(cm.MATERIALS):
            bg = ui.PANEL2 if r % 2 == 0 else P
            for c, txt in enumerate(rowd):
                lb = tk.Label(grid, text=txt, bg=bg, fg=ui.FG, font=ui.FONT_B if c == 0 else ui.FONT, anchor='nw', justify='left',
                              wraplength=wraps[c], padx=6, pady=5)
                lb.grid(row=r + 1, column=c, sticky='nsew', padx=(0, 1), pady=(0, 1))
                w.cells.append(lb)
        for n in cm.MATERIAL_NOTES:
            tk.Label(w, text='•  ' + i18n.T(n), bg=P, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left',
                     wraplength=sum(wraps) + ui.px(self, 420)).pack(fill='x', padx=16, pady=(6, 0))
        foot = tk.Frame(w, bg=P)
        foot.pack(fill='x', padx=16, pady=(10, 12))
        ui.Btn(foot, 'Schließen', self._chain_info_close, 'Fenster schließen', self, padx=14, pady=6).pack(side='right')
        w.update_idletasks()
        for lb in w.cells:                                       # Umbruch an die wirkliche Spaltenbreite (Bildschirm-Skalierung)
            lb.configure(wraplength=max(60, lb.winfo_width() - 16))
        w.update_idletasks()
        try:
            ui.place_on_screen(w, self, 120, 40)
        except Exception:   # noqa
            pass
        return w
