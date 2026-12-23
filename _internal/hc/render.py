# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kamera und Software-Renderer (Painter-Algorithmus auf einem Tk-Canvas)."""
import itertools
import math
from operator import itemgetter

from .geom import v_cross, v_norm, v_sub, v_dot

try:
    from PIL import Image, ImageDraw
    HAVE_PIL = True
except Exception:  # noqa
    HAVE_PIL = False
try:
    from PIL import ImageTk
except Exception:  # noqa
    ImageTk = None

_camver = itertools.count(1)

THEMES = {
    'dark': dict(BG='#14161b', PLANE_FILL='#222a38', GRID_MINOR='#2f3a4d', GRID_MAJOR='#41506a',
                 LABEL='#ffe29a', LABEL_SHADOW='#000000', EDGE='#06080c'),
    'light': dict(BG='#eef1f6', PLANE_FILL='#dfe8f5', GRID_MINOR='#bccbe3', GRID_MAJOR='#8fa7cc',
                  LABEL='#1f2430', LABEL_SHADOW='#ffffff', EDGE='#2a3b5a'),
}
BG = PLANE_FILL = GRID_MINOR = GRID_MAJOR = LABEL = LABEL_SHADOW = EDGE = ''


def set_theme(name):
    globals().update(THEMES[name])


set_theme('dark')
HOLE_COL = '#9aa7bd'
GHOST_COL = '#ffd23c'      # Hervorhebung gewaehlter Teile (gelblich, durchsichtig)
GHOST_ALPHA = 120
HONEY = '#f5a623'


def view_basis(yaw, pitch):
    """(rechts, oben, vorwaerts) der Kamera fuer Drehwinkel in Grad - haengt nur von den Winkeln ab, nicht vom Zielpunkt."""
    y, p = math.radians(yaw), math.radians(max(-89.0, min(89.0, pitch)))
    cp = math.cos(p)
    f = (-cp * math.cos(y), -cp * math.sin(y), -math.sin(p))
    r = v_norm(v_cross(f, (0.0, 0.0, 1.0)))
    return r, v_cross(r, f), f


def pivot_target(yaw, pitch, dist, P, v):
    """Zielpunkt der Kamera, bei dem der Weltpunkt P die Sichtkoordinaten v (rechts, oben, Tiefe) hat. Damit dreht sich die
    Ansicht um P, auch wenn P nicht in der Bildmitte liegt: P bleibt beim Drehen an seiner Stelle im Bild."""
    r, u, f = view_basis(yaw, pitch)
    return tuple(P[i] - (v[0] * r[i] + v[1] * u[i] + v[2] * f[i]) + f[i] * dist for i in range(3))


