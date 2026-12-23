# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ansichtswuerfel in einer Ecke der 3D-Ansicht (eigener Code; Verhalten beim Ziehen und Schwenken wie bei layerling).

Er dreht sich mit der Kamera und zeigt, von wo man schaut. Seit 0.169.0 (Idee und Vorlage des Nutzers) ist er kein Wuerfel mehr, sondern
ein honiggelber Rhombenkuboktaeder: EIN geschlossener Koerper mit 26 Flaechen und dunkleren Kanten.
  * 6 grosse Quadrate mit Aufschrift (OBEN, UNTEN, VORN, HINTEN, RECHTS, LINKS) -> gerade Ansicht
  * 12 schraege Vierecke dazwischen -> Ansicht zwischen zwei Seiten, 8 Dreiecke -> Ansicht ueber die Ecke
  * anklickbar sind nur FLAECHEN; die Kanten und Ecken des Koerpers sind bloss Linien und gehoeren zu keiner eigenen Ansicht
  * Ziehen (ab 4 Pixel) dreht die Ansicht; der Klick am Ende eines Ziehens springt nicht
  * der Schwenk nach einem Klick laeuft sanft (0,32 s, auslaufend, kuerzester Weg)
Abgewandte Flaechen werden weder gezeichnet noch getroffen (Grund: WISSEN/Patente_Marken.md, EP 2 669 781). Die Fassung mit schwebenden
Teilen (0.167.0/0.168.0) liegt in Claude-Context/Vorlagen/viewcube_schwebend_0168.py.
Eigene Zutat: die drei Achsen X/Y/Z schweben mit etwas Abstand neben dem Koerper, sie beginnen links vorn unten (Wunsch des Nutzers).

