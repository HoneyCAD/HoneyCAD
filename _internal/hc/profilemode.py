# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Profile im Fenster (seit 0.133.0): Knopf "Profil wählen", darunter der Name des passenden Profils (sonst "Individuell..."),
und der kleine Profil-Manager mit Liste, Laden, Speichern, Umbenennen, Löschen. Nutzer: "So öffnet sich eine übersichtliche
liste der vorhandenen profile und man kann diese sauber verwalten in jedem generator." Rechnung/Dateien: hc/profiles.py.

Ein Generator-Fenster gibt an: Ordner (gen), Titel, get() -> aktuelle Einstellungen, apply(Einstellungen) -> uebernehmen und
neu aufbauen, defaults() -> Vorgaben, keep = Werte, die zum Objekt gehoeren (nicht im Profil, bleiben beim Laden)."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox

from . import profiles as pr
from .i18n import T

POLL_MS = 600            # so oft prueft der Knopf, ob die Einstellungen noch zu einem Profil passen


def open_folder(path, select=None):
    """Ordner im Dateimanager oeffnen; select = Datei darin markieren (Windows: explorer /select - Namen enthalten nie ")."""
    if sys.platform == 'win32':
        if select and os.path.isfile(select):
            subprocess.Popen('explorer /select,"%s"' % os.path.normpath(select))
        else:
            os.startfile(os.path.normpath(path))
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', '-R', select] if select and os.path.isfile(select) else ['open', path])
    else:
        subprocess.Popen(['xdg-open', path])


class ProfileBar:
    """Knopf "Profil wählen" und darunter der Name des Profils, zu dem die Einstellungen gerade passen."""

    def __init__(self, parent, app, gen, title, get, apply, defaults, keep=(), bg=None, owner=None):
        from . import ui
        self.ui, self.app = ui, app
        self.gen, self.title = gen, title
        self.get_fn, self.apply_fn, self.defaults_fn, self.keep = get, apply, defaults, tuple(keep)
        self.owner = owner
        bg = bg or ui.PANEL
        self.frame = tk.Frame(parent, bg=bg)
        self.btn = ui.Btn(self.frame, 'Profil wählen', self.open, 'Gespeicherte Einstellungen laden, speichern, umbenennen, löschen',
                          app, padx=8, pady=2)
        self.btn.pack(side='top', anchor='e')
        self.lab = tk.Label(self.frame, text='', bg=bg, fg=ui.MUTED, font=ui.FONT, anchor='e')
        self.lab.pack(side='top', anchor='e')
        self.current = None                  # zuletzt geladenes oder gespeichertes Profil
        self.cache = {}                      # Name -> Einstellungen (wie auf der Platte)
        self.dialog = None
        self.error = None
        self.reload()
        self._job = self.frame.after(POLL_MS, self._poll)
        self.frame.bind('<Destroy>', self._stop)

    def _stop(self, e=None):
        if e is not None and e.widget is not self.frame:
            return
        if self._job is not None:
            try:
                self.frame.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if self.dialog is not None:
            self.dialog.close()

    def retarget(self, gen, title, defaults):
        """Anderer Ordner (Kettengeflecht: Art im Fenster gewechselt)"""
        if gen == self.gen:
            return
        if self.dialog is not None:
            self.dialog.close()
        self.gen, self.title, self.defaults_fn, self.current = gen, title, defaults, None
        self.reload()

    # ---------------------------------------------------------------- Zustand
    def stored(self):
        """Einstellungen, wie sie ins Profil kommen (ohne die Werte des Objekts)"""
        return {k: v for k, v in self.get_fn().items() if k not in self.keep}

    def defaults(self):
        return {k: v for k, v in self.defaults_fn().items() if k not in self.keep}

    def reload(self):
        """Standard-Profil sicherstellen, alle Profile neu lesen (kaputte werden uebergangen)."""
        self.error = None
        try:
            pr.ensure_standard(self.gen, self.defaults(), self.title)
        except pr.ProfileError as ex:
            self.error = ex.tr(T)
        except OSError as ex:                                    # Ordner nicht beschreibbar: Profile trotzdem lesen
            self.error = T('Der Ordner für Profile ist nicht beschreibbar (%s).') % type(ex).__name__
        self.cache = {}
        for n in pr.names(self.gen):
            try:
                self.cache[n] = pr.load(self.gen, n)
            except pr.ProfileError:
                continue
        if self.current is not None and self.current not in self.cache:
            self.current = None
        return self.refresh()

    def match(self):
        """Name des Profils, zu dem die Einstellungen passen (zuerst das zuletzt gewaehlte), sonst None"""
        try:
            a = pr.plain(self.stored())                          # einmal umwandeln, nicht je Profil (Vase: Bild im Zustand)
        except Exception:   # noqa - Fenster baut sich gerade um
            return self.current
        order = ([self.current] if self.current in self.cache else []) + [n for n in self.cache if n != self.current]
        return next((n for n in order if all(k in a and a[k] == v for k, v in self.cache[n].items())), None)

    def refresh(self):
        name = self.match()
        try:
            self.lab.configure(text=name if name is not None else pr.INDIVIDUAL)
        except tk.TclError:
            pass
        return name

    def _poll(self):
        try:
            if not self.frame.winfo_exists():
                return
        except tk.TclError:
            return
        self.refresh()
        self._job = self.frame.after(POLL_MS, self._poll)

    # ---------------------------------------------------------------- Aktionen (auch aus Tests)
    def load(self, name):
        """Profil uebernehmen: Vorgaben, darueber die Werte des Objekts (keep), darueber das Profil."""
        settings = pr.load(self.gen, name)
        full = pr.merged(self.defaults_fn(), self.get_fn(), settings, self.keep)
        self.apply_fn(full)
        self.current = pr.find(self.gen, name)
        self.refresh()
        return self.current

    def save(self, name):
        real = pr.save(self.gen, name, self.stored(), self.title)
        self.cache[real] = pr.load(self.gen, real)
        self.current = real
        self.refresh()
        return real

    def open(self):
        if self.dialog is not None and self.dialog.alive():
            self.dialog.win.lift()
            self.dialog.win.focus_force()
            return self.dialog
        self.reload()
        self.dialog = ProfileDialog(self)
        return self.dialog


