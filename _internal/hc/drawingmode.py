# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Oberflaeche zur technischen Zeichnung: Menuepunkt "Technische Zeichnung als PDF..." mit kleinem Einstellfenster (Blatt, Maßstab,
Benennung, Werkstoff, verdeckte Kanten, Raumbild, danach oeffnen). Gezeichnet wird die Auswahl - ohne Auswahl alle sichtbaren Objekte.

Seit 0.111.0 rechnet hc/techdraw.py (EIN Blatt nach ISO: drei Ansichten nach Projektionsmethode 1, Raumbild, Bemaßung aus dem Aufbau,
Schriftfeld) fuer alle eigenen Grundformen und Gruppen daraus. Objekte ohne exakte Form (importierte Netze, verformte Teile) bekommen
die alte Uebersicht aus hc/drawing.py (Netzkanten, Hauptmaße); legacy=True erzwingt den alten Zeichnungssatz (Maßblaetter, Bauplan)."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import drawing, i18n, techdraw

AUTO = 'Automatisch'
BAD = '\\/:*?"<>|'
SHEET_CHOICES = ('auto', 'A4', 'A3', 'A2', 'A1')


def scale_value(text):
    """'1:2' -> 0.5, '2:1' -> 2.0, sonst None (= automatisch)."""
    try:
        a, b = str(text).replace(',', '.').split(':')
        return float(a) / float(b)
    except Exception:   # noqa
        return None


