# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Duplikation (Taste O / Knopf), Bedienung. Am gewaehlten Objekt erscheinen:
  * Pfeile fuer X, Y und Z: ziehen = Kopien in einer Reihe, sauber Kante an Kante.
  * drei Ringe um den Drehpunkt: ziehen = Kopien im Kreis (Winkel je Stueck kommt von selbst, bis zum vollen Kreis).
  * der Drehpunkt (Kreuz im Kreis), anfangs in der Mitte: ziehen verschiebt ihn gerade entlang X oder Y, immer auf dem
    eingestellten Raster der Platte (seit 0.186.0, Nutzer); dazu die Mitte des Teils, mit Strg seine Kanten.
  * Shift gedrueckt: es entstehen keine Kopien, das Teil wird durchgehend erweitert (hc/dupl.py: Lin, Rot, Muster, sweep).
Loslassen setzt ab (ein Schritt Rueckgaengig). Danach lassen sich Stueckzahl, Abstand, Winkel und Laenge im Feld neben dem Icon noch
aendern - wie Blenders "Adjust Last Operation"; auch das bleibt derselbe Rueckgaengig-Schritt.

Tempo: Kopien in der Vorschau sind Klone mit gemeinsamem Netz - auf der Grafikkarte liegt es nur einmal, je Kopie kommt eine Lage dazu.
Beim Erweitern wird einmal aufgetrennt; beim Ziehen bewegen sich dann nur die Teile. Genau gerechnet wird beim Loslassen.
Als Mixin fuer die App (self.dupl = None | dict)."""
import math
import tkinter as tk

import numpy as np

from . import dupl as D, scene as sc
from .i18n import T
from .render import closest_on_line, ray_plane_z

COL = ('#e0584f', '#2fb35a', '#3b82f0')         # X, Y, Z wie ueberall
NAMES = ('X', 'Y', 'Z')
SHIFT_COL = '#ffd400'
RING = 62.0             # Radius der Ringe (Bildpunkte)
PT = 9.0                # Radius des Drehpunkts
PATTERN_TRIS = 300000   # darueber wird nicht nach Mustern gesucht (dauert zu lange)
SLOW_TRIS = 250000      # ab hier: Sanduhr zeigen
_C, _S = np.cos(np.linspace(0.0, 2 * math.pi, 73)), np.sin(np.linspace(0.0, 2 * math.pi, 73))


def _num(v, nd=3):
    """Zahl ohne ueberfluessige Nullen"""
    s = ('%.*f' % (nd, float(v))).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


class DuplMixin:
    def _dupl_init(self):
        self.dupl = None
        self._du_pan = None
        for ks in ('Shift_L', 'Shift_R'):
            self.bind_all('<KeyPress-%s>' % ks, lambda e: self._dupl_mod(True), add='+')
            self.bind_all('<KeyRelease-%s>' % ks, lambda e: self._dupl_mod(False), add='+')

    def _dupl_mod(self, on):
        """Shift gedrueckt / losgelassen: erweitern statt kopieren - auch mitten im Ziehen"""
        st = self.dupl
        if st is None or st['shift'] == bool(on):
            return
        st['shift'] = bool(on)
        self._dupl_panel_shift()
        d = self.drag
        if d and d.get('mode') == 'dupl' and d.get('on') and d.get('last') and d['what'] != 'piv':
            self._dupl_apply(*d['last'])
        else:
            self.request_redraw()

    # ---- ein / aus
    def cmd_dupl_toggle(self):
        if self.dupl is not None:
            self._dupl_off()
            return
        if self.place:
            return
        if not self.sel:
            self.nein('Duplikation: erst ein Objekt auswählen, dann O drücken')
            return
        if any(o.locked for o in self.sel):
            self.nein('Duplikation: ein gewähltes Objekt ist gesperrt (Strg+L zum Entsperren)')
            return
        for on, off in ((self.mirror is not None, self._mirror_off), (self.dock is not None, self._dock_off), (bool(self.align), self._align_exit),
                        (bool(self.selr), self._selr_exit), (bool(self.bend), self._bend_off), (self.deform is not None, self._deform_finish),
                        (self.tbend is not None, self._textbend_off)):
            if on:
                off()
        self.tfit = None
        self.dupl = dict(shift=False, piv=None, hover=None, hit=[], last=None, gap=0.0, ids=frozenset(o.id for o in self.sel), pattern=True)
        try:
            self.b_dupli.set_active(True)
        except Exception:  # noqa
            pass
        self._lift_clear()
        self._dupl_panel()
        self.hint('Duplikation AN: Pfeil ziehen = Kopien in einer Reihe · Ring ziehen = Kopien im Kreis · Punkt ziehen = Drehpunkt verschieben · '
                  'Shift = erweitern · O / Esc = aus')
        self.request_redraw()

    def _dupl_off(self, quiet=False):
        if self.dupl is None:
            return
        self._dupl_cancel_drag()
        if not quiet:
            self._dupl_commit()                             # angefangene Zahl nicht verlieren
        self.dupl = None
        self._dupl_panel_close()
        try:
            self.b_dupli.set_active(False)
        except Exception:  # noqa
            pass
        self.canvas.configure(cursor='arrow')
        if not quiet:
            self.hint('Duplikation ausgeschaltet')
        self.request_redraw()

    def _dupl_cancel_drag(self):
        """Laufendes Ziehen abbrechen: es ist noch nichts veraendert, nur die Vorschau verschwindet. -> war etwas im Gang?"""
        d = self.drag
        if not (d and d.get('mode') == 'dupl'):
            return False
        if d['what'] == 'piv' and self.dupl is not None:
            self.dupl['piv'] = d['piv0']
        self.drag = None
        self._end_interact_later()
        self.canvas.configure(cursor='arrow')
        self.request_redraw()
        return True

    def _dupl_esc(self):
        """Esc: erst das Ziehen abbrechen, dann den Modus beenden"""
        if not self._dupl_cancel_drag():
            self._dupl_off()

    def _dupl_fremd(self):
        """Hat inzwischen ein anderes Werkzeug uebernommen (Spiegeln, Ausrichten, neue Kachel ...)?"""
        return bool(self.mirror is not None or self.dock is not None or self.align or self.selr or self.bend or self.place or self.deform is not None
                    or self.tbend is not None or self.tfit is not None or getattr(self, '_surf_mode', None))

    def _dupl_sel_changed(self):
        """Aus _selection_changed: nichts mehr gewaehlt = aus; anderes Teil gewaehlt = Drehpunkt wieder in die Mitte"""
        st = self.dupl
        if not self.sel:
            self._dupl_off(quiet=True)
            return
        ids = frozenset(o.id for o in self.sel)
        if ids != st['ids']:
            if not ids & st['ids']:
                st['piv'] = None
            st['ids'] = ids
        self._dupl_panel()

    # ---- Geometrie
    def _dupl_movers(self):
        return [o for o in self.sel if not o.locked and not o.hidden]

    def _dupl_box(self):
        mn, mx = self._sel_box()
        return np.array(mn, dtype=np.float64), np.array(mx, dtype=np.float64)

    def _dupl_piv(self):
        p = self.dupl['piv']
        if p is not None:
            return np.array(p, dtype=np.float64)
        mn, mx = self._dupl_box()
        return 0.5 * (mn + mx)

    def _dupl_ppm(self, P):
        """Bildpunkte je mm an der Stelle P (quer zum Blick)"""
        cam = self.cam
        a = cam.project(tuple(P))
        b = cam.project(tuple(P[i] + cam.r[i] for i in range(3)))
        if not a or not b:
            return None
        return max(1e-6, math.hypot(b[0] - a[0], b[1] - a[1]))

    def _dupl_ring_pts(self, P, i, r):
        """Ring um P quer zur Achse i als Liste von Bildlinien (nur die dem Betrachter zugewandte Haelfte) und ob er ganz zu sehen ist"""
        cam = self.cam
        j, k = (i + 1) % 3, (i + 2) % 3
        Q = np.tile(P, (73, 1))
        Q[:, j] += r * _C
        Q[:, k] += r * _S
        pr = cam.project(tuple(P))
        look = np.asarray(cam.ray(pr[0], pr[1])[1], dtype=np.float64)
        ln = np.linalg.norm(look)
        vis = (Q - P) @ (look / ln) <= 0.06 * r
        full = bool(vis.all()) or abs(look[i]) / ln > 0.965
        if full:
            vis[:] = True
        pts = [cam.project(tuple(q)) if v else None for q, v in zip(Q, vis)]
        runs, cur = [], []
        for p in pts:
            if p is None:
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
            else:
                cur.append((p[0], p[1]))
        if len(cur) > 1:
            runs.append(cur)
        if len(runs) == 2 and pts[0] is not None and pts[-1] is not None:      # am Winkel 0 zusammensetzen
            runs = [runs[1][:-1] + runs[0]]
        return runs, full

    def _dupl_arrows(self):
        """Pfeile: [(Achse, Vorzeichen, Fusspunkt (Welt), Bildpunkt, Bildrichtung)] - nahe am Objekt, aber ausserhalb der Ringe"""
        cam = self.cam
        from . import ui
        mn, mx = self._dupl_box()
        cen, half = 0.5 * (mn + mx), 0.5 * (mx - mn)
        piv = self._dupl_piv()
        ps = cam.project(tuple(piv))
        ppm = self._dupl_ppm(cen)
        out = []
        if ppm is None:
            return out
        rad = (RING + 9.0) * ui.OV
        for i, sg in ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1)):
            a = np.zeros(3)
            a[i] = sg
            dist = half[i] + 7.0 * ui.OV / ppm
            q0, q1 = cam.project(tuple(cen + a * dist)), cam.project(tuple(cen + a * (dist + max(1.0, 30.0 / ppm))))
            if not q0 or not q1:
                continue
            dx, dy = q1[0] - q0[0], q1[1] - q0[1]
            ln = math.hypot(dx, dy)
            if ln < 5.0:
                continue                                     # Achse zeigt auf den Betrachter
            ux, uy = dx / ln, dy / ln
            x, y = q0[0], q0[1]
            if ps and math.hypot(x - ps[0], y - ps[1]) < rad:    # im Ring: entlang der Achse nach aussen
                bx, by = x - ps[0], y - ps[1]
                b = bx * ux + by * uy
                t = -b + math.sqrt(max(0.0, b * b - (bx * bx + by * by - rad * rad)))
                dist += t * max(1.0, 30.0 / ppm) / ln
                q0 = cam.project(tuple(cen + a * dist))
                if not q0:
                    continue
                x, y = q0[0], q0[1]
            out.append((i, sg, cen + a * dist, (x, y), (ux, uy)))
        return out

    @staticmethod
    def _dupl_arrow_poly(x, y, ux, uy, s):
        nx, ny = -uy * s, ux * s
        a1 = (x + ux * 15 * s, y + uy * 15 * s)
        a2 = (x + ux * 30 * s, y + uy * 30 * s)
        return [x + nx * 3, y + ny * 3, a1[0] + nx * 3, a1[1] + ny * 3, a1[0] + nx * 8.5, a1[1] + ny * 8.5, a2[0], a2[1],
                a1[0] - nx * 8.5, a1[1] - ny * 8.5, a1[0] - nx * 3, a1[1] - ny * 3, x - nx * 3, y - ny * 3]

    # ---- Zeichnen
    def _dupl_split(self, objs):
        """Aus _redraw_main: beim Erweitern steht statt der gewaehlten Teile die Vorschau da"""
        d = self.drag
        h = d.get('hide') if d and d.get('mode') == 'dupl' else None
        return [o for o in objs if id(o) not in h] if h else objs

    def _dupl_prev(self):
        d = self.drag
        return d.get('prev') or [] if d and d.get('mode') == 'dupl' else []

    def _draw_dupl(self):
        from . import ui
        st, c, cam = self.dupl, self.canvas, self.cam
        st['hit'] = []
        if not self._dupl_movers():
            return
        d = self.drag if self.drag and self.drag.get('mode') == 'dupl' else None
        busy = bool(self.drag) and d is None                 # Kamera dreht oder Objekt wird verschoben: Griffe nur zeigen
        ext, s = st['shift'], ui.OV
        piv = self._dupl_piv()
        p = cam.project(tuple(piv))
        ppm = self._dupl_ppm(piv)
        act = (d['what'], d.get('axis'), d.get('sign')) if d else None
        on = bool(d and d.get('on'))
        edge = SHIFT_COL if ext else '#1a1a1a'
        if p and ppm:
            x, y = p[0], p[1]
            r = RING * s / ppm
            for i in range(3):                                   # Drehringe
                if on and act[:2] != ('rot', i):
                    continue
                hot = st['hover'] == ('rot', i, 0) or (d is not None and act[:2] == ('rot', i))
                runs, full = self._dupl_ring_pts(piv, i, r)
                for run in runs:
                    f = [v for q in run for v in q]
                    if len(f) < 4:
                        continue
                    arrow = {} if full else dict(arrow='both', arrowshape=(11 * s, 13 * s, 6 * s))
                    c.create_line(f, fill=edge, width=(7 if hot else 5) * s, capstyle='round', joinstyle='round', tags='dupl',
                                  **({} if full else dict(arrow='both', arrowshape=(13 * s, 15 * s, 8 * s))))
                    c.create_line(f, fill=COL[i], width=(4 if hot else 2.5) * s, capstyle='round', joinstyle='round', tags='dupl', **arrow)
                    st['hit'].append((('rot', i, 0), run))
            if on and act[0] == 'rot':
                self._draw_dupl_turn(d, piv, p, ppm)
            if on and act[0] == 'piv':
                self._draw_dupl_pivline(d, piv, p)
            elif st['piv'] is not None and not on:               # Drehpunkt verschoben: Linie zur Mitte
                mn, mx = self._dupl_box()
                q = cam.project(tuple(0.5 * (mn + mx)))
                if q and math.hypot(q[0] - x, q[1] - y) > 6:
                    c.create_line(q[0], q[1], x, y, fill='#1a1a1a', width=3 * s, tags='dupl')
                    c.create_line(q[0], q[1], x, y, fill='#ffffff', width=1.4 * s, dash=(5, 4), tags='dupl')
        if not on or act[0] == 'lin':                            # Pfeile
            for i, sg, _P, (ax, ay), (ux, uy) in self._dupl_arrows():
                if on:
                    if (i, sg) != (d['axis'], d['sign']):
                        continue
                    q = cam.project(tuple(d['A'] + d['dist'] * np.eye(3)[i]))
                    if not q:
                        continue
                    ax, ay = q[0], q[1]
                hot = st['hover'] == ('lin', i, sg) or (d is not None and act == ('lin', i, sg))
                poly = self._dupl_arrow_poly(ax, ay, ux, uy, s * (1.15 if hot else 1.0))
                c.create_polygon(poly, fill=COL[i], outline=edge, width=(2.6 if ext else 1.5) * s, joinstyle='round', tags='dupl')
                st['hit'].append((('lin', i, sg), [(ax, ay), (ax + ux * 30 * s, ay + uy * 30 * s)]))
        if p and ppm and not (on and act[0] == 'lin'):
            hot = st['hover'] == ('piv', 0, 0) or (d is not None and act[0] == 'piv')
            r = PT * s * (1.2 if hot else 1.0)
            c.create_oval(x - r, y - r, x + r, y + r, fill='#ffd24a' if hot else '#ffffff', outline='#1a1a1a', width=2 * s, tags='dupl')
            for ux, uy in ((1, 0), (0, 1)):
                c.create_line(x - ux * r * 0.62, y - uy * r * 0.62, x + ux * r * 0.62, y + uy * r * 0.62, fill='#1a1a1a', width=1.6 * s, tags='dupl')
            c.create_oval(x - 2.2 * s, y - 2.2 * s, x + 2.2 * s, y + 2.2 * s, fill='#d9362b', outline='', tags='dupl')
            st['hit'].insert(0, (('piv', 0, 0), [(x, y)]))
        if on and d.get('text'):
            self._dupl_label(d['text'], d['last'][0], d['last'][1])
        if busy:
            st['hit'] = []

    def _dupl_label(self, text, x, y):
        from . import ui
        c, s = self.canvas, ui.OV
        W, H = c.winfo_width(), c.winfo_height()
        t = c.create_text(x + 20 * s, y - 24 * s, anchor='w', text=text, fill='#1f2430', font=ui.FONT_B, tags='dupl')
        b = c.bbox(t)
        dx = min(0, W - 10 - b[2] - 8)
        dy = max(0, 8 - b[1] + 4) + min(0, H - 8 - b[3])
        c.move(t, dx, dy)
        r = c.create_rectangle(b[0] - 8 + dx, b[1] - 4 + dy, b[2] + 8 + dx, b[3] + 4 + dy, fill=SHIFT_COL if self.dupl['shift'] else '#ffffff',
                               outline='#9aa3b2', tags='dupl')
        c.tag_lower(r, t)

    def _draw_dupl_turn(self, d, piv, p, ppm):
        """Beim Drehen: Bahn der Mitte um den Drehpunkt und der gedrehte Winkel"""
        from . import ui
        c, cam, s, i = self.canvas, self.cam, ui.OV, d['axis']
        j, k = (i + 1) % 3, (i + 2) % 3
        rad = max(float(np.hypot(*(d['cen'] - piv)[[j, k]])), RING * s / ppm)
        if rad > RING * s / ppm * 1.05:
            f = []
            for co, si in zip(_C[::2], _S[::2]):
                q = np.array(piv)
                q[j] += rad * co
                q[k] += rad * si
                pr = cam.project(tuple(q))
                if pr:
                    f += [pr[0], pr[1]]
            if len(f) >= 6:
                c.create_line(f, fill=COL[i], width=1.4 * s, dash=(4, 4), tags='dupl')
        a0 = d['a0'] if rad <= RING * s / ppm * 1.05 else math.atan2((d['cen'] - piv)[k], (d['cen'] - piv)[j])
        for a, col in ((a0, '#ffffff'), (a0 + math.radians(d['shown']), COL[i])):
            q = np.array(piv)
            q[j] += rad * math.cos(a)
            q[k] += rad * math.sin(a)
            pr = cam.project(tuple(q))
            if pr:
                c.create_line(p[0], p[1], pr[0], pr[1], fill='#1a1a1a', width=3.4 * s, tags='dupl')
                c.create_line(p[0], p[1], pr[0], pr[1], fill=col, width=1.8 * s, tags='dupl')

    def _draw_dupl_pivline(self, d, piv, p):
        """Beim Verschieben des Drehpunkts: die gerade Linie, auf der er laeuft"""
        from . import ui
        i = d.get('paxis')
        if i is None:
            return
        c, cam, s = self.canvas, self.cam, ui.OV
        mn, mx = self._dupl_box()
        L = max(float((mx - mn).max()) * 1.5, 40.0, 1.3 * abs(float(piv[i] - d['P0'][i])))
        e = np.zeros(3)
        e[i] = L
        sg = cam.segment(tuple(d['P0'] - e), tuple(d['P0'] + e))
        if sg:
            c.create_line(sg, fill='#1a1a1a', width=3 * s, tags='dupl')
            c.create_line(sg, fill=COL[i], width=1.6 * s, dash=(7, 4), tags='dupl')

    # ---- Maus
    def _dupl_hit(self, x, y):
        from . import ui
        best, lim = None, 9.0 * ui.OV
        for h, pts in self.dupl['hit']:
            if h[0] == 'piv':
                if math.hypot(x - pts[0][0], y - pts[0][1]) <= PT * ui.OV + 5:
                    return h
                continue
            P = np.asarray(pts)
            A, B = P[:-1], P[1:] - P[:-1]
            t = np.clip(((x - A[:, 0]) * B[:, 0] + (y - A[:, 1]) * B[:, 1]) / np.maximum((B * B).sum(1), 1e-9), 0.0, 1.0)
            q = float(np.hypot(A[:, 0] + t * B[:, 0] - x, A[:, 1] + t * B[:, 1] - y).min())
            if h[0] == 'lin':
                q *= 0.8                                     # Pfeile sind breiter als die Ringe
            if q < lim:
                best, lim = h, q
        return best

    def _dupl_hover(self, e):
        st = self.dupl
        sh = bool(e.state & 0x1)
        if sh != st['shift']:
            self._dupl_mod(sh)
        h = self._dupl_hit(e.x, e.y)
        if h != st['hover']:
            st['hover'] = h
            self.request_redraw()
            if h is not None:
                self.hint({'piv': 'Drehpunkt: ziehen verschiebt ihn entlang X oder Y auf dem Raster (mit Strg an die Kanten des Teils)',
                           'lin': 'Pfeil: ziehen = Kopien in einer Reihe · mit Shift = das Teil durchgehend verlängern',
                           'rot': 'Ring: ziehen = Kopien im Kreis um den Drehpunkt · mit Shift = das Teil durchgehend im Kreis erweitern'}[h[0]])
        if h is not None:
            cur = 'hand2'
        else:
            o = self._pick_obj(e.x, e.y)
            cur = 'fleur' if o is not None and o in self.sel else 'arrow'
        self.canvas.configure(cursor=cur)

    def _dupl_press(self, e):
        """True = von der Duplikation erledigt"""
        st = self.dupl
        if self._dupl_fremd():
            return False
        st['shift'] = bool(e.state & 0x1)
        self._dupl_panel_shift()
        h = self._dupl_hit(e.x, e.y)
        if h is not None and self._dupl_movers():
            self._begin_interact()
            self.drag = dict(mode='dupl', what=h[0], axis=h[1], sign=h[2], x=e.x, y=e.y, on=False, pushed=False, prev=[], hide=None, last=None,
                             piv0=st['piv'], plans={}, parts={}, copies={}, dist=0.0, shown=0.0, raw=0.0)
            self.canvas.configure(cursor='fleur')
            return True
        o = self._pick_obj(e.x, e.y)
        multi = bool(e.state & 0x5)
        if o is None:
            if not multi:
                self.sel = []
                self._selection_changed()                    # Klick ins Leere: Auswahl weg, Modus aus
            return True
        neu = o not in self.sel
        if multi and not neu:
            self.sel.remove(o)
            self._selection_changed()
            return True
        if neu:
            if o.locked:
                self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)', selten=True)
                return True
            self.sel = self.sel + [o] if multi else [o]
            self._selection_changed()
        self._move_start(o, e, neu)                          # Objekt selbst ziehen: ganz normal verschieben
        return True

    def _dupl_dbl(self, e):
        """Doppelklick: auf den Drehpunkt = zurueck in die Mitte; auf einen Griff = gleich noch einmal ziehen (Tk meldet einen schnellen
        zweiten Griff als Doppelklick)"""
        h = self._dupl_hit(e.x, e.y)
        if h is None:
            return False
        if h[0] == 'piv' and self.dupl['piv'] is not None:
            self._dupl_home()
        else:
            self._feld_fertig()
            self._dupl_press(e)
        return True

    def _dupl_begin(self, d):
        """Erste wirkliche Bewegung: alles, was waehrend des Ziehens gleich bleibt"""
        cam = self.cam
        d['objs'] = self._dupl_movers()
        d['tris'] = max(1, D.tri_count(d['objs']))
        d['cen'] = np.mean(self._dupl_box(), axis=0)
        d['size'] = self._dupl_box()[1] - self._dupl_box()[0]
        d['P0'] = self._dupl_piv()
        ro, rd = cam.ray(d['x'], d['y'])
        if d['what'] == 'lin':
            i = d['axis']
            d['A'] = next((P for j, sg, P, _q, _u in self._dupl_arrows() if (j, sg) == (i, d['sign'])), d['cen'])
            s0 = closest_on_line(tuple(d['A']), tuple(np.eye(3)[i]), ro, rd)
            if s0 is None:
                return False
            d['s0'] = s0
        elif d['what'] == 'rot':
            i = d['axis']
            look = np.asarray(rd, dtype=np.float64)
            d['edge'] = abs(look[i]) / np.linalg.norm(look) < 0.2      # Ring fast von der Seite: Winkel aus dem Weg auf dem Bildschirm
            ppm = self._dupl_ppm(d['P0']) or 1.0
            from . import ui
            r = RING * ui.OV / ppm
            j, k = (i + 1) % 3, (i + 2) % 3
            best = None
            for m in range(72):                                # angefasste Stelle des Rings (vordere Haelfte)
                q = np.array(d['P0'])
                q[j] += r * _C[m]
                q[k] += r * _S[m]
                if (q - d['P0']) @ look > 0.1 * r * np.linalg.norm(look):
                    continue
                pr = cam.project(tuple(q))
                if pr:
                    w = math.hypot(pr[0] - d['x'], pr[1] - d['y'])
                    if best is None or w < best[0]:
                        best = (w, m, pr)
            if best is None:
                return False
            m = best[1]
            q = np.array(d['P0'])
            q[j] += r * math.cos(2 * math.pi * (m + 0.5) / 72)
            q[k] += r * math.sin(2 * math.pi * (m + 0.5) / 72)
            pr = cam.project(tuple(q))
            tx, ty = pr[0] - best[2][0], pr[1] - best[2][1]
            ln = max(1e-6, math.hypot(tx, ty))
            d['tan'] = (tx / ln, ty / ln, ln / 2.5)            # Richtung und Bildpunkte je Grad
            d['a0'] = 2 * math.pi * m / 72
            if not d['edge']:
                a = self._dupl_angle(d, d['x'], d['y'])
                if a is None:
                    d['edge'] = True
                else:
                    d['a_prev'] = d['a0'] = a
        else:
            d['sx'] = [closest_on_line(tuple(d['P0']), tuple(np.eye(3)[i]), ro, rd) for i in (0, 1)]
        return True

    def _dupl_angle(self, d, x, y):
        """Winkel des Zeigers um den Drehpunkt in der Ebene des Rings (rad) oder None"""
        i = d['axis']
        o, v = self.cam.ray(x, y)
        if abs(v[i]) < 1e-6:
            return None
        t = (d['P0'][i] - o[i]) / v[i]
        if t <= 0:
            return None
        j, k = (i + 1) % 3, (i + 2) % 3
        return math.atan2(o[k] + t * v[k] - d['P0'][k], o[j] + t * v[j] - d['P0'][j])

    def _dupl_drag(self, e):
        d = self.drag
        if not d['on']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < 4:
                return
            if not self._dupl_begin(d):
                return
            d['on'] = True
        sh = bool(e.state & 0x1)
        if sh != self.dupl['shift']:
            self.dupl['shift'] = sh
            self._dupl_panel_shift()
        d['strg'] = bool(e.state & 0x4)
        if d['what'] == 'rot':                                   # Winkel weiterzaehlen (auch ueber 180 Grad hinaus)
            if d['edge']:
                d['raw'] = ((e.x - d['x']) * d['tan'][0] + (e.y - d['y']) * d['tan'][1]) / d['tan'][2]
            else:
                a = self._dupl_angle(d, e.x, e.y)
                if a is not None:
                    d['raw'] += math.degrees((a - d['a_prev'] + math.pi) % (2 * math.pi) - math.pi)
                    d['a_prev'] = a
            d['raw'] = max(-420.0, min(420.0, d['raw']))
        self._dupl_apply(e.x, e.y)

    def _dupl_apply(self, x, y):
        """Zeigerstand (x, y) in Vorschau umsetzen"""
        d = self.drag
        d['last'] = (x, y)
        if d['what'] == 'piv':
            self._dupl_move_piv(d, x, y)
            return
        if d['what'] == 'lin':
            ro, rd = self.cam.ray(x, y)
            s = closest_on_line(tuple(d['A']), tuple(np.eye(3)[d['axis']]), ro, rd)
            if s is None:
                return
            d['dist'] = s - d['s0']
        d['spec'] = None
        try:
            if self.dupl['shift']:
                self._dupl_try_ext(d)
            else:
                self._dupl_try_copies(d)
        except Exception as ex:   # noqa - Vorschau darf nie die Maus blockieren
            import sys
            print('Duplikation, Vorschau:', repr(ex), file=sys.stderr)
            d['prev'], d['hide'], d['spec'], d['text'] = [], None, None, ''
        self.request_redraw()

    def _dupl_max(self, d):
        """So viele Kopien sind hoechstens moeglich, ohne dass die Ansicht traege wird"""
        return max(1, min(D.MAX_N // max(1, len(d['objs'])) - 1, D.MAX_TRIS // d['tris'] - 1))

    def _dupl_step(self, d):
        """Winkel je Stueck fuer diesen Ring (einmal je Ziehen gerechnet)"""
        if 'step' not in d:
            d['step'] = D.auto_step(d['objs'], d['P0'], np.eye(3)[d['axis']])
        return d['step']

    def _dupl_try_copies(self, d):
        d['bad'] = False
        i, lim = d['axis'], self._dupl_max(d)
        base = d['objs']
        if d['what'] == 'lin':
            step = max(0.01, float(d['size'][i]) + self.dupl['gap'])
            n = int(math.floor(abs(d['dist']) / step + 0.5))
            sg = 1 if d['dist'] >= 0 else -1
            capped = n > lim
            n = min(n, lim)
            key, make = ('lin', sg), lambda k0, k1: D.copies_lin(base, np.eye(3)[i] * step * sg, k1)[k0 * len(base):]
            d['spec'] = dict(what='lin', ext=False, axis=i, sign=sg, n=n, gap=self.dupl['gap'], size=float(d['size'][i]))
            d['text'] = T('%d Stück') % (n + 1) + '  ·  %s mm' % _num((n + 1) * step - self.dupl['gap'], 2)
        else:
            step = self._dupl_step(d)
            full = max(1, int(math.floor(360.0 / step + 1e-6)))
            tot = d['raw']
            sg = 1 if tot >= 0 else -1
            n = min(full - 1, int(math.floor(abs(tot) / step + 0.5)))
            capped = n > lim
            n = min(n, lim)
            d['shown'] = sg * min(360.0, abs(tot))
            key, make = ('rot', sg), lambda k0, k1: D.copies_rot(base, d['P0'], np.eye(3)[i], step * sg, k1)[k0 * len(base):]
            d['spec'] = dict(what='rot', ext=False, axis=i, sign=sg, n=n, step=step, piv=d['P0'])
            d['text'] = T('%d Stück') % (n + 1) + '  ·  %s°' % _num(step * n) + ('  ·  ' + T('voller Kreis') if n == full - 1 and abs(full * step - 360) < 1e-6 else '')
        have = d['copies'].setdefault(key, [])
        if len(have) < n * len(base):                            # nur die fehlenden Kopien anlegen
            have += make(len(have) // len(base), n)
        d['prev'], d['hide'] = have[:n * len(base)], None
        if capped and not d.get('said'):
            d['said'] = True
            self.hint('Mehr Kopien auf einmal würden die Ansicht bremsen. Tipp: erst gruppieren oder zusammenfügen, dann weiter duplizieren')

    # ---- Erweitern: Vorschau aus Teilen, die sich nur bewegen
    def _dupl_plan(self, d, end):
        """Schnittstelle (einmal je Ziehen und Ende)"""
        key = (d['what'], end)
        pl = d['plans'].get(key)
        if pl is None:
            slow = d['tris'] > SLOW_TRIS
            if slow:
                self.canvas.configure(cursor='watch')
                self.hint('Einen Moment, das große Netz wird aufgetrennt …')
                self.update_idletasks()
            if d['what'] == 'lin':
                pl = D.plan_lin(d['objs'], np.eye(3)[d['axis']], end, pattern=d['tris'] <= PATTERN_TRIS)
            else:
                pl = D.plan_rot(d['objs'], d['P0'], np.eye(3)[d['axis']])
            d['plans'][key] = pl
            if slow:
                self.canvas.configure(cursor='fleur')
        return pl

    @staticmethod
    def _dupl_mesh(src, A, ci, names):
        """Dreiecke -> Vorschau-Objekt in der Farbe von src (None, wenn leer)"""
        if not len(A):
            return None
        cols = None if len(names) == 1 else [names[k] for k in np.clip(ci, 0, len(names) - 1)]
        q = sc.mesh_from_array(np.asarray(A, dtype=np.float64), names[0], src.name, cols)
        q.hole = src.hole
        return q

    def _dupl_use_pattern(self, pl):
        return bool(self.dupl['pattern'] and pl.get('pattern') and pl['pattern']['long'])

    def _dupl_try_ext(self, d):
        d['bad'] = False
        if any(o.kind == 'image' for o in d['objs']):
            d['prev'], d['hide'], d['spec'], d['text'], d['bad'] = [], None, None, T('Bilder lassen sich nicht erweitern'), True
            return
        i, base = d['axis'], d['objs']
        a = np.eye(3)[i]
        if d['what'] == 'lin':
            end = 1 if d['dist'] >= 0 else -1
            pl = self._dupl_plan(d, end)
            raw = abs(d['dist'])
            if self._dupl_use_pattern(pl):
                per = pl['pattern']['p']
                k = min(int(math.floor(raw / per + 0.5)), max(1, int(400.0 / max(1e-6, per / max(1e-6, pl['size'])))))
                spec, dd = dict(periods=k), k * per
                d['text'] = '+%s mm  ·  ' % _num(dd, 2) + T('%d × Muster') % k
            else:
                sn = float(self.snap or 0.0) or 0.1
                dd = max(0.0, round(raw / sn) * sn)
                spec = dict(periods=None)
                d['text'] = '+%s mm' % _num(dd, 2)
            d['dist'] = end * raw
            d['spec'] = dict(what='lin', ext=True, axis=i, sign=end, d=dd, plan=pl, **spec) if dd > 0 else None
            d['prev'], d['hide'] = (self._dupl_lin_parts(d, pl, end, dd, spec['periods']), set(map(id, base))) if dd > 0 else ([], None)
            return
        pl = self._dupl_plan(d, 1)
        deg = float(round(max(-360.0, min(360.0, d['raw']))))
        if abs(deg) >= 357.0:
            deg = math.copysign(360.0, deg)
        d['shown'] = deg
        d['text'] = '%s°' % _num(deg) + ('  ·  ' + T('voller Kreis') if abs(deg) >= 360.0 else '')
        d['spec'] = dict(what='rot', ext=True, axis=i, sign=1, deg=deg, plan=pl, piv=d['P0']) if deg else None
        if not pl['one'] and all(D.sweep_prep(pl, o)[5] is None for o in base):
            d['prev'], d['hide'], d['spec'], d['text'], d['bad'] = [], None, None, T('Um diese Achse ist das Teil schon rundum gleich'), True
            return
        d['prev'], d['hide'] = (self._dupl_rot_parts(d, pl, a, deg), set(map(id, base)) if pl['one'] else None) if deg else ([], None)

    def _dupl_lin_parts(self, d, pl, end, dd, periods):
        key = ('lin', end, periods is not None)
        P = d['parts'].get(key)
        n = pl['n']
        if P is None:
            P = []
            for o in d['objs']:
                A, ci, names = D.arrays(o)
                if periods is not None:
                    from . import csg
                    M = csg.manifold_from_arrays(A, ci, repair=True)
                    tri = [D._from_mf(q) if not q.is_empty() else (np.zeros((0, 3, 3)), ci[:0]) for q in D.pattern_parts(M, n, pl['pattern'], 0.0)]
                    tri = [tri[0], tri[2], tri[1]]
                else:
                    f = D.Lin(n, pl['c'], 1.0)
                    AL, cL, AR, cR, p, q, ce = D.split(A, ci, f.height(A), f.along(A))
                    tri = [(AL, cL), (AR, cR), f.wall(p, q, ce) if len(p) else (np.zeros((0, 3, 3)), ce)]
                P.append([self._dupl_mesh(o, B, c, names) for B, c in tri])
                P[-1] += [list(q.pos) if q is not None else None for q in P[-1]]
            d['parts'][key] = P
        i = int(np.argmax(np.abs(n)))
        out = []
        for left, right, mid, pl_, pr_, pm_ in P:
            go, stay, p0 = (right, left, pr_) if end > 0 else (left, right, pl_)
            if stay is not None:
                out.append(stay)
            if go is not None:
                go.pos = list(p0)
                go.pos[i] += end * dd
                go.touch()
                out.append(go)
            if mid is None:
                continue
            if periods is None:                                  # Zwischenstueck: nur laenger ziehen
                mid.size[i] = dd
                mid.pos = list(pm_)
                mid.pos[i] = pl['c'] + end * 0.5 * dd
                mid.touch()
                out.append(mid)
            else:
                have = d['copies'].setdefault(('per', end, id(mid)), [])
                while len(have) < periods:
                    q = mid.clone(new_id=True)
                    q.pos = list(pm_)
                    q.pos[i] += pl['pattern']['p'] * (len(have) if end > 0 else -(len(have) + 1))
                    q.touch()
                    have.append(q)
                out += have[:periods]
        return out

    def _dupl_rot_parts(self, d, pl, a, deg):
        """Vorschau beim Herumfuehren: Anfang und Ende sind Klone, dazwischen stehen Tortenstuecke von 5 und 1 Grad - ebenfalls Klone.
        Beim Ziehen aendert sich so nur, wo sie liegen (deg ist immer ganzzahlig)."""
        piv = d['P0']
        P = d['parts'].get('rot')
        if P is None:
            P = []
            for o in d['objs']:
                A, ci, names = D.arrays(o)
                segs = []
                if pl['one']:
                    f = D.Rot(piv, a, pl['m'], 1.0, pl['inf']['rmax'])
                    AL, cL, AR, cR, p, q, ce = D.split(A, ci, f.height(A), f.along(A))
                    for w in (5.0, 1.0):
                        segs.append(self._dupl_mesh(o, *D.revolve_strip(p, q, ce, piv, a, w, 0.01), names) if len(p) else None)
                    P.append((o, self._dupl_mesh(o, AL, cL, names), self._dupl_mesh(o, AR, cR, names), segs))
                    continue
                import manifold3d as mf
                M, ci, names, inf, _pk, secs = D.sweep_prep(pl, o)
                secs = secs or []
                for w, n in ((5.0, 72), (1.0, 360)):
                    B = [D._from_mf(mf.Manifold.revolve(cs, n, w).transform(D._frame(piv, inf, a, phi)[1]))[0] for phi, cs in secs]
                    B = np.concatenate(B) if B else np.zeros((0, 3, 3))
                    segs.append(self._dupl_mesh(o, B, np.zeros(len(B), dtype=np.int64), names[:1]))
                P.append((o, None, None, segs))
            d['parts']['rot'] = P

        def turned(q, w):
            if q is None or not w:
                return q
            key = ('dreh', id(q), w)
            r = d['copies'].get(key)
            if r is None:
                r = d['copies'][key] = q.clone(new_id=True)
                sc.rotate_obj(r, tuple(tuple(float(v) for v in t) for t in D.rot_about(a, w)), tuple(float(v) for v in piv))
            return r
        n, w0 = int(round(abs(deg))), min(0.0, deg)
        out = []
        for o, left, right, segs in P:
            if pl['one']:
                go, stay = (right, left) if deg > 0 else (left, right)
                out += [stay, turned(go, deg)]
            else:
                out.append(turned(o, deg))
            out += [turned(segs[0], w0 + 5.0 * k) for k in range(n // 5)]
            out += [turned(segs[1], w0 + 5.0 * (n // 5) + k) for k in range(n % 5)]
        return [q for q in out if q is not None]

    # ---- Drehpunkt
    def _dupl_move_piv(self, d, x, y):
        """Drehpunkt gerade entlang X oder Y ab der Stelle, an der er angefasst wurde; Achse = Zugrichtung"""
        cam, P0 = self.cam, d['P0']
        m = (x - d['x'], y - d['y'])
        ps = cam.project(tuple(P0))
        ppm = self._dupl_ppm(P0) or 1.0
        fit = []
        for i in (0, 1):
            q = np.array(P0)
            q[i] += 30.0 / ppm
            pr = cam.project(tuple(q))
            v = (pr[0] - ps[0], pr[1] - ps[1]) if pr and ps else (0.0, 0.0)
            ln = math.hypot(*v)
            fit.append(abs(m[0] * v[0] + m[1] * v[1]) / ln if ln > 3.0 else -1.0)
        i = d.get('paxis')
        if i is None or fit[1 - i] > 1.25 * fit[i] + 4.0:
            i = 0 if fit[0] >= fit[1] else 1
        d['paxis'] = i
        ro, rd = cam.ray(x, y)
        s = closest_on_line(tuple(P0), tuple(np.eye(3)[i]), ro, rd)
        if s is None or d['sx'][i] is None:
            return
        val = P0[i] + s - d['sx'][i]
        mn, mx = self._dupl_box()
        cen = 0.5 * (mn + mx)
        # Halte: die Rasterlinien der Platte (wie beim Verschieben von Teilen) und die Mitte des Teils, der naechste gilt. Kein Magnet mit
        # Fangweite: der hielt den Punkt neben Mitte und Kanten fest, dort war das Raster nicht einstellbar. Strg: Kanten und Mitte
        if d.get('strg'):
            halt = ((float(mn[i]), 'Kante'), (float(cen[i]), 'Mitte'), (float(mx[i]), 'Kante'))
        else:
            sn = float(self.snap or 0.0) or 0.1
            halt = ((float(cen[i]), 'Mitte'), (round(round(val / sn) * sn, 6), None))
        val, name = min(halt, key=lambda h: abs(val - h[0]))
        P = np.array(P0)
        P[i] = val
        home = float(np.abs(P[:2] - cen[:2]).max()) < 1e-9
        self.dupl['piv'] = None if home else [float(v) for v in P]
        r = math.hypot(P[0] - cen[0], P[1] - cen[1])             # Stelle auf der Platte (wie Position X/Y) und Radius des Kreises
        d['text'] = '%s  %s mm' % (NAMES[i], _num(val, 2)) + ('  ·  ' + T(name) if name else '') + ('  ·  ' + T('Abstand %s mm') % _num(r, 2) if r > 1e-6 else '')
        self.request_redraw()

    # ---- Loslassen und nachtraegliches Aendern
    def _dupl_release(self, d):
        st = self.dupl
        self.canvas.configure(cursor='arrow')
        if st is None:
            return
        if not d.get('on'):
            st['hover'] = None
            if d['what'] == 'piv':
                self.hint('Drehpunkt: ziehen verschiebt ihn entlang X oder Y auf dem Raster (mit Strg an die Kanten des Teils)')
            self.request_redraw()
            return
        if d['what'] == 'piv':
            self._dupl_panel()
            self.request_redraw()
            return
        sp = d.get('spec')
        if sp and (sp['ext'] or sp['n'] > 0):
            sp['base'] = d['objs']
            self._dupl_do(sp)
        elif d.get('bad'):
            self.nein(d['text'])                                 # sagen, warum nichts geschehen ist
        self.request_redraw()

    def _dupl_build(self, sp):
        """Ausfuehren -> neue Objekte (Kopien, bzw. Ersatz fuer die Ausgangsteile)"""
        a = np.eye(3)[sp['axis']]
        if not sp['ext']:
            if sp['what'] == 'lin':
                return D.copies_lin(sp['base'], a * sp['sign'] * (sp['size'] + sp['gap']), sp['n'])
            return D.copies_rot(sp['base'], sp['piv'], a, sp['sign'] * sp['step'], sp['n'])
        if sp['what'] == 'lin':
            return D.extend_lin(sp['base'], sp['plan'], sp['d'], sp.get('periods'))
        return D.extend_rot(sp['base'], sp['plan'], sp['deg'])

    def _dupl_do(self, sp, again=False):
        """Auftrag sp ausfuehren; again: der letzte Auftrag mit geaenderten Zahlen (gleicher Rueckgaengig-Schritt). -> geklappt?"""
        slow = sp['ext'] and (sp['what'] == 'rot' or D.tri_count(sp['base']) > SLOW_TRIS)
        if slow:
            self.canvas.configure(cursor='watch')
            self.update_idletasks()
        fast, sc.FAST = sc.FAST, False                           # genau rechnen, nicht die schnelle Zieh-Fassung
        try:
            made = self._dupl_build(sp)
        except Exception as ex:   # noqa
            self.nein(T('Duplikation: das hat nicht geklappt') + ' (%s)' % (T(ex.text) % ex.a if isinstance(ex, D.DuplError) else ex))
            return False
        finally:
            sc.FAST = fast
            if slow:
                self.canvas.configure(cursor='arrow')
        if again:
            self._set_dirty(True)
            self.redo_stack.clear()
            self._dupl_back(sp)
        else:
            self.push_undo()
        base = {id(o): k for k, o in enumerate(sp['base'])}
        if sp['ext']:                                            # gleiche Nummer, gleicher Platz in der Liste
            self.objs = [made[base[id(o)]] if id(o) in base else o for o in self.objs]
            rest = [o for o in self.sel if id(o) not in base]
            self.sel = rest + made
        else:
            self.objs.extend(made)
            self.sel = list(self.sel) + made
        sp['made'], sp['snap'] = made, self.undo_stack[-1] if self.undo_stack else None
        self.dupl['last'] = sp
        self.dupl['ids'] = sp['ids'] = frozenset(o.id for o in self.sel)
        self.rep = None                                          # Strg+D beginnt neu
        self._selection_changed()
        if sp['ext']:
            self.hint('Erweitert. Das Maß lässt sich neben dem Icon noch ändern · Strg+Z nimmt es zurück')
        else:
            self.hint(T('%d Stück. Anzahl und Abstand lassen sich neben dem Icon noch ändern · Strg+G macht ein Teil daraus') % (sp['n'] + 1))
        self.request_redraw()
        return True

    def _dupl_back(self, sp):
        """Ergebnis des letzten Auftrags wieder herausnehmen (ohne Rueckgaengig-Schritt)"""
        made = {id(o): k for k, o in enumerate(sp['made'])}
        if sp['ext']:
            self.objs = [sp['base'][made[id(o)]] if id(o) in made else o for o in self.objs]
            self.sel = [sp['base'][made[id(o)]] if id(o) in made else o for o in self.sel]
        else:
            self.objs = [o for o in self.objs if id(o) not in made]
            self.sel = [o for o in self.sel if id(o) not in made]

    def _dupl_last(self):
        """Der letzte Auftrag, solange danach nichts anderes geschehen ist (sonst None)"""
        st = self.dupl
        sp = st and st['last']
        if not sp:
            return None
        if not self.undo_stack or self.undo_stack[-1] is not sp['snap'] or frozenset(o.id for o in self.sel) != sp['ids']:
            return None
        have = set(map(id, self.objs))
        if not all(id(o) in have for o in sp['made']):
            return None
        return sp

    def _dupl_change(self, **kw):
        """Zahl im Feld neben dem Icon geaendert"""
        sp = self._dupl_last()
        if sp is None:
            return
        new = dict(sp, **kw)
        if not new['ext']:
            lim = max(1, min(D.MAX_N // max(1, len(sp['base'])) - 1, D.MAX_TRIS // max(1, D.tri_count(sp['base'])) - 1))
            if new['n'] > lim:
                new['n'] = lim
                self.nein('Duplikation: mehr Kopien auf einmal würden die Ansicht bremsen. Tipp: erst gruppieren, dann weiter duplizieren')
        if self._dupl_do(new, again=True) and new['what'] == 'lin' and not new['ext']:
            self.dupl['gap'] = new['gap']
        self._dupl_panel()

    # ---- Feld neben dem Icon
    def _dupl_panel_close(self):
        p, self._du_pan = self._du_pan, None
        if p:
            try:
                p['f'].destroy()
            except tk.TclError:
                pass

    def _dupl_panel(self):
        """Feld neben dem Icon: ohne Auftrag eine kurze Erklaerung, danach die Zahlen des letzten Auftrags. Baut nur neu, wenn sich die
        Zeilen aendern - sonst werden nur die Zahlen aufgefrischt."""
        if self.dupl is None:
            return
        from . import ui
        sp = self._dupl_last()
        kind = None if sp is None else (sp['what'], sp['ext'], sp['ext'] and sp['what'] == 'lin' and bool(sp['plan'].get('pattern')), sp.get('periods') is not None)
        sig = (kind, sp and sp['axis'], self.dupl['piv'] is not None, ui.THEME_NAME, T('Shift'), T('Stück'), ui.px(self, 100))
        p = self._du_pan
        if p and p['sig'] == sig:
            self._dupl_panel_vals(sp)
            return
        self._dupl_panel_close()
        bg = ui.PANEL2
        f = tk.Frame(self.canvas, bg=bg, highlightbackground=ui.LINE, highlightcolor=ui.LINE, highlightthickness=1, padx=ui.px(self, 9),
                     pady=ui.px(self, 7), cursor='arrow')
        p = self._du_pan = dict(f=f, sig=sig, ent={}, pos=None, shift=None)
        row = [0]

        def text(t, fg=None, font=None, col=0, span=4, **kw):
            lb = tk.Label(f, text=T(t), bg=bg, fg=fg or ui.FG, font=font or ui.FONT, anchor='w', justify='left')
            lb.grid(row=row[0], column=col, columnspan=span, sticky='w', **kw)
            return lb

        def field(key, label, unit, conv, steps=False):
            text(label, span=1, padx=(0, ui.px(self, 10)))
            box = tk.Frame(f, bg=bg)
            box.grid(row=row[0], column=1, columnspan=3, sticky='w', pady=ui.px(self, 2))
            var = tk.StringVar()
            e = tk.Entry(box, textvariable=var, width=7, justify='right', bg=ui.PANEL3 if ui.THEME_NAME == 'dark' else '#ffffff', fg=ui.FG,
                         insertbackground=ui.FG, relief='flat', bd=2, font=ui.FONT_B, highlightthickness=1, highlightbackground=ui.LINE,
                         highlightcolor=ui.HONEY)
            if steps:
                ui.Btn(box, '−', lambda: self._dupl_nudge(-1), 'Ein Stück weniger', self, bg=ui.PANEL3, padx=7).pack(side='left')
            e.pack(side='left', padx=(ui.px(self, 3) if steps else 0, ui.px(self, 3)))
            if steps:
                ui.Btn(box, '+', lambda: self._dupl_nudge(1), 'Ein Stück mehr', self, bg=ui.PANEL3, padx=7).pack(side='left')
            tk.Label(box, text=unit, bg=bg, fg=ui.MUTED, font=ui.FONT).pack(side='left')
            e.bind('<Return>', lambda ev: (self._dupl_commit(), e.select_range(0, 'end'), 'break')[2])
            e.bind('<KP_Enter>', lambda ev: (self._dupl_commit(), e.select_range(0, 'end'), 'break')[2])
            e.bind('<Escape>', lambda ev: self._dupl_entry_esc())
            e.bind('<FocusIn>', lambda ev: e.select_range(0, 'end'))
            e.bind('<FocusOut>', lambda ev: self._dupl_commit())
            p['ent'][key] = [var, conv, '']
            row[0] += 1

        def buttons(items):
            box = tk.Frame(f, bg=bg)
            box.grid(row=row[0], column=0, columnspan=4, sticky='w', pady=(ui.px(self, 4), 0))
            for t, cmd, hint in items:
                ui.Btn(box, t, cmd, hint, self, bg=ui.PANEL3, padx=7).pack(side='left', padx=(0, ui.px(self, 5)))
            row[0] += 1
        if sp is None:
            box = tk.Frame(f, bg=bg)
            box.grid(row=row[0], column=0, columnspan=4, sticky='w')
            for k, (a, b) in enumerate((('Pfeil ziehen', 'Kopien in einer Reihe'), ('Ring ziehen', 'Kopien im Kreis'),
                                        ('Punkt ziehen', 'Drehpunkt verschieben'))):
                tk.Label(box, text=T(a), bg=bg, fg=ui.FG, font=ui.FONT_B, anchor='w').grid(row=k, column=0, sticky='w', padx=(0, ui.px(self, 10)))
                tk.Label(box, text=T(b), bg=bg, fg=ui.FG, font=ui.FONT, anchor='w').grid(row=k, column=1, sticky='w')
            row[0] += 1
        else:
            ax = NAMES[sp['axis']]
            text(T({('lin', False): 'Reihe entlang %s', ('rot', False): 'Kreis um %s', ('lin', True): 'Verlängert entlang %s',
                    ('rot', True): 'Im Kreis erweitert um %s'}[sp['what'], sp['ext']]) % ax, font=ui.FONT_B, fg=COL[sp['axis']])
            row[0] += 1
            if not sp['ext']:
                field('n', 'Stück', '', int, steps=True)
                if sp['what'] == 'lin':
                    field('gap', 'Lücke dazwischen', 'mm', float)
                else:
                    field('step', 'Winkel je Stück', '°', float)
                    buttons((('Kreis füllen', self._dupl_fill, 'So viele Stücke, bis der Kreis voll ist - der Winkel je Stück bleibt'),
                             ('Gleichmäßig verteilen', self._dupl_even, 'Die Stücke gleichmäßig auf den ganzen Kreis verteilen - die Anzahl bleibt')))
            elif sp['what'] == 'lin':
                if sp.get('periods') is not None:
                    field('periods', 'Wiederholungen', '', int, steps=True)
                else:
                    field('d', 'Länge dazu', 'mm', float)
                if sp['plan'].get('pattern'):
                    on = sp.get('periods') is not None
                    buttons((('Glatt verlängern' if on else 'Muster fortsetzen', self._dupl_pattern,
                              'Zwischen beiden wechseln: das Muster (Löcher, Zähne, Gewinde) ganz fortsetzen oder ein glattes Stück einsetzen'),))
            else:
                field('deg', 'Winkel', '°', float)
                buttons((('Voller Kreis', lambda: self._dupl_change(deg=360.0), 'Einmal ganz herum: der Kreis wird geschlossen'),))
        if self.dupl['piv'] is not None:
            buttons((('Drehpunkt zur Mitte', self._dupl_home, 'Drehpunkt wieder in die Mitte der Auswahl setzen'),))
        kf = tk.Frame(f, bg=bg)
        kf.grid(row=row[0], column=0, columnspan=4, sticky='w', pady=(ui.px(self, 6), 0))
        p['shift'] = tk.Label(kf, text=T('Shift'), font=('Segoe UI', 8, 'bold'), padx=ui.px(self, 6), pady=1, bd=0, highlightthickness=1,
                              highlightbackground=ui.MUTED)
        p['shift'].pack(side='left')
        tk.Label(kf, text=T('gedrückt halten: erweitern statt kopieren'), bg=bg, fg=ui.FG, font=ui.FONT, justify='left', wraplength=ui.px(self, 190)).pack(side='left', padx=(ui.px(self, 7), 0))
        self._dupl_panel_shift()
        self._dupl_panel_vals(sp)
        f.update_idletasks()
        self._dupl_panel_place()

    def _dupl_panel_shift(self):
        p = self._du_pan
        if p and p['shift'] is not None and self.dupl is not None:
            from . import ui
            on = self.dupl['shift']
            try:
                p['shift'].configure(bg=SHIFT_COL if on else (ui.PANEL3 if ui.THEME_NAME == 'dark' else '#ffffff'), fg='#1b1d23' if on else ui.FG)
            except tk.TclError:
                pass

    def _dupl_panel_vals(self, sp):
        """Zahlen in die Felder schreiben (nicht in eins, in dem gerade getippt wird)"""
        p = self._du_pan
        if not p or sp is None:
            return
        for k, ent in p['ent'].items():
            v = sp['n'] + 1 if k == 'n' else sp[k]
            t = '%d' % v if ent[1] is int else _num(v, 6)
            if ent[0].get() != t:
                ent[0].set(t)
            ent[2] = t

    def _dupl_panel_place(self):
        """Aus _draw_toolicons: unter dem Icon am rechten Rand (dort verdeckt es am wenigsten), sonst links daneben; immer ganz im Bild.
        Beim Ziehen ist es weg, damit nichts im Weg steht."""
        p, ic = self._du_pan, getattr(self, 'b_dupli', None)
        if not p or ic is None or not ic.box:
            return
        f, c = p['f'], self.canvas
        w, h = f.winfo_reqwidth(), f.winfo_reqheight()
        chip = getattr(self, '_chip_box', None)
        d = self.drag
        if d and d.get('mode') == 'dupl' and d.get('on'):
            pos = None
        elif ic.box[3] + 8 + h <= (chip[1] if chip else c.winfo_height()) - 6:
            pos = (int(max(4, ic.box[2] - w)), int(ic.box[3] + 8))
        else:
            x = int(ic.box[0] - 8 - w)
            y = c.winfo_height() - h - 4                         # so tief wie moeglich, damit das Teil frei bleibt
            if chip and x < chip[2] and x + w > chip[0]:
                y = chip[1] - h - 4
            pos = (max(4, x), int(max(4, y)))
        if pos != p['pos']:
            p['pos'] = pos
            if pos is None:
                f.place_forget()
            else:
                f.place(x=pos[0], y=pos[1])
                tk.Misc.lift(f)

    def _dupl_entry_esc(self):
        sp = self._dupl_last()
        self._dupl_panel_vals(sp)
        self.canvas.focus_set()
        return 'break'

    def _dupl_commit(self):
        """Getippte Zahl uebernehmen (Enter, Feld verlassen, Klick in die Ansicht)"""
        p = self._du_pan
        if not p or self.dupl is None or p.get('busy'):
            return
        sp = self._dupl_last()
        for k, ent in p['ent'].items():
            t = ent[0].get().strip()
            if t == ent[2]:
                continue
            if sp is None:                                       # inzwischen etwas anderes gemacht: die Zahl gilt nicht mehr
                ent[0].set(ent[2])
                continue
            try:
                v = float(t.replace(',', '.'))
                if not math.isfinite(v):
                    raise ValueError
            except ValueError:
                ent[0].set(ent[2])
                self.nein('Duplikation: bitte eine Zahl eingeben')
                continue
            kw = self._dupl_check(k, v, sp)
            if kw is None:
                ent[0].set(ent[2])
                continue
            p['busy'] = True
            try:
                self._dupl_change(**kw)
            finally:
                p['busy'] = False
            return

    def _dupl_check(self, k, v, sp):
        """Eingabe pruefen -> dict fuer _dupl_change oder None (mit Hinweis)"""
        if k in ('n', 'periods'):
            v = int(round(v))
            if v < 1:
                self.nein('Duplikation: mindestens 1 Stück')
                return None
            if k == 'periods':
                return dict(periods=min(v, 2000))
            return dict(n=v - 1)
        if k == 'gap':
            if sp['size'] + v < 0.01:
                self.nein('Duplikation: so weit lassen sich die Kopien nicht ineinander schieben')
                return None
            return dict(gap=v)
        if k == 'step':
            if not 0.01 <= abs(v) <= 360.0:
                self.nein('Duplikation: der Winkel muss zwischen 0.01° und 360° liegen')
                return None
            return dict(step=abs(v), sign=sp['sign'] if v > 0 else -sp['sign'])
        if k == 'd':
            if v < 0.01:
                self.nein('Duplikation: die Länge muss mindestens 0.01 mm sein')
                return None
            return dict(d=v)
        if not 0.01 <= abs(v) <= 360.0:
            self.nein('Duplikation: der Winkel muss zwischen 0.01° und 360° liegen')
            return None
        return dict(deg=v)

    def _dupl_nudge(self, q):
        self._dupl_commit()
        sp = self._dupl_last()
        if sp is None:
            return
        if sp['ext']:
            self._dupl_change(periods=max(1, sp['periods'] + q))
        elif sp['n'] + q >= 0:
            self._dupl_change(n=sp['n'] + q)

    def _dupl_fill(self):
        sp = self._dupl_last()
        if sp:
            self._dupl_change(n=max(0, int(math.floor(360.0 / sp['step'] + 1e-6)) - 1))

    def _dupl_even(self):
        sp = self._dupl_last()
        if sp:
            self._dupl_change(step=360.0 / (sp['n'] + 1))

    def _dupl_pattern(self):
        """Zwischen „Muster fortsetzen“ und „glatt verlaengern“ wechseln"""
        sp = self._dupl_last()
        if not sp:
            return
        per = sp['plan']['pattern']['p']
        if sp.get('periods') is not None:
            self.dupl['pattern'] = False
            self._dupl_change(periods=None, d=sp['periods'] * per)
        else:
            self.dupl['pattern'] = True
            sp['plan']['pattern']['long'] = True
            self._dupl_change(periods=max(1, int(round(sp['d'] / per))))

    def _dupl_home(self):
        if self.dupl is not None:
            self.dupl['piv'] = None
            self._dupl_panel()
            self.request_redraw()
