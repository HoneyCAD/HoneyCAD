# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Farbplatte erstellen ..." (Datei-Menue unter "SVG Generator ...", seit 0.150.0): Farben des Motivs (markierte Objekte,
Draufsicht) den Acryl-Markern zuordnen, je Farbe Haken "bemalen" und Stift waehlbar; Farbplatte einfuegen (colorplate) und
Mal-Anleitung als PDF (paintguide). Vorschau rechts: die Seiten der Anleitung. Gerechnet wird in einem Hilfsfaden (wie die
Gussform-Vorschau seit 0.145.0), das Fenster bleibt bedienbar."""
import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog
from . import colorplate as cp, paintguide as pgd, i18n
from .hollowmode import _ToolWin, _num, gc_hold, gc_release, PV_W, PV_BG

T = i18n.T
PAGES = (('auto', 'Auto'), ('1', '1'), ('2', '2'), ('4', '4'), ('6', '6'), ('9', '9'))
KEPT = [k for k in cp.DEFAULTS if k != 'pages']     # gemerkt bis zum naechsten Mal; die Ausschnitte stehen immer auf "Auto" (Nutzer, 0.186.3)
VIEW_PX = 8.0e6                 # Draufsicht fuer Zuordnung, Vorschau UND PDF - dieselbe, sonst teilt Auto verschieden auf
                                # (Saitama mit 2,5 Mio. Pixeln: 161 Flaechen, 9 Ausschnitte; im PDF 152, 4 Ausschnitte)


def motif_name(app, objs):
    if app.path:
        return os.path.splitext(os.path.basename(app.path))[0]
    if len(objs) == 1:
        return objs[0].name
    return T('Motiv')


class ColorPlateTool:
    def __init__(self, app):
        self.app = app
        sel = [o for o in app.sel if not o.hidden and not o.hole]
        self.src = sel or [o for o in app.objs if not o.hidden and not o.hole and not o.name.startswith('Farbplatte')]
        self.from_sel = bool(sel)
        st = dict(cp.DEFAULTS)
        st.update({k: v for k, v in (app.settings.get('farbplatte') or {}).items() if k in KEPT})
        self.st = st
        self.fixed = {}
        self.page, self.pages, self.info = 0, None, None
        self.busy, self.again, self.export = False, False, None
        self.name = motif_name(app, self.src)
        self.tv = cp.top_view(self.src, VIEW_PX)
        self.paint = set(cp.default_paint(self.tv))
        self.assign = {}
        self.rows = {}
        t = self.win = _ToolWin(app, 'Farbplatte erstellen', 'Farben des Motivs den Acryl-Markern zuordnen',
                                'Farbplatte einfügen', self.apply, self.close)
        t.name.configure(text=self.name)
        t.help.configure(text=T('Je Stift ein Feld mit erhabener Nummer – zum Anmalen als Farbmuster. Dazu eine Mal-Anleitung '
                                'als PDF: Nummern mit Linien zu den Flächen, auf DIN A4 aufgeteilt.'))
        self._build()
        # seit 0.150.1 (Nutzer: "sonst wuesste man garnicht das es geht wenn man nicht runter scrollt"): PDF-Knopf in der Fusszeile
        # direkt neben "Farbplatte einfuegen" - Reihenfolge von rechts: Einfuegen, PDF speichern, Abbrechen
        ui = t.ui
        foot = t.apply_btn.master
        rest = [w for w in foot.pack_slaves() if w is not t.apply_btn]
        self.pdf_btn = ui.Btn(foot, 'PDF speichern …', self.save_pdf, 'Mal-Anleitung als PDF speichern und öffnen', app,
                              padx=12, pady=7)
        self.pdf_btn.pack(side='right', padx=(0, 8), **({'before': rest[0]} if rest else {}))
        t.pv = dict(scene=None, img=None)
        t.pv_ratio, t.on_size = None, self._resized              # A4-Seite: ganzer Platz statt 16:9
        t.on_rebuild = self._rebuild
        t.pv_frame.pack(fill='x', pady=(10, 0))
        t.pv_label.pack()
        t.pv_bar.pack(fill='x', pady=(4, 0))
        for i, (txt, d) in enumerate((('◀', -1), ('▶', 1))):
            b = ui.Btn(t.pv_bar, txt, (lambda d=d: self.flip(d)), T('Seite der Mal-Anleitung'), app, bg=ui.PANEL2, pady=3,
                       font=('Segoe UI', 9), highlightthickness=1, highlightbackground=ui.LINE)
            b.grid(row=0, column=i, sticky='ew', padx=2)
            t.pv_bar.grid_columnconfigure(i, weight=1, uniform='pv')
        t.pv_info.pack(fill='x', pady=(2, 0))
        t._pv_show(None, T('Vorschau wird berechnet …'))
        t.fit()
        self.reassign()

    # ---- Aufbau
    def _rebuild(self):
        """Neu aufbauen, weil die Spalte breiter oder schmaler wurde - Haken, Stifte und Vorschau bleiben"""
        self.win.clear()
        self._build()
        self._show_pens()

    def _build(self):
        t, ui, st = self.win, self.win.ui, self.st
        t.head('Farben im Motiv')
        t.hint(T('%s – Draufsicht. Haken = wird bemalt, daneben der Stift (anklicken zum Ändern, sortiert nach Ähnlichkeit).')
               % (T('Markierte Objekte') if self.from_sel else T('Alle sichtbaren Objekte (nichts markiert)')))
        total = sum(self.tv['area'].values()) or 1.0
        for h in sorted(self.tv['colors'], key=lambda h: -self.tv['area'][h]):
            fr = tk.Frame(t.body, bg=ui.PANEL)
            fr.pack(fill='x', padx=12, pady=1)
            var = tk.BooleanVar(value=h in self.paint)
            cb = tk.Checkbutton(fr, variable=var, command=lambda h=h, v=var: self.toggle(h, v.get()), bg=ui.PANEL,
                                selectcolor=ui.PANEL2, activebackground=ui.PANEL)
            cb.pack(side='left')
            a = 100.0 * self.tv['area'][h] / total            # Anteil an der Draufsicht steht auf dem Modellfarb-Feld
            r_, g_, b_ = cp.hex_rgb(h)
            tk.Label(fr, bg=h, fg='#1b1d23' if 0.2126 * r_ + 0.7152 * g_ + 0.0722 * b_ > 110 else '#f0f0f0', width=5,
                     relief='solid', bd=1, font=('Segoe UI', 8), text=('%s %%' % _num(a, 0 if a >= 1 else 1)) if a >= 0.05 else '<0.1 %').pack(side='left')
            sw = tk.Label(fr, bg=ui.PANEL, width=2, relief='solid', bd=1, font=('Segoe UI', 8))
            sw.pack(side='left', padx=(2, 3))
            D = cp.distances([h])[0]
            order = [int(i) for i in D.argsort()]
            box = ttk.Combobox(fr, state='readonly', width=24, font=ui.FONT,
                               values=['%s  (ΔE %d)' % (cp.paint_label(i), round(D[i])) for i in order])
            box.pack(side='left', fill='x', expand=True)
            box.bind('<<ComboboxSelected>>', lambda e, h=h, o=order, b=box: self.pick(h, o[b.current()]))
            self.rows[h] = dict(var=var, sw=sw, box=box, order=order, D=D)
        t.check('Jede Farbe ein eigener Stift (Schattierungen bleiben getrennt)', st['unique'], self.set_unique)
        t.hint(T('Zwei Farben teilen sich nur dann einen Stift, wenn der nächste freie deutlich schlechter passt.'))
        t.head('Farbplatte')
        t.slider('Feldbreite', *cp.LIMITS['w'], st['w'], lambda v: self.set('w', v), step=0.5, nd=2)
        t.slider('Feldhöhe', *cp.LIMITS['h'], st['h'], lambda v: self.set('h', v), step=0.5, nd=2)
        t.slider('Dicke', *cp.LIMITS['t'], st['t'], lambda v: self.set('t', v), step=0.1, nd=2)
        t.slider('Nummer erhaben', *cp.LIMITS['depth'], st['depth'], lambda v: self.set('depth', v), step=0.1, nd=2)
        t.slider('Felder je Spalte', *cp.LIMITS['per_col'], st['per_col'], lambda v: self.set('per_col', int(round(v))),
                 step=1, unit='', nd=0)
        t.head('Mal-Anleitung (PDF)')
        t.hint(T('Seiten: Übersicht mit Farbliste, dann je Ausschnitt eine Seite. Auto teilt so auf, dass die Teile mindestens in '
                 'Originalgröße und die Nummern lesbar sind. Speichern: Knopf „PDF speichern …“ unten.'))
        self.page_btns = t.chips([(k, txt) for k, txt in PAGES], 6, {str(st['pages'])}, self.set_pages,
                                 {k: T('Ausschnitte: %s') % txt for k, txt in PAGES})
        t.slider('Kleinste Fläche mit Linie', *cp.LIMITS['min_mm2'], st['min_mm2'], lambda v: self.set('min_mm2', v, True),
                 step=0.5, unit='mm²', nd=1)

    # ---- Einstellungen
    def toggle(self, h, on):
        (self.paint.add if on else self.paint.discard)(h)
        self.reassign()

    def pick(self, h, pid):
        self.fixed[h] = pid
        if h not in self.paint:
            self.paint.add(h)
            self.rows[h]['var'].set(True)
        self.reassign()

    def set_unique(self, v):
        self.st['unique'] = bool(v)
        self.reassign()

    def set(self, k, v, guide=False):
        self.st[k] = v
        if guide:
            self.request()

    def set_pages(self, k):
        self.st['pages'] = k
        for key, b in self.page_btns.items():
            b.set_active(key == k)
        self.page = 0
        self.request()

    def reassign(self):
        cols = sorted(self.paint)
        self.assign = cp.assign(cols, {h: i for h, i in self.fixed.items() if h in self.paint}, self.st['unique'])
        self._show_pens()
        self.request()

    def _show_pens(self):
        for h, r in self.rows.items():
            pid = self.assign.get(h)
            if pid is None:
                r['sw'].configure(bg=self.win.ui.PANEL)
                r['box'].set('–  ' + T('nicht bemalt'))
            else:
                r['sw'].configure(bg=cp.paint_hex(pid))
                r['box'].set('%s  (ΔE %d)' % (cp.paint_label(pid), round(r['D'][pid])))

    # ---- Vorschau (Hilfsfaden)
    def request(self):
        if self.win is None:
            return
        if self.busy:
            self.again = True
            return
        if not self.assign:
            self.pages, self.info = None, None
            self.win._pv_show(None, T('Keine Farbe zum Bemalen gewählt.'))
            return
        self.busy, self.again = True, False
        args = (self.tv, dict(self.assign), self.name, self.st['pages'], float(self.st['min_mm2']))
        self._res = None
        self.win._pv_show(self.win.pv.get('img'), T('Vorschau wird berechnet …'))

        def work():
            try:
                self._res = pgd.build(*args)
            except Exception as ex:   # noqa
                self._res = ex
        gc_hold()
        self._thr = threading.Thread(target=work, daemon=True)
        self._thr.start()
        self.app.after(40, self._poll)

    def _poll(self):
        if self._thr.is_alive():
            self.app.after(40, self._poll)
            return
        gc_release()
        self.busy = False
        if self.win is None:
            return
        res = self._res
        if isinstance(res, Exception):
            self.win.error(T('Mal-Anleitung: %s') % res)
            self.pages = None
        else:
            self.win.error('')
            self.pages, self.info = res
            self.page = min(self.page, len(self.pages) - 1)
            self.show()
        if self.again:
            self.request()

    def show(self):
        if self.win is None or not self.pages:
            return
        from PIL import Image
        h = self.win.pv_h
        img = pgd.render(self.pages[self.page], 2.0 * h / pgd.A4[1])
        img = img.resize((max(1, int(h * pgd.A4[0] / pgd.A4[1])), h), Image.LANCZOS)
        pw = getattr(self.win, 'pv_w', PV_W)                   # waechst mit DPI und UI-Groesse (0.162.0)
        bg = Image.new('RGB', (pw, h), PV_BG)
        bg.paste(img, ((pw - img.size[0]) // 2, 0))
        i = self.info
        self.win._pv_show(bg, T('Seite %d von %d · %d Stifte · %d Flächen mit Linie, %d Ausschnitt(e) in %d %%') % (
            self.page + 1, len(self.pages), len(set(self.assign.values())), i['regions'], i['tiles'], round(i['scale'] * 100)))

    def _resized(self):
        if self.pages:
            self.show()
        else:                                                    # noch keine Seite: leeres Bild in der neuen Groesse
            self.win._pv_show(None, self.win.pv_info.cget('text'))

    def flip(self, d):
        if self.pages:
            self.page = (self.page + d) % len(self.pages)
            self.show()

    # ---- PDF
    def save_pdf(self):
        if self.export is not None or not self.assign:
            return
        path = filedialog.asksaveasfilename(parent=self.win.win, title=T('Mal-Anleitung speichern'), defaultextension='.pdf',
                                            initialdir=self.app._work_dir(), initialfile='%s_Mal-Anleitung.pdf' % self.name,
                                            filetypes=[('PDF', '*.pdf')])
        if path:
            self.export_to(path)

    def export_to(self, path, open_after=True, wait=False):
        """PDF in voller Aufloesung schreiben (Hilfsfaden); wait=True fuer Tests (rechnet im Hauptfaden)."""
        tv, assign, name, st = self.tv, dict(self.assign), self.name, dict(self.st)
        box = {}

        def work():
            try:
                pages, info = pgd.build(tv, assign, name, st['pages'], float(st['min_mm2']))
                pgd.write_pdf(pages, path, T('Mal-Anleitung: %s') % name)
                box['info'] = info
            except Exception as ex:   # noqa
                box['err'] = ex

        def done():
            self.export = None
            if 'err' in box:
                self.win and self.win.error(T('PDF konnte nicht geschrieben werden: %s') % box['err'])
                return
            n = box['info']['pages']
            self.app.hint(T('Mal-Anleitung gespeichert: %s (%d Seiten)') % (os.path.basename(path), n) if n != 1 else
                          T('Mal-Anleitung gespeichert: %s (1 Seite)') % os.path.basename(path))
            if open_after:
                try:
                    os.startfile(path)
                except OSError:
                    pass
        if wait:
            work()
            done()
            return box
        self.export = threading.Thread(target=work, daemon=True)
        gc_hold()
        self.export.start()
        self.app.hint(T('Mal-Anleitung wird geschrieben …'))

        def poll():
            if self.export is not None and self.export.is_alive():
                self.app.after(80, poll)
                return
            gc_release()
            done()
        self.app.after(80, poll)
        return box

    # ---- Platte / Schliessen
    def apply(self):
        pids = sorted(set(self.assign.values()))
        if not pids:
            self.win.error(T('Keine Farbe zum Bemalen gewählt.'))
            return
        mn, mx = cp.bounds(self.src)
        left, top = cp.free_spot(pids, self.st, mn, mx, [o for o in self.app.objs if o not in self.src])
        g = cp.build_plate(pids, self.st, left, top, 'Farbplatte %s' % self.name)   # Namen deutsch speichern, die Anzeige uebersetzt
        if g is None:
            return
        app = self.app
        app.push_undo()
        app.objs.append(g)
        app.sel = [g]
        app._selection_changed()
        app.hint(T('Farbplatte eingefügt: %d Felder (%s)') % (len(pids), ', '.join(cp.PAINT_NUM[i] for i in
                                                                                  sorted(pids, key=lambda i: int(cp.PAINT_NUM[i])))))
        self.close()

    def close(self):
        app = self.app
        app.settings['farbplatte'] = {k: self.st[k] for k in KEPT}
        try:
            from . import ui
            ui.save_settings(app.settings)
        except Exception:   # noqa
            pass
        if self.win is not None:
            self.win.win.destroy()
            self.win = None
        if getattr(app, '_cp_tool', None) is self:
            app._cp_tool = None


def open_tool(app):
    old = getattr(app, '_cp_tool', None)
    if old is not None and old.win is not None:
        old.win.win.lift()
        return old
    try:
        app.configure(cursor='watch')
        app.update_idletasks()
        tool = ColorPlateTool(app)
    except ValueError as ex:
        app.hint(T('Farbplatte: %s') % str(ex))
        return None
    finally:
        app.configure(cursor='')
    app._cp_tool = tool
    return tool