class DrawingMixin:
    def _drawing_objs(self):
        return [o for o in (self.sel or self.objs) if not o.hidden and o.kind != 'image']      # Bild-Ebenen: Vorlagen

    def _drawing_name(self, objs):
        if len(objs) == 1:
            return objs[0].name
        if self.path:
            return os.path.splitext(os.path.basename(self.path))[0]
        return i18n.T('%d Objekte') % len(objs)

    def drawing_export(self, path, objs=None, sheet='auto', scale=None, hidden=True, detail=True, plan=True, title=None, material=None,
                       iso=True, legacy=False, section=True):
        """Zeichnung speichern (ohne Fenster) -> Sheet mit .info (generator 'iso' = neue Zeichnung, 'legacy' = alte Uebersicht /
        alter Satz). plan: Bauplan (MCP-Aufrufe) in info['steps'] (steht nicht im PDF der neuen Zeichnung)."""
        objs = objs if objs is not None else self._drawing_objs()
        name = title or self._drawing_name(objs)
        comma = False                                            # Punkt wie im ganzen Programm (0.186.0)
        why = None
        if not legacy:
            try:
                sh, info = techdraw.export(path, objs, title=name, sheet=sheet or 'auto', scale=scale, hidden=hidden, comma=comma,
                                           tr=i18n.T, material=material or None, iso=iso, section=section)
            except Exception as ex:   # noqa
                sh, info = None, dict(why=str(ex))
            if sh is not None:
                info['generator'] = 'iso'
                info['pages'] = int(info.get('pages', 1))
                info['size'] = tuple(float(v) for v in info['size'])
                if plan:
                    info['steps'] = drawing.plan_steps(objs)
                sh.info = info
                return sh
            why = info.get('why')
        old = sheet if sheet in drawing.SHEETS else 'A4'
        sh = drawing.export_pdf(path, objs, name=name, sheet=old, scale=scale, hidden=hidden, comma=comma, labels=i18n.T,
                                detail=bool(detail and legacy), plan=bool(plan and legacy),
                                source=os.path.basename(self.path) if self.path else '')
        sh.info['generator'] = 'legacy'
        sh.info['why_legacy'] = why
        if plan and not sh.info.get('steps'):
            sh.info['steps'] = drawing.plan_steps(objs)
        return sh

    def _drawing_dialog(self, objs):
        """Einstellfenster -> dict(sheet, scale, title, material, hidden, iso, section, open) oder None (abgebrochen)."""
        from . import ui
        st = self.settings
        win = tk.Toplevel(self)
        self._drawing_win = win
        win.title(i18n.T('Technische Zeichnung'))
        win.configure(bg=ui.PANEL)
        win.transient(self)
        win.resizable(False, False)
        tk.Label(win, text='Technische Zeichnung als PDF', bg=ui.PANEL, fg=ui.FG, font=ui.FONT_H).grid(
            row=0, column=0, columnspan=2, padx=14, pady=(12, 2), sticky='w')
        what = (i18n.T('Auswahl: %s') % self._drawing_name(objs)) if self.sel else i18n.T('Nichts ausgewählt - alle sichtbaren Objekte')
        tk.Label(win, text=what, bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).grid(row=1, column=0, columnspan=2, padx=14, sticky='w')
        tk.Label(win, text='Ein Blatt nach ISO: Vorderansicht, Draufsicht, Seitenansicht von links, Raumbild,\n'
                           'Bemaßung und Schriftfeld. Vorn ist die Seite zu −Y.',
                 bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT, justify='left').grid(row=2, column=0, columnspan=2, padx=14, pady=(0, 8), sticky='w')
        sheets = [i18n.T(AUTO)] + list(SHEET_CHOICES[1:])
        sv = st.get('drawing_sheet_iso', 'auto')               # eigener Schluessel: alte Wahl A4 nicht uebernehmen
        sheet = tk.StringVar(value=sv if sv in SHEET_CHOICES[1:] else i18n.T(AUTO))
        scale = tk.StringVar(value=i18n.T(AUTO))
        title = tk.StringVar(value=self._drawing_name(objs))
        material = tk.StringVar(value=st.get('drawing_material', ''))
        hidden = tk.BooleanVar(value=bool(st.get('drawing_hidden', True)))
        iso = tk.BooleanVar(value=bool(st.get('drawing_iso', True)))
        section = tk.BooleanVar(value=bool(st.get('drawing_section', True)))
        openit = tk.BooleanVar(value=bool(st.get('drawing_open', True)))
        rows = (('Blatt (quer)', ttk.Combobox(win, textvariable=sheet, values=sheets, state='readonly', width=14)),
                ('Maßstab', ttk.Combobox(win, textvariable=scale, values=[i18n.T(AUTO)] + [techdraw.scale_text(s) for s in techdraw.SCALES],
                                         state='readonly', width=14)),
                ('Benennung', tk.Entry(win, textvariable=title, width=28)),
                ('Werkstoff (optional)', tk.Entry(win, textvariable=material, width=28)))
        for r, (lab, w) in enumerate(rows):
            tk.Label(win, text=lab, bg=ui.PANEL, fg=ui.FG, font=ui.FONT).grid(row=3 + r, column=0, padx=(14, 6), pady=3, sticky='w')
            w.grid(row=3 + r, column=1, padx=(0, 14), sticky='w')
        for r, (txt, var) in enumerate((('Verdeckte Kanten gestrichelt zeichnen', hidden), ('Raumbild zeigen', iso),
                                        ('Schnitte zeigen', section), ('PDF nach dem Speichern öffnen', openit))):
            tk.Checkbutton(win, text=txt, variable=var, bg=ui.PANEL, fg=ui.FG, selectcolor=ui.PANEL2, activebackground=ui.PANEL,
                           activeforeground=ui.FG, font=ui.FONT).grid(row=7 + r, column=0, columnspan=2, padx=12, sticky='w')
        res = {}

        def ok(_e=None):
            sh_ = sheet.get()
            res.update(sheet=sh_ if sh_ in SHEET_CHOICES[1:] else 'auto', scale=scale_value(scale.get()), hidden=bool(hidden.get()),
                       iso=bool(iso.get()), section=bool(section.get()), open=bool(openit.get()),
                       title=title.get().strip() or self._drawing_name(objs),
                       material=material.get().strip())
            win.destroy()

        self._drawing_ok = ok
        row = tk.Frame(win, bg=ui.PANEL)
        row.grid(row=11, column=0, columnspan=2, padx=14, pady=(10, 12), sticky='e')
        ui.Btn(row, 'Abbrechen', win.destroy, '', self, padx=12).pack(side='right')
        ui.Btn(row, 'Speichern...', ok, 'Zeichnung als PDF-Datei speichern', self, bg=ui.HONEY, fg='#1b1d23', padx=12).pack(
            side='right', padx=(0, 8))
        win.bind('<Return>', ok)
        win.bind('<Escape>', lambda e: win.destroy())
        win.update_idletasks()
        win.geometry('+%d+%d' % (self.winfo_rootx() + max(0, (self.winfo_width() - win.winfo_width()) // 2),
                                 self.winfo_rooty() + max(0, (self.winfo_height() - win.winfo_height()) // 3)))
        win.grab_set()
        self.wait_window(win)
        if not res:
            return None
        st['drawing_sheet_iso'], st['drawing_hidden'], st['drawing_open'] = res['sheet'], res['hidden'], res['open']
        st['drawing_iso'], st['drawing_material'], st['drawing_section'] = res['iso'], res['material'], res['section']
        ui.save_settings(st)
        return res

    def cmd_export_drawing(self):
        objs = self._drawing_objs()
        if not objs:
            self.nein('Nichts zu exportieren')
            return
        opt = self._drawing_dialog(objs)
        if not opt:
            return
        base = opt['title'] if opt.get('title') else (self._drawing_name(objs) if (len(objs) == 1 or self.path) else 'HoneyCAD_Modell')
        base = ''.join('_' if c in BAD else c for c in base)
        p = filedialog.asksaveasfilename(parent=self, initialdir=self._work_dir(), title='Technische Zeichnung', defaultextension='.pdf',
                                         filetypes=[('PDF-Datei', '*.pdf')], initialfile=base + '_Zeichnung.pdf')
        if not p:
            return
        try:
            self.configure(cursor='watch')
            self.hint('Zeichnung wird gerechnet ...')
            self.update_idletasks()
            sh = self.drawing_export(p, objs, opt['sheet'], opt['scale'], opt['hidden'], plan=False, title=opt['title'],
                                     material=opt['material'], iso=opt['iso'], section=opt.get('section', True))
        except Exception as ex:  # noqa
            messagebox.showerror('Technische Zeichnung', str(ex))
            return
        finally:
            self.configure(cursor='')
        info = sh.info
        note = ''
        if opt['scale'] and abs(info['scale'] - opt['scale']) > 1e-9:
            note = i18n.T(' - gewählter Maßstab passt nicht auf das Blatt')
        if info.get('generator') == 'iso':
            self.hint(i18n.T('Zeichnung gespeichert: %s (%s, Maßstab %s)') % (p, info['sheet'], techdraw.scale_text(info['scale'])) + note)
        else:
            self.hint(i18n.T('Zeichnung gespeichert (vereinfachte Übersicht - %s): %s') % (info.get('why_legacy') or '', p))
        if opt['open']:
            try:
                os.startfile(p)   # noqa  (Windows)
            except Exception:   # noqa
                pass
