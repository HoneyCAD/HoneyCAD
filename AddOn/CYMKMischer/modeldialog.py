# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - Fenster fuer Modelle (0.5.0): Figuren mit Farben (Textur) aus fuenf Rollen. Gemischt wird im Slicer (Bambu Studio
"Gemischtes Filament"); HoneyCAD waehlt die Mischungen, zeigt die Vorhersage in 3D und schreibt die 3MF-Datei. Aufbau, Filamente und
Hintergrund-Rechnung wie das Fenster fuer flache Bilder (dialog.CymkDialog)."""
import os
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import numpy as np

from hc.i18n import T

from . import mixer as mx
from . import modelmix as mm
from .dialog import CymkDialog, _fmt, _num

SEC_PER_SWAP = 90.0          # grob je Wechsel mit EINER Duese und AMS (schneiden, zurueckziehen, laden, spuelen)
FLAT_TOP = 0.9               # Normale so weit nach oben: dort sieht man nur die oberste Unterschicht


class ModelDialog(CymkDialog):
    TITLE = 'CYMK Mischer – Modell (experimentell)'
    VIEWS = (('src', 'Vorlage'), ('pred', 'Druckbild'))
    TIPS = {'src': 'Farben des Modells. Linke Taste: drehen, Mausrad: zoomen, rechte Taste: verschieben.',
            'pred': 'So soll der Druck aussehen (Vorhersage der Mischungen). Linke Taste: drehen, Mausrad: zoomen, rechte Taste: verschieben.'}
    DEFAULTS = dict(nozzle=0.4, lh=0.20, set='bambu_palette', fourth='W', fifth=True, order=mm.ORDER, K=16, share=15, min_area=0.5,
                    edits={}, brands={}, picks={})
    KEY = 'model'
    COLORS_TITLE = 'Mischungen (Nummer wie in Bambu Studio)'

    # ------------------------------------------------------------------ Aufbau
    def _build_options(self, body):
        U, st = self.U, self.st
        P, M = U.PANEL, U.MUTED
        self.sp_layer.pack_forget()                              # Schicht-Ansicht gibt es nur bei flachen Bildern
        sec = self._section(body, 'Drucker')
        r = self._row(sec)
        self._lab(r, 'Düse (mm)')
        self.cb_noz = ttk.Combobox(r, state='readonly', width=8, values=[_fmt(n[0]) for n in mx.NOZZLES])
        self.cb_noz.pack(side='left', padx=(6, 0))
        self.cb_noz.bind('<<ComboboxSelected>>', lambda _e: self._nozzle_changed())
        self.l_noz = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_noz.pack(side='left', padx=6)
        r = self._row(sec)
        self._lab(r, 'Schichthöhe (mm)')
        self.v_lh = tk.StringVar()
        self.sp_lh = self._spin(r, self.v_lh, 0.02, 1.0, 0.01)
        self.l_lh = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_lh.pack(side='left', padx=6)
        self._note(sec, T('Gedacht für Drucker mit Werkzeugwechsler oder Wechselkopf (z. B. Bambu Lab H3C, Prusa XL): Gemischte Farben brauchen in '
                          'fast jeder Schicht mehrere Filamente. Mit nur einer Düse wird bei jedem Wechsel gespült – das kostet sehr viel '
                          'Zeit und Filament.')).configure(fg='#e8833a')
        sec = self._section(body, 'Filament')
        r = self._row(sec)
        self._lab(r, 'Hersteller / Material')
        self.cb_set = ttk.Combobox(r, state='readonly', width=22, values=[s['label'] for s in mx.SETS])
        self.cb_set.pack(side='left', padx=(6, 0))
        self.cb_set.bind('<<ComboboxSelected>>', lambda _e: self._set_changed())
        self._note(sec, T('Für Modelle sind 5 Rollen nötig: Cyan, Magenta, Gelb, Weiß und Schwarz.'))
        self._build_ams(body)
        sec = self._section(body, 'Mischung')
        r = self._row(sec)
        self._lab(r, 'Mischfarben höchstens', 22)
        self.v_K = tk.StringVar()
        self._spin(r, self.v_K, 1, mm.MAX_MIX)
        r = self._row(sec)
        self._lab(r, 'Kleinster Anteil (%)', 22)
        self.v_share = tk.StringVar()
        self._spin(r, self.v_share, 10, 30, mm.STEP)
        self.l_share = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_share.pack(side='left', padx=6)
        self._note(sec, T('Kleiner = hellere Töne (Haut, Pastell) möglich, aber sehr dünne Unterschichten.'))
        r = self._row(sec)
        self._lab(r, 'Kleinste Farbfläche (mm²)', 22)
        self.v_area = tk.StringVar()
        self._spin(r, self.v_area, 0, 50, 0.5)

    def _build_foot(self, foot):
        U = self.U
        U.Btn(foot, T('Standard'), self.cmd_defaults, '', None, padx=8).pack(side='left')
        self.b_ok = U.Btn(foot, T('Ins Projekt übernehmen'), self.ok, '', None, padx=8, bg=U.HONEY, fg='#1b1b1b')
        self.b_ok.pack(side='right', padx=(4, 0))
        self.b_3mf = U.Btn(foot, T('3MF speichern …'), self.cmd_3mf, '', None, padx=8)
        self.b_3mf.pack(side='right', padx=4)
        U.Btn(foot, T('Abbrechen'), self.close, '', None, padx=8).pack(side='right', padx=4)

    def _apply_settings(self, st):
        n = mx.nozzle(st['nozzle'])
        self.cb_noz.current(mx.NOZZLES.index(n))
        self.v_lh.set(_fmt(st['lh']))
        keys = [s['key'] for s in mx.SETS]
        self.cb_set.current(keys.index(st['set']) if st['set'] in keys else 0)
        self.v_K.set(str(int(st['K'])))
        self.v_share.set(str(int(st['share'])))
        self.v_area.set(_fmt(st['min_area']))
        self._nozzle_labels()
        self._fill_ams()

    def _nozzle_labels(self):
        n = mx.nozzle(_num(self.cb_noz.get()) or 0.4)
        self.l_noz.configure(text=T('Linie %s mm (%s)') % (_fmt(n[6]), T(n[7])))
        self.l_lh.configure(text=T('%s–%s, Vorschlag %s') % (_fmt(n[1]), _fmt(n[2]), _fmt(n[5])))
        self.sp_lh.configure(from_=n[1], to=n[2])

    def _nozzle_changed(self):
        n = mx.nozzle(_num(self.cb_noz.get()) or 0.4)
        self.v_lh.set(_fmt(n[5]))
        self.v_share.set(str(mm.min_share(n[5])))
        self._nozzle_labels()
        self._changed()

    def _changed(self):
        super()._changed()
        lh, s = _num(self.v_lh.get()), _num(self.v_share.get())
        if lh and s:
            self.l_share.configure(text=T('= %s mm je Unterschicht, Vorschlag %d') % (_fmt(lh * s / 100.0, 3), mm.min_share(lh)))

    def cmd_defaults(self):
        self.st = dict(self.DEFAULTS, edits={}, brands={}, picks={})
        self._apply_settings(self.st)
        self._changed()

    def values(self):
        lh, K, s, a = _num(self.v_lh.get()), _num(self.v_K.get()), _num(self.v_share.get()), _num(self.v_area.get())
        if None in (lh, K, s, a) or not (0.02 <= lh <= 1.5) or not (1 <= K <= mm.MAX_MIX) or not (10 <= s <= 30) or not (0 <= a <= 1000):
            return None
        return dict(nozzle=mx.nozzle(_num(self.cb_noz.get()) or 0.4)[0], lh=lh, K=int(K), share=int(round(s / mm.STEP)) * mm.STEP,
                    min_area=a, set=self.st['set'], fourth='W', fifth=True, order=self.st['order'], edits=self.st['edits'],
                    brands=dict(self.st.get('brands') or {}), picks=dict(self.st.get('picks') or {}))

    # ------------------------------------------------------------------ Rechnen
    def _prepare(self):
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            A, lb, cols = mm.mesh_of(self.objs)
        except Exception as ex:   # noqa
            self.l_info.configure(text=T('Das Objekt lässt sich nicht verwenden: %s') % T(str(ex)))
            return
        finally:
            self.win.configure(cursor='')
        mn, mxx = A.reshape(-1, 3).min(0), A.reshape(-1, 3).max(0)
        self.info = dict(A=A, lb=lb, cols=cols, box=(mn, mxx))
        self.l_name.configure(text=self._title()[:60])
        self.l_info.configure(text=T('%s Dreiecke · %d Farben · %s × %s × %s mm') % (
            ('{:,}'.format(len(A))).replace(',', '\u00a0'), len(cols), _fmt(mxx[0] - mn[0], 1), _fmt(mxx[1] - mn[1], 1), _fmt(mxx[2] - mn[2], 1)))
        self.cam.yaw, self.cam.pitch = -90.0, 12.0
        self.cam.fit(list(mn), list(mxx))
        self.recompute()

    def recompute(self):
        v = self.values()
        if v is not None:
            self.st.update({k: v[k] for k in ('nozzle', 'lh', 'K', 'share', 'min_area')})
            v = dict(v, N=0, save=0, flat=False, h1=v['lh'], base_min=0)
        self._v = v
        super().recompute()

    def _job_fn(self, v):
        info, fils = self.info, self.fils()

        def job(stop):
            from hc import texcolor as tx
            if 'nb' not in info:                                 # einmal je Modell: Flaechen, Nachbarn, Hoehen
                A = info['A']
                info['ar'] = tx.areas(A)
                stop(0)
                info['nb'] = tx.neighbours(A)
                z = A[:, :, 2]
                info['Z'] = np.stack([z.min(1), z.max(1)], 1) - z.min()
                nz = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])[:, 2] * 0.5
                info['flat'] = float(info['ar'][nz > FLAT_TOP * info['ar']].sum() / max(info['ar'].sum(), 1e-9))
                stop(0)
            area = np.bincount(info['lb'], weights=info['ar'], minlength=len(info['cols']))
            p = mm.plan(info['cols'], area, fils, v['lh'], v['K'], stop, v['share'])
            stop(0)
            p.tri = tx.clean(p.label[info['lb']], info['nb'], info['ar'], v['min_area'])
            p.area = np.bincount(p.tri, weights=info['ar'], minlength=len(p.pct))
            stop(0)
            p.swaps, p.layers, p.per_layer = mm.swaps(p, p.tri, info['Z'], v['lh'])
            return p, (0, 0)
        return info, job

    def _refresh(self):
        p = self.plan
        g0, g1 = mx.G_PER_SWAP
        kg = lambda g: (_fmt(g / 1000.0, 1) + ' kg') if g >= 1000 else (_fmt(g, 0) + ' g')
        self.l_res.configure(text='\n'.join([
            T('%d Mischungen aus 5 Rollen · %d Schichten, im Mittel %s Rollen je Schicht') % (p.n_mix, p.layers, _fmt(p.per_layer, 1)),
            T('Filamentwechsel (Schätzung): %s') % '{:,}'.format(p.swaps).replace(',', '\u00a0'),
            T('Farbabweichung dE: im Mittel %s, höchstens %s') % (_fmt(p.de_mean, 1), _fmt(p.de_max, 1))]))
        warn = [T('Mit einer Düse und AMS: etwa %s bis %s Spülabfall und grob %d Stunden nur für die Wechsel. Mit Werkzeugwechsler oder '
                  'Wechselkopf entfällt das Spülen fast ganz.') % (kg(p.swaps * g0), kg(p.swaps * g1), round(p.swaps * SEC_PER_SWAP / 3600.0))]
        if len(self.info['cols']) < 2:
            warn.insert(0, T('Das Modell hat nur eine Farbe. Beim Import einer GLB-Datei „Mit Textur importieren“ einschalten.'))
        if self.info.get('flat', 0) > 0.08:
            warn.append(T('%d %% der Oberfläche liegen flach oben: Dort sieht man nur die oberste Unterschicht, die Farbe weicht ab.')
                        % round(100 * self.info['flat']))
        mats = sorted({f['mat'] for f in p.fils})
        if len(mats) > 1:
            warn.append(T('Verschiedene Materialien (%s): PLA und PETG haften schlecht aneinander – möglichst ein Material.') % ' + '.join(mats))
        if not p.measured:
            warn.append(T('Für diese Rollen gibt es keine gemessenen Mischungen: Die Vorhersage ist aus Farbe und TD geschätzt.'))
        self.l_warn.configure(text='\n'.join(warn))
        self._draw_colors()
        self.body.update_idletasks()
        self.oc.configure(scrollregion=self.oc.bbox('all'))

    def _draw_colors(self):
        """Je Filament-Nummer: Vorhersagefarbe, Rezept mit Rollenfarben, Anteil an der Oberflaeche"""
        U, p, cv = self.U, self.plan, self.colors
        cv.delete('all')
        fnt = tkfont.Font(root=self.win, font=U.FONT)
        lh = fnt.metrics('linespace') + 6
        sw = max(22, fnt.measure('00') + 8)
        tot = max(float(p.area.sum()), 1e-9)
        y = 0
        for i in range(len(p.pct)):
            if i >= len(p.fils) and p.area[i] <= 0:
                continue
            c = p.pred[i] if i >= len(p.fils) else p.fils[i]['hex']
            r, g, b = mx.hex_rgb(c)
            cv.create_rectangle(1, y + 2, 1 + sw, y + lh - 3, fill=c, outline='#3a3a3a')
            cv.create_text(1 + sw / 2, y + lh / 2, text=str(i + 1), fill='#000000' if 0.3 * r + 0.6 * g + 0.1 * b > 120 else '#ffffff', font=U.FONT)
            x = sw + 10
            for k, v in enumerate(p.pct[i]):                     # Balken: Anteile in Rollenfarben
                if v:
                    cv.create_rectangle(x, y + 4, x + v * 0.6, y + lh - 5, fill=p.fils[k]['hex'], outline='#3a3a3a')
                    x += v * 0.6
            cv.create_text(sw + 78, y + lh / 2, text=mm.recipe_text(p, i, lambda r_: T(mx.ROLE_DE[r_])), fill=U.FG, font=U.FONT, anchor='w')
            cv.create_text(446, y + lh / 2, text='%s %%' % _fmt(100 * p.area[i] / tot, 1), fill=U.MUTED, font=U.FONT, anchor='e')
            y += lh
        cv.configure(height=y + 2)

    # ------------------------------------------------------------------ Vorschau
    def _pack(self):
        """Dreiecke fuer die Grafikkarte (Ort, Normale, Farbe) - einmal je Modell; die Farben tauscht draw()"""
        if self.info.get('pack') is None:
            A = self.info['A'].astype('f4')
            d = np.empty((len(A), 3, 9), dtype='f4')
            d[:, :, :3] = A
            n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
            d[:, :, 3:6] = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))[:, None, :]
            self.info['pack'] = d
            self._colkey = None
        return self.info['pack']

    def draw(self):
        from hc import render
        if self.info is None or self._closed:
            return
        g = getattr(self.app, 'gpu', None)
        self.cv.delete('all')
        if g is None:
            self.cv.create_text(self.pw / 2, self.ph / 2, text=T('Die 3D-Vorschau braucht die Grafikkarte (OpenGL 3.3).'), fill=self.U.MUTED,
                                font=self.U.FONT)
            return
        src = self.view == 'src' or self.plan is None
        key = ('src',) if src else ('pred', self._plan_gen)
        d = self._pack()
        if self._colkey != key:
            pal = np.array([mx.hex_rgb(c) for c in (self.info['cols'] if src else self.plan.pred)], dtype='f4') / 255.0
            d[:, :, 6:9] = pal[self.info['lb'] if src else self.plan.tri][:, None, :]
            self._colkey = key
        self.cam.update()
        old = g.raw
        g.raw = [dict(name='cymk', key=key, data=d)]
        try:
            img = g.render(self.cam, [], set(), None, 10, grid=False, gizmo=False, bg=self.U.PANEL2)
        finally:
            g.raw = old
        self._photo = render.ImageTk.PhotoImage(img)
        self.cv.create_image(0, 0, anchor='nw', image=self._photo)

    def _drag(self, e):
        if self._drag0 is None:
            return
        self.cam.yaw -= (e.x - self._drag0[0]) * 0.5
        self.cam.pitch = max(-89.0, min(89.0, self.cam.pitch + (e.y - self._drag0[1]) * 0.5))
        self._drag0 = (e.x, e.y)
        self._draw_soon()

    def _pan_drag(self, e):
        if self._pan0 is None:
            return
        self.cam.pan(e.x - self._pan0[0], e.y - self._pan0[1])
        self._pan0 = (e.x, e.y)
        self._draw_soon()

    def _wheel(self, e):
        self.cam.dist *= 0.9 ** (e.delta / 120.0)
        self._draw_soon()

    def _draw_soon(self):
        if getattr(self, '_soon', None) is None:
            def go():
                self._soon = None
                self.draw()
            self._soon = self.win.after(8, go)

    # ------------------------------------------------------------------ Ergebnis
    def table(self):
        """Mischtabelle fuer threemf: Rollen, Anteile, Anzeigefarben"""
        p = self.plan
        n = len(p.fils)
        return dict(f=[(f['hex'], f['mat'], mx.ROLE_DE[f['role']]) for f in p.fils], m=[list(w) for w in p.pct[n:]], c=list(p.pred))

    def save_3mf(self, path):
        from hc import threemf
        return threemf.export_mixed(path, self.table(), [(self._title() + ' CYMK', self.info['A'], self.plan.tri + 1)])

    def cmd_3mf(self, path=None):
        from tkinter import filedialog, messagebox
        if self._settling or getattr(self, '_saving', False) or not self._settle():
            return
        if path is None:
            try:
                start = self.app._work_dir()
            except Exception:   # noqa
                start = None
            base = self._title().replace('/', '_').replace('\\', '_')
            path = filedialog.asksaveasfilename(parent=self.win, title=T('3MF für Bambu Studio speichern'), initialdir=start,
                                                initialfile=base + '_CYMK.3mf', defaultextension='.3mf', filetypes=[('3MF', '*.3mf')])
        if not path:
            return
        from hc.hollowmode import gc_hold, gc_release
        box = {}

        def work():
            try:
                box['res'] = self.save_3mf(path)
            except Exception as ex:   # noqa
                box['err'] = ex
        self._saving = True
        self.stat.configure(text=T('3MF wird geschrieben …'))
        gc_hold()
        th = threading.Thread(target=work, name='cymk-3mf', daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                self.app.after(60, poll)
                return
            gc_release()
            self._saving = False
            if self._closed:
                return
            if 'err' in box:
                self.stat.configure(text='')
                messagebox.showerror(T('CYMK Mischer'), T('3MF konnte nicht gespeichert werden:\n%s') % box['err'], parent=self.win)
                return
            self._remember()
            self.stat.configure(text=T('Gespeichert: %s') % os.path.basename(path) + '\n' + T(
                'In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht importieren. Dann unter „Qualität“ die '
                'Schichthöhe %s mm und „Mischfarben-Subschicht“ einschalten.') % _fmt(self.plan.lh, 2))
        self.app.after(60, poll)

    def build_object(self):
        from hc import scene as sc
        from hc import threemf
        p = self.plan
        cols = np.array(p.pred, dtype=object)[p.tri].tolist()
        o = sc.mesh_from_array(self.info['A'], p.pred[int(np.argmax(p.area))], self._title() + ' ' + T('CYMK'), cols)
        t = self.table()
        o.params['cymk_mix'] = threemf.mix_text(t['f'], t['m'], t['c'], p.lh)
        mn, mxx = self.info['box']
        o.pos[0] += float(mxx[0] - mn[0]) + 10.0                 # rechts neben das Original
        o.touch()
        return o

    def ok(self):
        from tkinter import messagebox
        if self._settling or getattr(self, '_saving', False) or not self._settle():
            return
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            o = self.build_object()
        except Exception as ex:   # noqa
            messagebox.showerror(T('CYMK Mischer'), T('Berechnung fehlgeschlagen:\n%s') % ex, parent=self.win)
            return
        finally:
            self.win.configure(cursor='')
        self._remember()
        self.result = o
        self.api.add_object(o)
        self.api.message(T('CYMK Mischer: Modell mit %d Mischungen – Export: Datei > Export als 3MF') % self.plan.n_mix)
        self.close()

    def close(self):
        if self.info:
            self.info['pack'] = None
        super().close()


def open_dialog(api, objs):
    d = ModelDialog(api, objs)
    try:
        d.win.grab_set()
    except tk.TclError:
        pass
    return d
