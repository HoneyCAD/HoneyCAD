# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kleine 3D-Vorschau fuer Werkzeug-Fenster (Aushoehlen, Deckel, Text-Schild): Netze -> PIL-Bild.

Zeichnet mit der Grafikkarte (im Kontext des Hauptfensters, eigener Puffer, mit Tiefenpuffer und Kantenlinien), wenn sie da ist -
sonst mit einem einfachen Maler-Verfahren (PIL). Drehbar (yaw um z, pitch = Blick von oben); Parallelprojektion oder (persp=True,
seit 0.165.0 in den Werkzeug-Fenstern) perspektivisch wie das Hauptfenster."""
import math

import numpy as np
from PIL import Image, ImageDraw

try:
    import moderngl
except Exception:   # noqa
    moderngl = None

_VS = """
#version 330
in vec3 in_pos; in vec3 in_col;
out vec3 v_col;
void main() { gl_Position = vec4(in_pos, 1.0); v_col = in_col; }
"""
_FS = """
#version 330
uniform float a;
in vec3 v_col; out vec4 f;
void main() { f = vec4(v_col, a); }
"""
# Grosse Netze (ab BIG Dreiecken): Ecken bleiben auf der Grafikkarte, Drehung und Licht rechnet der Shader - beim Drehen wird
# nichts mehr neu hochgeladen (vorher wurden je Bild alle Dreiecke auf dem Prozessor gedreht, beleuchtet und uebertragen)
_VS_BIG = """
#version 330
uniform mat3 R; uniform vec3 c; uniform vec3 s; uniform vec3 o; uniform float q;
in vec3 in_pos;
out vec3 v_view;
void main() {
    vec3 v = R * in_pos - c; v_view = v;
    float w = 1.0 - v.z * q;                       // q = 1 / Abstand der Kamera (0 = Parallelprojektion), wie Proj
    gl_Position = vec4((v.x - o.x * w) * s.x, (v.y - o.y * w) * s.y, -(v.z - o.z * w) * s.z, w);
}
"""
_FS_BIG = """
#version 330
uniform vec3 col; uniform vec3 Lv; uniform vec3 r2; uniform float a; uniform float q;
in vec3 v_view; out vec4 f;
void main() {
    vec3 n = normalize(cross(dFdx(v_view), dFdy(v_view)));
    if (dot(n, vec3(0.0, 0.0, 1.0) - v_view * q) < 0.0) n = -n;      // zum Betrachter
    float i = 0.36 + 0.52 * clamp(dot(n, Lv), 0.0, 1.0) + 0.12 * (0.5 + 0.5 * dot(n, r2));
    f = vec4(clamp(col * i, 0.0, 1.0), a);
}
"""
# Leuchtende Teile (Lithophane, seit 0.193.0): Licht je Ecke, dazu das Licht im Raum; gerechnet in linearen Farben
_VS_GLOW = _VS_BIG.replace('in vec3 in_pos;', 'in vec3 in_pos; in vec3 in_glow; out vec3 v_glow;').replace('v_view = v;', 'v_view = v; v_glow = in_glow;')
_FS_GLOW = """
#version 330
uniform vec3 col; uniform vec3 Lv; uniform vec3 r2; uniform float q; uniform vec3 lamp; uniform float room;
in vec3 v_view; in vec3 v_glow; out vec4 f;
void main() {
    vec3 n = normalize(cross(dFdx(v_view), dFdy(v_view)));
    if (dot(n, vec3(0.0, 0.0, 1.0) - v_view * q) < 0.0) n = -n;
    float i = 0.30 + 0.60 * clamp(dot(n, Lv), 0.0, 1.0) + 0.10 * (0.5 + 0.5 * dot(n, r2));
    vec3 x = v_glow * lamp + col * i * room;
    float m = max(x.r, max(x.g, x.b));
    if (m > 1.0) x = mix(x / m, vec3(1.0), clamp((m - 1.0) * 0.35, 0.0, 0.8));      // ueberstrahlt: wird weisser, der Farbton bleibt
    f = vec4(pow(x, vec3(1.0 / 2.2)), 1.0);
}
"""
BIG = 60000
LIGHT = np.array([-0.35, -0.55, 0.76])
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def light(pitch):
    """Lichtrichtung: von oben; beim Blick von unten (pitch < 0) gespiegelt - sonst laege die sichtbare Seite im Schatten"""
    return LIGHT if pitch >= 0.0 else LIGHT * np.array([1.0, 1.0, -1.0])


def rgb(c):
    """'#rrggbb' -> (r, g, b) 0..1"""
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def mesh_of(M):
    """manifold3d-Netz -> (Ecken (n, 3), Dreiecke (m, 3)) in doppelter Genauigkeit: auf float32 gerundet kippen
    Splitter-Dreiecke flacher Seiten und werden als Scheinkanten gezeichnet (Faecher ueber Boeden im X-Ray)."""
    m = M.to_mesh64() if hasattr(M, 'to_mesh64') else M.to_mesh()
    return np.asarray(m.vert_properties, dtype=np.float64)[:, :3], np.asarray(m.tri_verts, dtype=np.int64)


def feature_edges(V, T, deg=28.0):
    """Kanten, an denen zwei Flaechen staerker als deg gegeneinander geknickt sind -> (k, 2, 3)"""
    if len(T) == 0:
        return np.zeros((0, 2, 3))
    P = V[T]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    n = n / np.where(ln > 1e-30, ln, 1.0)[:, None]
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    tri = np.concatenate([np.arange(len(T))] * 3)
    key = np.sort(e, axis=1)
    order = np.lexsort((key[:, 1], key[:, 0]))
    key, tri = key[order], tri[order]
    same = np.all(key[1:] == key[:-1], axis=1)
    i = np.nonzero(same)[0]
    if not len(i):
        return np.zeros((0, 2, 3))
    dot = np.einsum('ij,ij->i', n[tri[i]], n[tri[i + 1]])
    keep = dot < math.cos(math.radians(deg))
    return V[key[i[keep]]]


def view_matrix(yaw, pitch):
    """Welt -> Sicht (x rechts, y oben, z zum Betrachter)."""
    a, p = math.radians(yaw), math.radians(pitch)
    Rz = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    # danach um x kippen: Blick von schraeg oben
    t = math.radians(90.0 - pitch)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(t), math.sin(t)], [0.0, -math.sin(t), math.cos(t)]])
    del p
    return Rx @ Rz


def camera_side(yaw):
    """Die waagerechte Achsrichtung, die am ehesten zum Betrachter zeigt: (Achse 0/1, Vorzeichen)."""
    R = view_matrix(yaw, 30.0)
    d = R[2]                                                    # Welt-Richtung zum Betrachter
    return (0, 1 if d[0] > 0 else -1) if abs(d[0]) >= abs(d[1]) else (1, 1 if d[1] > 0 else -1)


FOV = 24.0                                              # Blickwinkel der perspektivischen Vorschau: das Teil fuellt hier das Bild - im
#                                                       Hauptfenster (40 Grad, render.Camera) nur einen Teil davon, das wirkt gleich


class Proj:
    """Abbildung der Sicht-Koordinaten (Ursprung = Mitte der Huelle): parallel unveraendert, perspektivisch x' = x / (1 - z / D) -
    auch die Tiefe, so bleiben Ebenen eben und Tiefenpuffer wie Kanten stimmen. o = Mitte der abgebildeten Huelle (Bildmitte)."""

    def __init__(self, D=None):
        self.q = 1.0 / D if D else 0.0
        self.o = np.zeros(3)

    def __call__(self, X):
        if not self.q:
            return X
        return X / (1.0 - X[..., 2:3] * self.q) - self.o

    @staticmethod
    def fit(A, w, h, zoom, persp, view=None):
        """A = Ecken in Sicht-Koordinaten -> (Mitte c, Proj, Massstab, halbe Tiefe). view haelt die Ansicht fest: dict(c=(x, y), s) =
        parallel; dict(c=(x, y, z), s, q, o=(x, y)) = perspektivisch mit 1/Kameraabstand q und Bildmitte o (Wandloecher)."""
        c = (A.min(0) + A.max(0)) / 2.0
        if view is not None and 'q' in view:
            c = np.asarray(view['c'], dtype=np.float64)
            pr = Proj(1.0 / view['q'] if view['q'] else None)
            z = (pr(A - c) if pr.q else A - c)[:, 2]
            if pr.q:
                pr.o = np.array([view['o'][0], view['o'][1], (z.min() + z.max()) / 2.0])
            else:
                c = c + np.array([view['o'][0], view['o'][1], 0.0])
            return c, pr, float(view['s']), (z.max() - z.min()) / 2.0 + 1.0
        X = A - c
        persp = persp and view is None
        D = None
        if persp:                                       # Kamera so weit weg, dass die Kugel um die Huelle den Blickwinkel fuellt
            D = max(1e-3, float(np.sqrt((X * X).sum(1).max()))) / math.sin(math.radians(FOV / 2.0))
        pr = Proj(D)
        Y = pr(X)
        lo, hi = Y.min(0), Y.max(0)
        pr.o = (lo + hi) / 2.0 if D else pr.o
        ext = np.maximum(hi - lo, 1e-6)
        s = zoom * min((w - 16) / ext[0], (h - 16) / ext[1])
        if view is not None:                                    # feste Ansicht: Mitte x/y und Massstab vorgegeben, Tiefe wie immer
            c, s = np.array([float(view['c'][0]), float(view['c'][1]), c[2]]), float(view['s'])
        return c, pr, s, ext[2] / 2.0 + 1.0


def _far(V):
    """Die aeussersten Punkte in 128 Richtungen -> Nummern. (nur entlang x, y, z fehlten Kastenecken, und die Vorschau schnitt sie ab, seit
    0.184.0). In kleinen Bloecken: so bleibt alles im Zwischenspeicher des Prozessors, bei 500 000 Punkten 19 statt 44 ms"""
    k = np.arange(120) + 0.5
    th = np.pi * (1.0 + math.sqrt(5.0)) * k
    z = 1.0 - 2.0 * k / len(k)
    r = np.sqrt(1.0 - z * z)
    ecken = np.array([[x, y, z_] for x in (-1, 1) for y in (-1, 1) for z_ in (-1, 1)])
    D = np.concatenate([np.stack([r * np.cos(th), r * np.sin(th), z], axis=1), ecken]).astype(np.float32).T
    V = np.asarray(V, dtype=np.float32)
    best, wo = np.full(D.shape[1], -np.inf, np.float32), np.zeros(D.shape[1], np.int64)
    for a in range(0, len(V), 1024):
        q = V[a:a + 1024] @ D
        m = q.max(axis=0)
        j = np.nonzero(m > best)[0]
        if len(j):
            best[j], wo[j] = m[j], a + q[:, j].argmax(axis=0)
    return wo


class Preview:
    def __init__(self, gpu=None):
        self.ctx = getattr(gpu, 'ctx', None) if moderngl is not None else None
        self.prog = None
        self.size = None
        self.mode = 'gl' if self.ctx is not None else 'soft'

    def release(self):
        """Grafikspeicher hergeben, wenn das Fenster zu ist (0.191.0): Bildspeicher mit achtfacher Kantenglaettung und die Netze der letzten
        Szene. moderngl gibt nichts von selbst frei, vorher blieb beides bis zum Programmende liegen. Wer danach zeichnet, legt neu an."""
        from .glrender import drop_fbo
        dinge = [x for e in (getattr(self, '_big', None) or (0, ()))[1] for x in e[:3]] + [self.prog, getattr(self, 'prog_big', None)]
        try:
            for a in ('fbo_ms', 'fbo'):
                drop_fbo(getattr(self, a, None))
            for x in dinge:
                if x is not None:
                    x.release()
        except Exception:   # noqa - Grafik schon weg (Programmende, Treiber neu gestartet)
            pass
        self._glow_weg()
        self.fbo_ms = self.fbo = self.size = self.prog = self.prog_big = self._big = self.prog_glow = None

    # ------------------------------------------------------------ gemeinsam
    @staticmethod
    def _prepare(items, w, h, yaw, pitch, zoom, view=None, persp=False):
        """items = [(V, T, (r, g, b), Kanten oder None[, Deckkraft])] -> je Teil (Sicht-Ecken, Farben je Dreieck, Kanten in Sicht,
        Deckkraft), Massstab, Mitte, halbe Tiefe, Abbildung (Proj). view = dict(c=(x, y), s=Massstab) haelt die Ansicht fest (Zerschneider: Drehen ohne Einpassen)."""
        R = view_matrix(yaw, pitch)
        allv = [it[0][np.unique(it[1])] @ R.T for it in items if len(it[1])]
        if not allv:
            return [], 1.0, np.zeros(3), 1.0, Proj()
        A = np.concatenate(allv)
        c, pj, s, depth = Proj.fit(A, w, h, zoom, persp, view)
        out = []
        for it in items:
            V, T, col, E = it[:4]
            a = float(it[4]) if len(it) > 4 else 1.0
            if not len(T):
                continue
            Vv = (V @ R.T) - c
            P = Vv[T]
            n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            ln = np.linalg.norm(n, axis=1)
            n = n / np.where(ln > 1e-30, ln, 1.0)[:, None]
            Lv = R @ light(pitch)
            inten = 0.36 + 0.52 * np.clip(n @ Lv, 0.0, 1.0) + 0.12 * (0.5 + 0.5 * (n @ R[:, 2]))
            C = np.clip(np.asarray(col)[None, :] * inten[:, None], 0.0, 1.0)
            Ev = pj((E @ R.T) - c) if E is not None and len(E) else None
            if pj.q:                                            # Licht von der wahren Lage, gezeichnet wird die Abbildung
                P = pj(P)
                n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            out.append((P, n, C, Ev, a))
        return out, s, c, depth, pj

    def render(self, items, w, h, yaw=-35.0, pitch=28.0, zoom=1.0, bg=(0.13, 0.14, 0.17), view=None, under=None,
               persp=False, over=None):
        """under (seit 0.134.3) = Hintergrund in Weltkoordinaten, z. B. das Bodengitter wie im Hauptfenster:
        dict(tris=[(Dreiecke (n, 3, 3), Farbe)], lines=[(Striche (k, 2, 3), Farbe)]) - wird zuerst und ohne Tiefe gezeichnet,
        liegt also immer hinter den Teilen (wie im Hauptfenster).
        persp = perspektivisch wie das Hauptfenster (mit view nur, wenn es den Kameraabstand mitbringt, siehe Proj.fit).
        over (Trennebene) = zuletzt gezeichnet: [(Striche (k, 2, 3), Farbe, Breite in Bildpunkten)] immer obenauf, oder
        [(Dreiecke (k, 3, 3), Farbe, Deckkraft)] als durchsichtige Flaeche (hinter Teilen verdeckt)."""
        if self.mode == 'gl':
            try:
                return self._render_gl(items, w, h, yaw, pitch, zoom, bg, view, under, persp, over)
            except Exception:   # noqa
                self.mode = 'soft'
        return self._render_soft(items, w, h, yaw, pitch, zoom, bg, view, under, persp, over)

    # ------------------------------------------------------------ Grafikkarte
    def _alpha(self, prog, a, line=False):
        """Deckkraft der naechsten Striche: unter 1 durchsichtig gemischt (X-Ray), ohne in den Tiefenpuffer zu schreiben."""
        ctx = self.ctx
        if a < 1.0:
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            self.fbo_ms.depth_mask = False
        else:
            ctx.disable(moderngl.BLEND)
            self.fbo_ms.depth_mask = True
        try:
            prog['a'].value = (min(1.0, a + 0.5) if line else a) if a < 1.0 else 1.0
        except KeyError:
            pass

    def _over_gl(self, over, R, c, sx, sy, w, h, pj, depth):
        """Linien in fester Bildbreite obenauf (als Rechtecke: Linien der Grafikkarte sind immer nur 1 Bildpunkt breit)"""
        ctx = self.ctx
        self._alpha(self.prog, 1.0)
        ctx.disable(moderngl.DEPTH_TEST)
        for E, col, width in over:
            E = np.asarray(E, dtype=np.float64)
            if not len(E):
                continue
            if E.shape[1] == 3:                                 # Flaeche: mit Tiefentest, durchsichtig (width = Deckkraft)
                Y = pj((E @ R.T) - c)
                data = np.empty((len(Y), 3, 6), dtype='f4')
                data[:, :, 0], data[:, :, 1] = Y[:, :, 0] * sx, Y[:, :, 1] * sy
                data[:, :, 2] = np.clip(-Y[:, :, 2] / depth * 0.98, -1.0, 1.0)
                data[:, :, 3:6] = np.asarray(col, dtype='f4')[None, None, :3]
                ctx.enable(moderngl.DEPTH_TEST)
                self._alpha(self.prog, min(0.99, float(width)))
                vbo = ctx.buffer(data.tobytes())
                vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
                vao.render(moderngl.TRIANGLES)
                vao.release()
                vbo.release()
                self._alpha(self.prog, 1.0)
                ctx.disable(moderngl.DEPTH_TEST)
                continue
            Q = pj((E @ R.T) - c)[:, :, :2] * np.array([sx * w / 2.0, sy * h / 2.0])         # Bildpunkte ab der Mitte
            d = Q[:, 1] - Q[:, 0]
            ln = np.linalg.norm(d, axis=1)
            d = d / np.where(ln > 1e-9, ln, 1.0)[:, None] * (width / 2.0)
            n = np.column_stack([-d[:, 1], d[:, 0]])
            a, b = Q[:, 0] - d * 0.6, Q[:, 1] + d * 0.6                                      # etwas laenger: Ecken geschlossen
            X = np.stack([a + n, a - n, b + n, b + n, a - n, b - n], axis=1) / np.array([w / 2.0, h / 2.0])
            data = np.zeros((len(X), 6, 6), dtype='f4')
            data[:, :, :2] = X
            data[:, :, 3:6] = np.asarray(col, dtype='f4')[None, None, :3]
            vbo = ctx.buffer(data.tobytes())
            vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
            vao.render(moderngl.TRIANGLES)
            vao.release()
            vbo.release()
        ctx.enable(moderngl.DEPTH_TEST)

    def _lines(self, E, R, c, sx, sy, depth, a, pj):
        """Kantenlinien (k, 2, 3) in Welt-Koordinaten zeichnen (fuer grosse Netze, wo der Shader dreht)."""
        ctx = self.ctx
        Ev = pj((np.asarray(E) @ R.T) - c)
        ld = np.empty((len(Ev), 2, 6), dtype='f4')
        ld[:, :, 0] = Ev[:, :, 0] * sx
        ld[:, :, 1] = Ev[:, :, 1] * sy
        ld[:, :, 2] = -Ev[:, :, 2] / depth * 0.98 - 0.004
        ld[:, :, 3:6] = 0.07
        self._alpha(self.prog, a, line=True)
        vbo = ctx.buffer(ld.tobytes())
        vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
        vao.render(moderngl.LINES)
        vao.release()
        vbo.release()

    def _under_gl(self, under, R, c, sx, sy):
        """Hintergrund (Boden) zeichnen: ohne Tiefentest und ohne in den Tiefenpuffer zu schreiben"""
        ctx = self.ctx
        self._alpha(self.prog, 1.0)
        ctx.disable(moderngl.DEPTH_TEST)
        self.fbo_ms.depth_mask = False
        for kind, mode, k in (('tris', moderngl.TRIANGLES, 3), ('lines', moderngl.LINES, 2)):
            for X, col in (under.get(kind) or []):
                X = np.asarray(X, dtype=np.float64).reshape(-1, k, 3)
                if not len(X):
                    continue
                Xv = (X @ R.T) - c
                data = np.empty((len(Xv), k, 6), dtype='f4')
                data[:, :, 0] = Xv[:, :, 0] * sx
                data[:, :, 1] = Xv[:, :, 1] * sy
                data[:, :, 2] = 0.0
                data[:, :, 3:6] = np.asarray(col, dtype='f4')[None, None, :3]
                vbo = ctx.buffer(data.tobytes())
                vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
                vao.render(mode)
                vao.release()
                vbo.release()
        self.fbo_ms.depth_mask = True
        ctx.enable(moderngl.DEPTH_TEST)

    def _render_gl(self, items, w, h, yaw, pitch, zoom, bg, view=None, under=None, persp=False, over=None):
        ctx = self.ctx
        if self.prog is None:
            self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        if self.size != (w, h):
            from .glrender import drop_fbo
            for a in ('fbo_ms', 'fbo'):
                drop_fbo(getattr(self, a, None))
            self.fbo_ms = ctx.simple_framebuffer((w, h), samples=8)
            self.fbo = ctx.simple_framebuffer((w, h))
            self.size = (w, h)
        if sum(len(it[1]) for it in items) >= BIG:
            return self._render_big(items, w, h, yaw, pitch, zoom, bg, view, under, persp, over)
        parts, s, _c, depth, pj = self._prepare(items, w, h, yaw, pitch, zoom, view, persp)
        if not parts and view is not None:
            s, _c = float(view['s']), np.array([float(view['c'][0]), float(view['c'][1]), 0.0])
        self.fbo_ms.use()
        ctx.viewport = (0, 0, w, h)
        ctx.clear(bg[0], bg[1], bg[2], 1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        sx, sy = 2.0 * s / w, 2.0 * s / h
        if under:
            self._under_gl(under, view_matrix(yaw, pitch), _c, sx, sy)
        parts = [p for p in parts if p[4] >= 1.0] + [p for p in parts if p[4] < 1.0]       # durchsichtige zuletzt (X-Ray)
        for P, _n, C, Ev, a in parts:
            self._alpha(self.prog, a)
            data = np.empty((len(P), 3, 6), dtype='f4')
            data[:, :, 0] = P[:, :, 0] * sx
            data[:, :, 1] = P[:, :, 1] * sy
            data[:, :, 2] = -P[:, :, 2] / depth * 0.98
            data[:, :, 3:6] = C[:, None, :]
            vbo = ctx.buffer(data.tobytes())
            vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
            vao.render(moderngl.TRIANGLES)
            vao.release()
            vbo.release()
            if Ev is not None and len(Ev):
                self._alpha(self.prog, a, line=True)
                ld = np.empty((len(Ev), 2, 6), dtype='f4')
                ld[:, :, 0] = Ev[:, :, 0] * sx
                ld[:, :, 1] = Ev[:, :, 1] * sy
                ld[:, :, 2] = -Ev[:, :, 2] / depth * 0.98 - 0.004
                ld[:, :, 3:6] = 0.07
                vbo = ctx.buffer(ld.tobytes())
                vao = ctx.vertex_array(self.prog, [(vbo, '3f 3f', 'in_pos', 'in_col')])
                vao.render(moderngl.LINES)
                vao.release()
                vbo.release()
        if over:
            self._over_gl(over, view_matrix(yaw, pitch), _c, sx, sy, w, h, pj, depth)
        self._alpha(self.prog, 1.0)
        ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        img = Image.frombytes('RGB', (w, h), self.fbo.read(components=3))
        return img.transpose(Image.FLIP_TOP_BOTTOM)

    def _big_cache(self, items):
        """Netze einmal auf die Grafikkarte legen; solange dieselben Felder kommen, wird nichts neu uebertragen."""
        ctx = self.ctx
        key = tuple((id(it[0]), id(it[1]), len(it[1]), tuple(it[2]), float(it[4]) if len(it) > 4 else 1.0) for it in items)
        old = getattr(self, '_big', None)
        if old is not None and old[0] == key:
            return old[1]
        if old is not None:
            for vao, vbo, ibo, *_rest in old[1]:
                for x in (vao, vbo, ibo):
                    x.release()
        if getattr(self, 'prog_big', None) is None:
            self.prog_big = ctx.program(vertex_shader=_VS_BIG, fragment_shader=_FS_BIG)
        ent = []
        for it in items:
            V, T, col, E = it[:4]
            a = float(it[4]) if len(it) > 4 else 1.0
            if not len(T):
                continue
            vbo = ctx.buffer(np.ascontiguousarray(V, dtype='f4').tobytes())
            ibo = ctx.buffer(np.ascontiguousarray(T, dtype='i4').tobytes())
            vao = ctx.vertex_array(self.prog_big, [(vbo, '3f', 'in_pos')], ibo)
            step = max(1, len(V) // 20000)                       # fuer den Bildausschnitt genuegt eine Auswahl der Ecken + die aeussersten
            ext = np.concatenate([V[::step], V[np.argmin(V, axis=0)], V[np.argmax(V, axis=0)], V[_far(V)]])
            ent.append((vao, vbo, ibo, col, np.asarray(ext, dtype=np.float64), a, E))
        self._big = (key, ent)
        return ent

    def _render_big(self, items, w, h, yaw, pitch, zoom, bg, view=None, under=None, persp=False, over=None):
        ctx = self.ctx
        ent = self._big_cache(items)
        R = view_matrix(yaw, pitch)
        self.fbo_ms.use()
        ctx.viewport = (0, 0, w, h)
        ctx.clear(bg[0], bg[1], bg[2], 1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        if ent:
            A = np.concatenate([e[4] for e in ent]) @ R.T
            c, pj, s, depth = Proj.fit(A, w, h, zoom, persp, view)
            if under:
                if self.prog is None:
                    self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
                self._under_gl(under, R, c, 2.0 * s / w, 2.0 * s / h)
            pr = self.prog_big
            pr['R'].write(np.ascontiguousarray(R.T, dtype='f4').tobytes())
            pr['c'].value = tuple(float(x) for x in c)
            pr['s'].value = (2.0 * s / w, 2.0 * s / h, 0.98 / depth)
            pr['o'].value = tuple(float(x) for x in pj.o)
            pr['q'].value = float(pj.q)
            pr['Lv'].value = tuple(float(x) for x in (R @ light(pitch)))
            pr['r2'].value = tuple(float(x) for x in R[:, 2])
            for vao, _vbo, _ibo, col, _pts, a, E in sorted(ent, key=lambda e_: e_[5] < 1.0):   # durchsichtige zuletzt
                self._alpha(pr, a)
                pr['col'].value = tuple(float(x) for x in col)
                vao.render(moderngl.TRIANGLES)
                if a < 1.0 and E is not None and len(E):
                    self._lines(E, R, c, 2.0 * s / w, 2.0 * s / h, depth, a, pj)
            if over:
                self._over_gl(over, R, c, 2.0 * s / w, 2.0 * s / h, w, h, pj, depth)
            self._alpha(pr, 1.0)
        ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        img = Image.frombytes('RGB', (w, h), self.fbo.read(components=3))
        return img.transpose(Image.FLIP_TOP_BOTTOM)

    # ------------------------------------------------------------ mit Licht von innen (Lithophane, seit 0.193.0)
    def glow(self, L, w, h, yaw, pitch, zoom=1.0, persp=True, lamp=(1.0, 0.9, 0.77), power=1.0, room='dark'):
        """Bild eines leuchtenden Stuecks. L = Leuchten, lamp = Lichtfarbe (linear), power = Helligkeit, room = ROOMS"""
        hell, hin, staerke = ROOMS.get(room, ROOMS['dark'])
        col = tuple(float(c) * float(power) * staerke for c in lamp)
        img = None
        if self.mode == 'gl':
            try:
                img = self._glow_gl(L, w, h, yaw, pitch, zoom, persp, col, hell, hin)
            except Exception:   # noqa - dann ohne Grafikkarte
                img = None
        if img is None:
            img = self._glow_soft(L, w, h, yaw, pitch, zoom, persp, col, hell, hin)
        if room != 'day':                                        # leichter Schein um helle Stellen
            from PIL import ImageChops, ImageFilter
            k = max(1, min(w, h) // 160)
            s = img.resize((max(1, w // k), max(1, h // k)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(min(w, h) / k / 22.0))
            s = s.point([int(v * 0.30) for v in range(256)] * 3).resize((w, h), Image.BILINEAR)
            img = ImageChops.screen(img, s)
        return img

    def _glow_gl(self, L, w, h, yaw, pitch, zoom, persp, lamp, room, bg):
        ctx = self.ctx
        if self.prog is None:
            self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        if self.size != (w, h):
            from .glrender import drop_fbo
            for a in ('fbo_ms', 'fbo'):
                drop_fbo(getattr(self, a, None))
            self.fbo_ms, self.fbo, self.size = ctx.simple_framebuffer((w, h), samples=8), ctx.simple_framebuffer((w, h)), (w, h)
        if getattr(self, 'prog_glow', None) is None:
            self.prog_glow = ctx.program(vertex_shader=_VS_GLOW, fragment_shader=_FS_GLOW)
        alt = getattr(self, '_glow', None)
        if alt is None or alt[0] is not L:
            self._glow_weg()
            ent = []
            for V, T, E, col in L.teile:
                D = np.empty((len(V), 6), dtype='f4')
                D[:, :3], D[:, 3:] = V, 0.0 if E is None else E
                vbo, ibo = ctx.buffer(D.tobytes()), ctx.buffer(np.ascontiguousarray(T, dtype='i4').tobytes())
                ent.append((ctx.vertex_array(self.prog_glow, [(vbo, '3f 3f', 'in_pos', 'in_glow')], ibo), vbo, ibo, col))
            self._glow = alt = (L, ent)
        R = view_matrix(yaw, pitch)
        self.fbo_ms.use()
        ctx.viewport = (0, 0, w, h)
        ctx.clear(bg[0], bg[1], bg[2], 1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        self.fbo_ms.depth_mask = True
        c, pj, s, depth = Proj.fit(L.ecken @ R.T, w, h, zoom, persp, None)
        pr = self.prog_glow
        pr['R'].write(np.ascontiguousarray(R.T, dtype='f4').tobytes())
        pr['c'].value = tuple(float(x) for x in c)
        Q = ((L.teile[L.tisch][0] if L.tisch < len(L.teile) else L.ecken) @ R.T) - c      # der Tisch reicht weiter nach vorn und hinten als das Stueck
        Q = Q[1.0 - Q[:, 2] * float(pj.q) > 0.15]
        weit = max(float(np.abs(pj(Q[None])[..., 2]).max()) if len(Q) else 0.0, depth)
        pr['s'].value = (2.0 * s / w, 2.0 * s / h, 0.98 / weit)
        pr['o'].value = tuple(float(x) for x in pj.o)
        pr['q'].value = float(pj.q)
        pr['Lv'].value = tuple(float(x) for x in (R @ light(pitch)))
        pr['r2'].value = tuple(float(x) for x in R[:, 2])
        pr['lamp'].value = lamp
        pr['room'].value = float(room)
        for i, (vao, _v, _i, col) in enumerate(alt[1]):
            if i == L.tisch and pitch < 1.0:                     # von unten gesehen: kein Tisch im Weg
                continue
            pr['col'].value = tuple(float(x) ** 2.2 for x in col)
            vao.render(moderngl.TRIANGLES)
        ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        return Image.frombytes('RGB', (w, h), self.fbo.read(components=3)).transpose(Image.FLIP_TOP_BOTTOM)

    def _glow_weg(self):
        for e in (getattr(self, '_glow', None) or (0, ()))[1]:
            for x in e[:3]:
                try:
                    x.release()
                except Exception:   # noqa
                    pass
        self._glow = None

    def _glow_soft(self, L, w, h, yaw, pitch, zoom, persp, lamp, room, bg):
        """Ohne Grafikkarte, im halb so grossen Bild: grosse Dreiecke malt PIL (ihre Nummer je Bildpunkt, daraus Tiefe und Farbe), kleine werden ein
        Punkt; der vorderste gewinnt"""
        from scipy.ndimage import distance_transform_edt
        R = view_matrix(yaw, pitch)
        w2, h2 = max(40, w // 2), max(40, h // 2)
        c, pj, s, _d = Proj.fit(L.ecken @ R.T, w2, h2, zoom, persp, None)
        nah = 0.1 / pj.q if pj.q else None                       # naeher an der Kamera kippt die Abbildung um (Tisch)
        G, K = [], []
        for i in [L.tisch] + [i for i in range(len(L.teile)) if i != L.tisch]:       # der Tisch liegt hinter allem
            V, T, E, col = L.teile[i]
            if i == L.tisch and pitch < 1.0:
                continue
            P = ((V @ R.T) - c)[T]
            gut = (P[:, :, 2] < 0.9 / pj.q).all(1) if nah else np.ones(len(P), dtype=bool)
            P, T = P[gut], T[gut]
            n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
            n *= np.where(n[:, 2] < 0.0, -1.0, 1.0)[:, None]
            q = 0.30 + 0.60 * np.clip(n @ (R @ light(pitch)), 0.0, 1.0) + 0.10 * (0.5 + 0.5 * (n @ R[:, 2]))
            K.append(np.asarray(col)[None] ** 2.2 * q[:, None] * room + (0.0 if E is None else E[T].mean(1) * np.asarray(lamp)[None]))
            P = pj(P)
            G.append(np.stack([P[..., 0] * s + w2 / 2.0, h2 / 2.0 - P[..., 1] * s, P[..., 2]], -1))
        nt = len(G[0]) if L.tisch < len(L.teile) and pitch >= 1.0 else 0
        G, K = np.concatenate(G), np.clip(np.concatenate(K), 0.0, 1.0) ** (1.0 / 2.2)
        gross = np.nonzero((np.ptp(G[:, :, 0], 1) > 2.0) | (np.ptp(G[:, :, 1], 1) > 2.0))[0]
        gross = gross[np.argsort(np.where(gross < nt, -1e9, 0.0) + G[gross, :, 2].mean(1), kind='stable')]
        nr = Image.new('I', (w2, h2), 0)
        d = ImageDraw.Draw(nr)
        for i, p in zip(gross.tolist(), G[gross][:, :, :2].reshape(-1, 6).tolist()):
            d.polygon(p, fill=i + 1)
        nr = np.asarray(nr).astype(np.int64)
        img = np.where((nr > 0)[..., None], K[np.maximum(nr - 1, 0)], np.asarray(bg, dtype=float))
        y, x = np.nonzero(nr)
        g = G[nr[y, x] - 1]
        e1, e2 = g[:, 1] - g[:, 0], g[:, 2] - g[:, 0]
        det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        det = np.where(np.abs(det) < 1e-9, 1e-9, det)
        dx, dy = x + 0.5 - g[:, 0, 0], y + 0.5 - g[:, 0, 1]
        u, v = (dx * e2[:, 1] - dy * e2[:, 0]) / det, (e1[:, 0] * dy - e1[:, 1] * dx) / det
        Zb = np.full((h2, w2), -1e18)
        Zb[y, x] = np.where(nr[y, x] - 1 < nt, -1e17, np.clip(g[:, 0, 2] + u * e1[:, 2] + v * e2[:, 2], g[:, :, 2].min(1), g[:, :, 2].max(1)))
        klein = np.ones(len(G), dtype=bool)
        klein[gross] = False
        X, Y, Z = G[klein].mean(1).T
        C = K[klein]
        X, Y = np.floor(X).astype(int), np.floor(Y).astype(int)
        m = (X >= 0) & (X < w2) & (Y >= 0) & (Y < h2)
        X, Y, Z, C = X[m], Y[m], Z[m], C[m]
        m = Z >= Zb[Y, X] - 0.02 * max(_d, 1.0)
        X, Y, Z, C = X[m], Y[m], Z[m], C[m]
        if len(Z):
            o = np.argsort(Z, kind='stable')
            da = np.zeros((h2, w2), dtype=bool)
            img[Y[o], X[o]] = C[o]
            da[Y, X] = True
            dist, (iy, ix) = distance_transform_edt(~da, return_indices=True)        # kleine Luecken zwischen den Punkten schliessen
            zu = (dist > 0) & (dist < 2.3) & (nr <= nt)
            img[zu] = img[iy[zu], ix[zu]]
        return Image.fromarray(np.uint8(np.clip(img, 0.0, 1.0) * 255.0 + 0.5)).resize((w, h), Image.BICUBIC)

    # ------------------------------------------------------------ ohne Grafikkarte: von hinten nach vorn malen
    def _render_soft(self, items, w, h, yaw, pitch, zoom, bg, view=None, under=None, persp=False, over=None):
        k = 2
        parts, s, _c, _d, pj = self._prepare(items, w * k, h * k, yaw, pitch, zoom,
                                             dict(view, s=float(view['s']) * k) if view is not None else None, persp)
        if not parts and view is not None:
            s, _c = float(view['s']) * k, np.array([float(view['c'][0]), float(view['c'][1]), 0.0])
        img = Image.new('RGB', (w * k, h * k), tuple(int(255 * v) for v in bg))
        d = ImageDraw.Draw(img)
        if under:                                       # Boden zuerst (liegt immer hinter den Teilen)
            R_ = view_matrix(yaw, pitch)
            for kind, kk in (('tris', 3), ('lines', 2)):
                for X, col in (under.get(kind) or []):
                    X = np.asarray(X, dtype=np.float64).reshape(-1, kk, 3)
                    if not len(X):
                        continue
                    Xv = (X @ R_.T) - _c
                    PX = Xv[:, :, 0] * s + w * k / 2.0
                    PY = h * k / 2.0 - Xv[:, :, 1] * s
                    cc = tuple(int(round(255 * float(v))) for v in col[:3])
                    for i in range(len(X)):
                        pts = [(PX[i, j], PY[i, j]) for j in range(kk)]
                        if kk == 3:
                            d.polygon(pts, fill=cc)
                        else:
                            d.line(pts, fill=cc, width=k)
        solid = [p for p in parts if p[4] >= 1.0]
        if solid:
            P = np.concatenate([p[0] for p in solid])
            n = np.concatenate([p[1] for p in solid])
            C = np.concatenate([p[2] for p in solid])
            front = n[:, 2] > 1e-6
            P, C = P[front], C[front]
            order = np.argsort(P[:, :, 2].mean(1))
            X = (P[order, :, 0] * s + w * k / 2.0)
            Y = (h * k / 2.0 - P[order, :, 1] * s)
            col = (C[order] * 255).astype(np.uint8)
            for i in range(len(X)):
                d.polygon([(X[i, 0], Y[i, 0]), (X[i, 1], Y[i, 1]), (X[i, 2], Y[i, 2])], fill=tuple(col[i]))
        for _P, _n, C_, Ev, a in parts:                 # durchsichtige Teile (X-Ray): ohne Grafikkarte nur ihr Umriss
            if a >= 1.0 or Ev is None or not len(Ev):
                continue
            col = tuple(int(255 * v) for v in np.clip(C_.mean(0) * 0.8, 0.0, 1.0))
            for e_ in Ev:
                d.line([(e_[0, 0] * s + w * k / 2.0, h * k / 2.0 - e_[0, 1] * s),
                        (e_[1, 0] * s + w * k / 2.0, h * k / 2.0 - e_[1, 1] * s)], fill=col, width=k)
        for E, col, width in over or []:
            if not len(E) or np.shape(E)[1] == 3:                # Flaeche: ohne Grafikkarte nur ihr Umriss (eigene Striche)
                continue
            Q = pj((np.asarray(E, dtype=np.float64) @ view_matrix(yaw, pitch).T) - _c)
            for e_ in Q:
                d.line([(e_[0, 0] * s + w * k / 2.0, h * k / 2.0 - e_[0, 1] * s),
                        (e_[1, 0] * s + w * k / 2.0, h * k / 2.0 - e_[1, 1] * s)],
                       fill=tuple(int(round(255 * float(v))) for v in col[:3]), width=max(1, int(round(width * k))))
        return img.resize((w, h), Image.LANCZOS)


def section(T, axis, at):
    """Schnittlinie von Dreiecken (n, 3, 3) mit der Ebene Achse = at -> Striche (k, 2, 3)"""
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    d = T[:, :, axis] - at
    up = d >= 0.0
    T, d, up = (x[up.any(1) & ~up.all(1)] for x in (T, d, up))
    if not len(T):
        return np.zeros((0, 2, 3))
    lone = np.where(up.sum(1) == 1, up.argmax(1), (~up).argmax(1))       # die eine Ecke auf der anderen Seite
    i = np.arange(len(T))
    out = np.empty((len(T), 2, 3))
    for j in (1, 2):
        o = (lone + j) % 3
        t = d[i, lone] / (d[i, lone] - d[i, o])
        out[:, j - 1] = T[i, lone] + (T[i, o] - T[i, lone]) * t[:, None]
    out[:, :, axis] = at
    return out


def plane_over(axis, at, lo, hi, tris=None, mid=None, col='#c2188f', width=2.5):
    """Trennebene Achse = at im Quader lo..hi fuer render(over=...): getoente Flaeche, Umriss, die Linie, an der sie das Objekt
    (tris) teilt, und - liegt sie nicht in der Mitte - die Mitte mid gestrichelt."""
    a, b = [i for i in range(3) if i != axis]

    def ring(v):
        Q = np.empty((4, 3))
        Q[:, axis] = v
        Q[:, a] = [lo[a], hi[a], hi[a], lo[a]]
        Q[:, b] = [lo[b], lo[b], hi[b], hi[b]]
        return Q
    Q = ring(at)
    out = [(Q[[[0, 1, 2], [0, 2, 3]]], rgb(col), 0.20)]
    if mid is not None and abs(mid - at) > 1e-6:
        m, seg = ring(mid), []
        step = max(1e-6, float(max(hi[a] - lo[a], hi[b] - lo[b]))) / 40.0
        for i in range(4):
            p, q = m[i], m[(i + 1) % 4]
            n = max(1, int(round(np.linalg.norm(q - p) / step / 2.0)))
            t = (np.arange(n)[:, None] + np.array([[0.2, 0.75]])) / n
            seg.append(p + (q - p) * t[:, :, None])
        out.append((np.concatenate(seg), rgb('#4a5568'), max(1.0, width * 0.5)))
    out.append((np.stack([Q, np.roll(Q, -1, axis=0)], axis=1), rgb(col), width * 0.7))
    if tris is not None:
        out.append((section(tris, axis, at), rgb(col), width * 1.3))
    return out


# Raum: (Licht im Raum, Hintergrund, Anteil der Lampe - bei Tag wirkt sie schwaecher)
ROOMS = {'dark': (0.030, (0.045, 0.050, 0.068), 1.0), 'dusk': (0.14, (0.17, 0.19, 0.25), 0.85), 'day': (0.80, (0.74, 0.77, 0.81), 0.40)}


class Leuchten:
    """Ein Stueck mit Licht darin: haut = [(Ecken, Dreiecke, Licht je Ecke (n, 3) linear)], fest = [(Netz, '#farbe')] ohne eigenes Licht,
    weiss = Farbe des Filaments im Raumlicht. Dazu kommt ein Tisch, auf den das Licht faellt."""

    def __init__(self, haut, fest=(), weiss='#f4f1e8'):
        self.teile = [(np.asarray(V, dtype=float), T, np.asarray(E, dtype=float), rgb(weiss)) for V, T, E in haut]
        for M, c in fest:
            V, T = M if isinstance(M, tuple) else mesh_of(M)
            self.teile.append((np.asarray(V, dtype=float), T, None, rgb(c)))
        A = np.concatenate([t[0][::max(1, len(t[0]) // 8000)] for t in self.teile] + [np.stack([t[0].min(0), t[0].max(0)]) for t in self.teile])
        self.ecken = A
        lo, hi = A.min(0), A.max(0)
        mitte, r0 = (lo + hi) / 2.0, max(0.5 * math.hypot(hi[0] - lo[0], hi[1] - lo[1]), 5.0)
        mw = np.mean([t[2].mean(0) for t in self.teile if t[2] is not None], axis=0) if haut else np.zeros(3)
        r = r0 * np.concatenate([[0.0], np.linspace(0.35, 1.3, 14), 1.3 + np.linspace(0.06, 1.0, 26) ** 1.5 * 5.5])
        a = np.linspace(0.0, 2.0 * math.pi, 73)[:-1]
        V = np.stack([mitte[0] + r[:, None] * np.cos(a), mitte[1] + r[:, None] * np.sin(a), np.full((len(r), len(a)), lo[2] - 0.05)], -1)
        i, j = np.meshgrid(np.arange(len(r) - 1), np.arange(len(a)), indexing='ij')
        n, j1 = len(a), (j + 1) % len(a)
        p, q, s, t = (i * n + j).ravel(), ((i + 1) * n + j).ravel(), ((i + 1) * n + j1).ravel(), (i * n + j1).ravel()
        H = max(hi[2] - lo[2], 1.0)
        f = 0.55 * (H * 0.5) ** 2 / ((np.maximum(r - 0.6 * r0, 0.0)) ** 2 + (H * 0.5) ** 2) ** 1.0 * np.clip((6.8 * r0 - r) / (3.0 * r0), 0.0, 1.0)
        E = np.repeat((f[:, None] * mw[None] * np.array([0.34, 0.27, 0.21]))[:, None], n, 1)
        self.tisch = len(self.teile)
        self.teile.append((V.reshape(-1, 3), np.concatenate([np.stack([p, q, s], 1), np.stack([p, s, t], 1)]), E.reshape(-1, 3), (0.42, 0.35, 0.29)))


def items_of(pairs, edges=True):
    """[(Manifold oder (Ecken, Dreiecke), '#farbe'[, Deckkraft])] -> Liste fuer Preview.render. Deckkraft unter 1 = durchsichtig mit Umriss
    (X-Ray der Gussform); solche Teile kommen mit fuenftem Eintrag, alle anderen wie bisher mit vier. mechgen.Leicht bringt die Kanten (E) mit."""
    out = []
    for p in pairs:
        M, col = p[0], p[1]
        a = float(p[2]) if len(p) > 2 else 1.0
        if M is None or not isinstance(M, tuple) and M.is_empty():
            continue
        V, T = M if isinstance(M, tuple) else mesh_of(M)
        E = getattr(M, 'E', None)
        if not (edges or a < 1.0) or len(T) >= BIG:
            E = None
        elif E is None:
            E = feature_edges(V, T)
        out.append((V, T, rgb(col), E) if a >= 1.0 else (V, T, rgb(col), E, a))
    return out


def cut_half(M, axis, sign, at):
    """Die Haelfte des Netzes wegnehmen, die auf der Seite sign der Ebene (Achse = at) liegt (Schnittansicht)."""
    n = [0.0, 0.0, 0.0]
    n[axis] = -float(sign)
    return M.trim_by_plane(tuple(n), -float(sign) * at)


def cut_pairs(pairs, b, side):
    """Schnittansicht: von allen Teilen [(Netz, Farbe)] die Haelfte wegnehmen, die zum Betrachter zeigt (Ebene durch die Mitte des Kastens b).
    Die Ebene liegt 0,02 mm weiter hinten (0.165.0): genau auf der Trennebene einer Gussform blieb von der vorderen Haelfte
    eine Haut ohne Dicke uebrig, die mit der hinteren um dieselben Bildpunkte stritt - die Flaeche flimmerte zweifarbig."""
    at = (b[side[0]] + b[side[0] + 3]) / 2.0 - 0.02 * side[1]
    return [(cut_half(m, side[0], side[1], at), c) for m, c in pairs]
