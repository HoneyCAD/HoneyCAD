# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Auswahl-Rahmen, Groessen-Griffe und Masspfeile an der FESTEN Huelle (achsparallel zur Arbeitsplatte, seit 0.99.2).

Nutzer 2026-11-19: "Wenn ich ein objekt gedreht habe, sagen wir um 90 Grad, dann haben sich alle punkte zum ziehen auch gedreht, das
duerfen sie nicht. Sie muessen immer ihre position behalten." - und: bei zwei gewaehlten Teilen "sind die punkte zum ziehen nicht mehr da".

Darum gibt es EINEN Weg fuer ein Objekt, gedrehte Objekte und mehrere Objekte:
  * Rahmen = Huelle der Auswahl entlang der Weltachsen. Vier Eck-Griffe und vier Kanten-Griffe unten, ein Hoehen-Griff oben in der
    Mitte - schaut die Kamera von unten auf die Auswahl, sitzt der Hoehen-Griff unten ("bot") und zieht nach unten.
  * Ziehen skaliert die Auswahl entlang der WELT-Achsen um die gegenueberliegende Seite. Ein Objekt hat nur Groesse und Drehung
    (keine Scherung): seine eigene Achse j wird um |S * r_j| laenger (r_j = Richtung dieser Achse in der Welt). Liegt das Objekt
    entlang der Achsen (Vierteldrehungen), ist das genau die gezogene Seite; schraeg stehende Objekte wachsen anteilig mit, und die
    Huelle wird nachgeregelt, bis sie das gezogene Mass hat (fit_box).
  * Masspfeile wie in Tinkercad: solange die Maus ueber einem Griff steht, er gezogen wird oder er angeklickt wurde, stehen an den
    Kanten, die der Griff aendert, Masslinien mit Pfeilen; die Zahlen sitzen direkt dahinter.

