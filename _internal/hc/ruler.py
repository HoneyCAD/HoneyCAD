# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Lineal (wie in Tinkercad): Nullpunkt auf der Arbeitsflaeche oder an einem Objekt setzen, Abstaende des gewaehlten Objekts
zu diesem Nullpunkt anzeigen (X, Y, Hoehe Z) und per Zahleneingabe verschieben.
Wie in Tinkercad: Klick auf den Nullpunkt (ohne Ziehen) dreht das Lineal um 90 Grad, ein Schalter daneben wechselt
zwischen Endpunkt (Kante des Objekts) und Mittelpunkt.
Zustand: self.ruler (None = aus, sonst dict(origin, rot 0..3, mode end|mid))."""
import tkinter as tk

from . import pick
from .geom import snap_val
from .render import ray_plane_z, Renderer
from .i18n import T

COLS = ('#e0584f', '#2fb35a', '#3b82f0')       # X, Y, Z
AXN = 'XYZ'
GREEN, GREEN_L, AXC = '#1f9d4d', '#6fd69a', '#1c8fe0'
# je Drehung: (Weltachse, Vorzeichen) der beiden Lineal-Achsen
ROTS = (((0, 1), (1, 1)), ((1, 1), (0, -1)), ((0, -1), (1, -1)), ((1, -1), (0, 1)))


def aero_hint_box(c, *ids):
    """Frutiger Aero (0.140.0): heller Glaskasten (PANEL2, Rand LINE, runde Ecken) hinter einem Hinweis oben links in der Ansicht -
    auf dem Hintergrundbild (Himmel) war der Text sonst kaum lesbar. Hell/Dunkel: nichts (Text auf der ruhigen Grundfarbe wie
    bisher). -> Kasten-Id oder None"""
    from . import aero
    if not aero.ACTIVE:
        return None
    bb = c.bbox(*ids)
    if not bb:
        return None
    x0, y0, x1, y1 = bb[0] - 8, bb[1] - 3, bb[2] + 8, bb[3] + 3
    r = 7
    pts = (x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0)
    box = c.create_polygon(pts, smooth=True, fill=aero.UI['PANEL2'], outline=aero.UI['LINE'])
    c.tag_lower(box, ids[0])
    return box


def _f(v):
    s = ('%.2f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


class RulerMixin:
    # ---- Zustand / Schalter
    def _ruler_init(self):
        self.ruler = None
        self._ruler_hits = []            # [(x0, y0, x1, y1, achse, seite)] klickbare Zahlenfelder
        self._ruler_entry = None
        self._ruler_hov = None

    def cmd_ruler_toggle(self):
        if self.ruler is None:
            self.ruler = dict(origin=getattr(self, '_ruler_last', None), rot=0, mode='end')
            self.ruler_on_var.set(True)
            self.b_ruler.configure(text='Lineal ▾')
            self.b_ruler.set_active(True)
            self.hint('Lineal AN: einmal auf die Arbeitsfläche klicken = Lineal setzen. Nullpunkt ziehen = verschieben, '
                      'anklicken = um 90° drehen, Symbol daneben = Endpunkt/Mittelpunkt. Zahl anklicken = eintippen. L / Esc = aus')
        else:
            self._ruler_off()
        self.request_redraw()

    def _ruler_off(self):
        self._ruler_close_entry()
        if self.ruler is not None:
            self._ruler_last = self.ruler.get('origin')
        self.ruler = None
        self._ruler_hits = []
        self.ruler_on_var.set(False)
        self.b_ruler.configure(text='Lineal ▾')
        self.b_ruler.set_active(False)
        self.hint('Lineal ausgeschaltet')

    def cmd_ruler_clear(self):
        """Nullpunkt entfernen (Lineal bleibt an)."""
        if self.ruler is not None:
            self.ruler['origin'] = None
            self._ruler_hits = []
            self.hint('Lineal-Nullpunkt entfernt - neu anklicken')
        self._ruler_last = None
        self.request_redraw()

    # ---- Klick
    def _ruler_press(self, e):
        """True, wenn der Klick vom Lineal verbraucht wurde."""
        r = self.ruler
        if r is None:
            return False
        for (x0, y0, x1, y1, ax, side) in self._ruler_hits:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self._ruler_edit(ax, side, (x0 + x1) / 2, (y0 + y1) / 2)
                return True
        self._ruler_close_entry()
        og = r['origin']
        if og is not None:
            # Lineal steht schon: nur der Griff am Nullpunkt (Ziehen = verschieben) und das x (entfernen) reagieren;
            # Klicks auf die Arbeitsflaeche lassen es wie es ist (wie in Tinkercad)
            po = self.cam.project(og)
            if po:
                ix, iy, xx, xy = self._ruler_btn(po)
                if (xx - e.x) ** 2 + (xy - e.y) ** 2 <= 100:
                    self.cmd_ruler_clear()
                    return True
                if (ix - e.x) ** 2 + (iy - e.y) ** 2 <= 121:
                    self._ruler_toggle_mode()
                    return True
                if (po[0] - e.x) ** 2 + (po[1] - e.y) ** 2 <= 12 ** 2:
                    self.drag = dict(mode='ruler', x=e.x, y=e.y, z=og[2], moved=False)
                    self.canvas.configure(cursor='fleur')
                    return True
            if not (e.state & 0x20000):
                return False
        o, d = self.cam.ray(e.x, e.y)
        hit = pick.raycast(o, d, [q for q in self.objs if not q.hidden])
        if hit is not None:
            # Alt+Klick auf ein Objekt = Nullpunkt an die Oberflaeche; sonst normal bedienen (waehlen/verschieben)
            return bool(e.state & 0x20000) and self._ruler_place_on_object(hit, e)
        if og is not None:
            return False
        p = ray_plane_z(o, d, 0.0)
        if p is None:
            return True
        g = self.snap or 0
        r['origin'] = (snap_val(p[0], g), snap_val(p[1], g), 0.0)
        self._ruler_last = r['origin']
        self.hint('Lineal-Nullpunkt (%s / %s / 0)' % (_f(r['origin'][0]), _f(r['origin'][1])))
        self.request_redraw()
        return True

    def _ruler_drag(self, e):
        """Nullpunkt per Drag&Drop verschieben (in der Ebene seiner Hoehe); erst ab ein paar Pixeln (sonst = Klick = Drehen)."""
        r = self.ruler
        d = self.drag
        if r is None or r['origin'] is None or not d:
            return
        if not d.get('moved'):
            if (e.x - d['x']) ** 2 + (e.y - d['y']) ** 2 < 25:
                return
            d['moved'] = True
        o, dr = self.cam.ray(e.x, e.y)
        p = ray_plane_z(o, dr, d.get('z', 0.0))
        if p is None:
            return
        g = self.snap or 0
        r['origin'] = (snap_val(p[0], g), snap_val(p[1], g), d.get('z', 0.0))
        self._ruler_last = r['origin']
        self._ruler_close_entry()
        self.request_redraw()

    def _ruler_release(self, d):
        """Klick auf den Nullpunkt ohne Ziehen: Lineal um 90 Grad drehen."""
        r = self.ruler
        if r is not None and not d.get('moved'):
            r['rot'] = (r.get('rot', 0) + 1) % 4
            self.hint('Lineal um 90° gedreht')
            self.request_redraw()

    def _ruler_toggle_mode(self):
        r = self.ruler
        r['mode'] = 'mid' if r.get('mode', 'end') == 'end' else 'end'
        self.hint('Lineal misst jetzt ab Mittelpunkt' if r['mode'] == 'mid' else 'Lineal misst jetzt ab Endpunkt')
        self.request_redraw()

    def _ruler_btn(self, po):
        """Bildschirmpositionen (Schalter Endpunkt/Mittelpunkt, x) neben dem Nullpunkt."""
        return po[0] + 30, po[1] + 8, po[0], po[1] + 38

    def _ruler_hover(self, e):
        r = self.ruler
        hv = None
        if r is not None and r['origin'] is not None and not self.drag:
            po = self.cam.project(r['origin'])
            if po:
                ix, iy, xx, xy = self._ruler_btn(po)
                if (ix - e.x) ** 2 + (iy - e.y) ** 2 <= 121:
                    hv = 'mode'
                elif (xx - e.x) ** 2 + (xy - e.y) ** 2 <= 100:
                    hv = 'x'
                elif (po[0] - e.x) ** 2 + (po[1] - e.y) ** 2 <= 144:
                    hv = 'ring'
        if hv != self._ruler_hov:
            self._ruler_hov = hv
            self.request_redraw()

    def _ruler_axes(self):
        """[(Weltachse, Vorzeichen)] fuer die Messungen: erste, zweite Lineal-Achse und Hoehe."""
        return list(ROTS[self.ruler.get('rot', 0) % 4]) + [(2, 1)]

    def _ruler_meas(self):
        """Messwerte [t0, t1, t2] des gewaehlten Objekts (Abstand Nullpunkt -> Kante/Mitte entlang jeder Achse)."""
        bb = self._ruler_bbox()
        r = self.ruler
        if bb is None or r is None or r['origin'] is None:
            return None
        mn, mx = bb
        og = r['origin']
        out = []
        for k, sg in self._ruler_axes():
            if sg > 0:
                lo, hi = mn[k] - og[k], mx[k] - og[k]
            else:
                lo, hi = og[k] - mx[k], og[k] - mn[k]
            out.append(lo if r.get('mode', 'end') == 'end' else (lo + hi) / 2)
        return out

    def _ruler_place_on_object(self, hit, e):
        """Mit Alt+Klick den Nullpunkt auf die Oberflaeche des Objekts setzen (sonst normal bedienen)."""
        if not (e.state & 0x20000):
            return False
        pt = hit[2]
        mn, mx = hit[1].aabb()
        out = []
        for k in range(3):
            best = min((mn[k], (mn[k] + mx[k]) / 2, mx[k]), key=lambda v: abs(v - pt[k]))
            out.append(best if abs(best - pt[k]) < 0.8 else snap_val(pt[k], self.snap or 0))
        self.ruler['origin'] = tuple(out)
        self._ruler_last = self.ruler['origin']
        self.hint('Lineal-Nullpunkt am Objekt (%s / %s / %s)' % tuple(_f(v) for v in out))
        self.request_redraw()
        return True

    # ---- Zahleneingabe
    def _ruler_bbox(self):
        objs = [o for o in self.sel if not o.hidden]
        if not objs:
            return None
        mn = [1e18] * 3
        mx = [-1e18] * 3
        for o in objs:
            a, b = o.aabb()
            for k in range(3):
                mn[k] = min(mn[k], a[k])
                mx[k] = max(mx[k], b[k])
        return mn, mx

    def _ruler_edit(self, ax, side, x, y):
        self._ruler_close_entry()
        ms = self._ruler_meas()
        if ms is None:
            return
        cur = ms[ax]
        var = tk.StringVar(value=_f(cur))
        en = tk.Entry(self.canvas, textvariable=var, width=7, justify='center', relief='solid', bd=1,
                      font=('Segoe UI', 9, 'bold'))
        self._ruler_entry = (en, ax, side, var)
        en.bind('<Return>', lambda ev: self._ruler_commit())
        en.bind('<KP_Enter>', lambda ev: self._ruler_commit())
        en.bind('<Escape>', lambda ev: self._ruler_close_entry())
        en.bind('<FocusOut>', lambda ev: self._ruler_commit())
        self.canvas.create_window(*self._feld_ort(en, (x, y)), window=en, tags='rulerwin')
        en.focus_set()
        en.select_range(0, 'end')

    def _ruler_close_entry(self):
        if self._ruler_entry:
            en = self._ruler_entry[0]
            self._ruler_entry = None
            try:
                en.destroy()
            except Exception:   # noqa
                pass
            self.canvas.focus_set()

    def _ruler_commit(self):
        from . import busy
        if not self._ruler_entry or busy.active():
            return
        en, ax, side, var = self._ruler_entry
        txt = var.get()
        self._ruler_entry = None
        try:
            en.destroy()
        except Exception:   # noqa
            pass
        self.canvas.focus_set()
        try:
            want = float(txt.replace(',', '.'))
        except ValueError:
            return
        ms = self._ruler_meas()
        if ms is None:
            return
        k, sg = self._ruler_axes()[ax]
        delta = sg * (want - ms[ax])
        ax = k
        movers = [o for o in self.sel if not o.locked]
        if abs(delta) < 1e-9 or not movers:
            if not movers:
                self.nein('Lineal: gesperrte Objekte lassen sich nicht verschieben', selten=True)
            return
        self.push_undo()
        for o in movers:
            o.pos[ax] += delta
            o.touch()
        self._sync_panel()
        self.hint('Verschoben: %s-Abstand %s mm' % (AXN[k], _f(want)))
        self.request_redraw()

    # ---- Geometrie der Groessenbalken (blau) an der dem Betrachter zugewandten Seite des Objekts
    def _ruler_geom(self):
        bb = self._ruler_bbox()
        r = self.ruler
        if bb is None or r is None or r['origin'] is None:
            return None
        mn, mx = bb
        eye = self.cam.eye
        sx = -1 if eye[0] < (mn[0] + mx[0]) / 2 else 1
        sy = -1 if eye[1] < (mn[1] + mx[1]) / 2 else 1
        fx = mn[0] if sx < 0 else mx[0]
        fy = mn[1] if sy < 0 else mx[1]
        off = max(6.0, 0.25 * max(mx[0] - mn[0], mx[1] - mn[1]))
        z0 = r['origin'][2]
        bx, by = fx + sx * off, fy + sy * off
        # Hoehenbalken an der rechten Seite des Objekts (auf dem Bildschirm), damit er die Lineal-Zahlen nicht stoert
        best = None
        for cxm in (mn[0], mx[0]):
            for cym in (mn[1], mx[1]):
                pr = self.cam.project((cxm, cym, mn[2]))
                if pr and (best is None or pr[0] > best[0]):
                    best = (pr[0], cxm, cym)
        if best is not None:
            zx = best[1] + (1 if best[1] >= (mn[0] + mx[0]) / 2 else -1) * off * 0.9
            zy = best[2] + (1 if best[2] >= (mn[1] + mx[1]) / 2 else -1) * off * 0.9
            zcorner = (best[1], best[2])
        else:
            zx, zy, zcorner = bx, by, (mx[0], fy)
        return dict(mn=mn, mx=mx, bx=bx, by=by, z0=z0,
                    zext=[((zcorner[0], zcorner[1], z), (zx, zy, z)) for z in (mn[2], mx[2])],
                    xbar=((mn[0], by, z0), (mx[0], by, z0)), ybar=((bx, mn[1], z0), (bx, mx[1], z0)),
                    zbar=((zx, zy, mn[2]), (zx, zy, mx[2])),
                    ext=[((x, fy, z0), (x, by + sy * 1.5, z0)) for x in (mn[0], mx[0])] +
                        [((fx, y, z0), (bx + sx * 1.5, y, z0)) for y in (mn[1], mx[1])])

    def _ruler_size_pts(self):
        """Weltpunkte fuer die drei Groessenzahlen (Mitte der blauen Balken) - None, wenn kein Lineal/keine Auswahl."""
        if self.ruler is None or self.ruler['origin'] is None:
            return None
        g = self._ruler_geom()
        if g is None:
            return None
        mid = lambda a, b: tuple((a[i] + b[i]) / 2.0 for i in range(3))   # noqa: E731
        return {0: mid(*g['xbar']), 1: mid(*g['ybar']), 2: mid(*g['zbar'])}

    def _ruler_pxmm(self, pt):
        """Bildschirm-Pixel je mm an einem Weltpunkt (fuer Groessen, die auf dem Bildschirm gleich bleiben sollen)."""
        cam = self.cam
        p0 = cam.project(pt)
        if not p0:
            return 3.0
        out = []
        for d in ((1, 0, 0), (0, 1, 0)):
            p1 = cam.project((pt[0] + d[0], pt[1] + d[1], pt[2] + d[2]))
            if p1:
                out.append(((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2) ** 0.5)
        return max(0.05, sum(out) / len(out)) if out else 3.0

    def _ruler_decals(self):
        """Lineal als Decals auf der Platte (tiefengeprueft: Objekte verdecken es, wie in Tinkercad):
        1) Achsen + Teilstriche (Weltgroesse), 2) Messbalken/Pfeile (gruen, blau) mit gleichbleibender Bildschirmgroesse."""
        r = self.ruler
        if r is None or r['origin'] is None:
            return []
        out = []
        d = self._ruler_axes_decal()
        if d:
            out.append(d)
        d = self._ruler_bars_decal()
        if d:
            out.append(d)
        return out

    def _ruler_cached(self, key, build):
        cache = self.__dict__.setdefault('_decal_cache', {})
        v = cache.get(key)
        if v is None:
            v = build()
            if len(cache) > 12:
                cache.pop(next(iter(cache)))
            cache[key] = v
        return v

    def _ruler_axes_decal(self):
        r = self.ruler
        og = r['origin']
        pw, pd = Renderer.plane_wd(self.plane)
        axes = self._ruler_axes()
        key = ('ruler', pw, pd, tuple(og), r.get('rot', 0))
        half = (pw / 2.0, pd / 2.0)
        x0, y1 = -pw / 2.0, pd / 2.0

        def build():
            from PIL import Image, ImageDraw
            ppm = min(5.0, 1400.0 / max(pw, pd))
            W, H = max(8, int(pw * ppm)), max(8, int(pd * ppm))
            im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)

            def P(q):
                return ((q[0] - x0) * ppm, (y1 - q[1]) * ppm)

            def line(a, b, wpx):
                dr.line([P(a), P(b)], fill=(28, 143, 224, 255), width=max(1, int(wpx)))
            lines = []
            for ai in range(2):
                k, sg = axes[ai]
                o2 = axes[1 - ai][0]
                a = list(og)
                b = list(og)
                a[k] = -half[k]
                b[k] = half[k]
                line(a, b, 0.3 * ppm)
                lines.append([(a[0], a[1]), (b[0], b[1])])
                n = int((half[k] - sg * og[k]) // 5)
                for i in range(1, n + 1):
                    p = list(og)
                    p[k] += sg * i * 5.0
                    ln = 4.5 if i % 2 == 0 else 2.6
                    q0, q1 = list(p), list(p)
                    q0[o2] -= ln
                    q1[o2] += ln
                    line(q0, q1, 0.25 * ppm)
                    lines.append([(q0[0], q0[1]), (q1[0], q1[1])])
            return im, (-pw / 2.0, -pd / 2.0, pw / 2.0, pd / 2.0), lines
        img, rect, lines = self._ruler_cached(key, build)
        return dict(key='ruler', img=img, rect=rect, z=og[2] + 0.08, lines=lines,
                    line_color=(28 / 255.0, 143 / 255.0, 224 / 255.0))

    def _ruler_bars_decal(self):
        r = self.ruler
        og = r['origin']
        ms = self._ruler_meas()
        g = self._ruler_geom()
        if ms is None or g is None:
            return None
        axes = self._ruler_axes()
        (k0, s0), (k1, s1) = axes[0], axes[1]
        Pt = list(og)
        Pt[k0] = og[k0] + s0 * ms[0]
        Pt[k1] = og[k1] + s1 * ms[1]
        b0, b1 = list(og), list(og)
        b0[k0] = Pt[k0]
        b1[k1] = Pt[k1]
        pts = [og, b0, b1, Pt] + [q for e in g['ext'] for q in e] + list(g['xbar']) + list(g['ybar'])
        mid = tuple(sum(q[i] for q in pts) / len(pts) for i in range(3))
        pxmm = self._ruler_pxmm(mid)
        bucket = int(round(__import__('math').log(pxmm) / __import__('math').log(1.08)))
        key = ('rulerb', tuple(og), r.get('rot', 0), tuple(round(v, 4) for v in ms), bucket,
               round(g['bx'], 3), round(g['by'], 3), tuple(round(v, 3) for v in g['mn']), tuple(round(v, 3) for v in g['mx']))
        px = 1.08 ** bucket                                   # quantisierte Pixel je mm
        mm = lambda n: n / px                                 # noqa: E731  Pixel -> mm

        def build():
            import math
            from PIL import Image, ImageDraw
            marg = mm(40)
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            rx0, rx1, ry0, ry1 = min(xs) - marg, max(xs) + marg, min(ys) - marg, max(ys) + marg
            ext = max(rx1 - rx0, ry1 - ry0, 1.0)
            ppm = max(0.3, min(px * 1.2, 1100.0 / ext, 40.0))
            W, H = max(8, int((rx1 - rx0) * ppm)), max(8, int((ry1 - ry0) * ppm))
            im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)

            def P(q):
                return ((q[0] - rx0) * ppm, (ry1 - q[1]) * ppm)

            def quad(a, b, wmm, fill):
                dx, dy = b[0] - a[0], b[1] - a[1]
                L = math.hypot(dx, dy)
                if L < 1e-9:
                    return
                nx, ny = -dy / L * wmm / 2, dx / L * wmm / 2
                dr.polygon([P((a[0] + nx, a[1] + ny)), P((b[0] + nx, b[1] + ny)), P((b[0] - nx, b[1] - ny)),
                            P((a[0] - nx, a[1] - ny))], fill=fill)

            def head(tip, frm, size, fill):
                dx, dy = tip[0] - frm[0], tip[1] - frm[1]
                L = math.hypot(dx, dy)
                if L < 1e-9:
                    return
                ux, uy = dx / L, dy / L
                bx_, by_ = tip[0] - ux * size, tip[1] - uy * size
                dr.polygon([P(tip), P((bx_ - uy * size * 0.45, by_ + ux * size * 0.45)),
                            P((bx_ + uy * size * 0.45, by_ - ux * size * 0.45))], fill=fill)

            def line(a, b, wpx, fill):
                dr.line([P(a), P(b)], fill=fill, width=max(1, int(round(wpx * ppm / px))))
            grey = (90, 90, 90, 255)
            for e0 in (b0, b1):
                line(e0, Pt, 1.0, grey)
            for e0 in g['ext']:
                line(e0[0], e0[1], 1.0, grey)
            gc = (25, 120, 65, 255)
            for e0 in (b0, b1):
                if math.dist(e0, og) > mm(6):
                    quad(og, e0, mm(12), (70, 200, 120, 120))
                    line(og, e0, 1.5, gc)
                    head(e0, og, mm(13), gc)
            bc = (40, 70, 100, 255)
            for a, b in (g['xbar'], g['ybar']):
                quad(a, b, mm(12), (100, 180, 235, 125))
                line(a, b, 1.5, bc)
                head(b, a, mm(13), bc)
                head(a, b, mm(13), bc)
            return im, (rx0, ry0, rx1, ry1)
        img, rect = self._ruler_cached(key, build)
        return dict(key='rulerb', img=img, rect=rect, z=og[2] + 0.09)

    # ---- Zeichnen
    def _draw_ruler(self):
        self._ruler_hits = []
        r = self.ruler
        if r is None:
            return
        c, cam = self.canvas, self.cam
        og = r['origin']
        if og is None:
            t = c.create_text(14, 14, anchor='nw', fill='#555555', font=('Segoe UI', 10, 'bold'),
                              text=T('Lineal: Nullpunkt auf Arbeitsfläche anklicken (Alt+Klick = an Objekt)'))
            aero_hint_box(c, t)
            return
        plane_here = self.gpu is None              # mit GPU liegt der Ebenenteil als Decal im 3D-Bild (siehe _ruler_decal)
        pw, pd = Renderer.plane_wd(self.plane)
        half = (pw / 2.0, pd / 2.0)
        axes = self._ruler_axes()
        if plane_here:
            for ai in range(2):
                k, sg = axes[ai]
                o2 = axes[1 - ai][0]
                a = list(og)
                b = list(og)
                a[k] = -half[k]
                b[k] = half[k]
                seg = cam.segment(tuple(a), tuple(b))
                if seg:
                    c.create_line(seg, fill=AXC, width=2)
                n = int((half[k] - sg * og[k]) // 5)
                for i in range(1, n + 1):
                    p = list(og)
                    p[k] += sg * i * 5.0
                    ln = 4.5 if i % 2 == 0 else 2.6
                    q0, q1 = list(p), list(p)
                    q0[o2] -= ln
                    q1[o2] += ln
                    sgm = cam.segment(tuple(q0), tuple(q1))
                    if sgm:
                        c.create_line(sgm, fill=AXC, width=2)
        po = cam.project(og)
        ms = self._ruler_meas()
        if ms is not None:
            self._ruler_bars(c, cam, og, axes, ms, plane_here)
        if po:
            hv = self._ruler_hov
            mid = r.get('mode', 'end') == 'mid'
            ringc = '#e03030' if mid else '#222222'
            c.create_oval(po[0] - 9, po[1] - 9, po[0] + 9, po[1] + 9, fill='#ffffff', outline=ringc,
                          width=4 if hv == 'ring' else 3)
            ix, iy, xx, xy = self._ruler_btn(po)
            col = '#e03030' if hv == 'mode' else '#444444'
            c.create_oval(ix - 8, iy - 8, ix + 8, iy + 8, fill='#ffffff', outline=col, width=2)
            for dy in (-3, 0, 3):
                c.create_line(ix - 4, iy + dy, ix + 4, iy + dy, fill=col, width=1)
            if hv == 'mode':
                txt = T('Endpunkt verwenden') if mid else T('Mittelpunkt verwenden')
                c.create_rectangle(ix + 12, iy - 10, ix + 18 + 7 * len(txt), iy + 10, fill='#ffffff', outline='')
                c.create_text(ix + 15, iy, anchor='w', text=txt, fill='#e03030', font=('Segoe UI', 10, 'italic bold'))
            xc = '#e03030' if hv == 'x' else '#444444'
            c.create_oval(xx - 8, xy - 8, xx + 8, xy + 8, fill='#ffffff', outline=xc, width=2)
            c.create_text(xx, xy - 1, text='×', fill=xc, font=('Segoe UI', 10, 'bold'))

    def _ruler_bars(self, c, cam, og, axes, ms, plane_here=True):
        """Gruene Messbalken Nullpunkt -> Objekt (Pfeil + Zahl), Hilfslinien, Hoehenbalken; ohne GPU auch die Ebenenteile."""
        (k0, s0), (k1, s1) = axes[0], axes[1]
        P = list(og)
        P[k0] = og[k0] + s0 * ms[0]
        P[k1] = og[k1] + s1 * ms[1]

        def bar(a, b, idx):
            sg = cam.segment(tuple(a), tuple(b))
            if not sg:
                return
            if plane_here and abs(sg[0] - sg[2]) + abs(sg[1] - sg[3]) > 6:
                c.create_line(sg, fill=GREEN_L, width=10)
                c.create_line(sg, fill=GREEN, width=2, arrow=tk.LAST, arrowshape=(12, 14, 5))
            self._ruler_label(c, (sg[0] + sg[2]) / 2, (sg[1] + sg[3]) / 2 - 16, ms[idx], GREEN, idx, 0)

        b0 = list(og)
        b0[k0] = P[k0]
        bar(list(og), b0, 0)
        b1 = list(og)
        b1[k1] = P[k1]
        bar(list(og), b1, 1)
        g = self._ruler_geom()
        if plane_here:
            for e0 in (b0, b1):
                sg = cam.segment(tuple(e0), (P[0], P[1], og[2]))
                if sg:
                    c.create_line(sg, fill='#555555', width=1, dash=(3, 2))
            if g:
                for a, b in g['ext']:
                    sg = cam.segment(a, b)
                    if sg:
                        c.create_line(sg, fill='#555555', width=1)
                for a, b in (g['xbar'], g['ybar']):
                    sg = cam.segment(a, b)
                    if sg:
                        c.create_line(sg, fill='#a9d6f0', width=10)
                        c.create_line(sg, fill='#28465f', width=2, arrow=tk.BOTH, arrowshape=(12, 14, 5))
        if g:                                          # senkrechter Groessenbalken (Hoehe) am Eck
            for a_, b_ in g['zext']:
                sgz = cam.segment(a_, b_)
                if sgz:
                    c.create_line(sgz, fill='#555555', width=1)
            sg = cam.segment(*g['zbar'])
            if sg:
                c.create_line(sg, fill='#a9d6f0', width=10)
                c.create_line(sg, fill='#28465f', width=2, arrow=tk.BOTH, arrowshape=(12, 14, 5))
        top = (P[0], P[1], og[2] + ms[2])
        sg = cam.segment((P[0], P[1], og[2]), top)
        if sg and abs(ms[2]) > 1e-9:
            c.create_line(sg, fill=GREEN_L, width=10)
            c.create_line(sg, fill=GREEN, width=2, arrow=tk.LAST, arrowshape=(12, 14, 5))
        pm = cam.project((P[0], P[1], og[2] + ms[2] / 2))
        if pm:
            self._ruler_label(c, pm[0] + 30, pm[1], ms[2], GREEN, 2, 0)

    def _ruler_label(self, c, x, y, val, col, ax, side):
        txt = _f(val)
        w = 7 * len(txt) + 12
        x0, y0, x1, y1 = x - w / 2, y - 9, x + w / 2, y + 9
        c.create_rectangle(x0, y0, x1, y1, fill='#ffffff', outline=col, width=2)
        c.create_text(x, y, text=txt, fill=col, font=('Segoe UI', 9, 'bold'))
        self._ruler_hits.append((x0, y0, x1, y1, ax, side))
