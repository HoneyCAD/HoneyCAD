# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Update" (seit 0.170.0): Knopf "Update …" im Startmenü unter "Über HoneyCAD" und Optionen > "Update …".

Fragt GitHub nach der neuesten veröffentlichten Version, zeigt was neu ist, lädt sie mit Fortschritt, prüft und entpackt sie. Erst
nach einem weiteren Klick schließt sich HoneyCAD, tauscht die Programmdateien und startet neu. "Aus Datei …" nimmt wie bisher ein
RAR/ZIP-Archiv. Von selbst fragt HoneyCAD höchstens beim Start, ob es eine neuere
Version gibt (hc/updatehinweis.py, abschaltbar); geladen wird nur nach einem Klick. Rechnung und Dateien: hc/updater.py.

"Dateien prüfen" (seit 0.175.0) vergleicht die Programmdateien mit GitHub und holt fehlende oder beschädigte neu (hc_reparatur.py). Gibt
es schon eine neuere Version, wird nicht geflickt, sondern aktualisiert: Alt und Neu mischen sich nie (Nutzer)."""
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser

import hc_reparatur as rep

from . import i18n, updater as up
from .i18n import T
from .version import VERSION

BREITE, NOTIZ_ZEILEN = 540, 12
ERR = '#e05a4a'


def _mb(n):
    return '%d' % round(n / 1e6)


def _mb1(n):
    """kleine Mengen genauer: 0,1 MB statt 0 MB"""
    s = _mb(n) if n >= 9.5e6 else ('%.1f' % max(0.1, n / 1e6))
    return s if i18n.LANG == 'en' else s.replace('.', ',')


def _date(d):
    p = d.split('-')
    return '%s.%s.%s' % (p[2], p[1], p[0]) if len(p) == 3 else d


class UpdateWin:
    """Zustände: suche -> neu | aktuell | fehler;  neu -> laden -> entpacken -> bereit
    Dateien prüfen: pruefen -> heil | kaputt | fehler;  kaputt -> holen -> repariert, bei neuerer Version kaputt -> laden"""

    def __init__(self, app):
        from . import ui as U
        self.app, self.U = app, U
        self.info, self.root, self.state = None, None, ''
        self.stop, self._job, self._thr = None, None, None
        f = self.f = U.ui_factor(app)
        self.frozen = getattr(sys, 'frozen', False)
        w = self.win = tk.Toplevel(app)
        w.title('HoneyCAD-Update')
        w.configure(bg=U.PANEL)
        w.transient(app)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda _e: self.close())
        wrap = int(BREITE * f)
        body = self.body = tk.Frame(w, bg=U.PANEL)
        body.pack(fill='both', expand=True, padx=18, pady=(16, 6))
        self.breite = tk.Frame(body, bg=U.PANEL, width=wrap, height=1)          # gleich breit in jedem Zustand
        self.breite.pack()
        self.head = tk.Label(body, text='', bg=U.PANEL, fg=U.FG, font=('Segoe UI', 13, 'bold'), justify='left', wraplength=wrap)
        self.head.pack(anchor='w')
        self.sub = tk.Label(body, text='', bg=U.PANEL, fg=U.MUTED, font=U.FONT, justify='left', wraplength=wrap)
        self.sub.pack(anchor='w', pady=(4, 0))
        self.nf = tk.Frame(body, bg=U.PANEL2, highlightthickness=1, highlightbackground=U.LINE)
        self.notes = tk.Text(self.nf, width=10, height=NOTIZ_ZEILEN, bg=U.PANEL2, fg=U.FG, font=U.FONT, wrap='word', bd=0,
                             highlightthickness=0, padx=10, pady=8, cursor='arrow')
        from .hollowmode import aero_sb
        self.sb = aero_sb(self.nf, [(self.notes, 'y')], orient='vertical', command=self.notes.yview)
        self.notes.pack(side='left', fill='both', expand=True)
        self.bar = tk.Canvas(body, width=wrap, height=int(16 * f), bg=U.PANEL3, highlightthickness=1, highlightbackground=U.LINE)
        self.fill = self.bar.create_rectangle(0, 0, 0, int(16 * f) + 2, fill=U.HONEY, width=0)
        self.msg = tk.Label(body, text='', bg=U.PANEL, fg=U.FG, font=U.FONT, justify='left', wraplength=wrap)
        self.foot = tk.Frame(w, bg=U.PANEL)
        self.foot.pack(side='bottom', fill='x', padx=18, pady=(8, 14))
        self.btn = {}
        self.search()
        U.place_on_screen(w, app, 120, 90)
        w.focus_set()

    # ---------------------------------------------------------------- Anzeige
    def _show(self, state, head, sub='', msg='', notes=None, bar=None, buttons=(), err=False):
        """Zustand zeigen. buttons: (Schlüssel, Text, Befehl, Hinweis, honig) von rechts nach links; "Aus Datei …" links kommt dazu,
        solange nichts läuft."""
        U = self.U
        self.state = state
        self.head.configure(text=head)
        self.sub.configure(text=sub)
        for x in (self.nf, self.bar, self.msg):
            x.pack_forget()
        if notes:
            self.notes.configure(state='normal', height=max(4, min(NOTIZ_ZEILEN, notes.count('\n') + len(notes) // 80 + 1)))
            self.notes.delete('1.0', 'end')
            self.notes.insert('1.0', notes)
            self.notes.configure(state='disabled')
            self.nf.pack(fill='x', pady=(10, 0))
            self.sb.pack_forget()
            self.win.update_idletasks()
            if self.notes.yview()[1] < 1.0:                      # Bildlaufleiste nur, wenn nicht alles hineinpasst
                self.sb.pack(side='right', fill='y', before=self.notes)
        if bar is not None:
            self.bar.pack(anchor='w', pady=(12, 0))
            self._bar(bar)
        if msg:
            self.msg.configure(text=msg, fg=ERR if err else U.FG)
            self.msg.pack(anchor='w', pady=(10, 0))
        for c in self.foot.winfo_children():
            c.destroy()
        self.btn = {}
        for key, text, cmd, hint, honig in buttons:
            kw = dict(bg=U.HONEY, fg='#1b1d23', font=('Segoe UI', 10, 'bold'), padx=14, pady=6) if honig else dict(padx=12, pady=6)
            b = self.btn[key] = U.Btn(self.foot, text, cmd, hint, self.app, **kw)
            b.pack(side='right', padx=(8, 0))
        if state in ('neu', 'aktuell', 'fehler', 'heil'):
            b = self.btn['datei'] = U.Btn(self.foot, 'Aus Datei …', self.from_file, 'Neue Version aus einem RAR/ZIP-Archiv einspielen', self.app, padx=12, pady=6)
            b.pack(side='left')
            if self.frozen and state in ('aktuell', 'fehler'):       # bei „neu“ unnötig: das Update ersetzt ohnehin alle Dateien
                b = self.btn['pruef'] = U.Btn(self.foot, 'Dateien prüfen', self.check, 'Fehlt eine Programmdatei oder ist sie beschädigt? HoneyCAD vergleicht sich mit GitHub und holt sie neu', self.app, padx=12, pady=6)
                b.pack(side='left', padx=(8, 0))

    def _bar(self, a):
        w = int(self.bar.cget('width')) + 2
        self.bar.coords(self.fill, 0, 0, int(w * max(0.0, min(1.0, a))), int(self.bar.cget('height')) + 2)

    def _close_btn(self, text='Schließen'):
        return ('zu', text, self.close, '', False)

    def _installed(self):
        return T('Installiert: Version %s') % VERSION

    # ---------------------------------------------------------------- Arbeit im Hintergrund
    def _run(self, fn, done):
        """fn(stop, melden) im Faden; Ergebnis bzw. Fehler kommt im Fenster an: done(Ergebnis, Fehler)"""
        stop, q, prev = threading.Event(), queue.Queue(), self._thr
        self.stop = stop

        def go():
            try:
                if prev is not None:
                    prev.join(120)                               # erst muss der abgebrochene Vorgänger _update_tmp aufgeräumt haben
                q.put(('fertig', fn(stop.is_set, lambda *a: q.put(('stand', a))), None))
            except (up.Abgebrochen, rep.Abgebrochen):
                q.put(('fertig', None, None))
            except Exception as ex:   # noqa - Meldung ins Fenster statt in die Konsole
                q.put(('fertig', None, ex))
        self._thr = threading.Thread(target=go, daemon=True, name='hc-update')
        self._thr.start()

        def poll():
            self._job = None
            stand = None
            try:
                while True:
                    m = q.get_nowait()
                    if m[0] == 'fertig':
                        if not stop.is_set():
                            done(m[1], m[2])
                        return
                    stand = m[1]
            except queue.Empty:
                pass
            if stand is not None and not stop.is_set():
                self._stand(*stand)
            self._job = self.win.after(80, poll)
        self._job = self.win.after(30, poll)

    def _stand(self, was, a, b=0):
        if was == 'laden':
            self._bar(a / float(b or 1))
            self.msg.configure(text=T('%s von %s MB geladen') % (_mb(a), _mb(b)))
        elif was == 'pruefen':
            self._bar(a)
        else:
            if self.state != 'entpacken':
                self._show('entpacken', T('Version %s wird vorbereitet') % self.info['version'], self._installed(), T('Prüfsumme stimmt. Die Dateien werden entpackt …'),
                           bar=0.0, buttons=[('ab', 'Abbrechen', self.cancel, '', False)])
            self._bar(a)

    # ---------------------------------------------------------------- Dateien prüfen und reparieren
    def check(self):
        self._show('pruefen', T('Programmdateien werden geprüft …'), self._installed(), T('HoneyCAD vergleicht jede Datei mit der Fassung auf GitHub.'), bar=0.0,
                   buttons=[('ab', 'Abbrechen', self._check_cancel, '', False)])
        rep.ENGLISCH = i18n.LANG == 'en'

        def go(stop, melden):
            up.cleanup()
            p = rep.Pruefung(up.APP_DIR, VERSION, lambda a: melden('pruefen', a), stop)
            neu = None
            if p.bereiche:                                       # etwas kaputt: gibt es schon eine neuere Version?
                neu = up.latest()
                if up.vkey(neu['version']) <= up.vkey(VERSION):
                    neu = None
            return p, neu
        self._run(go, self._checked)

    def _check_cancel(self):
        self._halt()
        self.search()

    def _checked(self, r, ex):
        if ex is not None:
            return self._fail(ex, 'Nach einer neuen Version suchen')
        self.pruef, neu = r
        p = self.pruef
        if not p.bereiche:
            self._show('heil', T('Alles in Ordnung'), self._installed(), T('Alle %d Programmdateien sind da und unbeschädigt.') % p.anzahl, buttons=[self._close_btn()])
            return
        n = len(p.fehlt) + len(p.kaputt)
        liste = '\n'.join(['%s   –   %s' % (x, T('fehlt')) for x in p.fehlt] + ['%s   –   %s' % (x, T('verändert oder beschädigt')) for x in p.kaputt])
        kopf = T('Eine Datei fehlt oder ist beschädigt') if n == 1 else T('%d Dateien fehlen oder sind beschädigt') % n
        if neu is not None:                                      # nie Alt und Neu mischen (Nutzer): dann gleich das ganze Update
            self.info = neu
            geht = neu['url'] and neu['sha']
            self._show('kaputt', kopf, self._installed(), T('Es gibt schon Version %s. HoneyCAD spielt sie vollständig ein, damit alle Dateien zusammenpassen. Projekte, Einstellungen, eigene Profile und Add-ons bleiben erhalten.')
                       % neu['version'], notes=liste, buttons=[('laden', T('Update laden (%s MB)') % _mb(neu['size']), self.load, 'Die neue Version von GitHub laden, prüfen und entpacken - eingespielt wird sie erst danach', True)
                                                               if geht else ('seite', 'Seite auf GitHub öffnen', self.page, 'Die neue Version im Browser ansehen und dort herunterladen', True), self._close_btn('Später')])
            return
        self._show('kaputt', kopf, self._installed(), T('HoneyCAD holt nur diese Dateien neu von GitHub (%s MB). Eigene Änderungen daran gehen verloren, Projekte und Einstellungen bleiben, wie sie sind.')
                   % _mb1(p.noetig), notes=liste, buttons=[('rep', 'Reparieren', self.repair, 'Fehlende und beschädigte Dateien neu holen', True), self._close_btn('Später')])

    def repair(self):
        p = self.pruef
        self._show('holen', T('Dateien werden geholt …'), self._installed(), ' ', bar=0.0, buttons=[('ab', 'Abbrechen', self._check_cancel, '', False)])

        def go(stop, melden):
            p.stop = p.fern.stop = stop
            up.check_folder(p.noetig)
            p.holen(up.TMP, lambda a, b: melden('laden', a, b))
            return p.einsetzen(up.TMP)
        self._run(go, self._repaired)

    def _repaired(self, zu, ex):
        if ex is not None:
            return self._fail(ex, 'Nach einer neuen Version suchen')
        self.offen = zu
        n = len(self.pruef.fehlt) + len(self.pruef.kaputt)
        self._show('repariert', T('Repariert'), self._installed(), (T('Eine Datei ist wieder in Ordnung.') if n == 1 else T('%d Dateien sind wieder in Ordnung.') % n) + ' '
                   + (T('Nach einem Neustart benutzt HoneyCAD sie. Ungespeichertes geht dabei nicht verloren.') if not zu else
                      T('Ein Teil davon wird gerade benutzt und kommt erst mit „Jetzt neu starten“ an seinen Platz. Ungespeichertes geht dabei nicht verloren.')),
                   buttons=[('start', '✓  Jetzt neu starten', self.restart, 'HoneyCAD schließen und gleich wieder öffnen', True), self._close_btn('Später')])

    def restart(self):
        def start():
            try:
                rep.neustart(up.APP_DIR, up.TMP, self.offen)
                return True
            except Exception as ex:   # noqa
                self._fail(ex, 'Nach einer neuen Version suchen')
                return False
        self.app.on_quit(start)

    # ---------------------------------------------------------------- Schritte
    def search(self):
        self._show('suche', T('Suche nach einer neuen Version …'), self._installed(), buttons=[self._close_btn()])

        def go(stop, melden):
            up.cleanup()                                         # Rest eines Downloads, bei dem HoneyCAD beendet wurde
            return up.latest()
        self._run(go, self._found)

    def _found(self, info, ex):
        if ex is not None:
            return self._fail(ex, 'Nach einer neuen Version suchen')
        self.info = info
        if up.vkey(info['version']) <= up.vkey(VERSION):
            self._show('aktuell', T('HoneyCAD ist auf dem neuesten Stand'), self._installed(), buttons=[self._close_btn()])
            return
        sub = self._installed() + '\n' + T('Neu: Version %s vom %s') % (info['version'], _date(info['date']))
        if info['size']:
            sub += '   ·   %s MB' % _mb(info['size'])
        if self.frozen and info['url'] and info['sha']:
            b = ('laden', 'Herunterladen', self.load, 'Die neue Version von GitHub laden, prüfen und entpacken - eingespielt wird sie erst danach', True)
            msg = T('Projekte, Einstellungen, eigene Profile und Add-ons bleiben erhalten.') + ' ' + T('Fehlende oder beschädigte Programmdateien sind danach auch wieder in Ordnung.')
        else:
            b = ('seite', 'Seite auf GitHub öffnen', self.page, 'Die neue Version im Browser ansehen und dort herunterladen', True)
            msg = (T('Diese Fassung läuft aus dem Quellcode. Auf GitHub gibt es das fertige Programm, deshalb lässt sie sich nicht von selbst ersetzen.')
                   if not self.frozen else T('Zu dieser Version fehlt auf GitHub das Programm-ZIP oder seine Prüfsumme.'))
        self._show('neu', T('Version %s ist da') % info['version'], sub, msg, notes=info['notes'], buttons=[b, self._close_btn('Später')])

    def _fail(self, ex, head):
        up.cleanup()
        text = str(ex) if isinstance(ex, RuntimeError) else T('Das Update ging nicht: %s') % (repr(ex)[:160])
        keine = getattr(ex, 'art', '') == 'keine'
        self._show('fehler', T('Noch keine Version auf GitHub') if keine else T('Das hat nicht geklappt'), self._installed(), text,
                   buttons=[self._close_btn(), ('neu', 'Noch einmal', self.search, head, False)], err=not keine)

    def page(self):
        webbrowser.open(self.info['page'] if self.info else up.PAGE)

    def load(self):
        info = self.info
        self._show('laden', T('Version %s wird heruntergeladen') % info['version'], self._installed(), T('%s von %s MB geladen') % ('0', _mb(info['size'])),
                   bar=0.0, buttons=[('ab', 'Abbrechen', self.cancel, '', False)])

        def go(stop, melden):
            p = up.download(info, lambda n: melden('laden', n, info['size']), stop)
            melden('entpacken', 0.0)
            root, ver, kind = up.prepare(p, lambda a: melden('entpacken', a), stop)
            if kind != 'exe' or ver != info['version']:
                raise up.UpdateError('datei', T('Das Archiv auf GitHub enthält nicht die angekündigte Version.'))
            return root
        self._run(go, self._loaded)

    def _loaded(self, root, ex):
        if ex is not None:
            return self._fail(ex, 'Nach einer neuen Version suchen')
        self.root = root
        self._show('bereit', T('Version %s liegt bereit') % self.info['version'], self._installed(),
                   T('HoneyCAD schließt sich jetzt kurz, tauscht die Programmdateien und startet neu. Ungespeichertes geht dabei nicht verloren.'),
                   buttons=[('ein', '✓  Jetzt einspielen', self.install, 'HoneyCAD schließen, Update einspielen und neu starten', True), self._close_btn('Später')])

    def install(self):
        def start():
            try:
                up.start_exe_update(self.root)
                return True
            except Exception as ex:   # noqa
                self._fail(ex, 'Nach einer neuen Version suchen')
                return False
        self.app.on_quit(start)                                  # sichert das Projekt oder fragt; bei „Abbrechen“ bleibt alles offen

    def cancel(self):
        """Laden/Entpacken abbrechen und zurück zur gefundenen Version"""
        self._halt()
        self._found(self.info, None)

    def from_file(self):
        self.close()
        self.app.cmd_update_file()

    def _halt(self):
        if self.stop is not None:
            self.stop.set()                                      # der Faden räumt _update_tmp selbst auf
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None

    def close(self):
        self._halt()
        if self.state in ('bereit', 'repariert'):
            threading.Thread(target=up.cleanup, daemon=True).start()     # 570 MB löschen: nicht im Fenster darauf warten
        self.win.destroy()
        self.app._update_win = None
