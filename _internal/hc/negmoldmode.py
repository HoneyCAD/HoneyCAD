# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Negative Gussform" (seit 0.121.0; seit 0.122.0 oben offen, Schale um die Figur): Silikonhaut um eine Figur,
gestuetzt von zwei Formhaelften, dazu Grundplatte, Klemmen und Klammern. Einstellungen links, Vorschau rechts: "X-Ray" (Haelften
und Platte durchsichtig, Silikonhaut hellblau), "Schnitt" (alles aufgeschnitten) und "Teile" (wie sie zum Drucken liegen).
Rechnung: hc.negmold.

Ergebnis: Netz-Objekte - Grundplatte, zwei Formhaelften, Klemmen, Klammern (druckfertig aufgeraeumt mitten auf der
Druckplatte oder zusammengebaut) und der Sockel unter der Figur (Figur und Sockel zusammen drucken) - ohne Sockel (seit
0.129.0) statt dessen Noppen auf der Platte und das Loch-Objekt "Noppen-Loecher" in der Figur; die Noppen setzt der Nutzer in
einer Draufsicht (_KnobEditor). Seit 0.144.0 (Vorbild Moldboxer): Dichtleiste, Fuellstueck (grosser Einguss, mit der Figur
drucken) und Trennplatte (Mittelstueck aus Figur und Platte, zweiter Satz Klemmen fuer den Silikonguss). Die Figur bleibt
unveraendert. Die Teile
merken sich Einstellungen und Figur (params['negmold']): mit einem gewaehlten Teil oeffnet "Negative Gussform" das Fenster
wieder, "Gussform machen" ersetzt dann alle Teile (jedes an seiner Stelle). Einstellungen werden NICHT gespeichert: jede neue
Form beginnt mit den Vorgaben (Wunsch des Nutzers)."""
import json
import math
import time
import tkinter as tk
import uuid

import numpy as np

from . import hollow as hw
from . import i18n
from . import negmold as nm
from . import preview3d as p3
from . import profiles as pr
from . import scene as sc
from .hollowmode import WRAP, _ToolWin, _num, gc_hold, gc_release
from .moldmode import SILICONE_INFO, SILICONE_NOTE, SILICONE_TITLE

TOLS = (('tol_base', 'Sockel in der Platte (Resin)'), ('tol_rim', 'Hälften im Rand der Platte'),
        ('tol_clip', 'Klemmen in den Einkerbungen (blau)'), ('tol_clamp', 'Klammern in den Aussparungen (orange)'),
        ('tol_cone', 'Passkegel der Hälften'), ('tol_seal', 'Dichtleiste (Feder in der Nut)'))
TOL_KNOB = 'Noppen in den Löchern der Figur (Resin)'     # ohne Sockel steht hier das Spiel der Noppen
WARN_COL = '#e0a030'


def _part_name(key, n):
    base = {'plate': 'Grundplatte', 'h1': 'Formhälfte 1', 'h2': 'Formhälfte 2', 'base': 'Sockel',
            'holes': 'Noppen-Löcher', 'q1a': 'Formteil 1a', 'q1b': 'Formteil 1b', 'q2a': 'Formteil 2a',
            'q2b': 'Formteil 2b', 'fill': 'Füllstück', 'mid': 'Mittelstück (Figur + Trennplatte)'}.get(key)
    if base is not None:
        return base
    return {'clip': 'Klemme %d', 'clipp': 'Klemme Silikonguss %d'}.get(key, 'Klammer %d') % n


class _KnobEditor:
    """Noppen ohne Sockel (seit 0.129.0): Draufsicht der Figur (grau), ihre Standflaeche in Noppenhoehe (dunkler) und die
    Noppen. Klick auf eine freie Stelle = Noppe dazu, ziehen = verschieben, Rechtsklick oder Entf = entfernen, Pfeiltasten
    schieben die gewaehlte um 0,1 mm (Umschalt: 1 mm); X/Y der gewaehlten genau eintippen. Gespeichert wird die Lage ab der
    Mitte der Figur - die Noppen wandern mit ihr."""
    PAD = 12

    def __init__(self, app, t):
        self.app, self.t = app, t
        ui = t.ui
        self.ui = ui
        self.sel, self.drag, self.added = None, None, False
        self.load()
        sb = self.geo['sil'].bounds()
        dx, dy = max(1.0, sb[2] - sb[0]), max(1.0, sb[3] - sb[1])
        self.W = getattr(t, 'wrap', WRAP) - 2
        self.H = int(min(300, max(150, (self.W - 2 * self.PAD) * dy / dx + 2 * self.PAD)))
        self.cv = tk.Canvas(t.body, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE, width=self.W,
                            height=self.H, cursor='crosshair', takefocus=1)
        self.cv.pack(padx=14, pady=(4, 2), anchor='w')
        row = tk.Frame(t.body, bg=ui.PANEL)
        row.pack(fill='x', padx=14, pady=(4, 0))
        self.lab = tk.Label(row, text='', bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w')
        self.lab.pack(side='left')
        self.ent = {}
        for k in ('y', 'x'):                                   # rechts: X, dann Y (pack von rechts)
            if k == 'y':
                tk.Label(row, text='mm', bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).pack(side='right')
            var = tk.StringVar(value='')
            e = tk.Entry(row, textvariable=var, width=7, justify='right', bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG,
                         relief='flat', font=(ui.FONT[0], 10, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
            e.pack(side='right', padx=(2, 4), ipady=2)
            tk.Label(row, text=k.upper(), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT_B).pack(side='right')
            e.bind('<Return>', lambda _e, k=k: self.typed(k))
            e.bind('<FocusOut>', lambda _e, k=k: self.typed(k))
            self.ent[k] = (e, var)
        row2 = tk.Frame(t.body, bg=ui.PANEL)
        row2.pack(fill='x', padx=12, pady=(4, 2))
        self.b_del = ui.Btn(row2, 'Noppe entfernen', self.remove, 'Die gewählte Noppe wegnehmen (auch Rechtsklick oder Entf)',
                            app, bg=ui.PANEL2, pady=5, font=ui.FONT_B, highlightthickness=1,
                            highlightbackground=ui.LINE)
        self.b_del.pack(side='left', padx=2)
        self.b_auto = ui.Btn(row2, 'Automatisch', self.auto, 'Noppen wieder von selbst setzen: je Figur höchstens drei, je Fuß eine',
                             app, bg=ui.PANEL2, pady=5, font=ui.FONT_B, highlightthickness=1,
                             highlightbackground=ui.LINE)
        self.b_auto.pack(side='left', padx=2)
        self.b_auto.set_active(self.app._nm_state['knobs'] is None)
        self.cv.bind('<Button-1>', self.press)
        self.cv.bind('<B1-Motion>', self.motion)
        self.cv.bind('<ButtonRelease-1>', self.release)
        self.cv.bind('<Button-3>', self.right)
        self.cv.bind('<Key>', self.key)
        self.draw()

    # ---- Daten
    def load(self):
        self.geo = self.app._nm_knob_geo()
        self.pts = [tuple(p) for p in self.app._nm_knobs_world()]
        if self.sel is not None and self.sel >= len(self.pts):
            self.sel = None

    def commit(self):
        cx, cy = self.geo['cx'], self.geo['cy']
        self.app._negmold_set('knobs', [[x - cx, y - cy] for x, y in self.pts])
        self.b_auto.set_active(False)
        self.draw()

    # ---- Umrechnung Welt <-> Bild (y nach oben, wie die Draufsicht)
    def _frame(self):
        sb = self.geo['sil'].bounds()
        dx, dy = max(1.0, sb[2] - sb[0]), max(1.0, sb[3] - sb[1])
        s = min((self.W - 2 * self.PAD) / dx, (self.H - 2 * self.PAD) / dy)
        ox = (self.W - dx * s) / 2.0 - sb[0] * s
        oy = (self.H - dy * s) / 2.0 + sb[3] * s
        return s, ox, oy

    def to_px(self, x, y):
        s, ox, oy = self._frame()
        return ox + x * s, oy - y * s

    def to_world(self, X, Y):
        s, ox, oy = self._frame()
        return (X - ox) / s, (oy - Y) / s

    # ---- Zeichnen
    def _rings(self, cs, fill, outline, hole_fill):
        s, ox, oy = self._frame()
        rings = []
        for r in cs.to_polygons():
            r = np.asarray(r, dtype=np.float64)
            if len(r) < 3:
                continue
            a = 0.5 * float(np.sum(r[:, 0] * np.roll(r[:, 1], -1) - np.roll(r[:, 0], -1) * r[:, 1]))
            rings.append((a < 0, r))
        for hole, r in sorted(rings, key=lambda q: q[0]):      # erst die Flaechen, dann ihre Loecher
            pts = np.column_stack([ox + r[:, 0] * s, oy - r[:, 1] * s]).ravel().tolist()
            self.cv.create_polygon(pts, fill=hole_fill if hole else fill, outline=outline)

    def draw(self):
        cv, ui = self.cv, self.ui
        st = self.app._nm_state
        cv.delete('all')
        self._rings(self.geo['sil'], ui.LINE, ui.MUTED, ui.PANEL2)
        self._rings(self.geo['stand'], '#8a909c', '', ui.LINE)
        s = self._frame()[0]
        rk, rh = st['knob_d'] / 2.0, st['knob_d'] / 2.0 + st['tol_base']
        self.states = [nm.knob_state(self.geo['stand'], x, y, st) for x, y in self.pts]
        for i, ((x, y), state) in enumerate(zip(self.pts, self.states)):
            X, Y = self.to_px(x, y)
            r = max(4.0, rk * s)
            rr = max(r + 1.5, rh * s)
            col = nm.COL_PLATE if state == 'ok' else WARN_COL
            cv.create_oval(X - rr, Y - rr, X + rr, Y + rr, outline=col, dash=(2, 2))
            cv.create_oval(X - r, Y - r, X + r, Y + r, fill=col, outline=ui.FG if i == self.sel else col,
                           width=2 if i == self.sel else 1)
            cv.create_text(X + rr + 2, Y - rr - 1, text=str(i + 1), anchor='sw', fill=ui.FG, font=(ui.FONT[0], 8, 'bold'))
        # Massstab unten links
        for L in (1, 2, 5, 10, 20, 50, 100, 200, 500):
            if L * s >= 40:
                break
        cv.create_line(8, self.H - 8, 8 + L * s, self.H - 8, fill=ui.FG, width=2)
        cv.create_text(8 + L * s + 4, self.H - 8, text='%d mm' % L, anchor='w', fill=ui.MUTED, font=(ui.FONT[0], 8))
        self._sel_row()

    def _sel_row(self):
        T = i18n.T
        on = self.sel is not None
        if on:
            txt = T('Noppe %d') % (self.sel + 1)
            st = self.states[self.sel] if self.sel < len(self.states) else 'ok'
            if st != 'ok':
                txt += '  ⚠'
        else:
            txt = T('%d Noppen - keine gewählt') % len(self.pts)
        self.lab.configure(text=txt, fg=WARN_COL if on and txt.endswith('⚠') else self.ui.FG)
        self._shown = {}
        for k, (e, var) in self.ent.items():
            e.configure(state='normal')
            self._shown[k] = _num(self.pts[self.sel][0 if k == 'x' else 1], 2) if on else ''
            var.set(self._shown[k])
            e.configure(state='normal' if on else 'disabled')

    # ---- Maus und Tasten
    def _hit(self, X, Y):
        s = self._frame()[0]
        st = self.app._nm_state
        best, bd = None, 1e9
        for i, (x, y) in enumerate(self.pts):
            px, py = self.to_px(x, y)
            d = math.hypot(px - X, py - Y)
            if d < bd:
                best, bd = i, d
        return best if best is not None and bd <= max(8.0, (st['knob_d'] / 2.0 + st['tol_base']) * s + 3.0) else None

    def press(self, e):
        self.cv.focus_set()
        i = self._hit(e.x, e.y)
        self.added = False
        if i is None:
            if len(self.pts) >= nm.N_KNOBS_MAX:
                self.app.hint(i18n.T('Höchstens %d Noppen') % nm.N_KNOBS_MAX)
                return
            self.pts.append(self.to_world(e.x, e.y))
            i, self.added = len(self.pts) - 1, True
        self.sel = i
        self.drag = (e.x, e.y, self.pts[i], False)
        self.draw()

    def motion(self, e):
        if self.drag is None or self.sel is None:
            return
        x0, y0, p0, moved = self.drag
        if not moved and abs(e.x - x0) + abs(e.y - y0) < 3:
            return
        s = self._frame()[0]
        self.pts[self.sel] = (p0[0] + (e.x - x0) / s, p0[1] - (e.y - y0) / s)
        self.drag = (x0, y0, p0, True)
        self.draw()

    def release(self, _e=None):
        d, self.drag = self.drag, None
        if d is not None and (d[3] or self.added):
            self.commit()
        self.added = False

    def right(self, e):
        i = self._hit(e.x, e.y)
        if i is not None:
            self.remove(i)

    def remove(self, i=None):
        i = self.sel if i is None else i
        if i is None or i >= len(self.pts):
            self.app.hint(i18n.T('Erst eine Noppe anklicken'))
            return
        del self.pts[i]
        self.sel = None
        self.commit()

    def auto(self):
        self.app._negmold_set('knobs', None)
        self.sel = None
        self.load()
        self.b_auto.set_active(True)
        self.draw()

    def key(self, e):
        if e.keysym in ('Delete', 'BackSpace'):
            self.remove()
            return 'break'
        step = 1.0 if e.state & 0x1 else 0.1
        mv = {'Left': (-step, 0.0), 'Right': (step, 0.0), 'Up': (0.0, step), 'Down': (0.0, -step)}.get(e.keysym)
        if mv is not None and self.sel is not None:
            x, y = self.pts[self.sel]
            self.pts[self.sel] = (x + mv[0], y + mv[1])
            self.commit()
        return None if e.keysym == 'Escape' else 'break'        # Tasten nicht an die Ansicht (Entf loeschte dort)

    def typed(self, k):
        if self.sel is None or self.sel >= len(self.pts):
            return
        e, var = self.ent[k]
        if var.get().strip() == getattr(self, '_shown', {}).get(k):     # nur angesehen: nicht auf 2 Stellen runden
            return
        try:
            v = float(var.get().replace(',', '.'))
        except ValueError:
            self._sel_row()
            return
        x, y = self.pts[self.sel]
        new = (v, y) if k == 'x' else (x, v)
        if new != (x, y):
            self.pts[self.sel] = new
            self.commit()

    def refresh(self):
        """nach Aenderungen an Figur, Noppen-Groesse oder Spiel"""
        self.load()
        self.draw()


class NegMoldMixin:
    def _negmold_init(self):
        self._nm_win = None
        self._nm_src = None                # Nummer der Figur
        self._nm_set = None                # beim Bearbeiten: Kennung der vorhandenen Teile
        self._nm_mc = None                 # (Schluessel, Netz der Figur)
        self._nm_memo = {}                 # Abstandsfeld und Hohlraum (fuer schnelle Vorschau bei kleinen Aenderungen)
        self._nm_ver = None
        self._nm_last = None
        self._nm_state = nm.norm({})
        self._nm_kgeo = None               # (Schluessel, Draufsicht fuer den Noppen-Editor)
        self._nm_kedit = None              # Noppen-Editor (nur ohne Sockel)
        self._nm_bg = None                 # Faden einer Rechnung, die noch laeuft (Fenster schon zu / Gussform machen)

    def _nm_obj(self):
        return next((x for x in self.objs if x.id == self._nm_src), None)

    def _nm_knob_geo(self):
        """Draufsicht fuer den Noppen-Editor (Welt): Umriss der Figur von oben, Standflaeche in Noppenhoehe, Mitte."""
        o = self._nm_obj()
        st = self._nm_state
        key = (o.id, o.version, st['knob_h'], st['fill'], st['fill_h'])
        if self._nm_kgeo is None or self._nm_kgeo[0] != key:
            M = self._nm_manifold(o)
            cx, cy, _zf = nm.knob_ref(M)
            self._nm_kgeo = (key, dict(cx=cx, cy=cy, sil=M.project(), stand=nm.stand_cs(M, st), M=M))
        return self._nm_kgeo[1]

    def _nm_knobs_world(self):
        """Noppen (Welt): gesetzte oder - bei 'Automatisch' - die von selbst gesetzten"""
        return nm.knob_world(self._nm_knob_geo()['M'], self._nm_state)

    @staticmethod
    def _nm_info(o):
        """Herkunft eines Teils (params['negmold'] als JSON-Text) -> dict oder None"""
        p = getattr(o, 'params', None)
        m = p.get('negmold') if isinstance(p, dict) else None
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = None
        return m if isinstance(m, dict) else None

    def _nm_manifold(self, o):
        key = (o.id, o.version)
        if self._nm_mc is None or self._nm_mc[0] != key:
            self._nm_mc = (key, hw.manifold_of(o))
            if getattr(self, '_nm_memo_key', None) != key:
                self._nm_memo, self._nm_memo_key = {}, key
        return self._nm_mc[1]

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_negmold(self):
        """Fenster fuer die gewaehlte Figur - oder, ist ein Teil einer negativen Gussform gewaehlt, fuer deren Figur."""
        if self._nm_win is not None:
            self._negmold_close()
            return
        if len(self.sel) != 1 or (self.sel[0].hole and self._nm_info(self.sel[0]) is None):   # Noppen-Loecher: ein Teil
            self.nein('Negative Gussform: zuerst genau eine Figur wählen (kein Loch)')
            return
        o, info = self.sel[0], self._nm_info(self.sel[0])
        if info is not None:
            src = sc.find_source(self.objs, info, 'negmold', o)
            if src is None:
                self.nein('Negative Gussform: die Figur dieser Form gibt es nicht mehr - wähle eine Figur für eine neue Form')
                return
            o = src
        for closer in ('_hollow_close', '_lid_close', '_mold_close', '_flatbox_close', '_stamp_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_mech_win', '_mech_close'), ('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._nm_src = o.id
        self._nm_set = info.get('set') if info else None
        d0 = dict(info.get('defn') or {}) if info else {}
        for k in (('seal', 'fill', 'plate') if info else ()):    # aeltere Formen: wie gemacht
            d0.setdefault(k, False)
        if info and 'mouth' not in d0:                           # vor 0.154.0: statt des Trichters die runde Oeffnung, sonst keine
            d0.setdefault('funnel', False)
        self._nm_state = nm.norm(d0)
        t = self._nm_win = _ToolWin(self, 'Negative Gussform', 'Silikonhaut um die Figur, gestützt von zwei Formhälften',
                                    'Gussform machen', self._negmold_apply, self._negmold_close,
                                    size=dict(hf=0.90, max_wh=1.40))      # hoch: die Info hat viele Zeilen
        t.info_button(SILICONE_TITLE, SILICONE_INFO, SILICONE_NOTE)
        t.profile_setup('Gussform_negativ', 'Negative Gussform', lambda: dict(self._nm_state), self._negmold_profile_apply,
                        lambda: nm.norm({}), pr.NEGMOLD_KEEP)    # Profile (seit 0.133.0); Schnitt und Noppen bleiben
        t.name.configure(text=o.name)
        self._nm_kgeo, self._nm_kedit = None, None
        for k in ('<Delete>', '<BackSpace>'):
            t.win.bind(k, self._nm_del_key)
        self.b_mold.set_active(True)
        t.preview_setup([('xray', 'X-Ray'), ('cut', 'Schnitt'), ('print', 'Teile')], self._negmold_scene,
                        job=self._negmold_job)                   # im Hintergrund (seit 0.145.0)
        t.preview_toggles([
            ('clips', 'Klemmen und Klammern', 'Klemmen (blau) und Klammern (orange) zeigen oder ausblenden - nur in der Vorschau',
             ('xray', 'cut'), (nm.COL_CLIP, nm.COL_CLIP_P, nm.COL_CLAMP)),
            ('plane', 'Trennebene', 'Zeigt, wo die Form geteilt wird: violette Fläche und Linie auf der Figur, gestrichelt = Mitte',
             ('xray',), ())])                                    # 0.165.0, Nutzer: Mitte im X-Ray schwer zu erkennen
        self._nm_ext = self._nm_tri = self._nm_sec = None
        t.overlay = self._negmold_overlay
        self._nm_ver = o.version
        t.on_rebuild = self._negmold_build
        self._negmold_build()
        t.preview_request(60)                                    # erste Vorschau von selbst
        self._negmold_poll()

    def _nm_del_key(self, e):
        """Entf im Gussform-Fenster bei offener Noppen-Draufsicht: nimmt die gewaehlte Noppe weg und loescht nie Objekte der
        Ansicht (die Taste ging sonst ueber bind_all an das Hauptfenster). In Eingabefeldern bleibt sie dort."""
        ke = self._nm_kedit
        if ke is None or e.widget.winfo_class() in ('Entry', 'TEntry', 'Text', 'Spinbox', 'TSpinbox'):
            return None
        if ke.sel is not None:
            ke.remove()
        return 'break'

    def _negmold_poll(self):
        t = self._nm_win
        if t is None:
            return
        o = self._nm_obj()
        if o is None:                                            # geloescht oder durch Rueckgaengig verschwunden
            self._negmold_close()
            return
        if o.version != self._nm_ver:                            # Figur veraendert: Vorschau neu
            self._nm_ver = o.version
            t.preview_request()
            if self._nm_kedit is not None:
                self._nm_kedit.refresh()
        self.after(400, self._negmold_poll)

    def _negmold_close(self, keep=False):
        t = self._nm_win
        if t is None or getattr(self, '_nm_applying', False):      # „Gussform machen“ rechnet: erst fertig werden lassen
            return
        self._nm_win = None
        self._nm_kedit = None
        self._nm_tri = self._nm_sec = None
        self._nm_bg = t.preview_thread() or self._nm_bg          # rechnet die Vorschau noch: die naechste Rechnung wartet
        self.b_mold.set_active(False)
        t.win.destroy()

    # ------------------------------------------------------------ Vorschau
    def _nm_inputs(self, o):
        """Was eine Rechnung im Hintergrund braucht, im Hauptfaden eingesammelt: (Schluessel, Netz der Figur oder None,
        Dreiecke der Figur, wenn das Netz erst noch gebaut werden muss - 2,6 s bei Groot, das macht der Hilfsfaden)."""
        key = (o.id, o.version)
        if self._nm_mc is not None and self._nm_mc[0] == key:
            return key, self._nm_mc[1], None
        if getattr(self, '_nm_memo_key', None) != key:           # andere Figur: neuer Zwischenspeicher (eine laufende
            self._nm_memo, self._nm_memo_key = {}, key           # Rechnung behaelt ihren alten; dieselbe Figur: weiter nutzen)
        return key, None, np.asarray(sc.world_tri_array(o)[0], dtype=np.float64)

    def _nm_mesh(self, key, M0, A):
        """Im Hilfsfaden: Netz der Figur - schon gebaut (auch von der vorigen Rechnung, auf die gewartet wurde) oder neu; gleich
        gemerkt, auch wenn das Fenster inzwischen zu ist (Pruefer 0.145.0: Schliessen + Oeffnen rechnete alles doppelt)."""
        if M0 is not None:
            return M0
        mc = self._nm_mc
        if mc is not None and mc[0] == key:
            return mc[1]
        M = hw.manifold_from_tris(A)
        self._nm_mc = (key, M)                                   # nur eine Zuweisung (kein Tk)
        return M

    def _negmold_scene(self):
        """Vorschau ohne Hintergrund (gleicher Weg wie _negmold_job, nur am Stueck)"""
        work, finish = self._negmold_job()
        return finish(work())

    def _negmold_job(self):
        """Vorschau im Hintergrund (seit 0.145.0, Nutzer an Groot mit 2 Mio. Dreiecken: nach „Dicke 2 mm“ lag das Fenster
        hinter dem Hauptfenster, mit Trennplatte war es weg - 9 s am Stueck gerechnet, Windows hielt es fuer haengend und
        ersetzte es durch ein Geisterbild). Hier im Hauptfaden nur einsammeln; work() rechnet im eigenen Faden (Netz der Figur,
        Plan, Teile, die Bild-Teile der gerade gezeigten Ansicht), finish() setzt danach im Hauptfaden Info und Hinweise.
        -> (work, finish) fuer _ToolWin.preview_setup"""
        o = self._nm_obj()
        if o is None:
            raise hw.HollowError('Die Figur der Gussform fehlt.')
        key, M0, A = self._nm_inputs(o)
        memo, st, bed = self._nm_memo, dict(self._nm_state), self.plane
        t = self._nm_win
        view = (t.pv['mode'], p3.camera_side(t.pv['yaw'])) if t is not None and t.pv is not None else None
        prev = self._nm_bg                                       # Rechnung eines geschlossenen Fensters: erst sie zu Ende

        def work():
            if prev is not None and prev.is_alive():
                prev.join()
            if self._nm_win is not t:                            # Fenster schon zu: nicht mehr rechnen (das Ergebnis verfiele)
                return None
            M = self._nm_mesh(key, M0, A)
            try:
                P = nm.plan(M, st, memo)
                if self._nm_win is not t:
                    return None
                r = nm.make(P, bed=bed, preview=True)            # gleich bauen: die Info nennt das Filament
            except nm.NegMoldError as ex:
                raise hw.HollowError(str(ex))
            build = self._negmold_builder(P, r)
            cache = {}
            if view is not None:
                mode, side = view
                try:
                    cache[(mode, side if mode == 'cut' else None)] = p3.items_of(build(mode, side), True)
                except Exception:   # noqa - dann zeichnet die Vorschau sie selbst
                    pass
            return M, P, r, build, cache

        def finish(res):
            if res is None:
                raise hw.HollowError('Die Figur der Gussform fehlt.')
            M, P, r, build, cache = res
            self._nm_last = P
            bb = np.array([np.asarray(m.bounding_box()) for _k, m, _c in nm.scene_parts(r)['halves']])
            self._nm_ext = (bb[:, :3].min(0), bb[:, 3:].max(0))
            warn = '\n'.join('⚠ ' + i18n.T(txt) % args for txt, args in P['warn'])
            if self._nm_win is not None:
                self.after_idle(lambda w=self._nm_win: w.error(warn) if w is self._nm_win else None)
            return dict(build=build, info=self._negmold_text(P, r), edges=True, cache=cache)
        return work, finish

    def _negmold_builder(self, P, r):
        """-> build(Modus, Blick-Seite) = [(Netz, Farbe)] fuer die Vorschau (ohne Tk - auch im Hilfsfaden)"""
        def build(mode, side):
            if mode == 'xray':
                return nm.xray(P, r)
            if mode == 'print':
                return [(m, c) for _k, m, c in r['print']]
            S = nm.scene_parts(r)                                 # mit Trennplatte in der Lage des Silikongusses (0.144.0)
            solid = nm._union([q[0] for q in S['solids']])
            pairs = [(m, c) for _k, m, c in S['halves']] + [(S['plate'], nm.COL_PLATE)] + \
                [(q[0], q[1]) for q in S['solids']] + [(c - solid, nm.COL_SIL) for c in S['cav']] + \
                [(c, nm.COL_CLIP_P if r.get('asm') else nm.COL_CLIP) for c in S['clips']] + \
                [(c, nm.COL_CLAMP) for c in S['clamps']]
            bbs = np.array([np.asarray(m.bounding_box()) for _k, m, _c in S['halves']])
            lo, hi = bbs[:, :3].min(axis=0), bbs[:, 3:].max(axis=0)
            return self._pv_cut(pairs, nm._box(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]), side)
        return build

    def _negmold_fill(self, P):
        """Text "Silikon: … ml ≈ … g" (1 ml = 1000 mm3)"""
        ml, dens = P['vol']['sil'] / 1000.0, P['d']['density']
        nd = 1 if ml >= 10.0 else 2
        return i18n.T('Silikon: %s ml ≈ %s g (Dichte %s g/cm³)') % (_num(ml, nd), _num(ml * dens, nd), _num(dens, 2))

    def _negmold_text(self, P, r=None):
        T = i18n.T
        st = P['d']

        def mm(v):                                               # wie eingetippt, ohne Nullen am Ende (1,25 bleibt 1,25)
            return _num(v, 2).rstrip('0').rstrip('.')
        fb = P['floor'].bounds()
        dx, dy = fb[2] - fb[0], fb[3] - fb[1]
        if P['deg']:
            dx, dy = dy, dx
        s = self._negmold_fill(P)
        s += '\n' + T('Haut %s mm (überall mindestens %s mm), %s mm über der Figur; oben offen: %d Öffnung(en)') % (
            _num(st['skin'], 1), _num(st['skin'] * nm.MIN_FRAC, 1), _num(st['top'], 1), P['n_open'])
        if P.get('vents'):                                       # seit 0.146.0: duenne Entlueftungen statt teurer Haelse
            s += T(', %d Entlüftung(en) Ø %s mm') % (len(P['vents']), mm(2.0 * nm.VENT_R))
        if P.get('mouth'):                                       # seit 0.154.0 (wirkliche Masse)
            f = max(P['mouth'], key=lambda q: q['r'])
            w = _num(2.0 * f['r'], 1 if st['mouth_d'] else 0)
            s += T(', Einguss %s mm (+%s ml)') % ('%s × %s' % (_num(2.0 * (f['r'] + f['l']), 0), w) if f['l'] > 0.5 else 'Ø ' + w,
                                                 _num(sum(q['ml'] for q in P['mouth']), 1))
        if P['chan'][0]:
            s += T(', %d Fließkanäle (+%s ml)') % (P['chan'][0], _num(P['chan'][1], 1))
        if st['skin'] < 3.0:                                     # seit 0.130.3 ab 1 mm
            s += '\n' + T('Dünne Haut: biegsamer beim Entformen, reißt aber leichter - dünnflüssiges Silikon langsam '
                          'eingießen, damit es den engen Spalt ganz füllt')
        s += '\n' + T('Form %s × %s × %s mm, Wand %s mm') % (_num(dx, 1), _num(dy, 1), _num(P['ztop'] - P['zp'], 1),
                                                          _num(st['wall'], 1))
        if r is not None:
            s += T(', Filament: Hälften %s cm³, Platte %s cm³') % (_num(r['v_print'] / 1000.0, 1),
                                                                 _num(r['plate'].volume() / 1000.0, 1))
        if P['sk']['cs'] is not None:
            regs = P['sk']['regions']
            b = max(regs, key=lambda q: q['cs'].area())['cs'].bounds()
            sx, sy = b[2] - b[0], b[3] - b[1]
            if P['deg']:
                sx, sy = sy, sx
            if len(regs) == 1:
                s += '\n' + T('Sockel-Öffnung %s × %s mm, %s mm über der Platte') % (_num(sx, 1), _num(sy, 1),
                                                                                    _num(st['base_h'], 1))
            else:                                                # mehrere Figuren: jede ihren eigenen Sockel
                s += '\n' + T('%d Sockel (jede Figur ihren), der größte %s × %s mm, %s mm über der Platte') % (
                    len(regs), _num(sx, 1), _num(sy, 1), _num(st['base_h'], 1))
        else:
            n_ok = sum(1 for q in P['knob_st'] if q == 'ok')
            s += '\n' + T('Ohne Sockel: Die Figur steht auf der Platte, %d Noppen Ø %s × %s mm (%d ganz unter der Figur)') % (
                len(P['knob_st']), mm(st['knob_d']), mm(st['knob_h']), n_ok)
        if st['seal'] and r is not None and r.get('seal') is not None:     # seit 0.144.0
            q = r['seal']
            s += '\n' + T('Dichtleiste: %d Steg(e) je Fuge') % st['seal_n']
            s += T(', Ringe um die Standfläche') if q['nr'] else T(', für Ringe um die Standfläche ist kein Platz')
            if not q['n1']:
                s += T(' - an der Fuge ist kein Platz')
            if q.get('h', 0.0) < q.get('h_want', 0.0) - 1e-6:   # Wand dahinter zu duenn (Pruefer 0.144.0)
                s += T(', Stege %s mm hoch (Wand dahinter)') % mm(q['h'])
            if q.get('wide'):                                    # aeussere Stege liegen neben der Form: dort offen
                s += T(' - Steg %s reicht seitlich über die Form hinaus (Abstand oder Breite kleiner wählen)') % ', '.join(
                    str(k) for k in q['wide'])
        if st['fill'] and P['B'].get('fr'):
            s += '\n' + T('Füllstück bis %s mm über dem tiefsten Punkt: die Haut ist unten über die ganze Standfläche offen') % (
                mm(st['fill_h']))
        if P.get('tp'):                                          # kurz halten: die rechte Spalte muss auf den Bildschirm passen
            n1, n2 = P.get('n_open2') or (0, 0)
            s += '\n' + T('Trennplatte %s mm: zwei Kammern (%d + %d Öffnungen)') % (mm(P['tp']), n1, n2)
            if r is not None:
                s += T(', %d Klemmen für den Silikonguss (dunkelblau)') % len(r['clips_p'])
                if P['B'].get('sprues'):
                    s += T(', %d Eingüsse oben') % len(P['B']['sprues'])
                if r.get('mid_loose'):
                    s += T(', %d lose Teilchen der Figur weggelassen') % r['mid_loose']
        if P.get('parts') == 4:                                  # seit 0.132.0
            s += '\n' + T('4 Teile: jede Hälfte an der Stützrippe geteilt, dort an beiden Enden %d Klemmen und %d Passkegel') % (
                2 * len(P['clip_rows']), (r or {}).get('n_cones_x', 0))
        if r is not None and r.get('n_top_small'):
            s += '\n' + T('%d kleine Klemmen oben in der Fuge') % r['n_top_small']
        if r is not None and r.get('n_top'):
            s += '\n' + T('Klemmen: %d je Seite + %d oben an der Rippe, Klammern: %d, Passkegel: %d') % (
                len(P['clip_rows']), r['n_top'], len(P['clamp_pos']), len(P['cones']))
        else:
            s += '\n' + T('Klemmen: %d je Seite, Klammern: %d, Passkegel: %d') % (
                len(P['clip_rows']), len(P['clamp_pos']), len(P['cones']))
            if r is not None and P['clip_rows'] and nm.rib_on(P):
                at_ = any(abs(f['x'] - P['rib_x']) < f['r'] + f['l'] + 5.0 for f in P['mouth'])      # dort ist die Oeffnung, keine Fuge
                s += T(' (oben an der Rippe liegt der Einguss)') if at_ else T(' (oben an der Rippe ist kein Platz für Klemmen)')
        if r is not None:
            s += '\n' + T('Füllmenge: %d g (aufgerundet + %d g)') % (r['fill_g'], nm.FILL_EXTRA)
            if r['fill_ok']:
                s += T(', steht auf der Stützrippe')
            elif st['fill_text']:
                s += T(' - für die Schrift ist auf der Rippe kein Platz') if nm.rib_on(P) else T(' - die Schrift braucht die Stützrippe')
        if r is not None and not r.get('fits', True):
            pw, pd = (self.plane[0], self.plane[1]) if isinstance(self.plane, (tuple, list)) else (self.plane, self.plane)
            s += '\n' + T('Die Teile passen nicht zusammen auf die Druckplatte (%s × %s mm) - einzeln drucken') % (
                _num(pw, 0), _num(pd, 0))
        for txt, args in P['notes']:
            s += '\n' + T(txt) % args
        return s

    # ------------------------------------------------------------ Einstellungen
    def _negmold_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0); andere Achse: Trennfläche wieder mittig (wie beim Achsen-Knopf)"""
        d = dict(d)
        if d.get('axis') != self._nm_state['axis']:
            d['cut'] = 0.0
        t = self._nm_win
        self._nm_state = nm.norm(d)
        if t is None:
            return
        y = t.canvas.yview()[0]
        self._negmold_build()
        t.canvas.yview_moveto(y)
        t.preview_request()

    def _negmold_set(self, key, value, rebuild=False):
        st = dict(self._nm_state)
        st[key] = value
        if key == 'axis':
            st['cut'] = 0.0
        self._nm_state = nm.norm(st)
        t = self._nm_win
        if t is None:
            return
        if key in ('cut', 'axis', 'plate', 'plate_t'):           # Trennebene sofort mitziehen, die Form folgt nach dem Rechnen
            t.preview_refresh()
        t.preview_request()
        if rebuild:
            y = t.canvas.yview()[0]
            self._negmold_build()
            t.canvas.yview_moveto(y)

    def _negmold_overlay(self, mode):
        """Trennebene im X-Ray (0.165.0) - nach den Einstellungen von jetzt, nicht erst nach dem Rechnen: so sieht man beim Ziehen
        am Regler sofort, wo sie die Figur teilt. Mit Trennplatte beide Seiten der Platte."""
        t, o, st = self._nm_win, self._nm_obj(), self._nm_state
        if mode != 'xray' or t is None or o is None or not t.shown('plane'):
            return None
        lo, hi = self._negmold_box()
        k = {'x': 0, 'y': 1}.get(st['axis'], 1 if hi[1] - lo[1] <= hi[0] - lo[0] else 0)      # wie nm.plan
        mid = float(lo[k] + hi[k]) / 2.0
        at = min(hi[k] - 1.0, max(lo[k] + 1.0, mid + st['cut']))
        key = (o.id, o.version)
        if self._nm_tri is None or self._nm_tri[0] != key:
            self._nm_tri = (key, np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3))
        tp = float(st['plate_t']) if st['plate'] else 0.0
        sec = (key, k, at, tp, None if self._nm_ext is None else tuple(map(tuple, self._nm_ext)))
        if self._nm_sec is None or self._nm_sec[0] != sec:
            a, b = self._nm_ext if self._nm_ext is not None else (lo - st['skin'], hi + st['skin'])
            over = p3.plane_over(k, at, a, b, self._nm_tri[1], mid, width=2.5 * t.ui.ui_factor(self))
            if tp:                                               # die Trennplatte liegt dazwischen: ihre andere Seite
                d = np.zeros(3)
                d[k] = tp
                over += [(X + d, c, w) for X, c, w in over[-2:]]
            self._nm_sec = (sec, over)
        return self._nm_sec[1]

    def _negmold_box(self):
        o = self._nm_obj()
        key = (o.id, o.version) if o is not None else None
        bc = getattr(self, '_nm_boxc', None)                     # je Figur gemerkt (seit 0.145.0: jeder Haken mit Neuaufbau
        if bc is not None and bc[0] == key:                      # las sonst 2 Mio. Dreiecke - 0,4 s, neben dem Faden 1,2 s)
            return bc[1]
        try:
            V = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3)
            self._nm_boxc = (key, (V.min(0), V.max(0)))
            return self._nm_boxc[1]
        except Exception:   # noqa - Fenster trotzdem aufbauen (Meldung kommt von der Vorschau)
            return np.array([-10.0, -10.0, -10.0]), np.array([10.0, 10.0, 10.0])

    def _negmold_build(self):
        t, st = self._nm_win, self._nm_state
        if t is None:
            return
        t.clear()
        self._nm_kedit = None
        if st['socket']:
            t.help.configure(text=i18n.T(
                'Die Haut folgt der Figur als unscharfer Doppelgänger, die Schale folgt der Haut. Die Form ist oben offen: '
                'Silikon hineingießen bis zum Rand. Danach die Figur unten durch den Sockel herausstülpen, die Haut zurück in '
                'die Hälften setzen und alles umdrehen - in den Sockel kommt der Gips. „X-Ray“: hellblau = Silikon.'))
        else:
            t.help.configure(text=i18n.T(
                'Die Haut folgt der Figur als unscharfer Doppelgänger, die Schale folgt der Haut. Die Form ist oben offen: '
                'Silikon hineingießen bis zum Rand. Ohne Sockel steht die Figur auf Noppen der Grundplatte; die Haut ist '
                'unten nur dort offen, wo die Figur auf der Platte steht. „X-Ray“: hellblau = Silikon.'))
        lo, hi = self._negmold_box()
        t.head('Silikonhaut')
        t.slider('Dicke', 1.0, 20.0, st['skin'], lambda v: self._negmold_set('skin', v), step=0.5, nd=1)
        t.slider('Unschärfe (füllt Ritzen)', 0.0, 8.0, st['blur'], lambda v: self._negmold_set('blur', v), step=0.5, nd=1)
        t.slider('Über der Figur', 2.0, 30.0, st['top'], lambda v: self._negmold_set('top', v), step=0.5, nd=1)
        t.hint('Die Haut folgt der Figur wie ein unscharfer Doppelgänger: Spalten und Ritzen füllt sie, dünner als drei '
               'Viertel der Dicke wird sie nirgends. Bis zum Rand gegossen, liegt so viel Silikon über dem höchsten Punkt '
               'der Figur - darauf steht die Form später beim Gießen des Gipses.')
        t.head('Einguss oben (für das Silikon)')
        t.chips([('round', 'Groß, rund'), ('oval', 'Langrund'), ('none', 'Keiner')], 3, {st['mouth']},
                lambda k: self._negmold_set('mouth', k, rebuild=True),
                hints={'round': 'Eine große runde Öffnung, so breit wie das obere Ende der Figur',
                       'oval': 'Ein Langloch längs der Fuge - braucht weniger Silikon',
                       'none': 'Die Öffnung folgt nur der Figur (bei Ohren und Spitzen sehr eng)'})
        if st['mouth'] != 'none':
            t.slider('Durchmesser (0 = automatisch)' if st['mouth'] == 'round' else 'Breite (0 = automatisch)', 0.0, 150.0,
                     st['mouth_d'], lambda v: self._negmold_set('mouth_d', v), step=1.0, nd=1)
            t.slider('Tiefe ab dem höchsten Punkt (0 = automatisch)', 0.0, max(10.0, float(round(hi[2] - lo[2]))), st['mouth_z'],
                     lambda v: self._negmold_set('mouth_z', v), step=1.0, nd=1)
        t.hint('Ein offenes Rund mit geraden Wänden, das Ohren und Spitzen weit umschließt - kein '
               'Trichter, der unten wieder eng wird. Bis zum Rand füllen; darauf steht die Form später beim Gießen des Gipses. '
               'Automatisch reicht die Öffnung so tief, dass das Silikon ringsum frei in die Haut läuft.')
        t.head('Fließkanäle')
        t.chips([('auto', 'Automatisch'), ('on', 'Immer'), ('off', 'Keine')], 3, {st['chan']},
                lambda k: self._negmold_set('chan', k, rebuild=True),
                hints={'auto': 'Fließkanäle nur bei dünner Haut (unter 4.5 mm)', 'on': 'Immer Fließkanäle',
                       'off': 'Keine Fließkanäle'})
        if st['chan'] != 'off':
            t.slider('Kanal-Breite', 3.0, 15.0, st['chan_w'], lambda v: self._negmold_set('chan_w', v), step=0.5, nd=1)
            t.slider('Kanal-Tiefe', 1.0, 15.0, st['chan_d'], lambda v: self._negmold_set('chan_d', v), step=0.5, nd=1)
        t.hint('Je Hälfte eine senkrechte Rinne vom Einguss bis zur Platte, am Silikon wird sie eine Rippe. Dort läuft '
               'zähes Silikon schnell nach unten, statt durch die dünne Haut zu kriechen, und die Luft steigt vor ihm her. Die '
               'Rippen halten die Haut später auch in der Schale.')
        t.head('Trennung')
        t.chips([('auto', 'Automatisch'), ('x', 'X-Achse'), ('y', 'Y-Achse')], 3, {st['axis']},
                lambda a: self._negmold_set('axis', a, rebuild=True),
                hints={'auto': 'Die Hälften ziehen quer zur längeren Seite der Figur ab',
                       'x': 'Die Hälften ziehen entlang der X-Achse ab', 'y': 'Die Hälften ziehen entlang der Y-Achse ab'})
        ext = hi - lo
        k = {'x': 0, 'y': 1}.get(st['axis'], 1 if ext[1] <= ext[0] else 0)
        half = max(0.5, ext[k] / 2.0 - 1.0)
        t.slider('Lage der Trennfläche (0 = Mitte)', -half, half, st['cut'], lambda v: self._negmold_set('cut', v), step=0.5, nd=1)
        t.hint('In „X-Ray“ ist die Trennebene violett; die Linie zeigt, wo sie die Figur teilt, gestrichelt ist die Mitte.')
        t.hint('Jede Hälfte hat keinen Hinterschnitt in ihrer Zugrichtung - sie geht ab, und die Silikonhaut passt später wieder '
               'hinein. Passkegel richten die Hälften aus.')
        t.chips([('2', '2 Teile'), ('4', '4 Teile')], 2, {str(st['parts'])},
                lambda k: self._negmold_set('parts', int(k), rebuild=True),
                hints={'2': 'Zwei Formhälften, geteilt an der Trennfläche',
                       '4': 'Jede Hälfte zusätzlich an der Stützrippe geteilt - kleinere Teile zum Drucken und Abnehmen'})
        if st['parts'] == 4:
            t.hint('4 Teile: Die Stützrippe ist die zweite Fuge - jede Hälfte ist dort noch einmal geteilt, jedes Teil zieht wie '
                   'seine Hälfte ab. An beiden Enden der Rippe halten Leisten mit Klemmen (blau) und Passkegeln die Teile zusammen, '
                   'die Klammern (orange) bleiben dort frei. Gut für lange Formen (mehrere Figuren) und kleine Druckplatten.')
        t.head('Zweiteiliges Silikon (Trennplatte)')
        t.check('Trennplatte: Mittelstück aus Figur und Platte (PETG)', st['plate'],
                lambda v: self._negmold_set('plate', v, rebuild=True))
        if st['plate']:
            t.slider('Plattendicke', 2.0, 5.0, st['plate_t'], lambda v: self._negmold_set('plate_t', v), step=0.1, nd=2)
            t.slider('Rillen rundum', 0, 3, st['rill_n'], lambda v: self._negmold_set('rill_n', v), step=1, unit='', nd=0)
            t.slider('Rillen-Breite', 0.8, 5.0, st['rill_w'], lambda v: self._negmold_set('rill_w', v), step=0.1, nd=2)
            t.slider('Rillen-Höhe', 0.3, 2.5, st['rill_h'], lambda v: self._negmold_set('rill_h', v), step=0.1, nd=2)
            t.slider('Eingüsse oben je Figur', 0, 4, st['sprue_n'], lambda v: self._negmold_set('sprue_n', v), step=1, unit='',
                     nd=0)
            t.slider('Einguss-Durchmesser', 2.0, 20.0, st['sprue_d'], lambda v: self._negmold_set('sprue_d', v), step=0.5, nd=1)
        t.hint('Ein Mittelstück - Figur und Trennplatte als EIN Teil aus PETG - teilt das Silikon in zwei '
               'Hälften. Die Figur ist dort um die Plattendicke auseinandergezogen, Hälfte 2 steht beim Silikonguss genauso weit '
               'versetzt; dafür gibt es eigene, breitere Klemmen (dunkelblau), Wanne und Klammern passen zu dieser Lage. Beide '
               'Kammern bis zum Rand füllen. Danach die Silikonhälften abziehen, zurück in die Formhälften legen, das Mittelstück '
               'weg, die Hälften mit den normalen Klemmen schließen und gießen: umgedreht durch die Standfläche oder aufrecht auf '
               'einer glatten Platte durch die Eingüsse oben. Die Rillen der Platte geben den Silikonhälften Nut und Feder - sie '
               'greifen ineinander und dichten. Der Abguss hat genau die Maße der Figur.')
        t.head('Formhälften (grün)')
        t.slider('Wandstärke', 1.6, 8.0, st['wall'], lambda v: self._negmold_set('wall', v), step=0.1, nd=1)
        t.check('Klemmen an den Leisten (blau)', st['clips'], lambda v: self._negmold_set('clips', v))
        t.slider('Klemmen je Seite', 0, nm.N_CLIPS_MAX, st['n_clips'],
                 lambda v: self._negmold_set('n_clips', v), step=1, unit='', nd=0)
        t.check('Kleine Klemmen oben in der Fuge', st['top_small'], lambda v: self._negmold_set('top_small', v))
        t.hint('Oben zwischen den Hälsen (und zwischen Leiste und erstem Hals) sitzt in jeder freien Stelle der Fuge eine '
               'kleinere Klemme - so geht die Fuge auch in der Mitte langer Formen nicht auf. Von oben aufsetzen und '
               'hinunterdrücken, bis sie bündig mit der Oberkante ist.')
        t.check('Klammern an Platte und Hälften (orange)', st['clamps'], lambda v: self._negmold_set('clamps', v))
        t.slider('Klammern je Längsseite', 0, nm.N_CLAMPS_MAX, st['n_clamps'],
                 lambda v: self._negmold_set('n_clamps', v), step=1, unit='', nd=0)
        t.hint('Klemmen je Seite und Klammern je Längsseite: 0 = automatisch (Klemmen etwa alle 20 mm, Klammern ringsum '
               'höchstens 60 mm auseinander, die äußeren nahe den Ecken). Die Klemmen von der Seite auf die Leisten schieben, '
               'bis sie fest sitzen: Die Leisten werden nach innen dicker (Keil, 3.4 Grad) - die Klemme zieht die Hälften '
               'zusammen und hält von selbst, die Einkerbungen halten sie in der Höhe. Oben an der Stützrippe sitzt auf '
               'jeder Seite eine Klemme über der Fuge: von oben aufsetzen und hinunterdrücken, bis sie bündig mit der '
               'Oberkante ist - so bleibt die Fuge auch oben dicht. Statt der Klemmen gehen auch Foldback-Klammern (ab '
               '19 mm). Die Klammern (orange) von außen über Boden und Platte schieben; ihr Keil zieht die Hälften auf die '
               'Platte - ringsum an den geraden Kanten der Wanne, damit sich nichts abhebt (auch Foldback-Klammern greifen '
               'dort). Die Schale druckt stehend ohne Stützen; kleine flache Stellen innen druckt der Drucker als Brücke.')
        if st['parts'] != 4:                                     # bei 4 Teilen ist die Rippe die zweite Fuge (immer da)
            t.check('Stützrippe quer (zum Umdrehen)', st['rib'], lambda v: self._negmold_set('rib', v))
        t.hint('Die Stützrippe steht in der Mitte quer zur Trennfuge, vom Boden bis zur Oberkante (wie im Video). Umgedreht - '
               'zum Gießen des Gipses - steht die Form so auf einem Kreuz aus Leisten, Stegen und Rippe und kippt nicht zur '
               'Seite.')
        t.head('Dichtleiste (Feder und Nut)')
        t.check('Dichtleiste an allen Fugen', st['seal'], lambda v: self._negmold_set('seal', v, rebuild=True))
        if st['seal']:
            t.slider('Stege je Fuge', 1, 3, st['seal_n'], lambda v: self._negmold_set('seal_n', v), step=1, unit='', nd=0)
            t.slider('Breite am Fuß', 1.0, 6.0, st['seal_w'], lambda v: self._negmold_set('seal_w', v), step=0.1, nd=2)
            t.slider('Höhe der Stege', 0.3, 3.0, st['seal_h'], lambda v: self._negmold_set('seal_h', v), step=0.1, nd=2)
            t.slider('Abstand zum Silikon', 0.3, 10.0, st['seal_d'], lambda v: self._negmold_set('seal_d', v), step=0.1, nd=2)
        t.hint('Dichtleisten: Entlang jeder Fuge läuft nahe am Silikon ein Steg (Feder) an Hälfte 1, '
               'Hälfte 2 hat die passende Nut - bei 4 Teilen auch an der zweiten Fuge. Dazu Ringe um die Standfläche: Steg auf '
               'der Grundplatte, Nut im Boden der Hälften. Silikon, das in eine Fuge dringt, muss um jeden Steg herum - so geht '
               'kaum etwas verloren. Die Flanken stehen 45 Grad schräg: ohne Stützen druckbar. Das Spiel steht unten bei „Spiel“.')
        t.head('Sockel (weiß) und Grundplatte (rot)')
        t.check('Sockel unter der Figur', st['socket'], lambda v: self._negmold_set('socket', v, rebuild=True))
        if st['socket']:
            t.slider('Sockel über der Platte', 1.0, 10.0, st['base_h'], lambda v: self._negmold_set('base_h', v), step=0.5, nd=1)
            t.hint('Der Sockel entsteht aus dem Fußabdruck der Figur und ist die Öffnung der Silikonhaut: durch sie wird die '
                   'Figur herausgestülpt, später wird dort gegossen. Er sitzt in der Tasche der Grundplatte, drei Stifte halten '
                   'ihn. Ohne Haken gibt es keinen Sockel: Die Figur steht direkt auf der Platte, Noppen halten sie.')
            t.slider('Sockel größer (rundum)', 0.0, 30.0, st['base_add'], lambda v: self._negmold_set('base_add', v), step=0.5,
                     nd=1)
            t.hint('Größerer Sockel = größere Öffnung in der Silikonhaut: Die Figur und später der Gips kommen leichter heraus.')
        else:
            t.hint('Ohne Sockel steht die Figur mit ihren Füßen direkt auf der Grundplatte. Noppen auf der Platte greifen in '
                   'Löcher der Figur und halten sie. Die Silikonhaut ist unten nur dort offen, wo die Figur auf der Platte '
                   'steht.')
            try:
                self._nm_kedit = _KnobEditor(self, t)
            except hw.HollowError as ex:                         # Figur nicht geschlossen: die Vorschau meldet es auch
                self._nm_kedit = None
                t.hint(i18n.T(str(ex)))
            t.hint('Draufsicht: grau die Figur, dunkler ihre Standfläche in Noppenhöhe. Klick auf eine freie Stelle setzt eine '
                   'Noppe, ziehen verschiebt sie, Rechtsklick oder Entf nimmt sie weg, Pfeiltasten schieben die gewählte um '
                   '0.1 mm (mit Umschalt 1 mm). Gelb = steht nicht ganz unter der Figur (zu wenig Wand um das Loch).')

            def knob_size(key, v):
                self._negmold_set(key, v)
                if self._nm_kedit is not None:
                    self._nm_kedit.refresh()
            t.slider('Noppen-Durchmesser', 1.0, 6.0, st['knob_d'], lambda v: knob_size('knob_d', v), step=0.1, nd=2)
            t.slider('Noppen-Höhe', 0.3, 3.0, st['knob_h'], lambda v: knob_size('knob_h', v), step=0.1, nd=2)
            t.hint('Die Löcher für die Noppen kommen als Loch-Objekt „Noppen-Löcher“ in die Figur (Noppe + Spiel). Die Figur '
                   'bleibt unverändert: Figur und Noppen-Löcher zusammen wählen und exportieren („Löcher abziehen“ = Ja) oder '
                   'gruppieren - dann drucken.')
        t.check('Spalten unter der Figur füllen (großer Einguss)', st['fill'],
                lambda v: self._negmold_set('fill', v, rebuild=True))
        if st['fill']:
            def fill_h(v):
                self._negmold_set('fill_h', v)
                if self._nm_kedit is not None:
                    self._nm_kedit.refresh()
            t.slider('Füllhöhe ab dem tiefsten Punkt', 0.5, 50.0, st['fill_h'], fill_h, step=0.5, nd=1)
        t.hint('Ein Füllstück schließt die Spalten zwischen Figur und Grundplatte - etwa '
               'zwischen den Beinen - bis zu dieser Höhe, nie über die Unterseite der Figur. Die Silikonhaut ist unten dann über '
               'die ganze Standfläche offen: dort fließt später Gips oder Wachs hinein, und das Silikon-Kreuz zwischen den Beinen '
               'wird kleiner (reicht die Höhe bis unter den Bauch, entfällt es). Mit Sockel füllt es über dem Sockel, ohne Sockel '
               'dürfen Noppen auch im Füllstück sitzen. Das Füllstück wird mit der Figur zusammen gedruckt (Objekt „Füllstück“), '
               'der Abguss bekommt es als Fuß mit.')
        t.slider('Grundplatte größer (rundum)', 0.0, 60.0, st['plate_add'], lambda v: self._negmold_set('plate_add', v),
                 step=0.5, nd=1)
        t.hint('Grundplatte und Boden der Hälften bilden eine Wanne wie im Video: ein Rechteck um die ganze Form. Silikon, '
               'das unter der Schale austritt, läuft zwischen Boden und Platte weit, bevor es den Rand erreicht. Größer = '
               'noch mehr Platz.')
        t.head('Gießen')
        t.slider('Dichte des Silikons', 0.5, 3.0, st['density'], lambda v: self._negmold_set('density', v), step=0.01,
                 unit='g/cm³', nd=2)
        t.check('Füllmenge auf die Rippe schreiben', st['fill_text'], lambda v: self._negmold_set('fill_text', v))
        t.hint('Auf die Stützrippe von Hälfte 1 kommt die Füllmenge als Schrift, 0.4 mm erhaben (stehend ohne Stützen druckbar): '
               'Silikon in g aufgerundet + 10 g. Die Dichte oben bestimmt die Gramm.')
        t.hint('Die Form ist oben offen. Über jeder Kuppe, unter der sich Luft fangen würde, geht ein Hals bis zum Rand - so '
               'kommt die Luft hinaus. Fugen vorher mit Vaseline abdichten, die Figur dünn mit Silikon einpinseln, dann '
               'das Silikon in dünnem Strahl langsam in eine Öffnung gießen, bis zum Rand. Die Silikonmenge (unter der '
               'Vorschau) enthält die Hälse, nicht die Reste im Becher.')
        t.head('Spiel')

        def tol(key, v):
            self._negmold_set(key, v)
            if key == 'tol_base' and self._nm_kedit is not None:
                self._nm_kedit.refresh()
        for key, label in TOLS:
            if key == 'tol_base' and not st['socket']:
                label = TOL_KNOB
            t.slider(label, 0.0, 1.0, st[key], lambda v, key=key: tol(key, v), step=0.01, nd=2)
        t.hint('Spiel je Seite in mm, auf 0.01 mm genau eintippbar.')
        t.head('Ablage')
        t.chips([('print', 'Druckfertig'), ('assembled', 'Zusammengebaut')], 2, {st['layout']},
                lambda v: self._negmold_set('layout', v, rebuild=True),
                hints={'print': 'Die Teile liegen druckfertig und aufgeräumt mitten auf der Druckplatte (Hälften stehend wie '
                                'zusammengebaut)',
                       'assembled': 'Die Teile stehen zusammengebaut um die Figur'})
        if st['socket']:
            t.hint('Die Figur bleibt unverändert; der Sockel sitzt unter ihr - Figur und Sockel zusammen drucken.')
        else:
            t.hint('Die Figur bleibt unverändert; die Noppen-Löcher sitzen in ihr - Figur und Noppen-Löcher zusammen '
                   'exportieren.')
        t.fit()

    # ------------------------------------------------------------ machen
    def negmold_add(self, o, P, r):
        """Alle Teile als Netz-Objekte einfuegen (ein Rueckgaengig-Schritt). Beim Bearbeiten ersetzen sie die alten, jedes an
        der Stelle seines Vorgaengers. -> Liste der neuen Objekte"""
        old = {}
        if self._nm_set:
            for x in self.objs:
                inf = self._nm_info(x)
                if inf is not None and inf.get('set') == self._nm_set:
                    old[inf.get('part')] = x
        sid = uuid.uuid4().hex[:12]
        defn = dict(P['d'])
        if defn['layout'] == 'print':
            items = list(r['print'])
        else:                                                    # mit Trennplatte: in der Lage des Silikongusses (0.144.0)
            S = nm.scene_parts(r)
            pm = bool(r.get('asm'))
            items = [('plate', S['plate'], nm.COL_PLATE)] + list(S['halves']) + \
                    [('clipp' if pm else 'clip', c, nm.COL_CLIP_P if pm else nm.COL_CLIP) for c in S['clips']] + \
                    [('clamp', c, nm.COL_CLAMP) for c in S['clamps']] + [('clip', c, nm.COL_CLIP) for c in S['spare']]
            if r.get('mid') is not None:
                items.append(('mid', r['mid'], nm.COL_MID))
        if r.get('base') is not None:
            items.append(('base', r['base'], nm.COL_BASE))
        if r.get('fill') is not None:                            # Spaltfueller: bleibt an der Figur (mit ihr drucken)
            items.append(('fill', r['fill'], nm.COL_BASE))
        if r.get('holes') is not None:                           # ohne Sockel: Loecher fuer die Noppen (Loch-Objekt)
            items.append(('holes', r['holes'], nm.COL_BASE))
        self.push_undo()
        made, count = [], {}
        for key, Mp, col in items:
            count[key] = count.get(key, 0) + 1
            part = key if key not in ('clip', 'clamp', 'clipp') else '%s%d' % (key, count[key])
            A = hw.arrays_of(Mp)
            if part in old and part not in ('base', 'holes', 'fill'):   # an die Stelle des alten Teils (Sockel usw.: an der Figur)
                Ao = np.asarray(sc.world_tri_array(old[part])[0], dtype=np.float64).reshape(-1, 3)
                A = A + (Ao.min(0) - A.reshape(-1, 3).min(0))
            x = sc.mesh_from_array(A, col, '%s %s' % (o.name, i18n.T(_part_name(key, count[key]))))
            if key == 'holes':
                x.hole = True
            x.params = dict(getattr(x, 'params', None) or {})
            x.params['negmold'] = json.dumps(dict(defn=defn, part=part, set=sid, **sc.source_ref(o)), sort_keys=True)
            made.append(x)
        for x in old.values():
            if x in self.objs:
                self.objs.remove(x)
        self.objs.extend(made)
        self._nm_set = sid
        return made

    def _nm_run(self, work, box, text):
        """work() in einem eigenen Faden (seit 0.145.0: Groot mit Trennplatte rechnet 13 s - am Stueck hielt Windows das
        Programm fuer haengend). Unten links laufen Balken (box['frac']) und Sekunden; Klicks wirken waehrenddessen nicht
        (grab wie bei der Rundung), Tasten pruefen busy. -> Ergebnis von work; seine Ausnahmen kommen hier an"""
        import threading
        from . import busy
        res = {}

        def run():
            try:
                res['v'] = work()
            except BaseException as ex:   # noqa - im Hauptfaden weiterreichen
                res['e'] = ex
        th = threading.Thread(target=run, name='HoneyCAD-Gussform', daemon=True)
        self._nm_bg = th
        busy.begin(self._busy_show, cancellable=False)
        try:
            self._prog_box.grab_set()
        except (tk.TclError, AttributeError):
            pass
        gc_hold()                                                # keine Speicherbereinigung im Faden (Tk-Variablen)
        try:
            th.start()
            busy.tick(box.get('frac'), text, force=True)
            while th.is_alive():
                th.join(0.05)
                busy.tick(box.get('frac'), text)
        finally:
            gc_release()
            busy.end()
            try:
                self._prog_box.grab_release()
            except (tk.TclError, AttributeError):
                pass
            self.progress(None)
        if 'e' in res:
            raise res['e']
        return res['v']

    def _negmold_apply(self):
        """Negative Gussform aus den Einstellungen machen; ein Rueckgaengig-Schritt. -> Liste der Teile oder None"""
        o, t = self._nm_obj(), self._nm_win
        if o is None:
            if t is not None:
                t.error('Die Figur der Gussform fehlt.')
            return None
        from . import busy
        if busy.active():                                        # rechnet schon (Doppelklick)
            return None
        key, M0, A = self._nm_inputs(o)
        memo, st, bed = self._nm_memo, dict(self._nm_state), self.plane
        prev = (t.preview_thread() if t is not None else None) or self._nm_bg     # laufende Vorschau: erst sie zu Ende
        self.configure(cursor='watch')
        self.hint('Negative Gussform entsteht …')
        self.update_idletasks()
        t0 = time.time()
        box = dict(frac=0.02)

        def work():                                              # im Hilfsfaden (seit 0.145.0): das Programm bleibt bedienbar
            if prev is not None and prev.is_alive():
                prev.join()
            M = self._nm_mesh(key, M0, A)
            box['frac'] = 0.1
            P_ = nm.plan(M, st, memo)
            box['frac'] = 0.45
            r_ = nm.make(P_, bed=bed)
            box['frac'] = 1.0
            return M, P_, r_
        self._nm_applying = True                                 # Esc/✕ schliessen das Fenster jetzt nicht (Pruefer 0.145.0)
        try:
            M, P, r = self._nm_run(work, box, 'Negative Gussform entsteht …')
            err = None
        except (nm.NegMoldError, hw.HollowError) as ex:
            P, r, err = None, None, str(ex)
        except Exception as ex:   # noqa
            P, r, err = None, None, 'Die Gussform ließ sich nicht machen (%s).' % (repr(ex)[:120])
        finally:
            self._nm_applying = False
            self.configure(cursor='')
        if r is None:
            self.hint('Negative Gussform: ' + i18n.T(err))
            if t is not None:
                t.error(err)
            return None
        if self._nm_obj() is not o:                              # waehrenddessen geloescht (Rueckgaengig)
            self.hint('Negative Gussform: ' + i18n.T('Die Figur der Gussform fehlt.'))
            return None
        made = self.negmold_add(o, P, r)
        self._negmold_close()
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        if P['d']['layout'] == 'print' and r.get('mid') is not None:     # Trennplatte (seit 0.144.0)
            msg = i18n.T('Negative Gussform mit Trennplatte: %d Teile liegen druckfertig mitten auf der Druckplatte - das '
                         'Mittelstück (Figur + Platte) aus PETG drucken') % len(made)
        elif P['d']['layout'] == 'print' and r.get('base') is not None:
            msg = i18n.T('Negative Gussform: %d Teile liegen druckfertig mitten auf der Druckplatte, der Sockel unter „%s“') % (
                len(made), o.name)
        elif P['d']['layout'] == 'print':
            msg = i18n.T('Negative Gussform: %d Teile liegen druckfertig mitten auf der Druckplatte, die Noppen-Löcher in „%s“'
                         ) % (len(made), o.name)
        else:
            msg = i18n.T('Negative Gussform: %d Teile stehen zusammengebaut um „%s“') % (len(made), o.name)
        msg += ' - ' + self._negmold_fill(P)
        if P['warn']:
            txt, args = P['warn'][0]
            msg += ' - ' + i18n.T('bitte prüfen: %s') % (i18n.T(txt) % args)
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return made