class Camera:
    def __init__(self):
        self.yaw = -50.0
        self.pitch = 32.0
        self.dist = 380.0
        self.target = [0.0, 0.0, 0.0]
        self.ortho = False
        self.fov = 40.0
        self.w = 800
        self.h = 600
        self.version = 0
        self._ss = None
        self.update()

    def home(self, plane=None):
        """Startansicht; mit plane (Breite, Laenge in mm) so weit weg, dass jede Platte gleich gross erscheint (wie 200 mm
        bei 380 mm Abstand) - eine 254-mm-Platte fuellte sonst die Ansicht uebervoll (Nutzer 2026-12-21, 0.161.1)"""
        d = 380.0
        try:
            if plane is not None:
                d = 1.9 * max(float(v) for v in (plane if isinstance(plane, (list, tuple)) else (plane,)))
        except (TypeError, ValueError):
            pass
        self.yaw, self.pitch, self.dist = -50.0, 32.0, max(120.0, min(6000.0, d))
        self.target = [0.0, 0.0, 0.0]
        self.update()

    def update(self):
        self.version = next(_camver)
        self.pitch = max(-89.0, min(89.0, self.pitch))
        self.dist = max(2.0, min(6000.0, self.dist))
        yaw, p = math.radians(self.yaw), math.radians(self.pitch)
        cp = math.cos(p)
        t = self.target
        self.eye = (t[0] + self.dist * cp * math.cos(yaw),
                    t[1] + self.dist * cp * math.sin(yaw),
                    t[2] + self.dist * math.sin(p))
        self.f = v_norm(v_sub(t, self.eye))
        self.r = v_norm(v_cross(self.f, (0.0, 0.0, 1.0)))
        self.u = v_cross(self.r, self.f)
        self.k = (self.h / 2.0) / math.tan(math.radians(self.fov) / 2.0)
        self.ok = self.k / self.dist
        self.near = -1e9 if self.ortho else 1.0
        # Licht (Richtung zum Licht) relativ zur Kamera: links-oben-vorne
        lx, ly, lz = -0.45, 0.6, -0.66
        n = math.sqrt(lx * lx + ly * ly + lz * lz)
        lx, ly, lz = lx / n, ly / n, lz / n
        self.light = tuple(lx * self.r[i] + ly * self.u[i] + lz * self.f[i] for i in range(3))

    def scaled(self, ss):
        """Kamera mit ss-facher Aufloesung (fuer Supersampling), gecacht."""
        c = self._ss
        if c and c[0] == self.version and c[1] == ss:
            return c[2]
        cam = Camera()
        cam.yaw, cam.pitch, cam.dist = self.yaw, self.pitch, self.dist
        cam.target = list(self.target)
        cam.ortho, cam.fov = self.ortho, self.fov
        cam.w, cam.h = self.w * ss, self.h * ss
        cam.update()
        self._ss = (self.version, ss, cam)
        return cam

    def set_size(self, w, h):
        self.w, self.h = max(1, w), max(1, h)
        self.update()

    def to_view(self, p):
        dx, dy, dz = p[0] - self.eye[0], p[1] - self.eye[1], p[2] - self.eye[2]
        return (dx * self.r[0] + dy * self.r[1] + dz * self.r[2],
                dx * self.u[0] + dy * self.u[1] + dz * self.u[2],
                dx * self.f[0] + dy * self.f[1] + dz * self.f[2])

    def _scr(self, v):
        if self.ortho:
            return (self.w / 2 + v[0] * self.ok, self.h / 2 - v[1] * self.ok)
        s = self.k / v[2]
        return (self.w / 2 + v[0] * s, self.h / 2 - v[1] * s)

    def project(self, p):
        """-> (sx, sy, tiefe) oder None wenn hinter der Kamera."""
        v = self.to_view(p)
        if v[2] < self.near:
            return None
        s = self._scr(v)
        return (s[0], s[1], v[2])

    def segment(self, p0, p1):
        """Projiziert Strecke mit Near-Clipping -> (x0,y0,x1,y1) oder None."""
        a, b = self.to_view(p0), self.to_view(p1)
        n = self.near
        if a[2] < n and b[2] < n:
            return None
        if a[2] < n:
            t = (n - a[2]) / (b[2] - a[2])
            a = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        elif b[2] < n:
            t = (n - b[2]) / (a[2] - b[2])
            b = tuple(b[i] + (a[i] - b[i]) * t for i in range(3))
        sa, sb = self._scr(a), self._scr(b)
        return (sa[0], sa[1], sb[0], sb[1])

    def ray(self, sx, sy):
        """Strahl durch Pixel -> (Ursprung, Richtung normiert)."""
        dx, dy = sx - self.w / 2, self.h / 2 - sy
        if self.ortho:
            o = tuple(self.eye[i] + self.r[i] * dx / self.ok + self.u[i] * dy / self.ok
                      for i in range(3))
            return o, self.f
        d = tuple(self.f[i] * self.k + self.r[i] * dx + self.u[i] * dy for i in range(3))
        return self.eye, v_norm(d)

    def orbit_about(self, P, v):
        """Nach geaendertem yaw/pitch: Ziel so setzen, dass der Weltpunkt P seine Sichtkoordinaten v = to_view(P) behaelt."""
        self.dist = max(2.0, min(6000.0, self.dist))
        self.target = list(pivot_target(self.yaw, self.pitch, self.dist, P, v))
        self.update()

    def pan(self, dx, dy):
        s = self.dist / self.k
        for i in range(3):
            self.target[i] += -self.r[i] * dx * s + self.u[i] * dy * s
        self.update()

    def fit(self, mn, mx):
        c = [(mn[i] + mx[i]) / 2 for i in range(3)]
        rad = max(math.sqrt(sum((mx[i] - mn[i]) ** 2 for i in range(3))) / 2, 10.0)
        self.target = c
        self.dist = rad / math.sin(math.radians(self.fov) / 2) * 1.05
        self.update()


def ray_plane_z(o, d, z):
    if abs(d[2]) < 1e-6:
        return None
    t = (z - o[2]) / d[2]
    if t < 0:
        return None
    return (o[0] + d[0] * t, o[1] + d[1] * t, z)


