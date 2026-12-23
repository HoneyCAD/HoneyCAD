# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""MCP-Server: Knopf oben rechts (aus / gelb = startet / gruen = laeuft) und Info-Fenster mit den Zugangsdaten (Mixin fuer die App).

Aus ist der Standard. Klick auf den Knopf startet den Server (gelb), sobald er antwortet wird er gruen und das Fenster geht auf:
Adresse, Token, fertige Befehle fuer Claude Code / Claude Desktop / andere Programme, Werkzeug-Liste, Protokoll der KI-Aufrufe."""
import json
import os
import secrets
import sys
import threading
import tkinter as tk
import urllib.request
from tkinter import ttk

from . import i18n
from .mcpserver import McpServer, MainThreadBridge
from .mcptools import McpTools, TOOLS

T = i18n.T
COL_OFF, COL_WAIT, COL_ON, COL_ERR = None, '#f2d04b', '#3fae5a', '#d8584f'


def _aero_knopf(w, lb):
    """Frutiger Aero (seit 0.140.0): Beschriftung, die als Knopf dient, als Glasknopf in ihrer flachen Groesse (aero.pill) -
    heller unter der Maus, neues Bild bei neuem Text („Kopiert ✓“, „Server stoppen“). Immer angemeldet: draw() zeichnet nur im
    Aero-Design (in Hell/Dunkel bleibt die Beschriftung, wie sie war); nach einem Wechsel des Designs zieht der theme_hook des
    Fensters die Bilder sofort nach bzw. nimmt sie weg (zusaetzlich _mcp_win_tick)."""
    from . import aero
    st = {'hot': False}

    def draw():
        try:
            if aero.ACTIVE:
                aero.pill(lb, 'normal', st['hot'])
            elif getattr(lb, '_aero_orig', None) is not None:
                aero.unshow(lb)
        except tk.TclError:
            pass

    def hot(on):
        st['hot'] = on
        draw()
    cfg = lb.configure

    def configure(cnf=None, **kw):
        r = cfg(cnf, **kw)
        if 'text' in kw:
            draw()
        return r
    lb.configure = lb.config = configure
    lb._aero_draw = draw
    lb.bind('<Enter>', lambda e: hot(True), add='+')
    lb.bind('<Leave>', lambda e: hot(False), add='+')
    w.setdefault('aero', []).append(lb)
    draw()


class McpUiMixin:
    # ------------------------------------------------------------------ Zustand
    def _mcp_init(self):
        self.mcp_state = 'off'               # off | starting | on
        self.mcp_server = None
        self.mcp_bridge = None
        self.mcp_tools = None
        self.mcp_win = None
        self._mcp_job = None
        self.b_mcp = None
        self._mcp_err = ''
        self._mcp_check_t0 = 0.0
        self._mcp_test_box = None

    def _mcp_token(self):
        tok = self.settings.get('mcp_token')
        if not tok or len(str(tok)) < 16:
            tok = secrets.token_urlsafe(24)
            self.settings['mcp_token'] = tok
            self._mcp_save()
        return tok

    def _mcp_save(self):
        from .ui import save_settings
        save_settings(self.settings)

    def _mcp_port(self):
        try:
            p = int(self.settings.get('mcp_port', 8765))
        except (TypeError, ValueError):
            p = 8765
        return p if p == 0 or 1024 <= p <= 65535 else 8765

    # ------------------------------------------------------------------ Knopf
    def _mcp_build_button(self, parent, Btn, bg):
        self.b_mcp = Btn(parent, 'MCP', self.cmd_mcp_click,
                         'MCP-Server für KI-Programme (Claude, Cursor ...): Klick = starten und Zugangsdaten anzeigen', self, bg=bg)
        self.b_mcp.pack(side='right', padx=(1, 8), pady=4)
        return self.b_mcp

    def _mcp_btn_update(self):
        b = self.b_mcp
        if b is None:
            return
        st = self.mcp_state
        if st == 'starting':
            b._bg, fg, txt = COL_WAIT, '#1b1d23', 'MCP …'
        elif st == 'on':
            b._bg, fg, txt = COL_ON, '#ffffff', 'MCP ●'
        elif st == 'error':
            b._bg, fg, txt = COL_ERR, '#ffffff', 'MCP !'
        else:
            b._bg, fg, txt = b._bg0, None, 'MCP'
        try:
            from . import ui as _u
            b.configure(bg=b._bg, fg=fg or _u.FG, text=txt)
        except Exception:   # noqa
            pass

    def cmd_mcp_click(self):
        if self.mcp_state in ('off', 'error'):
            self.mcp_start()
        else:
            self.mcp_show_window()

    # ------------------------------------------------------------------ Start / Stopp
    def mcp_start(self):
        if self.mcp_state in ('starting', 'on'):
            return
        self._mcp_err = ''
        self.mcp_state = 'starting'
        self._mcp_btn_update()
        self.update_idletasks()
        try:
            self.mcp_tools = McpTools(self)
            self.mcp_tools.readonly = bool(self.settings.get('mcp_readonly', False))
            self.mcp_bridge = MainThreadBridge(self)
            self.mcp_bridge.start()
            self.mcp_server = McpServer(self.mcp_bridge, self.mcp_tools, self._mcp_port(), self._mcp_token(),
                                        bool(self.settings.get('mcp_token_required', True)))
            self.mcp_server.start()
        except Exception as ex:   # noqa
            self._mcp_err = 'Server konnte nicht starten: %s' % ex
            self._mcp_cleanup()
            self.mcp_state = 'error'
            self._mcp_btn_update()
            self.hint(self._mcp_err)
            self.mcp_show_window()
            return
        self.hint('MCP-Server startet ...')
        self._mcp_check_t0 = __import__('time').time()
        self._mcp_test_box = {}
        threading.Thread(target=self._mcp_selftest, args=(self.mcp_server.url, self._mcp_token(),
                                                          bool(self.settings.get('mcp_token_required', True)),
                                                          self._mcp_test_box), daemon=True).start()
        self._mcp_job = self.after(80, self._mcp_check)

    @staticmethod
    def _mcp_selftest(url, token, need_token, box):
        """Fragt den eigenen Server per HTTP (initialize): erst wenn er wirklich antwortet, wird der Knopf gruen."""
        try:
            req = urllib.request.Request(url, data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                                               'params': {'protocolVersion': '2025-06-18', 'capabilities': {},
                                                                          'clientInfo': {'name': 'selftest', 'version': '1'}}}).encode(),
                                         headers={'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                                                  **({'Authorization': 'Bearer ' + token} if need_token else {})})
            with urllib.request.urlopen(req, timeout=4) as r:
                box['ok'] = json.loads(r.read().decode('utf-8')).get('result', {}).get('serverInfo', {}).get('name') == 'honeycad'
        except Exception as ex:   # noqa
            box['err'] = str(ex)
            box['ok'] = False

    def _mcp_check(self):
        self._mcp_job = None
        box = self._mcp_test_box or {}
        if self.mcp_state != 'starting':
            return
        if 'ok' in box:
            if box['ok']:
                self.mcp_state = 'on'
                self._mcp_btn_update()
                self.hint('MCP-Server läuft: %s' % self.mcp_server.url)
                self.mcp_show_window()
            else:
                self._mcp_err = 'Selbsttest fehlgeschlagen: %s' % box.get('err', '?')
                self._mcp_cleanup()
                self.mcp_state = 'error'
                self._mcp_btn_update()
                self.hint(self._mcp_err)
                self.mcp_show_window()
            return
        if __import__('time').time() - self._mcp_check_t0 > 8:
            self._mcp_err = 'Der Server antwortet nicht (Zeitüberschreitung)'
            self._mcp_cleanup()
            self.mcp_state = 'error'
            self._mcp_btn_update()
            self.mcp_show_window()
            return
        self._mcp_job = self.after(80, self._mcp_check)

    def _mcp_cleanup(self):
        if self._mcp_job is not None:
            try:
                self.after_cancel(self._mcp_job)
            except Exception:   # noqa
                pass
            self._mcp_job = None
        if self.mcp_server is not None:
            self.mcp_server.stop()
        if self.mcp_bridge is not None:
            self.mcp_bridge.stop()
        self.mcp_server = self.mcp_bridge = None

    def mcp_stop(self):
        if self.mcp_state == 'off':
            return
        self._mcp_cleanup()
        self.mcp_state = 'off'
        self._mcp_btn_update()
        self.hint('MCP-Server gestoppt')
        self._mcp_win_refresh()

    # ------------------------------------------------------------------ Fenster
    def _mcp_snippets(self):
        srv = self.mcp_server
        url = srv.url if srv else 'http://127.0.0.1:%d/mcp' % (self._mcp_port() or 8765)
        need = bool(self.settings.get('mcp_token_required', True))
        tok = self._mcp_token()
        hdr = ' --header "Authorization: Bearer %s"' % tok if need else ''
        py = 'python' if getattr(sys, 'frozen', False) else sys.executable
        from .ui import APP_DIR
        bridge = os.path.join(APP_DIR, 'honeycad_mcp_bridge.py')
        args = [bridge, '--url', url] + (['--token', tok] if need else [])
        desktop = json.dumps({'mcpServers': {'honeycad': {'command': py, 'args': args}}}, indent=2, ensure_ascii=False)
        generic = {'url': url}
        if need:
            generic['headers'] = {'Authorization': 'Bearer ' + tok}
        return {'url': url, 'token': tok,
                'code': 'claude mcp add --transport http honeycad %s%s' % (url, hdr),
                'desktop': desktop,
                'generic': json.dumps({'mcpServers': {'honeycad': generic}}, indent=2, ensure_ascii=False),
                'curl': ('curl -s %s -H "Content-Type: application/json" -H "Accept: application/json"%s '
                         '-d "{\\"jsonrpc\\":\\"2.0\\",\\"id\\":1,\\"method\\":\\"tools/list\\"}"') % (
                             url, ' -H "Authorization: Bearer %s"' % tok if need else '')}

    def mcp_show_window(self):
        if self.mcp_win is not None:
            try:
                self.mcp_win.deiconify()
                self.mcp_win.lift()
                self._mcp_win_refresh()
                return
            except Exception:   # noqa
                self.mcp_win = None
        from . import ui as _u
        P, F, M, P2, P3, HONEY = _u.PANEL, _u.FG, _u.MUTED, _u.PANEL2, _u.PANEL3, _u.HONEY
        win = tk.Toplevel(self)
        self.mcp_win = win
        win.title(T('MCP-Server – HoneyCAD'))
        win.configure(bg=P)
        win.geometry('820x620')
        win.minsize(640, 480)
        win.transient(self)
        w = {}
        self._mcp_w = w
        top = tk.Frame(win, bg=P)
        top.pack(fill='x', padx=14, pady=(12, 4))
        w['dot'] = tk.Label(top, text='●', bg=P, font=('Segoe UI', 16))
        w['dot'].pack(side='left')
        w['status'] = tk.Label(top, text='', bg=P, fg=F, font=('Segoe UI', 11, 'bold'))
        w['status'].pack(side='left', padx=6)
        w['toggle'] = tk.Label(top, text='', bg=P2, fg=F, padx=12, pady=5, cursor='hand2', font=_u.FONT_B)
        w['toggle'].pack(side='right')
        w['toggle'].bind('<Button-1>', lambda e: self._mcp_toggle_click())
        _aero_knopf(w, w['toggle'])
        w['err'] = tk.Label(win, text='', bg=P, fg=COL_ERR, anchor='w', justify='left', wraplength=_u.px(self, 720), font=_u.FONT)
        w['err'].pack(fill='x', padx=14)
        tk.Label(win, text=T('KI-Programme können sich hier verbinden und Modelle lesen, bauen und ändern. '
                             'Der Server läuft nur lokal auf diesem Rechner (127.0.0.1).'), bg=P, fg=M, anchor='w', justify='left',
                 wraplength=_u.px(self, 780), font=_u.FONT).pack(fill='x', padx=14, pady=(0, 6))

        def field(label, key, show=None, copy=True):
            row = tk.Frame(win, bg=P)
            row.pack(fill='x', padx=14, pady=2)
            tk.Label(row, text=label, bg=P, fg=M, width=11, anchor='w', font=_u.FONT).pack(side='left')
            e = tk.Entry(row, bg=P2, fg=F, relief='flat', font=('Consolas', 10), readonlybackground=P2, insertbackground=F)
            e.pack(side='left', fill='x', expand=True, ipady=3)
            w[key] = e
            if copy:
                b = tk.Label(row, text=T('Kopieren'), bg=P3, fg=F, padx=10, pady=3, cursor='hand2', font=_u.FONT)
                b.pack(side='left', padx=(6, 0))
                b.bind('<Button-1>', lambda ev, k=key: self._mcp_copy(w[k].get(), ev.widget))
                _aero_knopf(w, b)
            return row
        field(T('Adresse'), 'url')
        r = field(T('Token'), 'token')
        nb_ = tk.Label(r, text=T('Neu'), bg=P3, fg=F, padx=10, pady=3, cursor='hand2', font=_u.FONT)
        nb_.pack(side='left', padx=(6, 0))
        nb_.bind('<Button-1>', lambda ev: self._mcp_new_token())
        _aero_knopf(w, nb_)
        opt = tk.Frame(win, bg=P)
        opt.pack(fill='x', padx=14, pady=(4, 2))
        w['tok_var'] = tk.BooleanVar(value=bool(self.settings.get('mcp_token_required', True)))
        w['ro_var'] = tk.BooleanVar(value=bool(self.settings.get('mcp_readonly', False)))
        for text, var, cmd in ((T('Token verlangen (empfohlen)'), w['tok_var'], self._mcp_opt_token),
                               (T('Nur lesen (KI darf nichts ändern)'), w['ro_var'], self._mcp_opt_ro)):
            tk.Checkbutton(opt, text=text, variable=var, command=cmd, bg=P, fg=F, selectcolor=P2, activebackground=P,
                           activeforeground=F, font=_u.FONT).pack(side='left', padx=(0, 16))
        opt2 = tk.Frame(win, bg=P)
        opt2.pack(fill='x', padx=14, pady=(0, 2))
        tk.Label(opt2, text=T('Port:'), bg=P, fg=M, font=_u.FONT).pack(side='left')
        w['port'] = tk.Entry(opt2, width=6, bg=P2, fg=F, relief='flat', insertbackground=F, font=_u.FONT)
        w['port'].pack(side='left', padx=4, ipady=2)
        w['port'].insert(0, str(self._mcp_port()))
        w['port'].bind('<Return>', lambda e: self._mcp_opt_port())
        w['port'].bind('<FocusOut>', lambda e: self._mcp_opt_port())
        tk.Label(opt2, text=T('(gilt ab dem nächsten Start; 0 = automatisch)'), bg=P, fg=M, font=_u.FONT).pack(side='left')

        try:
            ttk.Style(win).configure('TNotebook.Tab', padding=(12, 4))
        except Exception:   # noqa
            pass
        nb = ttk.Notebook(win)
        nb.pack(fill='both', expand=True, padx=14, pady=(8, 4))

        def tab(title, key, intro):
            f = tk.Frame(nb, bg=P)
            nb.add(f, text=title)
            tk.Label(f, text=intro, bg=P, fg=M, anchor='w', justify='left', wraplength=_u.px(self, 700), font=_u.FONT).pack(fill='x', padx=6, pady=(6, 2))
            t = tk.Text(f, height=8, bg=P2, fg=F, relief='flat', font=('Consolas', 9), wrap='word', insertbackground=F)
            t.pack(fill='both', expand=True, padx=6, pady=2)
            b = tk.Label(f, text=T('Kopieren'), bg=P3, fg=F, padx=10, pady=3, cursor='hand2', font=_u.FONT)
            b.pack(anchor='e', padx=6, pady=(2, 6))
            b.bind('<Button-1>', lambda ev, k=key: self._mcp_copy(w[k].get('1.0', 'end').strip(), ev.widget))
            _aero_knopf(w, b)
            w[key] = t
        tab('Claude Code', 'code', T('Diesen Befehl in einem Terminal ausführen (einmalig):'))
        tab('Claude Desktop', 'desktop', T('In die Datei claude_desktop_config.json eintragen (Einstellungen > Entwickler > Konfiguration '
                                           'bearbeiten). Die kleine Brücke honeycad_mcp_bridge.py liegt im HoneyCAD-Ordner:'))
        tab(T('Andere'), 'generic', T('Für Programme mit HTTP-MCP-Unterstützung (z. B. Cursor, VS Code): Adresse + Header'))
        tab('curl', 'curl', T('Schneller Test in einer Konsole:'))
        f = tk.Frame(nb, bg=P)
        nb.add(f, text=T('Werkzeuge'))
        t = tk.Text(f, bg=P2, fg=F, relief='flat', font=_u.FONT, wrap='word')
        t.pack(fill='both', expand=True, padx=6, pady=6)
        for tl in TOOLS:
            t.insert('end', '%s%s\n' % (tl['name'], '' if tl['write'] else '  (nur lesen)'), 'b')
            t.insert('end', '   ' + tl['description'] + '\n')
        t.tag_configure('b', font=_u.FONT_B, foreground=HONEY if _u.THEME_NAME == 'dark' else _u.ACCTXT)
        t.configure(state='disabled')
        f = tk.Frame(nb, bg=P)
        nb.add(f, text=T('Protokoll'))
        t = tk.Text(f, bg=P2, fg=F, relief='flat', font=('Consolas', 9), wrap='none')
        t.pack(fill='both', expand=True, padx=6, pady=6)
        w['log'] = t
        win.protocol('WM_DELETE_WINDOW', self._mcp_win_close)
        self._mcp_win_refresh()
        self._mcp_win_tick()
        from .hollowmode import theme_follow                     # Designwechsel bei offenem Fenster: Glasknoepfe sofort
        theme_follow(self, w['log'], lambda: [b._aero_draw() for b in w.get('aero', ())])
        _u.fit_window(win, 820, 620)                              # 0.161.1: der Inhalt passt ganz hinein (vorher unten abgeschnitten)

    def _mcp_win_close(self):
        w = self.mcp_win
        self.mcp_win = None
        if w is not None:
            try:
                w.destroy()
            except Exception:   # noqa
                pass

    def _mcp_toggle_click(self):
        if self.mcp_state in ('on', 'starting'):
            self.mcp_stop()
        else:
            self.mcp_start()

    def _mcp_copy(self, text, widget=None):
        self.clipboard_clear()
        self.clipboard_append(text)
        if widget is not None:
            old = widget.cget('text')
            widget.configure(text=T('Kopiert ✓'))
            self.after(900, lambda: widget.winfo_exists() and widget.configure(text=old))

    def _mcp_new_token(self):
        self.settings['mcp_token'] = secrets.token_urlsafe(24)
        self._mcp_save()
        if self.mcp_server is not None:
            self.mcp_server.token = self.settings['mcp_token']
        self._mcp_win_refresh()
        self.hint('Neues Token erzeugt - die Befehle im Fenster enthalten es schon (alte Verbindungen müssen aktualisiert werden)')

    def _mcp_opt_token(self):
        v = bool(self._mcp_w['tok_var'].get())
        self.settings['mcp_token_required'] = v
        self._mcp_save()
        if self.mcp_server is not None:
            self.mcp_server.token_required = v
        self._mcp_win_refresh()

    def _mcp_opt_ro(self):
        v = bool(self._mcp_w['ro_var'].get())
        self.settings['mcp_readonly'] = v
        self._mcp_save()
        if self.mcp_tools is not None:
            self.mcp_tools.readonly = v
        self.hint('MCP: Nur-Lesen-Modus an' if v else 'MCP: KI darf wieder ändern')

    def _mcp_opt_port(self):
        try:
            p = int(self._mcp_w['port'].get())
        except (ValueError, KeyError):
            return
        if p == 0 or 1024 <= p <= 65535:
            if p != self.settings.get('mcp_port'):
                self.settings['mcp_port'] = p
                self._mcp_save()

    def _mcp_win_refresh(self):
        win = self.mcp_win
        if win is None:
            return
        try:
            if not win.winfo_exists():
                self.mcp_win = None
                return
        except Exception:   # noqa
            self.mcp_win = None
            return
        w = self._mcp_w
        st = self.mcp_state
        txt, col = {'off': (T('Server ist aus'), '#8a8f9c'), 'starting': (T('Server startet ...'), COL_WAIT),
                    'on': (T('Server läuft'), COL_ON), 'error': (T('Fehler'), COL_ERR)}[st]
        w['dot'].configure(fg=col)
        w['status'].configure(text=txt)
        w['toggle'].configure(text=T('Server stoppen') if st in ('on', 'starting') else T('Server starten'))
        w['err'].configure(text=self._mcp_err if st == 'error' else '')
        sn = self._mcp_snippets()
        for key, val in (('url', sn['url']), ('token', sn['token'])):
            e = w[key]
            e.configure(state='normal')
            e.delete(0, 'end')
            e.insert(0, val)
            e.configure(state='readonly')
        for key in ('code', 'desktop', 'generic', 'curl'):
            t = w[key]
            t.configure(state='normal')
            t.delete('1.0', 'end')
            t.insert('1.0', sn[key])
        w['tok_var'].set(bool(self.settings.get('mcp_token_required', True)))

    def _mcp_win_tick(self):
        win = self.mcp_win
        if win is None:
            return
        try:
            if not win.winfo_exists():
                self.mcp_win = None
                return
            for b in self._mcp_w.get('aero', ()):                # Aero: Glasknoepfe (auch nach einem Wechsel des Designs passend)
                b._aero_draw()
            t = self._mcp_w['log']
            srv = self.mcp_server
            lines = []
            if srv is not None:
                for (ts, name, ok, short, dt) in srv.log[-80:]:
                    lines.append('%s  %-18s %s  %5.2fs  %s' % (__import__('time').strftime('%H:%M:%S', __import__('time').localtime(ts)),
                                                              name, 'OK ' if ok else 'ERR', dt, short))
            body = '\n'.join(lines) if lines else T('(noch keine Aufrufe)')
            if t.get('1.0', 'end').strip() != body.strip():
                t.configure(state='normal')
                t.delete('1.0', 'end')
                t.insert('1.0', body)
                t.see('end')
                t.configure(state='disabled')
        except Exception:   # noqa
            pass
        self.after(700, self._mcp_win_tick)