Die reine Rechnung (scale_state, fit_box, quarter) braucht kein Fenster; SelBoxMixin haengt sie an die App (ui.App)."""
import math

import numpy as np

from .render import closest_on_line, ray_plane_z

MIN_SIZE = 0.1
SIZE_KINDS = ('c', 'ex', 'ey', 'top', 'bot')
HOT = '#e0352b'              # Griff unter der Maus / gezogener Griff (wie Tinkercad: rot)
DIM_OFF = 22.0               # Abstand der Masslinie von der Kante (Bildpunkte)
DIM_EXT = 29.0               # Laenge der Hilfslinien
DIM_GAP = 7.0                # Luft zwischen Masslinie und Zahl
FIT_TOL = 1e-3               # so genau (mm) trifft die Huelle das gezogene Mass
PREVIEW_TOL = 0.02           # ... beim Ziehen gebogener Formen (Rundung nur Vorschau); beim Loslassen wird exakt nachgeregelt
FIT_ITERS = 7


def is_size_handle(name):
    return bool(name) and name.split(':')[0] in SIZE_KINDS


def quarter(R, tol=1e-9):
    """Steht ein Objekt mit dieser Drehmatrix entlang der Weltachsen (nur Vierteldrehungen)?"""
    return all(min(abs(v), abs(abs(v) - 1.0)) < tol for row in R for v in row)


def scale_state(pos, size, R, anchor, S):
    """Lage und Groesse eines Objekts, nachdem die Welt um den Punkt anchor mit S = (sx, sy, sz) entlang ihrer Achsen gestreckt
    wurde - ohne Scherung: die eigene Achse j wird um die Laenge des gestreckten Achsvektors laenger."""
    npos = [anchor[i] + S[i] * (pos[i] - anchor[i]) for i in range(3)]
    nsize = []
    for j in range(3):
        f = math.sqrt(sum((S[i] * R[i][j]) ** 2 for i in range(3)))
        nsize.append(max(MIN_SIZE, size[j] * f))
    return npos, nsize


def box_items(objs):
    """Ausgangszustand je Objekt fuer das Skalieren: Lage, Groesse, Drehung, Eckpunkte der Huelle in Einheitskoordinaten.
    Gebogene Formen (und gebogener Text) merken sich ihre Biegeparameter beim Anfassen (p0): jeder Schritt rechnet von dort aus
    (scene.bent_resync) - bis 0.116.5 baute jeder Mausschritt auf dem vorigen auf und die Form sprang hin und her (Nutzer 0.116.6).
    Ihre Huelle waechst nicht einfach mit (Querschnitt und Rundung bleiben), darum wird sie wie bei verformten Formen neu gemessen."""
    from . import formdeform, npmesh, scene as sc
    out = []
    for o in objs:
        R = o.rot_mat()
        bent = sc.is_bent_obj(o)
        fd = bool(formdeform.has(o.params)) or bent
        H = None
        from . import offset as _of
        tol = _of.vec(o) if _of.offs(o) else None          # je Seite entlang der eigenen Achsen
        if tol and not fd:
            if len(o._base_unoffset() or ()) <= _of.HEAVY:
                fd = True                                 # kleines Netz mit Toleranz: wirklich nachmessen (spitze Ecken weichen
                                                          # beim Verkleinern weiter zurueck als der Rand - Text: sonst 0,28 mm daneben)
        if not fd:
            # mit Toleranz (hc.offset): Huelle der Nennform; die Toleranz waechst beim Skalieren NICHT mit (live_box rechnet sie in mm
            # dazu) - sonst ergab z. B. 40,24 an der Maßzahl wirklich 40,12 und die Unterseite hob ab (Pruefung 2026-12-12)
            base = o._base_unoffset() if tol else o.base_polys()
            if tol or len(base) <= sc.AABB_NP_MIN:
                H = np.asarray(npmesh.hull(base), dtype=np.float64)
            # sonst H = None: live_box rechnet ueber alle Ecken (0.191.0) - unter einer Millisekunde, ohne vorher die Huelle zu suchen
        out.append(dict(o=o, pos=tuple(o.pos), size=tuple(o.size), R=R, Rn=np.asarray(R, dtype=np.float64), fd=fd, H=H,
                        flip=np.asarray(o.flip, dtype=np.float64), quarter=quarter(R), p0=dict(o.params) if bent else None,
                        offs=tol))
    return out


def live_box(items):
    """Huelle (mn, mx als Listen) der Objekte in ihrem JETZIGEN Zustand - aus den Eckpunkten der Ausgangsform gerechnet
    (kein Netz wird neu gebaut); nur verjuengte/verdrehte/geneigte Formen werden neu gerechnet, weil ihre Huelle nicht einfach mitwaechst."""
    from . import npmesh
    mn = np.full(3, 1e18)
    mx = np.full(3, -1e18)
    for it in items:
        o = it['o']
        if it['fd']:
            o._cache = {}
            H = np.asarray(npmesh.tri_array(o.base_polys()), dtype=np.float64).reshape(-1, 3)
        else:
            H = it['H']
            if H is None:
                a, b = npmesh.world_aabb(o.base_polys(), it['R'], [o.size[i] * o.flip[i] for i in range(3)], o.pos)
                mn, mx = np.minimum(mn, a), np.maximum(mx, b)
                continue
        if not len(H):
            continue
        L = H * (np.asarray(o.size, dtype=np.float64) * it['flip'])
        if it.get('offs') and not it['fd']:
            L = L + np.sign(L) * np.asarray(it['offs'])                 # Toleranz je Seite in mm (Nennform + Rand)
        W = L @ it['Rn'].T + np.asarray(o.pos, dtype=np.float64)
        mn = np.minimum(mn, W.min(0))
        mx = np.maximum(mx, W.max(0))
    return [float(v) for v in mn], [float(v) for v in mx]


def _apply(items, S, anchor, keep=None):
    from . import scene as sc
    for it in items:
        a = anchor
        if keep is not None and it.get('offs'):
            # Toleranz (hc.offset): die Nennform liegt um den Rand innerhalb der wirklichen Huelle - um den entsprechend
            # versetzten Punkt skalieren, dann bleibt die wirkliche Seite stehen (sonst wanderte sie um Rand * (Faktor - 1))
            m = np.abs(it['Rn']) @ np.asarray(it['offs'], dtype=np.float64)
            a = [anchor[i] + (m[i] if keep[i] == 'lo' else -m[i] if keep[i] == 'hi' else 0.0) for i in range(3)]
        p, s = scale_state(it['pos'], it['size'], it['R'], a, S)
        o = it['o']
        if it.get('p0') is not None:                     # gebogen: immer von der Form beim Anfassen aus
            o.params.clear()
            o.params.update(it['p0'])
        o.pos = p
        o.size = s
        if it.get('p0') is not None:
            sc.bent_resync(o)


def _holds(it):
    """Gebogene GRUNDFORM (Quader/Zylinder/Roehre): ihre Biegeparameter halten die nicht gezogenen Masse genau (tubebend.fit).
    Gebogener Text nicht - bei ihm waechst mit der Breite auch die Hoehe des Bogens (die Buchstaben bleiben gleich hoch)."""
    from . import scene as sc
    return it.get('p0') is not None and it['o'].kind in sc.BENDABLE


def fit_box(items, target, keep, box0, uniform=False):
    """Skaliert die Objekte so, dass ihre gemeinsame Huelle die Masse target = {Achse: Ausdehnung} bekommt.
    keep[Achse] = 'lo' / 'hi' / 'mid': diese Seite (bzw. die Mitte) der Huelle bleibt stehen. uniform = alle drei Achsen im selben
    Verhaeltnis (Umschalt). Setzt o.pos / o.size (ohne touch) und liefert die neue Huelle (mn, mx)."""
    mn0, mx0 = box0
    ext0 = [max(1e-9, mx0[i] - mn0[i]) for i in range(3)]
    if not uniform and len(items) == 1 and _holds(items[0]) and items[0]['quarter']:
        # eine gebogene Grundform allein, entlang der Achsen: auch die nicht gezogenen Masse genau halten (ihre Kantenrundung sitzt an
        # schraegen Enden und verschiebt sich sonst um Hundertstel, wenn sich die Winkel der Schenkel aendern). Schraeg stehende
        # Objekte wachsen wie alle anderen anteilig mit (siehe oben) - dort wuerde das Halten gegen die Streckung arbeiten.
        target = dict(target)
        for a in range(3):
            target.setdefault(a, ext0[a])
    axes = sorted(target)
    off = [0.0, 0.0, 0.0]
    if not uniform and len(items) == 1 and _holds(items[0]) and items[0]['quarter']:
        # gerundete gebogene Form: ihre Huelle ist um die Rundung an schraegen Enden kleiner als die scharfe Form (o.size) - diesen
        # Abstand gleich im ersten Schritt einrechnen, dann trifft schon er auf Hundertstel
        it = items[0]
        es = np.abs(it['Rn']) @ np.asarray(it['size'], dtype=np.float64)
        off = [max(0.0, float(es[i]) - ext0[i]) for i in range(3)]
    S = [1.0, 1.0, 1.0]
    if uniform:
        ref = [max(axes, key=lambda a: abs(target[a] / ext0[a] - 1.0))]
        S = [target[ref[0]] / ext0[ref[0]]] * 3
    else:
        ref = axes
        for a in axes:
            S[a] = (target[a] + off[a]) / (ext0[a] + off[a])
    anchor = [mn0[i] if keep[i] == 'lo' else mx0[i] if keep[i] == 'hi' else (mn0[i] + mx0[i]) / 2.0 for i in range(3)]
    exact = all(it['quarter'] and not it['fd'] and not it.get('offs') for it in items)     # (Toleranz: Rand bleibt, also nachregeln)
    tol = FIT_TOL
    if any(it.get('p0') is not None for it in items):
        from . import roundfeat
        if roundfeat.PREVIEW:                           # beim Ziehen gebogener Formen reicht ein Hundertstel; beim Loslassen exakt
            tol = PREVIEW_TOL                           # (SelBoxMixin._box_refit)
    S0 = list(S)
    best = None
    prev = {}                                           # Achse -> (Faktor, Ausdehnung) des vorigen Schritts (Sekante)
    for _k in range(1 if exact else FIT_ITERS):
        _apply(items, S, anchor, keep)
        mn, mx = live_box(items)
        err = max(abs((mx[a] - mn[a]) - target[a]) for a in ref)
        if best is not None and err >= best[0] - 1e-9:
            break                                       # wird nicht mehr besser (z. B. Ecke eines schraeg stehenden Quaders)
        best = (err, list(S), mn, mx)
        if err < tol or exact:
            break
        for a in ref:
            j = 0 if uniform else a
            act = mx[a] - mn[a]
            sa = S[j]
            new = sa * target[a] / max(1e-9, act)
            pa = prev.get(a)
            # ab dem 2. Schritt die gemessene Steigung nehmen: schraeg stehende oder gebogene Formen wachsen nicht im selben
            # Verhaeltnis wie der Faktor (0.116.6: sonst nach 7 Schritten noch 0,3 mm daneben)
            if pa is not None and abs(sa - pa[0]) > 1e-12 and (act - pa[1]) / (sa - pa[0]) > 1e-9:
                new = sa + (target[a] - act) * (sa - pa[0]) / (act - pa[1])
            prev[a] = (sa, act)
            if uniform:
                S = [v * new / sa for v in S]
            else:
                S[a] = new
        S = [min(S0[i] * 2.5, max(S0[i] / 2.5, S[i])) for i in range(3)]
    _apply(items, best[1], anchor, keep)
    mn, mx = best[2], best[3]
    shift = [0.0, 0.0, 0.0]
    for i in range(3):
        if keep[i] == 'lo':
            shift[i] = mn0[i] - mn[i]
        elif keep[i] == 'hi':
            shift[i] = mx0[i] - mx[i]
        else:
            shift[i] = (mn0[i] + mx0[i]) / 2.0 - (mn[i] + mx[i]) / 2.0
    if any(abs(v) > 1e-9 for v in shift):
        for it in items:
            o = it['o']
            o.pos = [o.pos[i] + shift[i] for i in range(3)]
    return [mn[i] + shift[i] for i in range(3)], [mx[i] + shift[i] for i in range(3)]


def _side(prev, d, ext):
    """Seite (+1 / -1), auf der die Kamera steht - mit etwas Luft um die Mitte, damit die Zahlen nicht hin und her springen."""
    if prev not in (1, -1):
        return 1 if d >= 0 else -1
    if prev > 0 and d < -0.06 * ext:
        return -1
    if prev < 0 and d > 0.06 * ext:
        return 1
    return prev


class SelBoxMixin:
    def _sb_init(self):
        self._hov_handle = None        # Griff unter der Maus
        self._pin_handle = None        # zuletzt angeklickter/gezogener Griff: seine Masspfeile bleiben stehen
        self._low_handles = False      # Hoehen-Griff sitzt unten (Kamera schaut von unten)
        self._dim_near = [None, None]  # Seiten, an denen die Zahlen fuer Breite/Tiefe ohne Griff stehen
        self._dim_zedge = None         # senkrechte Kante, an der die Hoehenzahl steht

    # ---------------------------------------------------------------- Huelle
    def _sel_box(self):
        """Huelle der Auswahl entlang der Weltachsen: (mn, mx) als Listen."""
        d = getattr(self, 'drag', None)
        if d and d.get('box') and d.get('fit') and any(o.params.get('offs') for o in self.sel):
            return [list(q) for q in d['fit'][3]]          # beim Ziehen gerechnet (die gezeigte Toleranz ist dabei nur Vorschau)
        mn = [1e18] * 3
        mx = [-1e18] * 3
        for o in self.sel:
            a, b = o.aabb()
            for i in range(3):
                mn[i] = min(mn[i], a[i])
                mx[i] = max(mx[i], b[i])
        return mn, mx

    def _sb_movable(self):
        """Groessen-Griffe gibt es nur, wenn nichts in der Auswahl gesperrt ist."""
        return bool(self.sel) and not any(o.locked for o in self.sel)

    def _sb_low(self, mn, mx):
        """Sitzt der Hoehen-Griff unten? Ja, sobald die Kamera unter der Unterseite der Auswahl steht (Nutzer: "wenn ich mit der
        kamera unter ein objekt schaue, dann sollte der Z punkt zum ziehen auch nach unten wandern")."""
        h = max(1e-6, mx[2] - mn[2])
        ez = self.cam.eye[2]
        lim = mn[2] + (0.04 * h if self._low_handles else -0.04 * h)
        self._low_handles = ez < lim
        return self._low_handles

    def _sb_ctx(self, typing=True):
        """Griff, dessen Masspfeile gerade gezeigt werden: gezogen > unter der Maus > zuletzt angeklickt. typing: wird gerade eine
        Zahl eingetippt (ohne Griff), zaehlt das wie der Griff dieses Masses - nur fuer die Masslinie, rot wird dabei kein Griff."""
        d = self.drag
        if d and d.get('mode') == 'handle' and is_size_handle(d.get('name')):
            return d['name']
        if self._hov_handle or self._pin_handle:
            return self._hov_handle or self._pin_handle
        ent = getattr(self, '_dim_entry', None)
        if typing and ent and ent[1] < 3:
            return ('ex:1', 'ey:1', 'top')[ent[1]]
        return None

    # ---------------------------------------------------------------- Zeichnen
    def _sb_handle_pt(self, name, mn, mx):
        kind, *a = name.split(':')
        cx, cy = (mn[0] + mx[0]) / 2.0, (mn[1] + mx[1]) / 2.0
        if kind == 'c':
            return (mx[0] if int(a[0]) > 0 else mn[0], mx[1] if int(a[1]) > 0 else mn[1], mn[2])
        if kind == 'ex':
            return (mx[0] if int(a[0]) > 0 else mn[0], cy, mn[2])
        if kind == 'ey':
            return (cx, mx[1] if int(a[0]) > 0 else mn[1], mn[2])
        return (cx, cy, mn[2] if kind == 'bot' else mx[2])

    def _draw_size_handles(self, mn, mx):
        """Acht Griffe unten an der Huelle und der Hoehen-Griff. -> Weltpunkt des Hoehen-Griffs."""
        from . import ui as U
        cam, c = self.cam, self.canvas
        low = self._sb_low(mn, mx)
        ctx = self._sb_ctx(typing=False) or ''
        if ctx in ('top', 'bot'):
            ctx = 'bot' if low else 'top'
        names = ['c:%d:%d' % (sx, sy) for sx in (-1, 1) for sy in (-1, 1)]
        names += ['ex:-1', 'ex:1', 'ey:-1', 'ey:1', 'bot' if low else 'top']
        hot = None
        for name in names:
            pr = cam.project(self._sb_handle_pt(name, mn, mx))
            if not pr:
                continue
            x, y = pr[0], pr[1]
            if name == ctx:
                hot = (name, x, y)
                continue
            e = 4 * U.OV
            c.create_rectangle(x - e, y - e, x + e, y + e, fill='#ffffff', outline='#1a1a1a', tags=('h', 'h:' + name))
        if hot:                                           # der aktive Griff liegt oben und ist rot
            name, x, y = hot
            e = 5 * U.OV
            c.create_rectangle(x - e, y - e, x + e, y + e, fill=HOT, outline='#ffffff', tags=('h', 'h:' + name))
        return self._sb_handle_pt('bot' if low else 'top', mn, mx)

    def _sb_label(self, base, u, gap, text, axis, tan=None, avoid=()):
        """Zahl (anklickbar, Marke dim:<Achse>) so neben den Punkt base setzen, dass ihr Kasten in Richtung u um gap frei steht.
        avoid = Bildpunkte (Drehpfeile), die frei bleiben muessen: die Zahl rueckt dann entlang der Masslinie (tan) zur Seite."""
        from . import ui as U
        from . import render
        c = self.canvas
        tg = ('dim', 'dim:%d' % axis)
        t = c.create_text(0, 0, text=text, fill=render.LABEL, font=U.FONT_B, tags=tg)
        x0, y0, x1, y1 = c.bbox(t)
        s = U.OV
        w, h = (x1 - x0) + 12 * s, (y1 - y0) + 4 * s
        x = base[0] + u[0] * (gap + abs(u[0]) * w / 2.0 + abs(u[1]) * h / 2.0)
        y = base[1] + u[1] * (gap + abs(u[0]) * w / 2.0 + abs(u[1]) * h / 2.0)
        if avoid:
            def free(px, py):
                return all(abs(px - q[0]) > w / 2.0 + 21 * s or abs(py - q[1]) > h / 2.0 + 15 * s for q in avoid)
            tn = tan or (-u[1], u[0])
            for k, out in ((0, 0), (32, 0), (-32, 0), (54, 0), (-54, 0), (0, 30), (76, 0), (-76, 0)):
                k, out = k * s, out * s
                px, py = x + tn[0] * k + u[0] * out, y + tn[1] * k + u[1] * out
                if free(px, py):
                    x, y = px, py
                    break
        W, H = max(60, c.winfo_width()), max(40, c.winfo_height())
        ent = getattr(self, '_dim_entry', None)
        if -200 < x < W + 200 and -200 < y < H + 200 or (ent and ent[1] == axis):     # am Rand der Ansicht bleibt die Zahl sichtbar
            x = min(W - w / 2.0 - 2, max(w / 2.0 + 2, x))
            y = min(H - h / 2.0 - 2, max(h / 2.0 + 2, y))
        c.coords(t, x, y)
        x0, y0, x1, y1 = c.bbox(t)
        r = c.create_rectangle(x0 - 6 * s, y0 - 2 * s, x1 + 6 * s, y1 + 2 * s, fill=U.axis_tint(axis, U.PANEL2, 0.22), outline='#8d96a6',
                               width=1, tags=tg)
        c.tag_lower(r, t)
        self._dim_pos[axis] = (x, y)

    def _sb_arrow(self, a, b, u):
        """Masslinie mit Pfeilen zwischen den Bildpunkten a und b, um DIM_OFF in Richtung u abgesetzt, mit zwei Hilfslinien."""
        from . import ui as U
        c = self.canvas
        s = U.OV                                          # waechst mit DPI und UI-Groesse (0.161.1)
        do, de, d5 = DIM_OFF * s, DIM_EXT * s, 5 * s
        a1 = (a[0] + u[0] * do, a[1] + u[1] * do)
        b1 = (b[0] + u[0] * do, b[1] + u[1] * do)
        segs = [((a[0] + u[0] * d5, a[1] + u[1] * d5, a[0] + u[0] * de, a[1] + u[1] * de), None),
                ((b[0] + u[0] * d5, b[1] + u[1] * d5, b[0] + u[0] * de, b[1] + u[1] * de), None),
                ((a1[0], a1[1], b1[0], b1[1]), 'both' if math.hypot(b1[0] - a1[0], b1[1] - a1[1]) >= 18 * s else None)]
        for xy, _ar in segs:                              # heller Saum: auf hellem und dunklem Grund lesbar
            c.create_line(xy, fill='#ffffff', width=max(1, round(3 * s)), capstyle='round', tags=('dimarrow',))
        for xy, ar in segs:
            if ar:
                c.create_line(xy, fill='#1f2430', width=max(1, round(s)), arrow=ar, arrowshape=(9 * s, 11 * s, 3 * s), tags=('dimarrow',))
            else:
                c.create_line(xy, fill='#1f2430', width=max(1, round(s)), tags=('dimarrow',))

    @staticmethod
    def _sb_tan(pa, pb):
        if not (pa and pb):
            return None
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def _sb_out_dir(self, mid, out, a, b, cen):
        """Richtung am Bildschirm, in die eine Masslinie von ihrer Kante wegrueckt: die Richtung 'out' der Welt, wie sie an der
        Kantenmitte erscheint; zeigt sie fast auf die Kamera, quer zur Kante und weg von der Mitte der Huelle."""
        cam = self.cam
        p0 = cam.project(mid)
        ext = max(1.0, math.dist(a, b))
        p1 = cam.project(tuple(mid[i] + out[i] * 0.05 * ext for i in range(3)))
        if p0 and p1:
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            n = math.hypot(dx, dy)
            ea, eb = cam.project(a), cam.project(b)
            if ea and eb:
                ex_, ey_ = eb[0] - ea[0], eb[1] - ea[1]
                en = math.hypot(ex_, ey_)
                # deutlich quer zur Kante? sonst laege die Masslinie auf der Kante
                if n > 1e-6 and (en < 1e-6 or abs(dx * ey_ - dy * ex_) / (n * en) > 0.35):
                    return (dx / n, dy / n)
                if en > 1e-6:
                    nx_, ny_ = -ey_ / en, ex_ / en
                    pc = cam.project(cen)
                    if pc and (p0[0] - pc[0]) * nx_ + (p0[1] - pc[1]) * ny_ < 0:
                        nx_, ny_ = -nx_, -ny_
                    return (nx_, ny_)
            if n > 1e-6:
                return (dx / n, dy / n)
        return (0.0, 1.0)

    def _draw_dims(self, mn, mx, avoid=()):
        """Zahlen fuer Breite (X), Tiefe (Y) und Hoehe (Z) an der Huelle; zum aktiven Griff die Masspfeile."""
        from . import ui as U
        cam = self.cam
        ctx = self._sb_ctx()
        kind, args = (ctx.split(':')[0], [int(v) for v in ctx.split(':')[1:]]) if ctx else (None, [])
        cx, cy, cz = [(mn[i] + mx[i]) / 2.0 for i in range(3)]
        ex, ey, ez = [mx[i] - mn[i] for i in range(3)]
        cen = (cx, cy, cz)
        # Seite, die der Kamera zugewandt ist (dort stehen die Zahlen, wenn kein Eck-Griff sie an seine Kanten holt)
        self._dim_near[0] = _side(self._dim_near[0], cam.eye[0] - cx, ex)
        self._dim_near[1] = _side(self._dim_near[1], cam.eye[1] - cy, ey)
        sx, sy = self._dim_near
        if cam.eye[2] < mn[2] - 1e-6:
            sx, sy = -sx, -sy                            # von unten gesehen liegt die freie Seite der Unterkanten hinten
        if kind == 'c':
            sx, sy = args[0], args[1]
        arrows = {'c': (0, 1), 'ex': (0,), 'ey': (1,), 'top': (2,), 'bot': (2,)}.get(kind, ())
        z0 = mn[2]
        # Breite: Kante entlang X an der Y-Seite sy
        ys = mx[1] if sy > 0 else mn[1]
        a, b = (mn[0], ys, z0), (mx[0], ys, z0)
        mid = (cx, ys, z0)
        pa, pb, pm = cam.project(a), cam.project(b), cam.project(mid)
        self._dim_seg[0] = cam.segment(a, b)              # (fuer das Eingabefeld, wenn die Zahl neben dem Bild liegt)
        if pm:
            u = self._sb_out_dir(mid, (0.0, float(sy), 0.0), a, b, cen)
            if 0 in arrows and pa and pb:
                self._sb_arrow(pa, pb, u)
            base = ((pa[0] + pb[0]) / 2.0, (pa[1] + pb[1]) / 2.0) if (pa and pb) else (pm[0], pm[1])
            self._sb_label((base[0] + u[0] * DIM_OFF * U.OV, base[1] + u[1] * DIM_OFF * U.OV), u, DIM_GAP * U.OV, U.fmt(ex), 0, self._sb_tan(pa, pb), avoid)
        # Tiefe: Kante entlang Y an der X-Seite sx
        xs = mx[0] if sx > 0 else mn[0]
        a, b = (xs, mn[1], z0), (xs, mx[1], z0)
        mid = (xs, cy, z0)
        pa, pb, pm = cam.project(a), cam.project(b), cam.project(mid)
        self._dim_seg[1] = cam.segment(a, b)
        if pm:
            u = self._sb_out_dir(mid, (float(sx), 0.0, 0.0), a, b, cen)
            if 1 in arrows and pa and pb:
                self._sb_arrow(pa, pb, u)
            base = ((pa[0] + pb[0]) / 2.0, (pa[1] + pb[1]) / 2.0) if (pa and pb) else (pm[0], pm[1])
            self._sb_label((base[0] + u[0] * DIM_OFF * U.OV, base[1] + u[1] * DIM_OFF * U.OV), u, DIM_GAP * U.OV, U.fmt(ey), 1, self._sb_tan(pa, pb), avoid)
        # Hoehe: an der senkrechten Kante, die im Bild am weitesten links liegt (frei neben der Auswahl)
        cand = []
        for k, (qx, qy) in enumerate(((mn[0], mn[1]), (mx[0], mn[1]), (mx[0], mx[1]), (mn[0], mx[1]))):
            p0, p1 = cam.project((qx, qy, mn[2])), cam.project((qx, qy, mx[2]))
            if p0 and p1:
                cand.append((min(p0[0], p1[0]), k, p0, p1))
        if cand:
            best = min(cand)
            cur = next((q for q in cand if q[1] == self._dim_zedge), None)
            if cur is None or best[0] < cur[0] - 6.0:
                cur = best
            self._dim_zedge = cur[1]
            p0, p1 = cur[2], cur[3]
            self._dim_seg[2] = (p0[0], p0[1], p1[0], p1[1])
            u = (-1.0, 0.0)
            if 2 in arrows:
                self._sb_arrow(p0, p1, u)
            base = ((p0[0] + p1[0]) / 2.0 - DIM_OFF, (p0[1] + p1[1]) / 2.0)
            self._sb_label(base, u, DIM_GAP, U.fmt(ez), 2, (0.0, 1.0), avoid)
        self.canvas.tag_raise('dim')

    # ---------------------------------------------------------------- Ziehen
    def _box_handle_start(self, name, e):
        objs = list(self.sel)
        mn, mx = self._sel_box()
        o = objs[0]
        d = dict(mode='handle', name=name, box=True, items=box_items(objs), box0=(list(mn), list(mx)), pushed=False, x=e.x, y=e.y,
                 o=o, st=dict(pos=tuple(o.pos), size=tuple(o.size), rot=tuple(o.rot)))
        ro, rd = self.cam.ray(e.x, e.y)
        hp = self._sb_handle_pt(name, mn, mx)
        if name in ('top', 'bot'):
            s = closest_on_line((hp[0], hp[1], 0.0), (0.0, 0.0, 1.0), ro, rd)
            d['s0'] = s if s is not None else hp[2]
            d['axy'] = (hp[0], hp[1])
        else:
            p = ray_plane_z(ro, rd, mn[2])
            d['g0'] = (p[0] - hp[0], p[1] - hp[1]) if p else (0.0, 0.0)     # wo am Griff angefasst wurde
        self._pin_handle = name
        self._begin_interact()
        self.drag = d

    def _box_handle_drag(self, e):
        from . import ui as U
        d = self.drag
        if not d['pushed'] and math.hypot(e.x - d['x'], e.y - d['y']) < 2:
            return
        shift, alt = bool(e.state & 0x1), bool(e.state & 0x20000)
        mn, mx = d['box0']
        ext0 = [mx[i] - mn[i] for i in range(3)]
        g = self.snap
        kind, *args = d['name'].split(':')
        ro, rd = self.cam.ray(e.x, e.y)
        target = {}
        keep = ['mid', 'mid', 'hi' if kind == 'bot' else 'lo']
        if kind in ('top', 'bot'):
            s = closest_on_line((d['axy'][0], d['axy'][1], 0.0), (0.0, 0.0, 1.0), ro, rd)
            if s is None:
                return
            dz = s - d['s0']
            hn = max(MIN_SIZE, ext0[2] + (dz if kind == 'top' else -dz))
            if g:
                hn = max(g, round(hn / g) * g)
            target[2] = hn
        else:
            p = ray_plane_z(ro, rd, mn[2])
            if p is None:
                return
            if kind == 'c':
                axes = [(0, int(args[0])), (1, int(args[1]))]
            elif kind == 'ex':
                axes = [(0, int(args[0]))]
            else:
                axes = [(1, int(args[0]))]
            for a, s in axes:
                q = p[a] - d['g0'][a]
                if alt:
                    ns = 2.0 * abs(q - (mn[a] + mx[a]) / 2.0)
                else:
                    ns = (q - (mn[a] if s > 0 else mx[a])) * s
                    keep[a] = 'lo' if s > 0 else 'hi'
                ns = max(ns, MIN_SIZE)
                if g:
                    ns = max(g, round(ns / g) * g)
                target[a] = ns
        if not d['pushed']:
            self.push_undo()
            d['pushed'] = True
        bmn, bmx = fit_box(d['items'], target, keep, d['box0'], uniform=shift)
        for it in d['items']:
            it['o'].touch()
        d['fit'] = (dict(target), list(keep), shift, (list(bmn), list(bmx)), ext0)
        self.hint('Größe  %s × %s × %s mm' % tuple(U.fmt(bmx[i] - bmn[i]) for i in range(3)))
        self._sync_panel()
        self.request_redraw()

    def _box_refit(self, d):
        """Nach dem Loslassen (0.116.6): gebogene Formen mit Kantenabrundung bekommen erst jetzt ihre exakte Rundung - beim Ziehen war
        sie nur mitskaliert, und an schraegen Enden aendert das die Huelle um Hundertstel. Einmal exakt nachregeln, damit das gezogene
        Mass und die feste Seite genau so stehen wie beim Ziehen."""
        from . import offset as _of, scene as sc
        if not d.get('fit') or not any(sc.is_bent_obj(o) or (_of.offs(o) and len(o._base_unoffset() or ()) <= _of.HEAVY) for o in self.sel):
            return                                         # (0.181.0: kleine Netze mit Toleranz - beim Ziehen nur Vorschau, jetzt genau)
        target, keep, uni, (emn, emx), ext_start = d['fit']
        target = dict(target)
        if not uni and len(self.sel) == 1 and self.sel[0].kind in sc.BENDABLE and quarter(self.sel[0].rot_mat()):
            for a in range(3):
                target.setdefault(a, ext_start[a])         # nicht gezogene Masse: wie beim Anfassen
        mn, mx = self._sel_box()
        ok = all(abs((mx[a] - mn[a]) - target[a]) <= FIT_TOL for a in target)
        for i in range(3):
            if keep[i] == 'lo':
                ok = ok and abs(mn[i] - emn[i]) <= FIT_TOL
            elif keep[i] == 'hi':
                ok = ok and abs(mx[i] - emx[i]) <= FIT_TOL
        if ok:
            return
        items = box_items(list(self.sel))
        fit_box(items, target, keep, (emn, emx), uniform=uni)
        for it in items:
            it['o'].touch()
        self._sync_panel()
        self.request_redraw()

    def _box_set_extent(self, axis, val):
        """Mass der Huelle entlang einer Weltachse setzen (Zahl am Objekt eingetippt). Die Seite gegenueber dem zuletzt benutzten
        Griff bleibt stehen (wie beim Ziehen); ohne Griff die Mitte, in der Hoehe die Unterseite. -> True, wenn etwas geaendert wurde"""
        if not self._sb_movable():
            return False
        mn, mx = self._sel_box()
        val = max(MIN_SIZE, float(val))
        if abs(val - (mx[axis] - mn[axis])) < 1e-7:
            return False
        keep = ['mid', 'mid', 'lo']
        ctx = self._pin_handle or ''
        kind, *args = ctx.split(':')
        if kind == 'c':
            keep[0] = 'lo' if int(args[0]) > 0 else 'hi'
            keep[1] = 'lo' if int(args[1]) > 0 else 'hi'
        elif kind == 'ex':
            keep[0] = 'lo' if int(args[0]) > 0 else 'hi'
        elif kind == 'ey':
            keep[1] = 'lo' if int(args[0]) > 0 else 'hi'
        elif kind == 'bot':
            keep[2] = 'hi'
        self.push_undo()
        items = box_items(list(self.sel))
        fit_box(items, {axis: val}, keep, (list(mn), list(mx)))
        for it in items:
            it['o'].touch()
        return True