class ProfileDialog:
    """Liste der Profile eines Generators: Laden (auch Doppelklick), Speichern (Enter), Umbenennen, Löschen (Entf)."""

    def __init__(self, bar):
        ui = bar.ui
        self.bar, self.ui = bar, ui
        P = ui.PANEL
        parent = bar.owner or bar.frame.winfo_toplevel()
        w = self.win = tk.Toplevel(parent)
        w.title(T('Profile – %s') % T(bar.title))
        w.configure(bg=P)
        w.transient(parent)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda e: self.close())
        top = tk.Frame(w, bg=P)
        top.pack(fill='x', padx=14, pady=(12, 2))
        tk.Label(top, text=T('Profile – %s') % T(bar.title), bg=P, fg=ui.FG, font=('Segoe UI', 12, 'bold'), anchor='w').pack(side='left')
        ui.Btn(top, '✕', self.close, 'Schließen', bar.app, padx=8, pady=2).pack(side='right')
        tk.Label(w, text='Gespeicherte Einstellungen dieses Generators. „Laden“ übernimmt das gewählte Profil (auch Doppelklick), '
                         '„Speichern“ legt die aktuellen Einstellungen unter dem Namen ab. „Standard“ sind die Vorgaben des '
                         'Programms und bleiben geschützt.', bg=P, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left',
                 wraplength=ui.px(bar.app, 380)).pack(fill='x', padx=14, pady=(0, 6))
        box = tk.Frame(w, bg=ui.LINE)
        box.pack(fill='x', padx=14)
        self.lb = tk.Listbox(box, height=10, width=40, activestyle='none', exportselection=False, bg=ui.PANEL2, fg=ui.FG,
                             selectbackground=ui.HONEY, selectforeground='#1b1d23', highlightthickness=0, bd=0, font=ui.FONT)
        from .hollowmode import aero_sb, aero_sb_follow, theme_follow
        sb = aero_sb(box, [(self.lb, 'y')], orient='vertical', command=self.lb.yview)   # Aero: ttk (hell), sonst wie bisher
        self.lb.pack(side='left', fill='both', expand=True, padx=1, pady=1)
        sb.pack(side='right', fill='y')
        theme_follow(bar.app, self.lb, lambda: aero_sb_follow(box))   # Designwechsel bei offenem Fenster
        self.lb.bind('<<ListboxSelect>>', lambda e: self._picked())
        self.lb.bind('<Double-Button-1>', lambda e: self.cmd_load())
        self.lb.bind('<Delete>', lambda e: self.cmd_delete())
        self.lb.bind('<Return>', lambda e: self.cmd_load())          # in der Liste: Enter = Laden (im Feld „Name“: Speichern)
        self.info = tk.Label(w, text='', bg=P, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left', wraplength=ui.px(bar.app, 380))
        self.info.pack(fill='x', padx=14, pady=(4, 6))
        row = tk.Frame(w, bg=P)
        row.pack(fill='x', padx=14)
        tk.Label(row, text='Name', bg=P, fg=ui.FG, font=ui.FONT_B).pack(side='left')
        self.v_name = tk.StringVar(value='')
        self.ent = tk.Entry(row, textvariable=self.v_name, width=30, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat',
                            font=ui.FONT, highlightthickness=1, highlightbackground=ui.LINE)
        self.ent.pack(side='left', padx=(10, 0), fill='x', expand=True)
        self.ent.bind('<Return>', lambda e: self.cmd_save())
        btns = tk.Frame(w, bg=P)
        btns.pack(fill='x', padx=14, pady=(10, 0))
        self.b_load = ui.Btn(btns, 'Laden', self.cmd_load, 'Das gewählte Profil übernehmen', bar.app, bg=ui.HONEY, fg='#1b1d23',
                             padx=12, pady=5, font=ui.FONT_B)
        self.b_load.pack(side='left')
        self.b_save = ui.Btn(btns, 'Speichern', self.cmd_save, 'Die aktuellen Einstellungen unter dem Namen speichern', bar.app,
                             padx=12, pady=5)
        self.b_save.pack(side='left', padx=(6, 0))
        self.b_ren = ui.Btn(btns, 'Umbenennen', self.cmd_rename, 'Das gewählte Profil bekommt den Namen aus dem Feld', bar.app,
                            padx=12, pady=5)
        self.b_ren.pack(side='left', padx=(6, 0))
        self.b_del = ui.Btn(btns, 'Löschen', self.cmd_delete, 'Das gewählte Profil löschen', bar.app, padx=12, pady=5)
        self.b_del.pack(side='left', padx=(6, 0))
        foot = tk.Frame(w, bg=P)
        foot.pack(fill='x', padx=14, pady=(12, 12))
        self.err = tk.Label(foot, text='', bg=P, fg='#e05a4a', font=ui.FONT, anchor='w', justify='left', wraplength=ui.px(bar.app, 280))
        self.err.pack(side='left', fill='x', expand=True)
        ui.Btn(foot, 'Schließen', self.close, 'Schließen', bar.app, padx=12, pady=5).pack(side='right')
        # Nutzer: "Ordner öffnen ... somit muss man nicht suchen und kann dann sein profil extern sichern" (auch fuer alle, die
        # mit den deutschen Ordnernamen nichts anfangen koennen)
        self.b_dir = ui.Btn(foot, 'Ordner öffnen', self.cmd_folder,
                            T('Den Ordner mit den Profilen dieses Generators öffnen - zum Sichern oder Weitergeben: %s')
                            % pr.folder(bar.gen, create=False), bar.app, padx=12, pady=5)
        self.b_dir.pack(side='right', padx=(0, 6))
        self.fill(bar.match() or bar.current or pr.STANDARD)
        if bar.match() is None:                                  # eigene Einstellungen: gleich einen freien Namen anbieten
            self.v_name.set(pr.free_name(bar.gen, T('Profil')))
        if bar.error:
            self.err.configure(text=bar.error)
        w.update_idletasks()
        try:
            bx, by = bar.btn.winfo_rootx(), bar.btn.winfo_rooty() + bar.btn.winfo_height() + 6
            ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
            x = min(bx + bar.btn.winfo_width() - ww, w.winfo_screenwidth() - ww - 8)
            y = min(by, w.winfo_screenheight() - wh - 70)
            w.geometry('+%d+%d' % (max(0, x), max(0, y)))
        except tk.TclError:
            pass
        self.ent.focus_set()

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.bar.dialog is self:
            self.bar.dialog = None

    # ---------------------------------------------------------------- Liste
    def fill(self, select=None):
        self.names = list(self.bar.cache)
        self.lb.delete(0, 'end')
        for n in self.names:
            self.lb.insert('end', (n + '   ' + T('(Vorgaben, geschützt)')) if n == pr.STANDARD else n)
        if select is not None:
            real = next((n for n in self.names if n.lower() == str(select).lower()), None)
            if real is not None:
                i = self.names.index(real)
                self.lb.selection_clear(0, 'end')
                self.lb.selection_set(i)
                self.lb.see(i)
        self._picked()

    def selected(self):
        sel = self.lb.curselection()
        return self.names[sel[0]] if sel and sel[0] < len(self.names) else None

    def _picked(self):
        ui = self.ui
        n = self.selected()
        prot = n == pr.STANDARD
        for b in (self.b_ren, self.b_del):                       # Standard: grau (geschuetzt)
            b.configure(fg=ui.MUTED if prot or n is None else ui.FG)
        if n is None:
            self.info.configure(text='')
            return
        if n != pr.STANDARD:
            self.v_name.set(n)
        try:
            d = pr.read(self.bar.gen, n)
            when = str(d.get('saved', ''))
            if len(when) >= 16:                                  # 2026-12-11 02:10:33 -> 11.12.2026 02:10
                when = '%s.%s.%s %s' % (when[8:10], when[5:7], when[0:4], when[11:16])
            txt = (T('Vorgaben des Programms (geschützt), HoneyCAD %s') % d.get('app', '?') if n == pr.STANDARD
                   else T('Gespeichert %s mit HoneyCAD %s') % (when, d.get('app', '?')))
            if n == self.bar.match():
                txt += ' - ' + T('passt zu den aktuellen Einstellungen')
        except pr.ProfileError as ex:
            txt = ex.tr(T)
        self.info.configure(text=txt)

    def _fail(self, ex):
        if isinstance(ex, pr.ProfileError):
            txt = ex.tr(T)
        elif isinstance(ex, OSError):
            txt = T('Die Profil-Datei lässt sich nicht schreiben (%s).') % type(ex).__name__
        else:
            txt = T('Das ging nicht (%s).') % repr(ex)[:120]
        self.err.configure(text=txt)

    # ---------------------------------------------------------------- Knoepfe
    def cmd_folder(self):
        """Ordner dieses Generators im Explorer oeffnen, das gewaehlte Profil darin markiert. -> Ordner oder None"""
        try:
            path = pr.folder(self.bar.gen)                       # legt ihn an, falls er fehlt
            n = self.selected()
            open_folder(path, pr.path_of(self.bar.gen, n) if n is not None else None)
        except Exception as ex:   # noqa - kein Dateimanager, keine Rechte
            self.err.configure(text=T('Der Ordner ließ sich nicht öffnen (%s).') % type(ex).__name__)
            return None
        self.err.configure(text='')
        return path

    def cmd_load(self):
        n = self.selected()
        if n is None:
            self.err.configure(text=T('Bitte zuerst ein Profil in der Liste wählen.'))
            return None
        try:
            self.bar.load(n)
        except Exception as ex:   # noqa - kaputtes Profil, Fehler beim Uebernehmen: im Fenster melden
            self._fail(ex)
            return None
        self.close()
        return n

    def cmd_save(self):
        name = self.v_name.get().strip()
        self.v_name.set(name)
        msg = pr.check_name(name)
        if msg:
            self.err.configure(text=T(msg[0]) % msg[1] if msg[1] else T(msg[0]))
            return None
        have = pr.find(self.bar.gen, name)
        if have is not None and not messagebox.askyesno(T('Profil speichern'),
                                                        T('Das Profil „%s“ gibt es schon. Mit den aktuellen Einstellungen '
                                                          'überschreiben?') % have, parent=self.win):
            return None
        try:
            real = self.bar.save(name)
        except Exception as ex:   # noqa
            self._fail(ex)
            return None
        self.err.configure(text='')
        self.fill(real)
        return real

    def cmd_rename(self):
        old, new = self.selected(), self.v_name.get().strip()
        if old is None:
            self.err.configure(text=T('Bitte zuerst ein Profil in der Liste wählen.'))
            return None
        if old == pr.STANDARD:
            self.err.configure(text=T('„Standard“ sind die Vorgaben des Programms und bleiben geschützt.'))
            return None
        if new == old:
            self.err.configure(text=T('Bitte im Feld „Name“ den neuen Namen eintragen.'))
            return None
        try:
            real = pr.rename(self.bar.gen, old, new)
        except Exception as ex:   # noqa
            self._fail(ex)
            return None
        if self.bar.current == old:
            self.bar.current = real
        self.bar.reload()
        self.err.configure(text='')
        self.fill(real)
        return real

    def cmd_delete(self):
        n = self.selected()
        if n is None:
            self.err.configure(text=T('Bitte zuerst ein Profil in der Liste wählen.'))
            return False
        if n == pr.STANDARD:
            self.err.configure(text=T('„Standard“ sind die Vorgaben des Programms und bleiben geschützt.'))
            return False
        if not messagebox.askyesno(T('Profil löschen'), T('Das Profil „%s“ löschen? Das lässt sich nicht rückgängig machen.') % n,
                                   parent=self.win):
            return False
        try:
            pr.delete(self.bar.gen, n)
        except Exception as ex:   # noqa
            self._fail(ex)
            return False
        if self.bar.current == n:
            self.bar.current = None
        self.bar.reload()
        self.err.configure(text='')
        self.fill(pr.STANDARD)
        return True
