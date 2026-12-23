# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Zeichnen auf der Grafikkarte: das Netz liegt einmal im Grafikspeicher, die Farbe je Dreieck in einer kleinen Textur
(4 Byte je Dreieck). Ein Pinselstrich tauscht nur die Textur und die geteilten Dreiecke, nicht das ganze Netz. Gleiches Licht wie in der
Hauptansicht. Dazu Bilder mit Dreiecksnummer und Tiefe (was sieht man wo) fuer Lasso und KI."""
import numpy as np

TW = 4096                    # Breite der Farbtextur
CHUNK = 2048                 # Dreiecke je Schreibblock

VS = """
#version 330
uniform mat4 vp;
in vec3 in_pos; in vec3 in_nrm;
out vec3 v_n; out vec3 v_w;
void main() { gl_Position = vp * vec4(in_pos, 1.0); v_n = in_nrm; v_w = in_pos; }
"""
FS = """
#version 330
uniform vec3 light; uniform float alpha;
uniform sampler2D state;
uniform int nb;                    // Zahl der Pinselpunkte (0 = keiner, 2 = mit Spiegelbild)
uniform vec4 brush[2];             // Mitte, Radius
uniform vec3 axis;                 // Kreis: Blickrichtung (0 = Kugel)
uniform vec3 bcol;
uniform vec4 band;                 // Hoehenbereich: von, bis, an, Achse
uniform vec3 tint;                 // Farbe der Hervorhebung
in vec3 v_n; in vec3 v_w;
out vec4 f;
void main() {
    vec4 s = texelFetch(state, ivec2(gl_PrimitiveID % 4096, gl_PrimitiveID / 4096), 0);
    vec3 n = normalize(v_n);
    float diff = max(dot(n, light), 0.0);
    float inten = 0.34 + 0.56 * diff + 0.12 * (0.5 + 0.5 * n.z);
    vec3 c = s.rgb * inten;
    int fl = int(s.a * 255.0 + 0.5);
    if (fl == 1) c = mix(c, tint, 0.45);
    for (int i = 0; i < nb; i++) {
        vec3 d = v_w - brush[i].xyz;
        if (dot(axis, axis) > 0.5) d -= axis * dot(d, axis);
        float r = length(d), w = fwidth(r);
        if (r < brush[i].w) c = mix(c, bcol * inten, 0.35);
        float k = 1.0 - smoothstep(w * 0.8, w * 2.2, abs(r - brush[i].w));
        c = mix(c, vec3(1.0), 0.9 * k);
    }
    if (band.z > 0.5) {
        float h = band.w < 0.5 ? v_w.x : band.w < 1.5 ? v_w.y : v_w.z;
        if (h >= band.x && h <= band.y) c = mix(c, bcol * inten, 0.6);
    }
    f = vec4(min(c, vec3(1.0)), alpha);
}
"""
FS_ID = """
#version 330
uniform vec3 eye; uniform vec3 fwd;
in vec3 v_n; in vec3 v_w;
layout(location = 0) out vec4 f;
layout(location = 1) out float z;
void main() {
    int k = gl_PrimitiveID + 1;
    f = vec4(float(k & 255), float((k >> 8) & 255), float((k >> 16) & 255), 255.0) / 255.0;
    z = dot(v_w - eye, fwd);
}
"""


class PaintGL:
    """Puffer eines PaintMesh im Grafikspeicher des Hauptfensters (gpu = hc.glrender.GPURenderer)"""

    def __init__(self, gpu, mesh):
        self.gpu, self.mesh = gpu, mesh
        c = self.ctx = gpu.ctx
        self.prog = c.program(vertex_shader=VS, fragment_shader=FS)
        self.pid = c.program(vertex_shader=VS, fragment_shader=FS_ID)
        self.vbo = self.vao = self.vao_id = self.tex = None
        self.cap = self.nup = 0
        self._state = None
        self._fbo = None
        self.brush = None                                         # (Punkte [(x, y, z, r)], Achse oder None, Farbe 0..1)
        self.band = None                                          # (Achse 0..2, von, bis)
        self.tint = (1.0, 1.0, 1.0)

    def _rel(self, *names):
        for k in names:
            r = getattr(self, k, None)
            if r is not None:
                try:
                    r.release()
                except Exception:   # noqa
                    pass
            setattr(self, k, None)

    def release(self):
        self._rel('vao', 'vao_id', 'vbo', 'tex', 'prog', 'pid')
        if self._fbo is not None:
            for r in self._fbo[1:]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass
            self._fbo = None

    def _pack(self, idx):
        A = self.mesh.tris(idx).astype('f4')
        d = np.empty((len(A), 3, 6), dtype='f4')
        d[:, :, :3] = A
        d[:, :, 3:] = self.mesh.N[idx if idx is not None else slice(0, self.mesh.n), None, :3]
        return d

    def sync(self):
        """Geaenderte und neue Dreiecke hochladen"""
        m = self.mesh
        ch = m.take_changed()
        if self.vbo is None or m.n > self.cap:
            self._rel('vao', 'vao_id', 'vbo')
            self.cap = int(m.n * (1.25 if self.nup else 1.05)) + 20000
            self.vbo = self.ctx.buffer(reserve=self.cap * 72, dynamic=True)
            self.vbo.write(self._pack(None))
            self.vao = self.ctx.vertex_array(self.prog, [(self.vbo, '3f 3f', 'in_pos', 'in_nrm')])
            self.vao_id = self.ctx.vertex_array(self.pid, [(self.vbo, '3f 12x', 'in_pos')])
            self.nup += 1
        elif ch is not None and len(ch):
            bl = np.unique(ch // CHUNK)
            cut = np.nonzero(np.r_[True, np.diff(bl) > 1])[0]
            for i, a in enumerate(cut):                           # zusammenhaengende Bloecke in einem Stueck
                b = bl[(cut[i + 1] if i + 1 < len(cut) else len(bl)) - 1]
                lo, hi = int(bl[a]) * CHUNK, min(int(b + 1) * CHUNK, m.n)
                self.vbo.write(self._pack(np.arange(lo, hi)), offset=lo * 72)

    def colors(self, ci, pal, flag=None):
        """Farben setzen: ci = Nummer je Dreieck, pal = (k, 3) uint8, flag = bool je Dreieck (hervorgehoben)"""
        n = self.mesh.n
        h = (n + TW - 1) // TW
        if self._state is None or len(self._state) < h * TW:
            self._state = np.zeros((int(h * 1.25 + 1) * TW, 4), np.uint8)
            self._rel('tex')
            self.tex = self.ctx.texture((TW, len(self._state) // TW), 4, dtype='f1')
            import moderngl
            self.tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        s = self._state
        P = np.zeros((len(pal), 4), np.uint8)
        P[:, :3] = pal
        s[:n] = P[ci[:n]]
        if flag is not None:
            s[:n, 3] = flag[:n]
        self.tex.write(s[:h * TW].tobytes(), viewport=(0, 0, TW, h))

    # ------------------------------------------------------------------ Zeichnen (Haken in GPURenderer._draw_raw)
    def entry(self):
        return dict(name='colorierer', key='colorierer', draw=self.draw)

    def draw(self, gpu, alpha):
        import moderngl
        p = self.prog
        p['vp'].write(gpu._vp(self._cam))
        p['light'].value = tuple(self._cam.light)
        p['alpha'].value = alpha
        self.tex.use(3)
        p['state'].value = 3
        b = self.brush
        pts = list(b[0]) if b else []
        p['nb'].value = len(pts)
        pts = (pts + [(0.0, 0.0, 0.0, 0.0)] * 2)[:2]
        p['brush'].value = [tuple(float(v) for v in q) for q in pts]
        p['axis'].value = tuple(float(v) for v in b[1]) if b and b[1] is not None else (0.0, 0.0, 0.0)
        p['bcol'].value = tuple(float(v) for v in (b[2] if b else (self.band[3] if self.band else (1, 1, 1))))
        p['band'].value = (float(self.band[1]), float(self.band[2]), 1.0, float(self.band[0])) if self.band else (0.0, 0.0, 0.0, 0.0)
        p['tint'].value = self.tint
        self.vao.render(moderngl.TRIANGLES, vertices=self.mesh.n * 3)

    def render(self, cam, plane, step, grid=True, bg=None, raw=False, others=()):
        """Bild wie in der Hauptansicht (Bodennetz, Licht) mit dem bemalten Netz; others = weitere Objekte der Szene"""
        g = self.gpu
        self._cam = cam
        keep = {k: getattr(g, k) for k in ('raw', 'decals', 'vmode', 'xray', 'wire', 'overlay', 'backdrop', 'draw_edges', 'hole_alpha')}
        g.raw, g.decals, g.vmode, g.xray, g.wire, g.overlay, g.backdrop, g.draw_edges = [self.entry()], [], 0, False, False, None, None, False
        try:
            return g.render(cam, list(others), set(), plane, step, grid=grid and plane is not None, gizmo=False, bg=bg, raw=raw)
        finally:
            for k, v in keep.items():
                setattr(g, k, v)

    def ids(self, cam, w=None, h=None):
        """(Nummer des sichtbaren Dreiecks je Bildpunkt (H, W), -1 = keins; Tiefe (H, W) in mm, inf = keins)"""
        import moderngl
        c = self.ctx
        w, h = int(w or cam.w), int(h or cam.h)
        if self._fbo is None or self._fbo[0] != (w, h):
            if self._fbo is not None:
                for r in self._fbo[1:]:
                    r.release()
            t1, t2 = c.texture((w, h), 4, dtype='f1'), c.texture((w, h), 1, dtype='f4')
            db = c.depth_renderbuffer((w, h))
            self._fbo = ((w, h), c.framebuffer([t1, t2], db), t1, t2, db)
        fb = self._fbo[1]
        fb.use()
        c.viewport = (0, 0, w, h)
        fb.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        c.enable(moderngl.DEPTH_TEST)
        c.enable(moderngl.CULL_FACE)
        c.disable(moderngl.BLEND)
        c.front_face = 'ccw'
        p = self.pid
        p['vp'].write(self.gpu._vp(cam))
        p['eye'].value = tuple(cam.eye)
        p['fwd'].value = tuple(cam.f)
        self.vao_id.render(moderngl.TRIANGLES, vertices=self.mesh.n * 3)
        a = np.frombuffer(fb.read(components=4, attachment=0), np.uint8).reshape(h, w, 4).astype(np.int64)[::-1]
        z = np.frombuffer(fb.read(components=1, attachment=1, dtype='f4'), 'f4').reshape(h, w)[::-1].copy()
        k = (a[:, :, 0] | (a[:, :, 1] << 8) | (a[:, :, 2] << 16)) - 1
        z[k < 0] = np.inf
        return k, z
