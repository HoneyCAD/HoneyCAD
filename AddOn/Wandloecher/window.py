# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Wandloecher - Fenster (Tk).

Links: Muster (Knopf mit Bild, klappt die Mustertafel mit allen Mustern auf) und aufklappbare Abschnitte Masse / Anordnung /
Rand / Flaechen / Tiefe / Druckpruefung. Rechts: grosse Vorschau mit Ansichten (Schraeg, Vorne, Seite, Oben, X-Ray), Zoom und
Verschieben; Flaechen anklicken (sie leuchten auf) oder einen Bereich zeichnen - direkt in der Vorschau.
Die Vorschau rechnet auf dem jetzigen Netz des Objekts (ohne Toleranz; alte Wandloecher x_wl: auf dem Netz davor).
"Uebernehmen" rechnet die Loecher seit 0.139.1 FEST ein (api.set_mesh, mit Rueckgaengig): das Objekt wird ein Netz, beim
Strecken werden die Loecher mitgestreckt. Fuer DASSELBE Objekt merkt sich das Fenster in dieser Sitzung die zuletzt
uebernommenen Einstellungen (z. B. nach Rueckgaengig, mit Flaechen/Bereichen); andere Objekte beginnen mit den Vorgaben (feine
Werte vom letzten Mal koennten das Oeffnen an grossen Objekten lange rechnen lassen). Hat das Objekt die Loecher noch (gleiches
Netz), sagt die Druckpruefung das: neue kaemen dazu.
"""
import math
import tkinter as tk

import numpy as np

from hc import hollow as hw
from hc import hollowmode as hm
from hc import i18n
from hc import preview3d as p3

from . import holes as H
from . import patterns as pt

VIEWS = [('iso', 'Schräg', (-32.0, 30.0)), ('front', 'Vorne', (0.0, 3.0)), ('side', 'Seite', (90.0, 3.0)),
         ('top', 'Oben', (0.0, 89.0)), ('xray', 'X-Ray', None)]
XRAY = 0.3
HL = '#ffd23f'                  # gewaehlte Flaechen leuchten
HL2 = '#4cc9f0'                 # ... in Blau, wenn das Objekt selbst gelblich ist
HOVER = '#ffe066'
FACES = [('walls', 'Alle Wände'), ('sides', 'Nur Seitenwände'), ('pick', 'Flächen anklicken'), ('region', 'Bereich zeichnen')]
FACE_HINT = {
    'walls': 'Jede Wand bekommt Löcher (Innen- und Außenseite derselben Wand zählen einmal).',
    'sides': 'Nur stehende Wände – Boden und Deckel bleiben zu.',
    'pick': 'In der Vorschau auf eine Fläche klicken: sie leuchtet auf und bekommt Löcher. Nochmal klicken wählt sie ab. '
            'Ziehen dreht die Ansicht.',
    'region': 'In der Vorschau mit gedrückter linker Maustaste einen Bereich auf einer ebenen Fläche umfahren – nur dort '
              'kommen Löcher hin. Rechte Maustaste dreht.',
}
LONG = ('slot', 'slot_v', 'brick', 'wave')
ROUND = ('circle', 'circle_grid', 'dots2', 'clover')
FLAT_TOP = ('square', 'slot', 'brick', 'cross', 'octagon', 'slot_v')
_THUMBS = {}
_LAST = {}                      # zuletzt uebernommen (diese Sitzung): {'oid': Kennung, 's': Einstellungen, 'base': das feste Netz}


def thumb_img(key, w=104, h=70):
    from PIL import ImageTk
    k = (key, w, h)
    if k not in _THUMBS:
        _THUMBS[k] = ImageTk.PhotoImage(pt.thumb(key, w, h))
    return _THUMBS[k]


def _hexrgb(c):
    c = (c or '#cccccc').lstrip('#')
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _aero_section(root, ui, app, text, cmd):
    """Frutiger Aero (0.140.0): Abschnittskopf als Aqua-Glanzband wie die Ueberschriften des Fensters (hollowmode.aero_head) und
    die Abschnitte im Hauptfenster - mit Rand, unter der Maus heller ('head_hot'). Der Knopf bleibt ein ui.Btn mit demselben Text
    (Klick, Hinweis); er steht in natuerlicher Groesse links auf dem Band, sein Bild ist der Verlauf an seiner Stelle. Fertige
    Bilder, nicht bei aero angemeldet (das Fenster baut sich bei jeder Aenderung neu auf). Wechselt das Design bei offenem
    Fenster, wird der Kopf wieder flach (wie in Hell/Dunkel) bzw. glaenzend. -> Btn oder None (dann der flache Knopf wie bisher)"""
    try:
        from hc import aero
    except ImportError:                                          # aeltere HoneyCAD-Version: ohne Aero-Design
        return None
    if not (getattr(aero, 'ACTIVE', False) and aero.HAVE_PIL and aero.ImageTk is not None):
        return None
    band = tk.Frame(root, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE, highlightcolor=ui.LINE, cursor='hand2')
    band.pack(fill='x', padx=10, pady=(8, 2))
    b = ui.Btn(band, text, cmd, 'Abschnitt auf- oder zuklappen', app, bg=ui.PANEL2, anchor='w', font=ui.FONT_B, pady=5)
    b.pack(fill='x')
    W, H = b.winfo_reqwidth(), b.winfo_reqheight()
    flat = {k: b.cget(k) for k in ('borderwidth', 'padx', 'pady', 'width', 'height', 'compound')}
    rows = {hot: aero.bar_rows('head_hot' if hot else 'head', H) for hot in (False, True)}
    Wd = aero.wide(band) if hasattr(aero, 'wide') else 4096   # breiter auf 5K-Bildschirmen
    wide = {hot: aero.photo(band, ('wide', Wd, tuple(r)), lambda r=r: aero.rows_img(Wd, r)) for hot, r in rows.items()}
    own = {hot: aero.photo(b, ('hc_head', W, H, tuple(r)), lambda r=r: aero.rows_img(W, r)) for hot, r in rows.items()}
    bl = tk.Label(band, bd=0, highlightthickness=0, padx=0, pady=0, anchor='nw', cursor='hand2')
    bl._aero_ph = wide
    b._aero_ph2 = own
    st = {'hot': False, 'sig': None}

    def sync():
        on = bool(aero.ACTIVE)
        sig = (on, on and st['hot'])
        if st['sig'] == sig:
            return
        st['sig'] = sig
        try:
            if on:
                tk.Label.configure(b, image=own[sig[1]], compound='center', bd=0, highlightthickness=0, padx=0, pady=0, width=W,
                                   height=H, fg=ui.FG)
                b.pack_configure(fill='none', anchor='w')
                bl.configure(image=wide[sig[1]])
                bl.place(x=0, y=0, relwidth=1, relheight=1)
                bl.lower()
            else:
                tk.Label.configure(b, image='', **flat)
                b.pack_configure(fill='x')
                bl.place_forget()
        except tk.TclError:
            pass
    b._aero_update = sync                                        # das Bild verwaltet dieser Kopf selbst (auch beim Designwechsel)

    def hot(on):
        st['hot'] = on
        sync()
    for w in (band, bl, b):
        w.bind('<Enter>', lambda e: hot(True), add='+')
        w.bind('<Leave>', lambda e: hot(False), add='+')
    for w in (band, bl):
        w.bind('<Button-1>', lambda e: cmd())
    sync()
    return b


class BigWin(hm._ToolWin):
    """Werkzeug-Fenster mit grosser Vorschau: Zoom (Rad), Verschieben (rechte Taste), Klick und Zeichnen in der Vorschau."""

    PW = property(lambda self: self.pv_w)                      # Bildgroesse wie in allen Werkzeug-Fenstern: 16:9, waechst mit
    PH = property(lambda self: self.pv_h)

    def __init__(self, app, *a, **kw):
        super().__init__(app, *a, **kw)
        self.warn = tk.Label(self.right, text='', bg=self.ui.PANEL, fg='#e8a33a', font=self.ui.FONT, anchor='w', justify='left',
                             wraplength=self.pv_w)
        self.wraps.append((self.warn, 0))
        self.zoom, self.pan = 1.0, [0.0, 0.0]
        self.on_click = self.on_lasso = self.on_hover = None
        self.drawing = False                                   # Bereich zeichnen: linke Taste zeichnet
        self.lasso = None
        self._view = None
        self._img0 = None
        self._hover_job = None

    # ---- Vorschau
    def preview_setup(self, modes, compute, start=None):
        super().preview_setup(modes, compute, start)
        lb = self.pv_label
        lb.bind('<ButtonRelease-1>', self._pv_release)
        lb.bind('<Button-3>', self._pv_press3)
        lb.bind('<B3-Motion>', self._pv_drag3)
        lb.bind('<Motion>', self._pv_motion)
        lb.bind('<Leave>', lambda e: self._pv_motion(None))
        # kein Doppelklick: zwei schnelle Klicks auf eine Flaeche (an/ab) waeren sonst ein Doppelklick

    def reset_view(self):
        self.zoom, self.pan = 1.0, [0.0, 0.0]
        self._pv_draw()

    def _wheel(self, e):
        x, y = self.win.winfo_pointerxy()
        lb = self.pv_label
        if lb.winfo_rootx() <= x < lb.winfo_rootx() + lb.winfo_width() and lb.winfo_rooty() <= y < lb.winfo_rooty() + lb.winfo_height():
            self.zoom = min(12.0, max(0.3, self.zoom * (1.15 if e.delta > 0 else 1 / 1.15)))
            self._pv_draw()
            return
        super()._wheel(e)

    def _pv_press(self, e):
        self.pv['drag'] = (e.x, e.y, self.pv['yaw'], self.pv['pitch'], False)
        if self.drawing:
            self.lasso = [(e.x, e.y)]

    def _pv_drag(self, e):
        d = self.pv['drag']
        if d is None:
            return
        if self.drawing and self.lasso is not None:
            if math.hypot(e.x - self.lasso[-1][0], e.y - self.lasso[-1][1]) >= 3:
                self.lasso.append((e.x, e.y))
                self._overlay()
            return
        if not d[4] and math.hypot(e.x - d[0], e.y - d[1]) < 4:
            return
        self.pv['drag'] = d[:4] + (True,)
        self.pv['yaw'] = d[2] - (e.x - d[0]) * 0.6
        self.pv['pitch'] = min(89.0, max(-89.0, d[3] + (e.y - d[1]) * 0.5))
        self._pv_draw()

    def _pv_release(self, e):
        d = self.pv.get('drag') if self.pv else None
        self.pv['drag'] = None
        if self.drawing and self.lasso is not None:
            pts, self.lasso = self.lasso, None
            if len(pts) >= 3 and self.on_lasso is not None:
                self.on_lasso(pts)
            else:
                self._pv_draw()
            return
        if d is not None and not d[4] and self.on_click is not None:
            self.on_click(e.x, e.y)

    def _pv_press3(self, e):
        self.pv['drag3'] = (e.x, e.y, self.pv['yaw'], self.pv['pitch'], list(self.pan))

    def _pv_drag3(self, e):
        d = self.pv.get('drag3')
        if d is None or self._view is None:
            return
        if self.drawing:                                       # beim Zeichnen dreht die rechte Taste
            self.pv['yaw'] = d[2] - (e.x - d[0]) * 0.6
            self.pv['pitch'] = min(89.0, max(-89.0, d[3] + (e.y - d[1]) * 0.5))
        else:                                                  # sonst: verschieben
            s = self._view[2]
            self.pan = [d[4][0] - (e.x - d[0]) / s, d[4][1] + (e.y - d[1]) / s]
        self._pv_draw()

    def _pv_motion(self, e):
        if self.on_hover is None:
            return
        if self._hover_job is not None:
            try:
                self.win.after_cancel(self._hover_job)
            except Exception:   # noqa
                pass
        xy = None if e is None else (e.x, e.y)
        self._hover_job = self.win.after(40, lambda: self.on_hover(xy))

    def _pv_show(self, img, text=''):
        from PIL import Image, ImageTk
        if img is None:
            img = Image.new('RGB', (self.PW, self.PH), hm.PV_BG)
        self.pv['img'] = img
        self._pv_tk = ImageTk.PhotoImage(img)
        self.pv_label.configure(image=self._pv_tk)
        self.pv_info.configure(text=text)

    def _pv_draw(self):
        pv = self.pv
        if pv is None:
            return
        sc = pv['scene']
        if sc is None:
            self._img0 = None
            self._pv_show(None, 'Keine Vorschau: mit diesen Einstellungen geht es nicht (Meldung darunter).' if pv['error'] else '')
            return
        mode = pv['mode']
        items = pv['cache'].get(mode)
        if items is None:
            try:
                items = sc['items'](mode)
            except Exception:   # noqa
                items = []
            pv['cache'][mode] = items
        extra = sc.get('extra', lambda: [])()
        R = p3.view_matrix(pv['yaw'], pv['pitch'])
        V = sc['V']
        persp = not getattr(getattr(self.app, 'cam', None), 'ortho', False)       # wie das Hauptfenster (0.165.0)
        c, pj, s, _d = p3.Proj.fit(V @ R.T if len(V) else np.array([[-1.0] * 3, [1.0] * 3]), self.PW, self.PH, self.zoom, persp)
        o = (pj.o[0] + self.pan[0], pj.o[1] + self.pan[1])
        bg = p3.rgb(hm.PV_BG)
        img = self.renderer.render(items + extra, self.PW, self.PH, pv['yaw'], pv['pitch'], 1.0, bg,
                                   view=dict(c=c, s=s, q=pj.q, o=o))
        self._view = (R, c, s, pj.q, o)
        self._img0 = img
        lines = sc.get('lines', lambda: [])()
        if lines or self.lasso:
            img = self._draw_lines(img.copy(), lines)
        self._pv_show(img, sc.get('info', '') + i18n.T('   (links drehen, Rad zoomt, rechts verschieben; Ansicht-Knopf: alles zeigen)'))

    def _flat(self, P):
        """Punkte (mm, lokal) -> (Bildpunkte, Naehe zum Betrachter, Teiler der Perspektive)"""
        R, c, s, q, o = self._view
        X = np.asarray(P, dtype=np.float64) @ R.T - c
        w = 1.0 - X[:, 2] * q
        return np.column_stack([(X[:, 0] / w - o[0]) * s + self.PW / 2.0, self.PH / 2.0 - (X[:, 1] / w - o[1]) * s]), X[:, 2] / w, w

    def project(self, P):
        """Punkte (mm, lokal) -> Bildpunkte der Vorschau"""
        return self._flat(P)[0]

    def _draw_lines(self, img, lines):
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        for P, col in lines:
            q = self.project(P)
            d.line([tuple(x) for x in q] + [tuple(q[0])], fill=col, width=2)
        if self.lasso and len(self.lasso) > 1:
            d.line(self.lasso, fill=HL, width=2)
        return img

    def _overlay(self):
        if self._img0 is None:
            return
        sc = self.pv['scene'] or {}
        img = self._draw_lines(self._img0.copy(), sc.get('lines', lambda: [])())
        self._pv_show(img, self.pv_info.cget('text'))

    def ray(self, x, y):
        """Bildpunkt -> Strahl (Ursprung, Richtung) in mm, lokal"""
        R, c, s, q, o = self._view
        X = np.array([(x - self.PW / 2.0) / s + o[0], (self.PH / 2.0 - y) / s + o[1], 0.0])       # auf der Ebene durch die Mitte
        d = X * q - np.array([0.0, 0.0, 1.0])                  # vom Betrachter (0, 0, 1/q) weg; q = 0: parallel
        return (X + c) @ R, (d / np.linalg.norm(d)) @ R

    def hit(self, x, y, V, F):
        """Dreieck unter dem Bildpunkt (vorderstes, zum Betrachter gewandt) -> (Punkt, Normale, Dreieck) oder None"""
        if self._view is None or not len(F):
            return None
        R, c, _s, q, _o = self._view
        S, near, w = self._flat(V)
        X, Y = S[:, 0], S[:, 1]
        a, b, cc = F[:, 0], F[:, 1], F[:, 2]
        x0, y0, x1, y1, x2, y2 = X[a], Y[a], X[b], Y[b], X[cc], Y[cc]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        ok = np.abs(den) > 1e-12
        den = np.where(ok, den, 1.0)
        l0 = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / den
        l1 = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / den
        l2 = 1.0 - l0 - l1
        inside = ok & (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        N = np.cross(V[b] - V[a], V[cc] - V[a])
        front = np.einsum('ij,ij->i', N, R[2] - ((V[a] @ R.T - c) * q) @ R) > 0       # zeigt zum Betrachter
        cand = np.nonzero(inside & front)[0]
        if not len(cand):
            return None
        z = l0[cand] * near[a[cand]] + l1[cand] * near[b[cand]] + l2[cand] * near[cc[cand]]
        j = int(cand[int(np.argmax(z))])
        l0, l1, l2 = (v[j] / w[k_[j]] for v, k_ in ((l0, a), (l1, b), (l2, cc)))           # Anteile im Raum statt im Bild
        l0, l1, l2 = (v / (l0 + l1 + l2) for v in (l0, l1, l2))
        P = l0 * V[a[j]] + l1 * V[b[j]] + l2 * V[cc[j]]
        n = N[j] / max(np.linalg.norm(N[j]), 1e-30)
        return P, n, j


class WallWin:
    """Das Fenster der Wandloecher fuer ein Objekt."""

    def __init__(self, api, obj):
        self.api, self.app = api, api.app
        self.oid, self.project = obj.id, api.project
        last = (_LAST.get('oid'), _LAST.get('project')) == (self.oid, self.project)
        # hat das Objekt noch die Loecher, die dieses Fenster zuletzt eingerechnet hat (gleiches Netz, auch gestreckt)?
        self.prior = last and _LAST.get('base') is not None and getattr(obj, 'base', None) is _LAST['base']
        cur = H.get(obj.params)                                # alte Wandloecher (0.139.0): deren Einstellungen
        if cur is None and last:                               # dasselbe Objekt (z. B. nach Rueckgaengig): alles wie zuletzt
            cur = dict(_LAST['s'])
            if self.prior:                                     # ... die Loecher sind noch drin: Flaechen/Bereiche passen nicht mehr
                cur.pop('pick', None)
                cur.pop('region', None)
        try:
            self.s = dict(H.norm(cur or {}))
        except Exception:   # noqa - unlesbare Einstellungen: Vorgaben
            self.s = dict(H.norm({}))
        self.nozzle, self.open_sec = 0.4, {'size', 'faces', 'check'}      # immer die Vorgaben (0.190.0)
        self.res = None
        self.hover = None
        self.closed = False
        t = self.t = BigWin(self.app, 'Wandlöcher', 'Lochmuster durch die Wände – „Übernehmen“ rechnet die Löcher fest ein, '
                            'beim Strecken bleibt ihre Zahl', 'Übernehmen', self.ok, self.cancel)
        t.name.configure(text=obj.name)
        t.help.configure(text=i18n.T('Wählt Muster, Lochgröße und Stege. Der Steg innen darf anders sein als außen – dann '
                                     'werden die Löcher konisch (wie Kegel). Flächen lassen sich in der Vorschau anklicken; '
                                     'die gewählten leuchten auf. „Übernehmen“ macht das Objekt zu einem festen Netz mit '
                                     'Löchern (Rückgängig: Strg+Z).'))
        try:
            from hc import profiles as pr
            t.profile_setup(pr.folder_name('Wandlöcher'), 'Wandlöcher', self.prof_get, self.prof_apply,
                            lambda: dict(H.norm({})), keep=('pick', 'region'))
        except Exception:   # noqa - ohne Profile geht es auch
            pass
        t.preview_setup([(k, txt) for k, txt, _v in VIEWS], self.scene)
        t.pv['yaw'], t.pv['pitch'] = VIEWS[0][2]
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self.view(k))
        t.on_click = self.click
        t.on_lasso = self.lasso
        t.on_hover = self.hover_at
        t.on_rebuild = self.build
        self.build()
        t.preview_request(30)
        self.app.after(500, self.poll)
        try:                                                   # Frutiger Aero (0.140.0): Wechsel nach/aus Aero bei offenem Fenster
            from hc import aero as _aero                       # - die Abschnittskoepfe entstehen beim Aufbau: neu aufbauen
            self._aero_built = bool(_aero.ACTIVE)
            hm.theme_follow(self.app, t.canvas, self._theme)
        except Exception:   # noqa - aeltere HoneyCAD-Version ohne Aero-Design
            pass

    def _theme(self):
        from hc import aero
        on = bool(aero.ACTIVE)
        if self.closed or on == getattr(self, '_aero_built', on):     # Hell <-> Dunkel: wie bisher (Farbtabellen)
            return
        self._aero_built = on
        self.rebuild()

    # ------------------------------------------------------------ Objekt
    def obj(self):
        if self.api.project != self.project:                   # anderes Projekt offen: dort kann ein fremdes Teil dieselbe Nummer haben
            return None
        return next((o for o in self.app.objs if o.id == self.oid), None)

    def poll(self):
        if self.closed:
            return
        if self.obj() is None:                                 # geloescht, durch Rueckgaengig verschwunden oder anderes Projekt
            self.close()
            return
        self.app.after(500, self.poll)

    def norm(self):
        return dict(H.norm(self.s))

    # ------------------------------------------------------------ Profile
    def prof_get(self):
        return dict(self.s)

    def prof_apply(self, d):
        keep = {k: self.s[k] for k in ('pick', 'region')}
        self.s = dict(H.norm(dict(d, **keep)))
        self.rebuild()

    # ------------------------------------------------------------ Einstellungen
    def set(self, key, value, rebuild=False):
        self.s[key] = value
        self.s = dict(H.norm(self.s))
        if rebuild:
            self.rebuild()
        else:
            self.t.preview_request()
            self.update_checks()

    def rebuild(self):
        t = self.t
        y = t.canvas.yview()[0]
        self.build()
        t.canvas.yview_moveto(y)
        t.preview_request()

    def toggle(self, key):
        if key in self.open_sec:
            self.open_sec.discard(key)
        else:
            self.open_sec.add(key)
        y = self.t.canvas.yview()[0]
        self.build()
        self.t.canvas.yview_moveto(y)

    def section(self, key, title):
        t, ui = self.t, self.t.ui
        root = self._root
        on = key in self.open_sec
        text, cmd = ('▾   ' if on else '▸   ') + i18n.T(title), (lambda k=key: self.toggle(k))
        if _aero_section(root, ui, self.app, text, cmd) is None:
            b = ui.Btn(root, text, cmd, 'Abschnitt auf- oder zuklappen', self.app, bg=ui.PANEL2, anchor='w', font=ui.FONT_B, pady=5,
                       highlightthickness=1, highlightbackground=ui.LINE)
            b.pack(fill='x', padx=10, pady=(8, 2))
        fr = tk.Frame(root, bg=ui.PANEL)
        if on:
            fr.pack(fill='x')
        t.body = fr
        return on

    def build(self):
        t, ui = self.t, self.t.ui
        if getattr(self, '_root', None) is not None:
            t.body = self._root
        self._root = t.body
        t.clear()
        s = self.s
        pat = s['pattern']
        # Muster: Knopf mit Bild, klappt die Tafel auf
        t.head('Muster')
        fr = tk.Frame(self._root, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.HONEY, cursor='hand2')
        fr.pack(fill='x', padx=14, pady=(0, 2))
        il = tk.Label(fr, image=thumb_img(pat), bg=ui.PANEL2, cursor='hand2')
        il.pack(side='left', padx=4, pady=4)
        tl = tk.Label(fr, text=i18n.T(pt.PATTERNS[pat][0]), bg=ui.PANEL2, fg=ui.FG, font=('Segoe UI', 11, 'bold'), anchor='w',
                      cursor='hand2')
        tl.pack(side='left', padx=(6, 0))
        al = tk.Label(fr, text='▾', bg=ui.PANEL2, fg=ui.HONEY, font=('Segoe UI', 12, 'bold'), cursor='hand2')
        al.pack(side='right', padx=8)
        for x in (fr, il, tl, al):
            x.bind('<Button-1>', lambda e: self.board())
        self.pat_btn = fr
        t.hint(pt.PATTERNS[pat][1])
        # Masse
        if self.section('size', 'Maße'):
            t.slider('Lochgröße', 0.5, 30.0, s['size'], lambda v: self.set('size', v), step=0.1)
            t.hint('Weite eines Lochs: Durchmesser, Schlüsselweite der Wabe, Breite des Quadrats …')
            t.slider('Steg außen', 0.2, 10.0, s['strut'], lambda v: self.set('strut', v), step=0.05)
            t.check('Steg innen wie außen', s['same'], lambda v: self.set('same', v, rebuild=True))
            if not s['same']:
                t.slider('Steg innen', 0.2, 10.0, s['strut_in'], lambda v: self.set('strut_in', v), step=0.05)
                t.hint('Innen breiter als außen: die Löcher werden nach innen enger (konisch). Bei vollen Körpern und Platten '
                       'ist „innen“ die Mitte – beide Seiten sehen dann gleich aus.')
            if pat in LONG:
                t.slider('Länge (× Lochgröße)', 1.0, 8.0, s['aspect'], lambda v: self.set('aspect', v), step=0.1, unit='×')
            self.pitch_lab = t.hint('')
        else:
            self.pitch_lab = None
        # Anordnung
        if self.section('layout', 'Anordnung'):
            t.slider('Drehung', -90.0, 90.0, s['angle'], lambda v: self.set('angle', v), step=1.0, unit='°', nd=1)
            t.hint('Am Zylinder rundum gilt der nächste Winkel, bei dem das Muster ohne Naht aufgeht (Waben: 30°-Schritte).')
            t.slider('Verschieben waagerecht', -30.0, 30.0, s['shift_u'], lambda v: self.set('shift_u', v), step=0.1)
            t.slider('Verschieben senkrecht', -30.0, 30.0, s['shift_v'], lambda v: self.set('shift_v', v), step=0.1)
            t.hint('Bei 0 sucht das Programm selbst die Lage, in der die meisten ganzen Löcher passen.')
            t.slider('Verlauf zum Rand', -100.0, 100.0, s['grad'] * 100.0, lambda v: self.set('grad', v / 100.0), step=1.0,
                     unit='%', nd=0)
            t.hint('Positiv: Löcher werden zum Rand hin kleiner, negativ: zur Mitte hin.')
            if pat == 'voronoi':
                t.slider('Zufall (Muster Nr.)', 1, 99, s['seed'], lambda v: self.set('seed', int(v)), step=1.0, unit='', nd=0)
        # Rand
        if self.section('edge', 'Rand'):
            t.slider('Randabstand', 0.0, 20.0, s['margin'], lambda v: self.set('margin', v), step=0.1)
            t.hint('Geschlossener Streifen an jeder Kante – trägt Kanten und Ecken (mindestens so breit wie ein Steg).')
            t.check('Nur ganze Löcher', s['whole'], lambda v: self.set('whole', v))
            t.hint('Aus: Löcher am Rand werden angeschnitten – das Muster läuft bis an den Rand.')
        # Flaechen
        if self.section('faces', 'Flächen'):
            t.chips(FACES, 2, {s['faces']}, lambda k: self.set_faces(k))
            t.hint(FACE_HINT[s['faces']])
            if s['faces'] == 'pick':
                n = len(s['pick'])
                t.hint(i18n.T('%d Fläche(n) gewählt.') % n if n else i18n.T('Noch keine Fläche gewählt – in der Vorschau '
                                                                              'anklicken.'))
                if n:
                    t.wide('Auswahl leeren', False, lambda: self.set('pick', (), rebuild=True))
            if s['faces'] == 'region':
                n = len(s['region'])
                t.hint(i18n.T('%d Bereich(e) gezeichnet.') % n if n else i18n.T('Noch kein Bereich – in der Vorschau zeichnen.'))
                if n:
                    t.wide('Letzten Bereich löschen', False, lambda: self.set('region', self.s['region'][:-1], rebuild=True))
        # Tiefe
        if self.section('depth', 'Tiefe'):
            blind = s['depth'] > 0
            t.chips([('thru', 'Durch die Wand'), ('blind', 'Nur Vertiefung')], 2, {'blind' if blind else 'thru'},
                    lambda k: self.set('depth', 0.0 if k == 'thru' else max(0.4, self.s['depth'] or 0.6), rebuild=True))
            if blind:
                t.slider('Tiefe', 0.1, 20.0, s['depth'], lambda v: self.set('depth', v), step=0.05)
                t.hint('Vertiefungen statt Löchern – z. B. als Muster auf einer dicken Wand.')
        # Druckpruefung
        if self.section('check', 'Druckprüfung'):
            t.slider('Düse', 0.2, 1.0, self.nozzle, self.set_nozzle, step=0.05)
            self.check_lab = t.hint('')
        else:
            self.check_lab = None
        t.body = self._root
        t.drawing = s['faces'] == 'region'
        t.pv_label.configure(cursor='crosshair' if s['faces'] in ('pick', 'region') else 'fleur')
        t.fit()
        self.update_checks()

    def set_faces(self, k):
        self.s['faces'] = k
        self.s = dict(H.norm(self.s))
        self.hover = None
        self.rebuild()

    def set_nozzle(self, v):
        self.nozzle = float(v)
        self.update_checks()

    def view(self, key):
        t = self.t
        for k, _txt, v in VIEWS:
            if k == key and v is not None:
                t.pv['yaw'], t.pv['pitch'] = v
                t.zoom, t.pan = 1.0, [0.0, 0.0]
        t.preview_mode(key)

    # ------------------------------------------------------------ Mustertafel
    def board(self):
        """Tafel mit allen Mustern (Bild + Name, zweispaltig, mit Suche) - klappt unter dem Muster-Knopf auf"""
        ui = self.t.ui
        old = getattr(self, '_pop', None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
            self._pop = None
            return
        w = tk.Toplevel(self.t.win)
        self._pop = w
        w.overrideredirect(True)
        w.configure(bg=ui.LINE)
        box = tk.Frame(w, bg=ui.PANEL, padx=6, pady=6)
        box.pack(padx=1, pady=1)
        qv = tk.StringVar()
        q = tk.Entry(box, textvariable=qv, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat', font=ui.FONT,
                     highlightthickness=1, highlightbackground=ui.LINE, highlightcolor=ui.HONEY)
        q.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 6))
        grid = tk.Frame(box, bg=ui.PANEL)
        grid.grid(row=1, column=0, columnspan=2)
        cur = self.s['pattern']

        def close():
            self._pop = None
            try:
                w.destroy()
            except tk.TclError:
                pass

        def choose(k):
            close()
            self.set('pattern', k, rebuild=True)

        def cell(r, c, k):
            on = k == cur
            f = tk.Frame(grid, bg=ui.SEL if on else ui.PANEL2, highlightthickness=1, highlightbackground=ui.HONEY if on else ui.LINE,
                         cursor='hand2')
            f.grid(row=r, column=c, sticky='nsew', padx=2, pady=2)
            kw = dict(bg=f.cget('bg'), cursor='hand2')
            il = tk.Label(f, image=thumb_img(k), **kw)
            il.pack(padx=3, pady=(3, 0))
            tl = tk.Label(f, text=i18n.T(pt.PATTERNS[k][0]), fg=ui.FG, font=ui.FONT_B if on else ui.FONT, **kw)
            tl.pack(pady=(1, 3))
            for x in (f, il, tl):
                x.bind('<Button-1>', lambda e, k_=k: choose(k_))
                x.bind('<Enter>', lambda e, k_=k: desc.configure(text=i18n.T(pt.PATTERNS[k_][0]) + ': ' +
                                                                     i18n.T(pt.PATTERNS[k_][1])))

        def fill(*_a):
            for ch in grid.winfo_children():
                ch.destroy()
            tq = qv.get().strip().lower()
            items = [k for k in pt.ORDER if not tq or tq in i18n.T(pt.PATTERNS[k][0]).lower() or tq in pt.PATTERNS[k][0].lower()]
            for i, k in enumerate(items):
                cell(i // 4, i % 4, k)
            if not items:
                tk.Label(grid, text=i18n.T('kein Muster gefunden'), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).grid(row=0, column=0,
                                                                                                                padx=8, pady=8)
        desc = tk.Label(box, text=i18n.T(pt.PATTERNS[cur][0]) + ': ' + i18n.T(pt.PATTERNS[cur][1]), bg=ui.PANEL, fg=ui.MUTED,
                        font=ui.FONT, anchor='w', justify='left', wraplength=ui.px(self.app, 4 * 116))
        desc.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        qv.trace_add('write', fill)
        fill()
        w.bind('<Escape>', lambda e: close())
        w.update_idletasks()
        bx = self.pat_btn.winfo_rootx()
        by = self.pat_btn.winfo_rooty() + self.pat_btn.winfo_height() + 2
        hh, sh = w.winfo_reqheight(), w.winfo_screenheight()
        by = max(4, min(by, sh - hh - 50))
        try:
            if self.t.win.attributes('-topmost'):
                w.attributes('-topmost', True)
        except tk.TclError:
            pass
        w.geometry('+%d+%d' % (bx, by))
        w.lift()
        q.focus_set()
        self._choose = choose                                  # (fuer Tests)

    # ------------------------------------------------------------ Vorschau
    @staticmethod
    def base_of(o):
        """Netz, auf das die Loecher kommen (Einheitskoordinaten): das jetzige Netz ohne Toleranz - bei alten Wandloechern
        (Merkmal x_wl, 0.139.0) das Netz davor"""
        if H.KEY in (o.params or {}):
            return o._base_unoffset(stop=H.KEY)
        return o._base_unoffset()

    def scene(self):
        o = self.obj()
        if o is None:
            raise hw.HollowError('Das Objekt ist nicht mehr da.')
        base = self.base_of(o)
        if not base:
            raise hw.HollowError('Das Objekt hat keine Form.')
        size = np.asarray([float(v) for v in o.size], dtype=np.float64)
        s = self.norm()
        try:
            R, info, A, col = H.compute(base, size, s)
            fp = H._src(base)[2]
        except ValueError as ex:
            raise hw.HollowError(i18n.T(str(ex)))
        mesh = R.to_mesh64()
        V = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
        F = np.asarray(mesh.tri_verts, dtype=np.int64)
        N = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]) if len(F) else np.zeros((0, 3))
        FN = N / np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None] if len(F) else N
        if s['faces'] in ('pick', 'region'):
            sel = H.targets(A, s, size)                        # auch gewaehlte Flaechen ohne Platz fuer ein Loch leuchten
        else:
            sel = []
        hl = H.highlight(V, F, FN, A, sel)
        color = getattr(o, 'color', None) or col or '#e8a830'
        self.res = dict(R=R, info=info, A=A, col=col, fp=fp, size=size, V=V, F=F, FN=FN, hl=hl, s=s, color=color)
        rgb = _hexrgb(color)
        lit = HL2 if (rgb[0] > 0.6 and rgb[1] > 0.45 and rgb[2] < 0.45) else HL
        mask = np.zeros(len(F), dtype=bool)
        mask[hl] = True
        E = p3.feature_edges(V, F) if len(F) < p3.BIG else None

        def items(mode):
            a = XRAY if mode == 'xray' else 1.0
            out = []
            rest, lt = F[~mask], F[mask]
            if a < 1.0:
                out.append((V, rest, p3.rgb(color), E, a))
                if len(lt):
                    out.append((V, lt, p3.rgb(lit), None, 0.55))
            else:
                out.append((V, rest, p3.rgb(color), E))
                if len(lt):
                    out.append((V, lt, p3.rgb(lit), None))
            return out

        def extra():
            hv = self.hover
            if hv is None or not len(hv) or self.t.pv['mode'] == 'xray':
                return []
            Vh = (V[F[hv]] + FN[hv][:, None, :] * 0.02).reshape(-1, 3)   # knapp vor der Flaeche (sonst verdeckt)
            return [(Vh, np.arange(len(Vh)).reshape(-1, 3), p3.rgb(HOVER), None)]

        def lines():
            out = []
            for reg in s['region']:
                P = np.asarray(reg[6:], dtype=np.float64).reshape(-1, 3) * size
                if len(P) >= 2:
                    out.append((P, lit))
            return out
        self.update_checks()
        return dict(V=V, F=F, items=items, extra=extra, lines=lines, info=self.info_text(info))

    def info_text(self, info):
        n, nf = info['holes'], info['faces']
        if not n:
            txt = i18n.T('Keine Löcher.')
        else:
            txt = i18n.T('%d Löcher auf %d Fläche(n)') % (n, nf)
            ws = sorted(set(info['walls']))
            if ws:
                txt += i18n.T(' · Wand %s mm') % '/'.join(hm._num(w_, 2) for w_ in ws[:4])
            txt += i18n.T(' · offen %d %%') % int(round(100 * info.get('open', 0.0)))
        notes = [(i18n.T(x[0]) % x[1]) if isinstance(x, tuple) else i18n.T(x) for x in info.get('notes', [])]
        return txt + ('\n' + '\n'.join(notes) if notes else '')

    # ------------------------------------------------------------ Klick / Zeichnen in der Vorschau
    def _face_of(self, p, n):
        """Flaeche (Nummer im Netz vor den Loechern) am Punkt p mit Normale n, oder -1"""
        from hc import surface
        A = self.res['A']
        k = surface.locate_face(A['V'], A['F'], A['FN'], p, n)
        if k < 0 or A['label'][k] < 0 or float(A['FN'][k] @ n) < 0.8:
            return -1
        return int(A['label'][k])

    def _pick(self, x, y):
        """Flaeche unter dem Bildpunkt - getroffen wird das Netz VOR den Loechern (ein Klick in ein Loch zaehlt fuer seine
        Flaeche) -> (Punkt, Normale, Flaeche oder -1) oder None"""
        A = self.res['A']
        hit = self.t.hit(x, y, A['V'], A['F'])
        if hit is None:
            return None
        p, n, j = hit
        return p, n, int(A['label'][j])

    def click(self, x, y):
        if self.res is None or self.s['faces'] != 'pick':
            return
        hit = self._pick(x, y)
        if hit is None:
            return
        p, n, k = hit
        if k < 0:
            self.t.error(i18n.T('Diese Stelle gehört zu keiner ebenen oder runden Fläche – bitte eine Wand anklicken.'))
            return
        self.t.error('')
        size = self.res['size']
        keep, found = [], False
        for it in self.s['pick']:
            if self._face_of(np.asarray(it[:3]) * size, np.asarray(it[3:6])) == k:
                found = True
            else:
                keep.append(it)
        if not found:
            keep.append(tuple(float(v) for v in p / size) + tuple(float(v) for v in n))
        self.set('pick', tuple(keep), rebuild=True)

    def hover_at(self, xy):
        """Flaechen anklicken: die Flaeche unter der Maus leuchtet hell auf"""
        if self.res is None or self.s['faces'] != 'pick' or self.t.pv is None or self.t.pv.get('drag'):
            if self.hover is not None:
                self.hover = None
                self.t._pv_draw()
            return
        new = None
        if xy is not None:
            hit = self._pick(xy[0], xy[1])
            if hit is not None and hit[2] >= 0:
                new = hit[2]
        if new == getattr(self, '_hover_face', None):
            return
        self._hover_face = new
        if new is None:
            self.hover = None
        else:
            self.hover = H.highlight(self.res['V'], self.res['F'], self.res['FN'], self.res['A'], [new])
        self.t._pv_draw()

    def lasso(self, pts):
        """gezeichneter Bereich (Bildpunkte) -> auf die ebene Flaeche unter dem Startpunkt legen, als Bereich merken"""
        if self.res is None:
            return
        t = self.t
        hit = self._pick(pts[0][0], pts[0][1])
        if hit is None:
            t.error(i18n.T('Der Bereich muss auf dem Objekt beginnen.'))
            t._pv_draw()
            return
        p0, n0, k = hit
        A = self.res['A']
        if k < 0 or A['faces'][k].kind != 'plane':
            t.error(i18n.T('Bereiche gehen bisher nur auf ebenen Flächen – am Zylinder bitte „Flächen anklicken“.'))
            t._pv_draw()
            return
        f = A['faces'][k]
        P = []
        for x, y in pts:
            O, d = t.ray(x, y)
            den = float(d @ f.n)
            if abs(den) < 1e-9:
                continue
            tt = float((f.o - O) @ f.n) / den
            P.append(O + d * tt)
        if len(P) < 3:
            t._pv_draw()
            return
        t.error('')
        size = self.res['size']
        P = np.asarray(P) / size
        if len(P) > 120:                                       # nicht zu viele Punkte speichern
            P = P[np.linspace(0, len(P) - 1, 120).astype(int)]
        reg = tuple(float(v) for v in p0 / size) + tuple(float(v) for v in n0) + tuple(float(v) for v in P.reshape(-1))
        self.set('region', self.s['region'] + (reg,), rebuild=True)

    # ------------------------------------------------------------ Druckpruefung
    def checks(self):
        s, info = self.s, (self.res or {}).get('info') or {}
        lw = self.nozzle * 1.05                                # Spurbreite etwa 105 % der Duese
        out = []
        if getattr(self, 'prior', False):
            out.append(i18n.T('Dieses Objekt hat schon fest eingerechnete Wandlöcher – neue kämen dazu. Zum Ändern erst '
                              'Rückgängig (Strg+Z).'))
        wmin = min(s['strut'], s['strut_in'])
        if wmin < lw * 0.85:
            out.append(i18n.T('Steg %s mm ist schmaler als eine Druckspur (%s mm) – wird nicht gedruckt.') % (hm._num(wmin, 2),
                                                                                                            hm._num(lw, 2)))
        elif wmin < 2 * lw:
            out.append(i18n.T('Steg %s mm ist nur eine Druckspur breit – zerbrechlich; ab %s mm (zwei Spuren) stabil.') % (
                hm._num(wmin, 2), hm._num(2 * lw, 2)))
        if s['size'] < 2.0:
            out.append(i18n.T('Löcher unter 2 mm gehen beim Druck oft zu.'))
        A = (self.res or {}).get('A')
        sel = info.get('sel', [])
        upright = bool(A) and any(A['faces'][k].side() for k in sel if k < len(A['faces']))
        flat = bool(A) and any(not A['faces'][k].side() for k in sel if k < len(A['faces']))
        if upright:
            if s['pattern'] in ROUND and s['size'] > 8.0:
                out.append(i18n.T('Runde Löcher über 8 mm hängen in stehenden Wänden oben durch – „Tropfen“ oder „Rauten“ '
                                  'drucken ohne Stütze.'))
            if s['pattern'] == 'hex' and abs(((s['angle'] % 60.0) + 60.0) % 60.0 - 30.0) < 5.0 and s['size'] > 6.0:
                out.append(i18n.T('Waben mit Spitze oben haben oben 60°-Überhänge – Drehung 0° (flach oben) druckt sauberer.'))
            if s['pattern'] in FLAT_TOP:
                top = s['size'] * (s['aspect'] if s['pattern'] in ('slot', 'brick') else 1.0)
                if top > 10.0:
                    out.append(i18n.T('Die Oberkante der Löcher ist eine Brücke über %s mm – bis etwa 10 mm geht das ohne '
                                      'Stütze.') % hm._num(top, 1))
        walls = info.get('walls') or []
        if walls and abs(s['strut_in'] - s['strut']) > 1e-6 and flat:
            t_ = min(walls)
            ang = math.degrees(math.atan2(abs(s['strut_in'] - s['strut']) / 2.0, t_ / (2.0 if any(
                A['faces'][k].thru for k in sel) else 1.0)))
            if ang > 45.0:
                out.append(i18n.T('Die Lochwände in Boden/Deckel sind %d° schräg – über 45° hängen sie beim Druck über.') %
                           int(round(ang)))
        if walls and min(walls) < 2 * lw:
            out.append(i18n.T('Wand %s mm: die Stege bestehen aus einzelnen Druckspuren.') % hm._num(min(walls), 2))
        return out

    def update_checks(self):
        t = self.t
        out = self.checks()
        txt = '\n'.join('⚠ ' + x for x in out) if out else i18n.T('Keine Bedenken für den Druck gefunden.')
        if getattr(self, 'check_lab', None) is not None:
            try:
                self.check_lab.configure(text=txt, fg='#e8a33a' if out else t.ui.MUTED)
            except tk.TclError:
                pass
        t.warn.configure(text='\n'.join('⚠ ' + x for x in out))
        if out:
            t.warn.pack(fill='x', pady=(6, 0))
        else:
            t.warn.pack_forget()
        if getattr(self, 'pitch_lab', None) is not None:
            s = self.s
            p = s['size'] + s['strut']
            txt = i18n.T('Mittenabstand %s mm') % hm._num(p, 2)
            if abs(s['strut_in'] - s['strut']) > 1e-6:
                walls = ((self.res or {}).get('info') or {}).get('walls') or []
                if walls:
                    ang = math.degrees(math.atan2(abs(s['strut_in'] - s['strut']) / 2.0, min(walls)))
                    txt += i18n.T(' · Lochwand %s° schräg') % hm._num(ang, 1)
            try:
                self.pitch_lab.configure(text=txt)
            except tk.TclError:
                pass

    # ------------------------------------------------------------ Uebernehmen / Abbrechen
    def ok(self):
        """Loecher FEST ins Objekt einrechnen (es wird ein Netz, mit Rueckgaengig) - das Ergebnis der Vorschau, wenn es noch
        zum Objekt passt (sonst jetzt rechnen)"""
        if getattr(self.app, '_hist_win', None) is not None:   # Verlauf-Rueckblick offen (dort nur Kopien): erst zurueck zum
            self.app._hist_close()                             # Entwurf - dort gilt das Uebernehmen
        o = self.obj()
        if o is None:
            self.close()
            return
        t = self.t
        s = self.norm()
        res = self.res
        size = np.asarray([float(v) for v in o.size], dtype=np.float64)
        try:
            base = self.base_of(o)
            if not base:
                raise ValueError('Das Objekt hat keine Form.')
            if res is not None and res.get('s') == s and np.array_equal(res['size'], size) and res.get('fp') == H._src(base)[2]:
                R, info, col = res['R'], res['info'], res['col']
            else:                                              # seit der Vorschau geaendert (Objekt oder Einstellung): jetzt rechnen
                try:
                    t.win.configure(cursor='watch')
                    t.win.update_idletasks()
                except tk.TclError:
                    pass
                try:
                    R, info, _A, col = H.compute(base, size, s)
                finally:
                    try:
                        t.win.configure(cursor='')
                    except tk.TclError:
                        pass
            if not info.get('holes'):
                raise ValueError('Keine Löcher – mit diesen Einstellungen gibt es nichts zu übernehmen.')
            U = H.unit_tris(R, size)
            self.api.set_mesh(o, U, color=col)
        except ValueError as ex:
            t.error(i18n.T(str(ex)))
            return
        except Exception as ex:   # noqa - Fenster bleibt offen, Objekt unveraendert
            t.error(i18n.T('Wandlöcher nicht möglich (%s).') % repr(ex)[:120])
            return
        _LAST.clear()
        _LAST.update(oid=self.oid, project=self.project, s=dict(s), base=o.base)
        self.api.save_settings()
        self.close()

    def cancel(self):
        self.api.save_settings()
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        pop = getattr(self, '_pop', None)
        if pop is not None:
            try:
                pop.destroy()
            except tk.TclError:
                pass
        try:
            self.t.info_close()
        except Exception:   # noqa
            pass
        try:
            self.t.win.destroy()
        except tk.TclError:
            pass
        from . import _closed
        _closed(self)


def open_window(api, obj):
    return WallWin(api, obj)
