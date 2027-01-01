# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster der Mechanik-Generatoren (Zahnriemen, Scheiben, Getriebe, Schnecke, Kegelraeder, Zahnstange, Schrauben, Muttern, Federn).

Rechnung und Beschreibung der Einstellungen: hc.mechgen (FIELDS). Das Fenster baut sich aus dieser Beschreibung, deshalb sehen
alle Generatoren gleich aus und arbeiten gleich: jede Aenderung baut das Teil im Entwurf sofort neu (ein Rueckgaengig-Schritt
fuer alle Aenderungen eines Fensters); "Abbrechen" stellt den Zustand vom Oeffnen wieder her. Ein vorhandenes Teil oeffnet der
Knopf "Generator bearbeiten" bei den Eigenschaften.

Die Vorschau folgt dem Regler; steht er still, kommt dasselbe Ergebnis in den Entwurf. Was laenger rechnet (mechgen.SCHWER oder gemessen),
rechnet seit 0.191.0 ein Hilfsprozess (hc.rechner), das Fenster bleibt dabei bedienbar."""
import json
import tkinter as tk

from . import hollow as hw
from . import i18n
from . import mechgen as mg
from . import profiles as pr
from . import rechner
from .hollowmode import _ToolWin, _num, aero_sb

PV_VIEWS = {'iso': (-32.0, 40.0), 'top': (0.0, 89.0), 'side': (0.0, 6.0), 'cast': (-22.0, 16.0), 'sil': (-22.0, 16.0), 'light': (-16.0, 12.0)}
XRAY_ALPHA = 0.3                                                 # Vorschau "X-Ray" (seit 0.114.1)
NEBEN = 0.05                                                     # so lange (s) darf das Fenster selbst rechnen, dann uebernimmt der Hilfsprozess
RUHE = 200                                                       # so lange (ms) muss der Regler stehen, bis das Teil in den Entwurf kommt


class MechMixin:
    def _mech_init(self):
        self._mech_win = None
        self._mech_id = None
        self._mech_job = None                                    # gleich kommt das Teil in den Entwurf (_mech_apply)
        self._mech_due = False                                   # geaendert, das Ergebnis steht noch aus
        self._mech_rech = None                                   # Hilfsprozess
        self._mech_lauf = None                                   # diese Einstellungen rechnet er gerade
        self._mech_res0 = None                                   # Ergebnis vom Oeffnen, fuer "Abbrechen"

    def _mech_obj(self):
        return next((o for o in self.objs if o.id == self._mech_id), None)

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_mech(self, o=None):
        """Fenster fuer das gewaehlte (oder uebergebene) Generator-Teil oeffnen."""
        if o is None:
            o = self.sel[0] if len(self.sel) == 1 else None
        if mg.is_mech(o) and mg.fremd(o) is not None and not self._mech_addon_an(mg.fremd(o)[1]):
            return
        if not mg.is_mech(o):
            self.nein('Generator: zuerst ein Teil aus den Ordnern „Zahnräder“, „Zahnriemen“, „Federn“, „Vasen“ oder „Schrauben“ wählen (Reiter „Generator“)')
            return
        if self._mech_win is not None:
            self._mech_close(keep=True)
        for closer in ('_hollow_close', '_lid_close', '_flatbox_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._mech_id = o.id
        self._mech_def = mg.get(o)
        self._mech_orig = mg.get(o)
        self._mech_res0 = self._mech_lauf = None
        self._mech_changed = False
        self._mech_sig = None
        self._mech_due = bool(o.params.get('mech_draft'))        # Teil wartet auf die Rechnung im Hintergrund (mg.SLOW)
        self._mech_fresh = self._mech_due and o.id == getattr(self, '_mech_new_id', None)     # eben erst eingefuegt: Abbrechen nimmt es wieder weg
        self._mech_changed = self._mech_fresh                    # ... und Einfuegen + Fertigrechnen sind EIN Rueckgaengig-Schritt
        self._mech_new_id = None
        t = self._mech_win = _ToolWin(self, mg.label(self._mech_def['style']), 'Maße einstellen - das Teil baut sich sofort neu',
                                      'Fertig', lambda: self._mech_close(keep=True), lambda: self._mech_close(keep=False))
        t.name.configure(text=o.name)
        st0 = self._mech_def['style']                            # Profile (seit 0.133.0): je Generator ein Ordner
        t.profile_setup(pr.folder_name(mg.label(st0)), mg.label(st0), lambda: dict(self._mech_def), self._mech_profile_apply,
                        lambda: mg.norm({'style': st0}))
        views = [('iso', 'Schräg'), ('top', 'Von oben'), ('side', 'Von der Seite'), ('xray', 'X-Ray')]
        if st0 == 'bigletter':                                   # dazu: wie gut jeder Buchstabe aufliegt, und wie alles auf der Platte liegt
            views = [('iso', 'Schräg'), ('top', 'Von oben'), ('side', 'Von der Seite'), ('xray', 'X-Ray'), ('grip', 'Halt'), ('plate', 'Druckplatte')]
        if st0 == 'relief':                                      # dazu: was am Ende herauskommt, und die Silikonform dazwischen
            from . import reliefcalc as rlf
            views = [('iso', 'Schräg'), ('top', 'Von oben'), ('side', 'Von der Seite'), ('xray', 'X-Ray'), ('cast', 'Fertiger Guss'), ('sil', 'Silikonform')]
            t.info_button(rlf.INFO_TITLE, rlf.INFO, rlf.INFO_NOTE)
        spec = mg.EXTERN.get(st0) or {}                          # Generator aus einem Add-on: eigene Ansichten und eigener Info-Knopf
        views = spec.get('views') or views
        if spec.get('info'):
            t.info_button(*spec['info'])
        t.preview_setup(views, None, cols=3 if len(views) > 4 else None, job=self._mech_jobs)
        t.pv['still'] = 0.8                                      # (die Schnecke braucht 0.6 s je Schritt: das Bild flackerte beim Ziehen)
        t.pv['yaw'], t.pv['pitch'] = PV_VIEWS.get(views[0][0], PV_VIEWS['iso'])
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self._mech_view(k))
        t.on_rebuild = self._mech_build
        self._mech_build()
        self._mech_poll()

    def _mech_addon_an(self, key):
        """Das Teil kommt aus einem Add-on, das gerade aus ist: anbieten, es einzuschalten (seit 0.193.0) -> ist es jetzt an?"""
        from tkinter import messagebox
        man = self._addons
        man.rescan()
        titel = i18n.T('Generator')
        if key not in man.infos:
            messagebox.showinfo(titel, i18n.T('Dieses Teil stammt aus dem Add-on „%s“. Das fehlt im Ordner „AddOn“. Das Teil bleibt, wie es ist, nur seine '
                                              'Einstellungen lassen sich ohne das Add-on nicht ändern.') % (key or '?'), parent=self)
            return False
        name = man.infos[key].name
        if not messagebox.askyesno(titel, i18n.T('Dieses Teil stammt aus dem Add-on „%s“, und das ist gerade aus.') % name + chr(10) * 2
                                   + i18n.T('Jetzt einschalten und das Teil öffnen?'), parent=self):
            return False
        if not man.enable(key):
            messagebox.showerror(titel, i18n.T('Fehler: %s') % i18n.T(man.errors.get(key, '?')), parent=self)
            return False
        return True

    def _mech_view(self, key):
        t = self._mech_win
        if t is None:
            return
        if key in PV_VIEWS:                                      # X-Ray behaelt den Blickwinkel (mit der Maus drehen)
            t.pv['yaw'], t.pv['pitch'] = PV_VIEWS[key]
        t.preview_mode(key)

    def _mech_poll(self):
        if self._mech_win is None:
            return
        if self._mech_obj() is None:                             # geloescht oder durch Rueckgaengig verschwunden
            self._mech_close(keep=True)
            return
        self.after(500, self._mech_poll)

    def _mech_close(self, keep=True):
        t = self._mech_win
        if t is None:
            return
        offen = self._mech_due or self._mech_job is not None
        self._mech_halt()
        self._mech_due = False
        if keep and offen and self._mech_obj() is not None:      # noch nicht im Entwurf
            th = t.preview_thread()
            self.configure(cursor='watch')
            if th is not None and self._mech_lauf == self._mech_def:
                th.join(60.0)                                    # genau das rechnet gerade
            self._mech_apply()
            self.configure(cursor='')
        rech, self._mech_rech = self._mech_rech, None
        if rech is not None:
            rech.zu()
        if self._mech_changed and self._mech_obj() is not None:      # Verlauf und Datei bekommen das Ergebnis (startmenu._auto_flush)
            self._set_dirty(True)
        if not keep and self._mech_fresh and self._mech_obj() is not None:
            o = self._mech_obj()
            self.objs.remove(o)
            self.sel = [q for q in self.sel if q is not o]
            if self.undo_stack:
                self.undo_stack.pop()
            self._selection_changed()
            self.request_redraw()
            self.hint('Generator: nicht eingefügt')
        elif not keep and self._mech_changed and self._mech_obj() is not None:
            self._mech_def = self._mech_orig
            mg.uebernimm(self._mech_res0)
            self._mech_apply(undo=False)
            if self.undo_stack:
                self.undo_stack.pop()
            self.hint('Generator: Änderungen verworfen')
        self._mech_win = self._mech_res0 = None
        mg.uebernimm(None)
        if getattr(self, '_vimg_win', None) is not None:         # Fenster "Bild bearbeiten" der Vase gehoert dazu
            self._vimg_close(True)
        if getattr(self, '_vpat_pop', None) is not None:         # ... und die offene Musterauswahl
            self._vpat_close()
        t.win.destroy()

    # ------------------------------------------------------------ rechnen
    def _mech_text(self, res):
        w, d, h = res['size']
        s = i18n.T('%s × %s × %s mm') % (_num(w, 1), _num(d, 1), _num(h, 1))
        if len(res['parts']) > 1:
            s += i18n.T(' · %d Teile') % len(res['parts'])
        for lab, val in res['facts']:
            s += chr(10) + '%s: %s' % (lab, val)
        if res.get('notes') and res['defn']['style'] != 'bigletter':      # (dort oft mehrere: sie stehen nur rot darunter)
            s += chr(10) + ' '.join(res['notes']) + chr(10)
        return s

    def _mech_jobs(self):
        """Vorschau (hollowmode.preview_setup): kurze Rechnungen gleich hier, lange im Hilfsprozess"""
        d = self._mech_def = mg.norm(self._mech_def)
        st = d['style']
        if self._mech_rech is None and (st in mg.SCHWER or mg.DAUER.get(st, 0.0) > NEBEN):
            self._mech_rech = rechner.Rechner('mechgen')
        rech = self._mech_rech

        def hier():
            try:
                return mg.build(d)
            except mg.MechError as ex:
                return str(ex)

        def zeige(res):
            """Steht der Regler noch dort, kommt gleich auch das Teil in den Entwurf"""
            jetzt = self._mech_due and self._mech_def == d
            if jetzt:
                self._mech_due = False
            if isinstance(res, str):
                raise hw.HollowError(i18n.T(res))
            if jetzt:
                self._mech_job = self.after(RUHE, lambda: self._gen_spaeter('_mech_job', self._mech_apply))
            if d == self._mech_orig:
                self._mech_res0 = res
            return self._mech_show(res)
        res = mg.ergebnis(d, False)
        if res is None and rech is None:
            res = hier()
        if res is not None:
            return None, lambda _r: zeige(res)

        def work():
            try:
                r = rech.rechne(d, i18n.LANG, mg.quelle(st))
            except rechner.Keiner:
                if self._mech_rech is not rech:                  # (Fenster zu)
                    return None
                r = hier()
                if not isinstance(r, str):
                    mg.netze(r)
            if not isinstance(r, str):
                mg.uebernimm(r)
            return r
        self._mech_lauf = d
        return work, zeige

    def _mech_show(self, res):
        d = res['defn']
        own = d['color'] != mg.DEF[d['style']]['color'] and d['style'] not in mg.CONNECTORS      # selbst gewaehlte Farbe: alles in dieser Farbe (Steckverbinder: Gegenstueck heller)
        items = [(m, d['color'] if own or len(res['parts']) == 1 else c) for m, c, _n in res['parts']]
        if d['style'] in mg.MULTICOLOR:                          # Teile behalten ihre Farben (QR: Platte hell, Code dunkel)
            items = [(m, c) for m, c, _n in res['parts']]

        big = d['style'] == 'bigletter'
        if big:                                                  # zusammengebaut von vorn, auch wenn die Teile zum Drucken daneben liegen
            items = [(m, c) for m, c, _n in res['raw']['asm']]

        relief = d['style'] == 'relief'

        def build(mode, side):
            if relief and mode in ('cast', 'sil'):
                from . import reliefcalc as rlf
                from .preview3d import mesh_of
                asm = res['raw']['asm']
                if mode == 'sil' and asm['sil'] is not None:
                    V, F = asm['sil'] if isinstance(asm['sil'], tuple) else mesh_of(asm['sil'])
                    return [((V * (-1.0, -1.0, 1.0), F), rlf.C_SIL)]                    # mit der Mulde zum Licht
                return [(asm['cast'], rlf.C_CAST)]
            if big and mode == 'grip':
                return [(m, c) for m, c, _n in res['raw']['grip3d']]
            if big and mode == 'plate':
                return [(m, c) for m, c, _n in res['parts']]
            if mode == 'xray':                                   # durchsichtig mit Kanten: Stift, Kegel, Mulden innen sichtbar
                return [(m, c, XRAY_ALPHA) for m, c in items]
            return items
        sz = dict(build=build, edges=res['n'] < mg.KANTEN and not (big and d['edge'] != 'none'), info=self._mech_text(res))
        licht = (mg.EXTERN.get(d['style']) or {}).get('light')
        if licht is not None and res['raw'].get('licht'):        # Ansicht „Mit Licht“ (Lithophane): Lampe und Raum gelten sofort, ohne neu zu rechnen
            from .preview3d import Leuchten
            sz['leuchten'] = L = Leuchten(**res['raw']['licht'])
            persp = not getattr(getattr(self, 'cam', None), 'ortho', False)
            sz['bild'] = lambda mode, r, w, h, yaw, pitch: r.glow(L, w, h, yaw, pitch, persp=persp, **licht(self._mech_def)) if mode == 'light' else None
        return sz

    def _mech_halt(self):
        """Das Teil soll doch noch nicht in den Entwurf"""
        if self._mech_job is not None:
            try:
                self.after_cancel(self._mech_job)
            except Exception:   # noqa
                pass
            self._mech_job = None

    def _mech_touch(self, rebuild=False):
        """Nach einer Aenderung: gleich die Vorschau, steht der Regler still, auch das Teil im Entwurf (_mech_jobs)"""
        t = self._mech_win
        if t is None:
            return
        self._mech_halt()
        self._mech_due = True
        if rebuild:
            y = t.canvas.yview()[0]
            self._mech_build()
            t.canvas.yview_moveto(y)
        t.preview_follow()

    def _mech_apply(self, undo=True):
        """Das Teil im Entwurf aus self._mech_def neu aufbauen (gleiche Stelle, gleiche Drehung). -> neues Objekt oder None"""
        self._mech_halt()
        self._mech_due = False
        o = self._mech_obj()
        t = self._mech_win
        if o is None:
            return None
        try:
            g, res = mg.make_obj(self._mech_def, o.name)
        except mg.MechError as ex:
            if t is not None:
                t.error(i18n.T(str(ex)))
            return None
        except Exception as ex:   # noqa
            if t is not None:
                t.error(i18n.T('Das Teil ließ sich nicht aufbauen (%s).') % repr(ex)[:100])
            return None
        if undo and not self._mech_changed:
            self.push_undo()
            self._mech_changed = True
        mg.place_like(g, o)
        g.hidden, g.locked = o.hidden, o.locked
        if o.params.get('offs'):                      # Toleranz (hc.offset) bleibt beim Bearbeiten erhalten
            g.params['offs'] = o.params['offs']
        g.hole = mg.keep_hole(self._mech_def, mg.get(o), o.hole)
        g.touch()
        old = o.base_polys() if hasattr(o, 'base_polys') else None
        was_sel = o in self.sel
        self.objs[self.objs.index(o)] = g
        if old is not None and hasattr(self, '_gpu_forget'):
            try:
                self._gpu_forget(old)
            except Exception:   # noqa
                pass
        self._mech_id = g.id
        self._live_changed()                                     # auch die zweite, dritte ... Aenderung ist ungespeichert
        if was_sel:
            self.sel = [g if q is o else q for q in self.sel]
        self._selection_changed()
        self.request_redraw()
        if t is not None:
            t.error(' '.join(i18n.T(n) for n in res['notes']))
        return g

    def _mech_textbox(self, t, f, d, setter):
        """Mehrzeiliges Textfeld (z. B. Inhalt des QR-Codes): jede Aenderung baut das Teil kurz verzoegert neu."""
        from . import ui
        k = f['k']
        tk.Label(t.body, text=f['label'], bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w', justify='left',
                 wraplength=t.wrap - 6).pack(fill='x', padx=14, pady=(6, 2))
        box = tk.Text(t.body, height=f.get('lines', 3), wrap='char', bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat',
                      font=('Segoe UI', 10), highlightthickness=1, highlightbackground=ui.LINE, undo=True)
        box.pack(fill='x', padx=14, pady=(0, 4))
        box.insert('1.0', d[k])

        def changed(_e=None):
            v = box.get('1.0', 'end-1c')
            if v != self._mech_def.get(k):
                setter(k, v)
        box.bind('<KeyRelease>', changed)
        box.bind('<<Paste>>', lambda e: box.after(20, changed))
        box.bind('<<Cut>>', lambda e: box.after(20, changed))
        return box

    def _mech_font(self, t, f, d, setter):
        """Zeile mit der Schriftart: der Knopf oeffnet die Schriftauswahl (leer = die vorgeschlagene Schrift)"""
        from . import textgen, ui
        from .bigletter import FONTS_L, FONTS_S, font_or, initial, name_of
        k = f['k']
        cur = font_or(d[k], FONTS_L if f['pick'] == 'L' else FONTS_S)[0]
        row = tk.Frame(t.body, bg=ui.PANEL)
        row.pack(fill='x', padx=14, pady=(4, 2))
        tk.Label(row, text=f['label'], bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')

        def pick():
            from .fontpicker import FontPicker
            now = self._mech_def
            txt = initial(now) if f['pick'] == 'L' else name_of(now) or 'Honey'
            return FontPicker(self, txt, textgen.display_name(cur), lambda name: setter(k, name, True))
        b = ui.Btn(row, textgen.display_name(cur) + '  ▾', pick, 'Schriftart wählen (alle Schriften des Systems)', self, padx=10, pady=4,
                   font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        b.pack(side='right')
        return b

    def _mech_colorrow(self, t, f, d, setter):
        """Zeile mit einem Farbfeld (ein Teil mit mehreren Farben)"""
        from . import ui
        row = tk.Frame(t.body, bg=ui.PANEL)
        row.pack(fill='x', padx=14, pady=(6, 2))
        tk.Label(row, text=f['label'], bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')
        sw = tk.Label(row, bg=d[f['k']], width=5, height=1, cursor='hand2', highlightthickness=1, highlightbackground=ui.LINE)
        sw.pack(side='right')

        def pick(_e=None):
            from tkinter import colorchooser
            c = colorchooser.askcolor(color=self._mech_def[f['k']], parent=t.win, title=i18n.T('Farbe des Teils'))[1]
            if c:
                setter(f['k'], c.lower(), True)
        sw.bind('<Button-1>', pick)
        return sw

    def _mech_magnet(self):
        """Liste gaengiger Magnete (dieselbe wie im SVG Generator)"""
        from . import ui
        from .svggendialog import MagnetPicker
        d = self._mech_def
        pk = self._mech_magpick = MagnetPicker(self._mech_win.win, ui, (d['mag_form'], d['mag_a'], d['mag_b'], d['mag_h']))
        pk.win.grab_set()
        self._mech_win.win.wait_window(pk.win)
        if pk.result and self._mech_win is not None:
            form, a, b, h = pk.result
            self._mech_def = mg.norm(dict(self._mech_def, mag_form=form, mag_a=a, mag_b=b, mag_h=h, mag_on=True))
            self._mech_touch(True)

    def _mech_readout(self, t, f, d):
        """Feld nur zum Lesen, das bei jeder Aenderung mitlaeuft (Blindenschrift als Unicode-Braille unter dem Textfeld)"""
        from . import ui
        tk.Label(t.body, text=i18n.T(f['label']), bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w', justify='left',
                 wraplength=t.wrap - 6).pack(fill='x', padx=14, pady=(6, 2))
        fr = tk.Frame(t.body, bg=ui.PANEL)
        fr.pack(fill='x', padx=14, pady=(0, 4))
        box = tk.Text(fr, height=f.get('lines', 3), wrap='none', bg=ui.PANEL2, fg=ui.FG, relief='flat', font=('Segoe UI Symbol', 15),
                      highlightthickness=1, highlightbackground=ui.LINE, cursor='arrow', takefocus=0)
        bar = aero_sb(fr, [(box, 'x')], orient='horizontal', command=box.xview)   # Aero: ttk (hell), sonst wie bisher
        box.pack(fill='x')
        bar.pack(fill='x')
        self._mech_readout_fill(box, f['text'], d)
        return box

    @staticmethod
    def _mech_readout_fill(box, func, d):
        try:
            txt = func(d)
        except Exception as ex:   # noqa
            txt = i18n.T('(nicht darstellbar: %s)') % repr(ex)[:80]
        box.configure(state='normal')
        box.delete('1.0', 'end')
        box.insert('1.0', txt)
        box.configure(state='disabled')

    def _mech_readouts(self):
        t = self._mech_win
        for box, func in (getattr(t, 'w', None) or {}).get('_readouts', []) if t is not None else []:
            try:
                self._mech_readout_fill(box, func, self._mech_def)
            except tk.TclError:
                pass

    # ------------------------------------------------------------ Fenster
    def _mech_visible(self, d):
        return tuple(bool(f['when'](d)) if f.get('when') else True for f in mg.FIELDS[d['style']]) + (d.get('join'),)

    def _mech_set(self, key, value, rebuild=False):
        d, again = mg.on_change(self._mech_def, key, value)
        self._mech_def = d
        if key in ((mg.EXTERN.get(d['style']) or {}).get('view_keys') or ()):
            return self._mech_nur_ansicht(rebuild)
        self._mech_touch(rebuild or again or self._mech_visible(d) != self._mech_sig)
        self._mech_readouts()                                    # Lesefelder (Blindenschrift) sofort mitziehen
        if getattr(self, '_vimg_win', None) is not None:         # Fenster "Bild bearbeiten" ist offen: dort mitziehen
            self._vimg_follow(key, d.get(key))

    def _mech_nur_ansicht(self, rebuild):
        """Ein Wert, der nur die Vorschau aendert (Licht): neu zeichnen, das Teil im Entwurf merkt ihn sich und bleibt sonst, wie es ist"""
        t, o = self._mech_win, self._mech_obj()
        if o is not None and not self._mech_due:
            if not self._mech_changed:
                self.push_undo()
                self._mech_changed = True
            o.params['mech'] = json.dumps(self._mech_def)
        if t is None:
            return
        if rebuild:
            y = t.canvas.yview()[0]
            self._mech_build()
            t.canvas.yview_moveto(y)
        if t.pv is not None and t.pv['mode'] != 'light' and 'light' in t.pv['btn']:
            self._mech_view('light')                             # sonst saehe man nichts von der Aenderung
        else:
            t._pv_draw()

    def _mech_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0): alle Werte auf einmal, Teil und Fenster neu"""
        if getattr(self, '_vimg_win', None) is not None:         # "Bild bearbeiten" der Vase zeigte sonst alte Werte
            self._vimg_close(True)
        self._mech_def = mg.norm(dict(d, style=self._mech_def['style']))
        self._mech_touch(True)

    def _mech_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self._mech_def['color'], parent=self._mech_win.win, title=i18n.T('Farbe des Teils'))[1]
        if c:
            self._mech_set('color', c.lower(), True)

    def _mech_put(self, t, fields, d, setter):
        """Die Felder einer Beschreibung (mechgen.FIELDS / EXTRA) in ein Werkzeug-Fenster setzen; setter(Schluessel, Wert, neu aufbauen).
        -> welche Felder sichtbar sind (aendert sich das, muss das Fenster neu aufgebaut werden)"""
        if not hasattr(t, 'w'):
            t.w = {}
        vis = tuple(bool(f['when'](d)) if f.get('when') else True for f in fields)
        for f, show in zip(fields, vis):
            if not show:
                continue
            k = f.get('k')
            if f['t'] == 'head':
                t.head(f['text'])
            elif f['t'] == 'hint':
                t.hint(f['text'](d) if callable(f['text']) else f['text'])
            elif f['t'] == 'button':                             # Knopf: ruft die Methode f['act'] des Fensters auf
                a = f['act']                                     # (Add-ons geben eine Funktion, sie bekommt das Hauptfenster)
                t.w['btn_' + getattr(a, '__name__', str(a))] = t.wide(f['label'], False, (lambda a=a: a(self)) if callable(a) else getattr(self, a), f['label'])
            elif f['t'] == 'chips' and f.get('pick'):            # Auswahl mit Vorschaubild statt vieler Knoepfe (Muster der Vase)
                t.w[k] = getattr(self, f['pick'])(t, f, d, setter)
            elif f['t'] == 'chips':
                t.w[k] = t.chips(list(f['items']), f['cols'], {d[k]}, lambda v, k=k: setter(k, v, True))
            elif f['t'] == 'check':
                t.w[k] = t.check(f['label'], d[k], lambda v, k=k: setter(k, bool(v), True))
            elif f['t'] == 'text':
                t.w[k] = self._mech_textbox(t, f, d, setter)
            elif f['t'] == 'font':
                t.w[k] = self._mech_font(t, f, d, setter)
            elif f['t'] == 'color':
                t.w[k] = self._mech_colorrow(t, f, d, setter)
            elif f['t'] == 'readout':
                t.w.setdefault('_readouts', []).append((self._mech_readout(t, f, d), f['text']))
            elif f['t'] == 'slider':
                whole = f['nd'] == 0 and f['unit'] == ''
                lo, hi, step = mg.limits(f, d)
                t.w[k] = t.slider(f['label'], lo, hi, d[k],
                                  lambda v, k=k, whole=whole: setter(k, int(round(v)) if whole else float(v)),
                                  step=step, unit=f['unit'], nd=f['nd'])
        return vis

    def _mech_build(self):
        from . import ui
        t, d = self._mech_win, self._mech_def
        if t is None:
            return
        P = ui.PANEL
        t.clear()
        st = d['style']
        t.help.configure(text=mg.HELP[st])
        t.w = {}
        self._mech_put(t, mg.FIELDS[st], d, self._mech_set)
        if st == 'relief' and t.pv is not None:                  # Silikonform gibt es nur bei der negativen Form
            b = t.pv['btn']['sil']
            if d['kind'] == 'neg':
                b.grid()
            else:
                b.grid_remove()
                if t.pv['mode'] == 'sil':
                    self._mech_view('cast')
        self._mech_sig = self._mech_visible(d)
        if mg.tol_used(d):                                       # Federn und Vasen haben kein Gegenstueck
            t.head('Toleranz')
            t.w['tol'] = t.slider('Toleranz (Spiel)', mg.TOL_MIN, mg.TOL_MAX, d['tol'], lambda v: self._mech_set('tol', float(v)), step=0.01)
            t.hint(mg.TOL_HINT[mg.TOL_KIND.get(st, 'gear')])
        t.head('Feinheit')
        t.w['fine'] = t.chips(list(mg.FINES), 4, {d['fine']}, lambda k: self._mech_set('fine', k, True))
        t.hint('Entwurf rechnet schnell und reicht zum Einstellen; Fein und Sehr fein machen Rundungen glatter und brauchen länger.')
        if any(f['t'] == 'color' for f in mg.FIELDS[st]):        # mehrere Farben: ihre Felder stehen schon oben
            t.hint(mg.PRINT[st])
            t.error('')
            t.fit()
            t.preview_request(60)
            return
        row = tk.Frame(t.body, bg=P)
        row.pack(fill='x', padx=14, pady=(10, 2))
        tk.Label(row, text='Farbe', bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left')
        sw = tk.Label(row, bg=d['color'], width=5, height=1, cursor='hand2', highlightthickness=1, highlightbackground=ui.LINE)
        sw.pack(side='left', padx=10)
        sw.bind('<Button-1>', lambda e: self._mech_color())
        t.w['color'] = sw
        t.hint(mg.PRINT[st])
        if st not in mg.NO_TOL and st not in mg.SINGLE:
            t.hint('Mehrere Teile liegen als EIN Objekt im Entwurf; „Objekte separieren“ macht einzelne Objekte daraus.')
        t.error('')
        t.fit()
        t.preview_request(60)