Koordinaten von HoneyCAD: z nach oben, VORN ist -y. Die Kamera schaut aus Richtung (cos yaw, sin yaw) * cos pitch, sin pitch.
Laengen in HALF; jede Flaeche wird durch ihre Blickseite d = (x, y, z) aus -1/0/1 benannt."""
import math
import time

BASE_SIZE, BASE_HALF, BASE_TOP = 186, 34.0, 10
SIZE = BASE_SIZE      # Kantenlaenge des Bildes in Pixel (mal ZOOM, siehe set_zoom)
HALF = BASE_HALF      # Laengeneinheit in Pixel (mal ZOOM)
TOP_SHIFT = BASE_TOP  # oben links steht der Wuerfel naeher am Rand (sein Bild hat rundum Luft fuer die Achsen)
ZOOM = 1.0            # Groesse des Wuerfels (Optionen > Groesse des Ansichtswuerfels, seit 0.159.0)
ZOOM_MIN, ZOOM_MAX, ZOOM_DEFAULT = 50, 250, 100        # Prozent
FAC = 1.0             # DPI/UI-Groesse (ui.ui_factor, 0.161.1): bei 4K mit 200 % sonst halb so gross wie frueher
MARGIN = 6            # Abstand des Bildes vom Rand der Ansicht
OUT, FACE = 1.28, 0.72      # Abstand der sechs Quadrate von der Mitte, ihre halbe Breite (regelmaessig waere 0,53: dann passt die Schrift schlecht)
REACH = math.sqrt(OUT * OUT + 2.0 * FACE * FACE)       # bis hierhin reichen die Eckpunkte
GRAB = 2.0            # so viel weiter als gezeichnet greift der Rand des Koerpers (Pixel mal ZOOM)
DRAG_PX = 4           # ab so vielen Pixeln ist ein Druecken ein Ziehen
DRAG_DEG = 2.3        # Grad je Pixel beim Ziehen (0,04 rad wie im Vorbild: der Wuerfel folgt der Maus)
TURN_MS = 320         # Dauer des Schwenks nach einem Klick
AXIS_AT, AXIS_END = 1.50, 1.10         # die Achsen schweben neben dem Koerper: gemeinsamer Anfang bei (-AT, -AT, -AT), Spitze bei END
SS = 2                # Ueberabtastung beim Zeichnen
TEX = 120             # Kantenlaenge der Flaechen-Textur

# Flaeche: (Schluessel, Aufschrift, nach aussen, in der Flaeche nach rechts, in der Flaeche nach unten)
FACES = (('top', 'OBEN', (0, 0, 1), (1, 0, 0), (0, -1, 0)),
         ('bottom', 'UNTEN', (0, 0, -1), (1, 0, 0), (0, 1, 0)),
         ('front', 'VORN', (0, -1, 0), (1, 0, 0), (0, 0, -1)),
         ('back', 'HINTEN', (0, 1, 0), (-1, 0, 0), (0, 0, -1)),
         ('right', 'RECHTS', (1, 0, 0), (0, 1, 0), (0, 0, -1)),
         ('left', 'LINKS', (-1, 0, 0), (0, -1, 0), (0, 0, -1)))
AXES = (((1, 0, 0), (224, 88, 79), 'X'), ((0, 1, 0), (70, 170, 86), 'Y'), ((0, 0, 1), (74, 138, 232), 'Z'))
_ALL = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
SLANTS = tuple(d for d in _ALL if d.count(0) == 1)       # zwoelf schraege Vierecke
TRIS = tuple(d for d in _ALL if d.count(0) == 0)         # acht Dreiecke


def _outline(d):
    """Eckpunkte der Flaeche zur Blickseite d, der Reihe nach"""
    k = [i for i in range(3) if d[i]]
    if len(k) == 3:
        return tuple(tuple(d[i] * (OUT if i == j else FACE) for i in range(3)) for j in range(3))
    q = []
    if len(k) == 1:
        a, b = [i for i in range(3) if not d[i]]
        for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = [d[i] * OUT for i in range(3)]
            p[a], p[b] = sa * FACE, sb * FACE
            q.append(tuple(p))
        return tuple(q)
    z = d.index(0)
    for i, sz in ((k[0], -1), (k[1], -1), (k[1], 1), (k[0], 1)):
        p = [d[j] * (OUT if j == i else FACE) for j in range(3)]
        p[z] = sz * FACE
        q.append(tuple(p))
    return tuple(q)


BODY = tuple((d, tuple(v / math.sqrt(sum(map(abs, d))) for v in d), _outline(d)) for d in [f[2] for f in FACES] + list(SLANTS) + list(TRIS))
_DIST = tuple(sum(a * b for a, b in zip(n, P[0])) for _d, n, P in BODY)        # Abstand der Ebene jeder Flaeche von der Mitte
# Farben je Design: Honig im Licht, mittel, im Schatten; Kante; Aufschrift; Saum nach aussen; Flaeche unter der Maus
COLORS = {'dark': dict(hi=(255, 222, 128), mid=(247, 186, 60), low=(196, 126, 24), edge=(126, 72, 6), text=(66, 36, 0), halo=(20, 22, 27), hot=(255, 249, 226)),
          'light': dict(hi=(255, 230, 146), mid=(255, 198, 74), low=(222, 150, 36), edge=(158, 94, 10), text=(74, 40, 0), halo=(238, 241, 246), hot=(255, 252, 238)),
          # Frutiger Aero (seit 0.140.0): heller, mit Glanzstreifen
          'aero': dict(hi=(255, 240, 176), mid=(255, 206, 84), low=(232, 158, 34), edge=(164, 96, 6), text=(74, 40, 0), halo=(236, 246, 253), hot=(255, 253, 242))}
LIGHT = (-0.36, 0.74, 0.57)              # Licht von links oben vor dem Bild (rechts, oben, zum Betrachter)
_fonts = {}
_tex = {}


def _add(a, b, s=1.0):
    return (a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def dir_angles(d, yaw_now=-90.0):
    """(yaw, pitch) in Grad, aus denen die Kamera bei Blickseite d schaut. Genau von oben/unten: VORN liegt unten im Bild."""
    L = math.sqrt(_dot(d, d)) or 1.0
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, d[2] / L))))
    if d[0] == 0 and d[1] == 0:
        return -90.0, pitch
    return math.degrees(math.atan2(d[1], d[0])), pitch


def dir_name(d):
    """'Ansicht von vorn links oben' usw."""
    parts = []
    if d[1]:
        parts.append('vorn' if d[1] < 0 else 'hinten')
    if d[0]:
        parts.append('rechts' if d[0] > 0 else 'links')
    if d[2]:
        parts.append('oben' if d[2] > 0 else 'unten')
    return 'Ansicht von ' + ' '.join(parts)


def set_zoom(pct, fac=None):
    """Groesse des Wuerfels in Prozent (50..250) -> die genommene Prozentzahl. Bild, Kanten, Schrift und Trefferflaeche wachsen mit;
    fac = Faktor fuer Bildschirm-DPI und UI-Groesse (bleibt, wenn nicht angegeben)."""
    global ZOOM, SIZE, HALF, TOP_SHIFT, FAC
    try:
        p = int(min(ZOOM_MAX, max(ZOOM_MIN, round(float(pct)))))
    except (TypeError, ValueError):
        p = ZOOM_DEFAULT
    if fac is not None:
        FAC = max(1.0, float(fac))
    ZOOM = p / 100.0 * FAC
    SIZE = int(round(BASE_SIZE * ZOOM))
    HALF = BASE_HALF * ZOOM
    TOP_SHIFT = int(round(BASE_TOP * ZOOM))
    return p


def origin(cam):
    """Linke obere Ecke des Wuerfel-Bildes: unten links - oder oben links, wenn dort unten die Biene steht (cam.vc_top)"""
    if getattr(cam, 'vc_top', False):
        return MARGIN, MARGIN - TOP_SHIFT
    return MARGIN, cam.h - MARGIN - SIZE


def center(cam):
    """Mitte des Wuerfels in der Ansicht"""
    x, y = origin(cam)
    return x + SIZE / 2.0, y + SIZE / 2.0


def _basis(cam):
    return cam.r, cam.u, tuple(-v for v in cam.f)


def _p2(p, r, u):
    return _dot(p, r) * HALF, -_dot(p, u) * HALF


def visible(e):
    """Nummern der Flaechen (BODY), die man von e aus sieht"""
    return [i for i, (_d, n, _P) in enumerate(BODY) if _dot(n, e) > 0.02]


def middle(d):
    """Mitte der Flaeche zur Blickseite d (in HALF)"""
    P = _outline(d)
    return tuple(sum(p[i] for p in P) / len(P) for i in range(3))


def _depth(px, py, Q):
    """Wie weit liegt der Bildpunkt im Vieleck Q (konvex)? Pixel bis zum naechsten Rand, negativ = draussen"""
    A = sum(Q[i][0] * Q[(i + 1) % len(Q)][1] - Q[(i + 1) % len(Q)][0] * Q[i][1] for i in range(len(Q)))
    s, best = (1.0 if A > 0 else -1.0), 9e9
    for i in range(len(Q)):
        (ax, ay), (bx, by) = Q[i], Q[(i + 1) % len(Q)]
        L = math.hypot(bx - ax, by - ay)
        if L > 1e-9:
            best = min(best, s * ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / L)
    return best


def target(cam, x, y):
    """Flaeche unter der Maus -> ihre Blickseite (x, y, z) oder None. Die sichtbaren Flaechen liegen lueckenlos nebeneinander."""
    cx, cy = center(cam)
    px, py = x - cx, y - cy
    if math.hypot(px, py) > REACH * HALF + GRAB * ZOOM:
        return None
    r, u, e = _basis(cam)
    t, d = max((_depth(px, py, [_p2(p, r, u) for p in BODY[i][2]]), BODY[i][0]) for i in visible(e))
    return d if t >= -GRAB * ZOOM else None


def _hidden(p, e):
    """Verdeckt der Koerper den Punkt p, wenn man aus Richtung e schaut?"""
    lo, hi = 1e-3, 9e9
    for (_d, n, _P), w in zip(BODY, _DIST):
        a, b = _dot(n, e), w - _dot(n, p)                        # a * t <= b
        if abs(a) < 1e-9:
            if b < 0:
                return False
        elif a > 0:
            hi = min(hi, b / a)
        else:
            lo = max(lo, b / a)
        if lo >= hi:
            return False
    return True


def inside(cam, x, y):
    """Gehoert (x, y) dem Ansichtswuerfel? Ein Kreis um die Mitte, in dem er in jeder Drehung Platz hat"""
    cx, cy = center(cam)
    return math.hypot(x - cx, y - cy) <= REACH * HALF + GRAB * ZOOM


def _font(size):
    f = _fonts.get(size)
    if f is None:
        from .textgen import file_font
        f = _fonts[size] = file_font(('segoeuib.ttf', 'arialbd.ttf'), size)
    return f


def _texture(theme, label):
    """Aufschrift eines Quadrats von vorn (durchsichtiger Grund)"""
    key = (theme, label)
    t = _tex.get(key)
    if t is not None:
        return t
    from PIL import Image, ImageDraw
    col = COLORS[theme]['text']
    img = Image.new('RGBA', (TEX, TEX), col + (0,))              # (Grund in der Schriftfarbe: keine hellen Saeume beim Umrechnen)
    d = ImageDraw.Draw(img)
    size = 34
    f = _font(size)
    while size > 12 and d.textlength(label, font=f) > TEX * 0.82:
        size -= 1
        f = _font(size)
    d.text((TEX / 2.0, TEX / 2.0), label, font=f, fill=col + (255,), anchor='mm')
    if len(_tex) > 100:
        _tex.clear()
    _tex[key] = img
    return img


def _mix(a, b, t):
    return tuple(int(round(p + (q - p) * t)) for p, q in zip(a, b))


def _shade(col, n, r, u, e):
    """Honig je nach Lage der Flaeche zum Licht"""
    t = _dot(n, r) * LIGHT[0] + _dot(n, u) * LIGHT[1] + _dot(n, e) * LIGHT[2]
    return _mix(col['mid'], col['hi'], min(1.0, (t - 0.45) / 0.5)) if t > 0.45 else _mix(col['low'], col['mid'], max(0.0, (t + 0.45) / 0.9))


def image(cam, theme='dark', hot=None, labels=None, ss=None):
    """Bild des Koerpers (RGBA, SIZE x SIZE) fuer die Kamera. hot = Blickseite der Flaeche unter der Maus. ss = Ueberabtastung (1 =
    schnell, ohne Glaettung: waehrend sich die Ansicht bewegt, 0.162.0 - bei 4K und grossem Wuerfel kostete jedes Bild sonst bis 36 ms)"""
    ss = (SS if SIZE > 230 else SS + 1) if ss is None else max(1, int(ss))     # klein: feiner glaetten (kostet dort kaum etwas)
    from PIL import Image, ImageDraw
    theme = theme if theme in COLORS else 'light'        # unbekanntes Design: hell (seit 0.140.0, vorher dunkel)
    col = COLORS[theme]
    r, u, e = _basis(cam)
    W = SIZE * ss
    c = W / 2.0
    out = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    draw = ImageDraw.Draw(out)

    def P(p):
        x, y = _p2(p, r, u)
        return c + x * ss, c + y * ss

    def dick(px):
        return max(1, int(round(ss * px * ZOOM)))

    def strich(a, b, colr, px):
        """Strich mit runden Enden"""
        draw.line((a, b), fill=colr + (255,), width=dick(px))
        q = dick(px) / 2.0
        if q > 1:
            for m in (a, b):
                draw.ellipse((m[0] - q, m[1] - q, m[0] + q, m[1] + q), fill=colr + (255,))

    org = (-AXIS_AT,) * 3
    N = 24                                               # Teilstuecke je Achse: gezeichnet wird, was der Koerper nicht verdeckt
    ln = AXIS_AT + AXIS_END
    vis = visible(e)
    Q = {i: [P(p) for p in BODY[i][2]] for i in vis}
    for i in vis:                                        # Saum: haelt den Koerper auf jedem Hintergrund sichtbar
        for j, q in enumerate(Q[i]):
            strich(q, Q[i][(j + 1) % len(Q[i])], col['halo'], 4.2)
    for i in vis:
        d, n, _P = BODY[i]
        draw.polygon(Q[i], fill=(col['hot'] if d == hot else _shade(col, n, r, u, e)) + (255,))
    if theme == 'aero' and ss > 1:                       # Glanz: die obere Haelfte jeder Flaeche etwas heller, sanft auslaufend
        lay = Image.new('RGBA', (W, W), (255, 255, 255, 0))
        g = ImageDraw.Draw(lay)
        for i in vis:
            top, low = min(q[1] for q in Q[i]), max(q[1] for q in Q[i])
            for k in range(6):
                y = top + (low - top) * 0.55 * (1.0 - k / 6.0)
                g.polygon(_cut(Q[i], y), fill=(255, 255, 255, 14 * (k + 1)))
        out.alpha_composite(lay)
    for i in vis:                                        # Aufschriften
        key = next((f for f in FACES if f[2] == BODY[i][0]), None)
        if key is None:
            continue
        name, lab, n, fr, fd = key
        tex = _texture(theme, (labels or {}).get(name, lab))
        c0, a0, b0 = P(tuple(v * OUT for v in n)), _p2(fr, r, u), _p2(fd, r, u)
        ax_, ay_, bx_, by_ = (v * ss * FACE for v in (a0[0], a0[1], b0[0], b0[1]))
        det = ax_ * by_ - ay_ * bx_
        if abs(det) < 1e-6:
            continue
        # Bildpunkt (x, y) -> Flaechenkoordinaten (a, b) in -1..1 -> Texturpunkt
        k = TEX / 2.0
        m00, m01 = by_ / det * k, -bx_ / det * k
        m10, m11 = -ay_ / det * k, ax_ / det * k
        # nur das Rechteck um die Flaeche umrechnen (schneller als das ganze Bild)
        ex, ey = abs(ax_) + abs(bx_), abs(ay_) + abs(by_)
        x0, y0 = max(0, int(c0[0] - ex) - 1), max(0, int(c0[1] - ey) - 1)
        x1, y1 = min(W, int(c0[0] + ex) + 2), min(W, int(c0[1] + ey) + 2)
        if x1 <= x0 or y1 <= y0:
            continue
        ox, oy = c0[0] - x0, c0[1] - y0
        data = (m00, m01, k - m00 * ox - m01 * oy, m10, m11, k - m10 * ox - m11 * oy)
        out.alpha_composite(tex.transform((x1 - x0, y1 - y0), Image.AFFINE, data, resample=Image.BILINEAR), (x0, y0))
    draw = ImageDraw.Draw(out)
    for i in vis:                                        # Kanten: etwas dunkler als der Honig
        for j, q in enumerate(Q[i]):
            strich(q, Q[i][(j + 1) % len(Q[i])], col['edge'], 1.5)
    if hot is not None:
        for i in vis:
            if BODY[i][0] == hot:
                for j, q in enumerate(Q[i]):
                    strich(q, Q[i][(j + 1) % len(Q[i])], col['edge'], 2.4)
    zuege = []
    for ax, acol, _l in AXES:
        frei = [not _hidden(_add(org, ax, ln * (k + 0.5) / N), e) for k in range(N)] + [False]
        k = 0
        while k < N:
            j = k
            while frei[j]:
                j += 1
            if j > k:
                zuege.append((P(_add(org, ax, ln * k / N)), P(_add(org, ax, ln * j / N)), acol))
            k = j + 1
    for a, b, _c in zuege:                               # erst alle Saeume, dann die Farben (am gemeinsamen Anfang)
        strich(a, b, col['halo'], 4.8)
    for a, b, acol in zuege:
        strich(a, b, acol, 2.6)
    f = _font(max(6, int(11.5 * ss * ZOOM)))
    for ax, acol, lab in AXES:
        t3 = _add(org, ax, ln + 0.25)
        if not _hidden(t3, e):
            draw.text(P(t3), lab, font=f, fill=acol + (255,), anchor='mm', stroke_width=max(1, int(ss * 1.2 * ZOOM)), stroke_fill=col['halo'] + (255,))
    return out if ss == 1 else out.resize((SIZE, SIZE), Image.LANCZOS)


def _cut(Q, y):
    """Teil des Vielecks oberhalb der Bildzeile y"""
    out = []
    for i in range(len(Q)):
        a, b = Q[i], Q[(i + 1) % len(Q)]
        if a[1] <= y:
            out.append(a)
        if (a[1] <= y) != (b[1] <= y):
            t = (y - a[1]) / (b[1] - a[1])
            out.append((a[0] + (b[0] - a[0]) * t, y))
    return out if len(out) > 2 else [Q[0]] * 3


def ease(t):
    """Auslaufende Bewegung 0..1"""
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


class ViewCubeMixin:
    """Ansichtswuerfel in der 3D-Ansicht der App: zeichnen, anklicken, ziehen."""

    def _vc_init(self):
        self._vc_hot = None          # Blickseite unter der Maus
        self._vc_down = None         # dict(x, y, lx, ly, drag) waehrend die Maus auf dem Wuerfel gedrueckt ist
        self._vc_turn = None         # laufender Schwenk
        self._vc_photo = None
        self._vc_key = None
        self._vc_on = True
        from .ui import ui_factor
        self.vc_zoom = set_zoom(getattr(self, 'settings', {}).get('viewcube_size', ZOOM_DEFAULT), ui_factor(self))

    def vc_set_size(self, pct):
        """Groesse des Ansichtswuerfels in Prozent setzen, merken und neu zeichnen"""
        self.vc_zoom = set_zoom(pct)
        self.settings['viewcube_size'] = self.vc_zoom
        try:
            from . import ui
            ui.save_settings(self.settings)
        except Exception:   # noqa
            pass
        self._vc_photo = self._vc_key = None
        self._vc_draw()

    def cmd_vc_size(self):
        """Fenster mit Schieberegler wie bei der Biene: wie gross der Ansichtswuerfel ist (Nutzer 2026-12-21)."""
        import tkinter as tk
        from . import ui
        win = tk.Toplevel(self)
        win.title('Größe des Ansichtswürfels')
        win.configure(bg=ui.PANEL)
        win.transient(self)
        win.resizable(False, False)
        tk.Label(win, text='Größe des Ansichtswürfels (Prozent)', bg=ui.PANEL, fg=ui.FG).pack(padx=14, pady=(12, 4), anchor='w')
        var = tk.IntVar(value=self.vc_zoom)
        sc = tk.Scale(win, from_=ZOOM_MIN, to=ZOOM_MAX, orient='horizontal', variable=var, length=ui.px(self, 320), resolution=10,
                      bg=ui.PANEL, fg=ui.FG, highlightthickness=0, troughcolor=ui.PANEL2, command=lambda v: self.vc_set_size(v))
        sc.pack(padx=14, pady=4)
        from .hollowmode import aero_scale, theme_follow
        aero_scale(sc)
        theme_follow(self, sc, lambda: aero_scale(sc))
        row = tk.Frame(win, bg=ui.PANEL)
        row.pack(fill='x', padx=14, pady=(6, 12))
        ui.Btn(row, 'Standard', lambda: (var.set(ZOOM_DEFAULT), self.vc_set_size(ZOOM_DEFAULT)),
               'Größe des Ansichtswürfels auf den Standard zurücksetzen', self, bg=ui.PANEL2, pady=3).pack(side='left')
        ui.Btn(row, 'Schließen', win.destroy, 'Fenster schließen', self, bg=ui.HONEY, fg='#1b1d23', pady=3).pack(side='right')
        win.scale, win.var = sc, var
        self._vc_size_win = win
        return win

    def _vc_theme(self):
        from . import ui
        return ui.THEME_NAME

    def _vc_labels(self):
        from . import i18n
        return {f[0]: i18n.T(f[1]) for f in FACES}

    def _vc_draw(self):
        """Wuerfel auf die Ansicht legen (nach jedem Neuzeichnen und wenn sich die Zone unter der Maus aendert)."""
        if not getattr(self, '_vc_on', False):
            return
        from PIL import ImageTk
        c = self.canvas
        c.delete('viewcube')
        cam = self.cam
        fast = bool(getattr(self, '_interacting', False) or getattr(self, '_sc_goal', None) is not None)   # Ansicht bewegt sich
        key = (round(cam.yaw, 2), round(cam.pitch, 2), self._vc_theme(), self._vc_hot, fast)
        if self._vc_photo is None or self._vc_key != key:      # steht die Kamera (Objekt ziehen ...), kostet der Wuerfel nichts
            try:
                img = image(cam, key[2], self._vc_hot, self._vc_labels(), ss=1 if fast else None)
            except Exception:   # noqa
                return
            self._vc_photo, self._vc_key = ImageTk.PhotoImage(img), key
        ox, oy = origin(self.cam)
        c.create_image(ox, oy, anchor='nw', image=self._vc_photo, tags='viewcube')
        if fast and getattr(self, '_vc_refine_job', None) is None:   # steht die Ansicht wieder: scharfes Bild nachreichen
            self._vc_refine_job = self.after(200, self._vc_refine)

    def _vc_refine(self):
        self._vc_refine_job = None
        if getattr(self, '_interacting', False) or getattr(self, '_sc_goal', None) is not None:
            self._vc_refine_job = self.after(200, self._vc_refine)
            return
        try:
            self._vc_draw()
        except Exception:   # noqa
            pass

    def _vc_set_hot(self, hot):
        if hot != self._vc_hot:
            self._vc_hot = hot
            self._vc_draw()
            try:
                self.canvas.configure(cursor='hand2' if hot is not None else '')
            except Exception:   # noqa
                pass
            if hot is not None:
                self.hint(dir_name(hot) + ' – ziehen dreht die Ansicht')

    def _vc_hover(self, e):
        """-> True, wenn die Maus ueber dem Wuerfel steht (die Ansicht darunter reagiert dann nicht)"""
        if not self._vc_on or self.drag or not inside(self.cam, e.x, e.y):
            self._vc_set_hot(None)
            return False
        self._vc_set_hot(target(self.cam, e.x, e.y))
        return True

    def _vc_press(self, e):
        if not self._vc_on or self.drag or not inside(self.cam, e.x, e.y):
            return False
        self._vc_stop()
        self._vc_down = dict(x=e.x, y=e.y, lx=e.x, ly=e.y, drag=False)
        return True

    def _vc_motion(self, e):
        d = self._vc_down
        if d is None:
            return False
        if not d['drag']:
            if math.hypot(e.x - d['x'], e.y - d['y']) < DRAG_PX:
                return True
            d['drag'] = True
            self._vc_set_hot(None)
            self.canvas.configure(cursor='fleur')
            if hasattr(self, '_orbit_begin'):
                d['piv'] = self._orbit_begin()           # Drehpunkt bei Platte/Objekten (siehe ui._pivot_clamp)
        cam = self.cam
        cam.yaw -= (e.x - d['lx']) * DRAG_DEG
        cam.pitch = max(-89.0, min(89.0, cam.pitch + (e.y - d['ly']) * DRAG_DEG))
        d['lx'], d['ly'] = e.x, e.y
        if d.get('piv'):
            cam.orbit_about(*d['piv'])
        else:
            cam.update()
        self.request_redraw()
        return True

    def _vc_release(self, e):
        d = self._vc_down
        if d is None:
            return False
        self._vc_down = None
        if d['drag']:
            self.canvas.configure(cursor='')
            self._vc_hover(e)
            return True
        z = target(self.cam, e.x, e.y)
        if z is not None:
            self.view_cube_look(z)
        return True

    # ---- Schwenk
    def view_cube_look(self, d, animate=True):
        """Ansicht von der Blickseite d = (x, y, z) aus -1/0/1, z. B. (0, -1, 0) = von vorn, (1, -1, 1) = Ecke vorn rechts oben."""
        self._vc_turn_to(*dir_angles(d), animate=animate)

    def _vc_turn_to(self, yaw, pitch, animate=True):
        """Sanft auf diese Winkel schwenken (kuerzester Weg)"""
        cam = self.cam
        pitch = max(-89.0, min(89.0, pitch))
        self._vc_stop()
        if hasattr(self, '_sc_stop'):
            try:
                self._sc_stop()
            except Exception:   # noqa
                pass
        piv = self._orbit_begin() if hasattr(self, '_orbit_begin') else None     # Drehpunkt bei Platte/Objekten (siehe ui._pivot_clamp)
        dy = (yaw - cam.yaw + 180.0) % 360.0 - 180.0
        if not animate or (abs(dy) < 0.05 and abs(pitch - cam.pitch) < 0.05):
            cam.yaw, cam.pitch = yaw, pitch
            if piv:
                cam.orbit_about(*piv)
            else:
                cam.update()
            self.request_redraw()
            return
        self._vc_turn = dict(y0=cam.yaw, p0=cam.pitch, dy=dy, dp=pitch - cam.pitch, t0=time.perf_counter(), yaw=yaw, pitch=pitch, job=None,
                             piv=piv)
        self._vc_step()

    def _vc_stop(self):
        t = self._vc_turn
        self._vc_turn = None
        if t is not None and t.get('job') is not None:
            try:
                self.after_cancel(t['job'])
            except Exception:   # noqa
                pass

    def _vc_step(self):
        t = self._vc_turn
        if t is None:
            return
        cam = self.cam
        k = (time.perf_counter() - t['t0']) * 1000.0 / TURN_MS
        if k >= 1.0:
            cam.yaw, cam.pitch = t['yaw'], t['pitch']
            self._vc_turn = None
        else:
            s = ease(k)
            cam.yaw, cam.pitch = t['y0'] + t['dy'] * s, t['p0'] + t['dp'] * s
            t['job'] = self.after(12, self._vc_step)
        if t.get('piv'):
            cam.orbit_about(*t['piv'])
        else:
            cam.update()
        self.request_redraw()