def closest_on_line(p1, d1, p2, d2):
    """Parameter s auf Gerade 1 (p1 + s*d1), die der Geraden 2 am naechsten liegt."""
    w0 = v_sub(p1, p2)
    a, b, c = v_dot(d1, d1), v_dot(d1, d2), v_dot(d2, d2)
    d, e = v_dot(d1, w0), v_dot(d2, w0)
    den = a * c - b * b
    if abs(den) < 1e-8:
        return None
    return (b * e - c * d) / den


def _hex(c):
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


class Renderer:
    def __init__(self):
        self._cc = {}
        self.auto_hide_minor = True
        self.draw_edges = True
        self.hole_alpha = 255

    def shade(self, col, q, sel):
        key = (col, q, sel)
        h = self._cc.get(key)
        if h is None:
            r, g, b = _hex(col)
            i = q / 31.0
            r, g, b = r * i, g * i, b * i
            if sel:
                r, g, b = r + (255 - r) * 0.18, g + (205 - g) * 0.18, b + (110 - b) * 0.18
            h = '#%02x%02x%02x' % (min(255, int(r)), min(255, int(g)), min(255, int(b)))
            self._cc[key] = h
        return h

    # ------------------------------------------------------------ Projektion
    def project_obj(self, obj, cam, lod=False, regions=None):
        key = (cam.version, obj.version, lod, regions)
        pc = obj._pc
        if pc is not None and pc[0] == key:
            return pc[1]
        ex, ey, ez = cam.eye
        rx, ry, rz = cam.r
        ux, uy, uz = cam.u
        fx, fy, fz = cam.f
        lx, ly, lz = cam.light
        cx, cy = cam.w / 2.0, cam.h / 2.0
        k, ok, near, ortho = cam.k, cam.ok, cam.near, cam.ortho
        out = []
        add = out.append
        for (a, b, c, col) in (obj.lod_tris() if lod else obj.render_tris(24.0, regions)):
            pts = []
            good = True
            for p in (a, b, c):
                dx, dy, dz = p[0] - ex, p[1] - ey, p[2] - ez
                vz = dx * fx + dy * fy + dz * fz
                if vz < near:
                    good = False
                    break
                vx = dx * rx + dy * ry + dz * rz
                vy = dx * ux + dy * uy + dz * uz
                if ortho:
                    pts.append((cx + vx * ok, cy - vy * ok, vz))
                else:
                    s = k / vz
                    pts.append((cx + vx * s, cy - vy * s, vz))
            if not good:
                continue
            (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = pts
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if area >= -0.02:
                continue  # Rueckseite / entartet
            e1x, e1y, e1z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            e2x, e2y, e2z = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx = e1y * e2z - e1z * e2y
            ny = e1z * e2x - e1x * e2z
            nz = e1x * e2y - e1y * e2x
            ln = math.sqrt(nx * nx + ny * ny + nz * nz)
            if ln < 1e-12:
                continue
            nx /= ln
            ny /= ln
            nz /= ln
            diff = nx * lx + ny * ly + nz * lz
            if diff < 0:
                diff = 0.0
            inten = 0.34 + 0.56 * diff + 0.12 * (0.5 + 0.5 * nz)
            q = int(inten * 31)
            add(((z0 + z1 + z2) / 3.0, (x0, y0, x1, y1, x2, y2), q, col, obj))
        obj._pc = (key, out)
        return out

    # ------------------------------------------------------------ Zeichnen
    def draw_scene(self, canvas, cam, objs, sel_ids, plane=200, step=10, grid=True,
                   gizmo=True, bg=None):
        canvas.delete('all')
        canvas.configure(bg=bg or BG)
        if grid and plane:
            self._draw_grid(canvas, cam, plane, step)
        items = []
        for o in objs:
            it = self.project_obj(o, cam)
            if getattr(o, 'ghost', False):
                it = [(-1e9,) + tuple(t[1:]) for t in it]      # Hervorhebung zuletzt (oben) zeichnen
            items.extend(it)
        items.sort(key=itemgetter(0), reverse=True)
        shade = self.shade
        cp = canvas.create_polygon
        for d, co, q, col, o in items:
            sel = o.id in sel_ids
            if o.hole:
                f = shade(GHOST_COL if getattr(o, 'ghost', False) else HOLE_COL, q, sel)
                cp(co, fill=f, outline=f, stipple='gray50', tags=o.tag)
            else:
                f = shade(col, q, sel)
                cp(co, fill=f, outline=f, tags=o.tag)
        if gizmo:
            self._draw_gizmo(canvas, cam)

    def shade_rgb(self, col, q, sel):
        key = ('rgb', col, q, sel)
        h = self._cc.get(key)
        if h is None:
            r, g, b = _hex(col)
            i = q / 31.0
            r, g, b = r * i, g * i, b * i
            if sel:
                r, g, b = r + (255 - r) * 0.18, g + (205 - g) * 0.18, b + (110 - b) * 0.18
            h = (min(255, int(r)), min(255, int(g)), min(255, int(b)))
            self._cc[key] = h
        return h

    # ------------------------------------------------------------ Raster
    @staticmethod
    def plane_wd(plane):
        if isinstance(plane, (tuple, list)):
            return float(plane[0]), float(plane[1])
        return float(plane), float(plane)

    @staticmethod
    def minor_visible(cam, step, thr=4.0):
        p0, p1, p2 = cam.project((0, 0, 0)), cam.project((step, 0, 0)), cam.project((0, step, 0))
        if not (p0 and p1 and p2):
            return True
        return max(math.hypot(p1[0] - p0[0], p1[1] - p0[1]),
                   math.hypot(p2[0] - p0[0], p2[1] - p0[1])) >= thr

    @staticmethod
    def grid_lines(plane, step, minor=True):
        w, d = Renderer.plane_wd(plane)
        hx, hy = w / 2.0, d / 2.0
        out = []
        major_mm = 50.0 if step >= 10 else 10.0

        def is_major(t):
            return abs(t / major_mm - round(t / major_mm)) < 1e-6

        n = int(hx / step + 1e-9)
        for i in range(-n, n + 1):
            mj = is_major(i * step)
            if mj or minor:
                out.append(((i * step, -hy, 0), (i * step, hy, 0), 'major' if mj else 'minor'))
        n = int(hy / step + 1e-9)
        for i in range(-n, n + 1):
            mj = is_major(i * step)
            if mj or minor:
                out.append(((-hx, i * step, 0), (hx, i * step, 0), 'major' if mj else 'minor'))
        out.append(((-hx, 0, 0), (hx, 0, 0), 'axx'))
        out.append(((0, -hy, 0), (0, hy, 0), 'axy'))
        c = [(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0)]
        for i in range(4):
            out.append((c[i], c[(i + 1) % 4], 'border'))
        return out

    def _draw_grid(self, canvas, cam, plane, step):
        w, d = self.plane_wd(plane)
        hx, hy = w / 2.0, d / 2.0
        corners = [(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0)]
        pr = [cam.project(c) for c in corners]
        if all(pr):
            canvas.create_polygon([v for p in pr for v in p[:2]], fill=PLANE_FILL,
                                  outline='', tags='plane')
        cols = {'minor': GRID_MINOR, 'major': GRID_MAJOR, 'axx': '#a8483f', 'axy': '#3f9a58',
                'border': HONEY}
        for p0, p1, kind in self.grid_lines(plane, step, (not self.auto_hide_minor) or self.minor_visible(cam, step)):
            sg = cam.segment(p0, p1)
            if sg:
                canvas.create_line(sg, fill=cols[kind], width=2 if kind == 'border' else 1,
                                   tags='grid')

    def _draw_gizmo(self, canvas, cam):
        ox, oy = 52, cam.h - 52
        for axis, col, lab in (((1, 0, 0), '#e0584f', 'X'), ((0, 1, 0), '#5cc26a', 'Y'),
                               ((0, 0, 1), '#5a9bf0', 'Z')):
            dx = v_dot(axis, cam.r) * 32
            dy = -v_dot(axis, cam.u) * 32
            canvas.create_line(ox, oy, ox + dx, oy + dy, fill=col, width=2)
            canvas.create_text(ox + dx * 1.35, oy + dy * 1.35, text=lab, fill=col,
                               font=('Segoe UI', 9, 'bold'))

    def draw_gizmo_labels(self, canvas, cam):
        ox, oy = 52, cam.h - 52
        for axis, col, lab in (((1, 0, 0), '#e0584f', 'X'), ((0, 1, 0), '#5cc26a', 'Y'),
                               ((0, 0, 1), '#5a9bf0', 'Z')):
            dx = v_dot(axis, cam.r) * 32
            dy = -v_dot(axis, cam.u) * 32
            canvas.create_text(ox + dx * 1.35, oy + dy * 1.35, text=lab, fill=col,
                               font=('Segoe UI', 9, 'bold'))

    # ------------------------------------------------------------ Supersampling (Anti-Aliasing)
    def render_pil(self, cam, objs, sel_ids, plane=200, step=10, ss=2, grid=True, gizmo=True,
                   bg=None, lod=False, regions=None):
        c2 = cam.scaled(ss)
        W, H = c2.w, c2.h
        img = Image.new('RGB', (W, H), _hex(bg or BG))
        d = ImageDraw.Draw(img, 'RGBA')
        if grid and plane:
            pw, pd = self.plane_wd(plane)
            hx, hy = pw / 2.0, pd / 2.0
            pr = [c2.project(c) for c in ((-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0))]
            if all(pr):
                d.polygon([v for p in pr for v in p[:2]], fill=_hex(PLANE_FILL))
            cols = {'minor': _hex(GRID_MINOR), 'major': _hex(GRID_MAJOR), 'axx': (168, 72, 63),
                    'axy': (63, 154, 88), 'border': _hex(HONEY)}
            for p0, p1, kind in self.grid_lines(plane, step, (not self.auto_hide_minor) or self.minor_visible(c2, step, 4.0 * ss)):
                sg = c2.segment(p0, p1)
                if sg:
                    d.line(sg, fill=cols[kind], width=ss * (2 if kind == 'border' else 1))
        items = []
        edge_w = max(1, int(round(ss * 1.4)))
        ecol = _hex(EDGE)
        ex, ey, ez = c2.eye
        fx, fy, fz = c2.f
        edges = []
        for o in objs:
            heavy = lod and o.is_heavy()
            it = self.project_obj(o, c2, heavy, (regions or {}).get(o.id))
            if getattr(o, 'ghost', False):
                it = [(-1e9,) + tuple(t[1:]) for t in it]
            items.extend(it)
            if it and not o.hole and self.draw_edges and not heavy:
                for (p0, p1, n1, n2) in o.feature_edges():
                    if c2.ortho:
                        vx, vy, vz = -fx, -fy, -fz
                    else:
                        vx, vy, vz = ex - p0[0], ey - p0[1], ez - p0[2]
                    if (n1[0] * vx + n1[1] * vy + n1[2] * vz) > 0 or                             (n2[0] * vx + n2[1] * vy + n2[2] * vz) > 0:
                        edges.append((p0, p1))
        items.sort(key=itemgetter(0), reverse=True)
        shade = self.shade_rgb
        poly = d.polygon
        use_depth = bool(edges)
        if use_depth:
            dimg = Image.new('F', (W, H), 1e9)
            dpoly = ImageDraw.Draw(dimg).polygon
        for dep, co, q, col, o in items:
            sel = o.id in sel_ids
            if o.hole:
                gh = getattr(o, 'ghost', False)
                poly(co, fill=shade(GHOST_COL if gh else HOLE_COL, q, sel) + (GHOST_ALPHA if gh else self.hole_alpha,))
                if use_depth and self.hole_alpha >= 255 and not gh:
                    dpoly(co, fill=dep)
            else:
                f = shade(col, q, sel)
                poly(co, fill=f, outline=f)
                if use_depth:
                    dpoly(co, fill=dep)
        if use_depth:
            tol = 16.0
            gp = dimg.getpixel
            for p0, p1 in edges:
                sg = c2.segment(p0, p1)
                if not sg:
                    continue
                plen = math.hypot(sg[2] - sg[0], sg[3] - sg[1])
                if plen < 1.0:
                    continue
                n = max(2, min(80, int(plen / (5.0 * ss)) + 1))
                run = []
                for k in range(n + 1):
                    t = k / float(n)
                    pt = (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t,
                          p0[2] + (p1[2] - p0[2]) * t)
                    pr = c2.project(pt)
                    vis = False
                    if pr is not None:
                        ix, iy = int(pr[0]), int(pr[1])
                        if 0 <= ix < W and 0 <= iy < H and pr[2] <= gp((ix, iy)) + tol:
                            vis = True
                    if vis:
                        run.append((pr[0], pr[1]))
                    else:
                        if len(run) >= 2:
                            d.line(run, fill=ecol, width=edge_w)
                        run = []
                if len(run) >= 2:
                    d.line(run, fill=ecol, width=edge_w)
        if gizmo:
            ox, oy = 52 * ss, H - 52 * ss
            for axis, col in (((1, 0, 0), (224, 88, 79)), ((0, 1, 0), (92, 194, 106)),
                              ((0, 0, 1), (90, 155, 240))):
                dx = v_dot(axis, cam.r) * 32 * ss
                dy = -v_dot(axis, cam.u) * 32 * ss
                d.line((ox, oy, ox + dx, oy + dy), fill=col, width=2 * ss)
        return img.reduce(ss) if ss > 1 else img
