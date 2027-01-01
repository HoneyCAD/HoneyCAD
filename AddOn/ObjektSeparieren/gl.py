# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Zeichnen auf der Grafikkarte. Das Netz liegt einmal im Grafikspeicher, jedes Teil hat nur seine Dreiecksliste, seine
Farbe und seine Verschiebung - Auseinanderziehen kostet darum nichts. Die Auswahl ist ein Wert je Punkt (psi): die Naht ist die Linie
psi = 0 und wird auf den Bildpunkt genau gezeichnet. Dazu ein Bild mit Teil, Dreieck und Tiefe je Bildpunkt (was liegt unter der Maus)."""
import numpy as np

from hc import bigmesh

from .session import STEP, rgb

VS = """
#version 330
uniform mat4 vp; uniform vec3 off; uniform vec4 mid;       // mid: Drehpunkt der Vergroesserung, Faktor
uniform mat3 rot; uniform vec3 piv;                         // Drehung des Teils um seine Mitte
in vec3 in_pos; in float in_h; in float in_psi; in vec4 in_pre; in vec4 in_own;
out vec3 v_w; out float v_h; out float v_psi; out vec4 v_pre; out vec4 v_own; out vec3 v_m;
void main() {
    v_w = (rot * (in_pos - piv) + piv + off - mid.xyz) * mid.w + mid.xyz;
    gl_Position = vp * vec4(v_w, 1.0); v_h = in_h; v_psi = in_psi; v_pre = in_pre; v_own = in_own; v_m = in_pos;
}
"""
FS = """
#version 330
uniform vec3 light; uniform float alpha; uniform vec3 eye; uniform vec3 fwd; uniform int ortho;
uniform vec3 col; uniform int cap; uniform float sel; uniform vec3 tint; uniform float pre; uniform float glow; uniform float dim; uniform float under; uniform float own; uniform int marks;
uniform mat3 rot; uniform int nface; uniform vec4 fc[4]; uniform vec4 fd[4]; uniform vec3 fu[4];      // Gesichter: Mitte und Radius, Blickrichtung und Grenze, oben
uniform int nthin; uniform vec4 th[4];                     // duenne Stellen, die beim Drucken abbrechen koennen: Mitte und Radius
in vec3 v_w; in float v_h; in float v_psi; in vec4 v_pre; in vec4 v_own; in vec3 v_m;
out vec4 f;
void main() {
    vec3 n = normalize(cross(dFdx(v_w), dFdy(v_w)));
    vec3 e = ortho == 1 ? -fwd : normalize(eye - v_w);
    if (dot(n, e) < 0.0) n = -n;
    float diff = max(dot(n, light), 0.0);
    float inten = 0.34 + 0.56 * diff + 0.12 * (0.5 + 0.5 * n.z);
    vec3 c = col;
    if (cap == 1) {
        c = mix(col, vec3(1.0), 0.30);
    } else {
        inten *= 1.0 - 0.42 * clamp(v_h, 0.0, 1.0);        // Falten dunkler: die Form ist besser zu lesen
        c = mix(c, v_own.rgb, v_own.a * own);                 // Farben des Modells
        if (pre > 0.0) c = mix(c, v_pre.rgb, v_pre.a * pre);
        if (sel > 0.0 && v_psi > 0.0) c = marks == 1 ? mix(c, v_pre.rgb / max(v_pre.a, 0.05), sel * clamp(v_pre.a * 1.1, 0.0, 1.0)) : mix(c, tint, sel);
    }
    float edge = 0.0;
    if (cap == 0) for (int i = 0; i < nface; i++) {
        float d = length(v_m - fc[i].xyz), g = dot(transpose(rot) * n, fd[i].xyz);
        bool chin = dot(v_m - fc[i].xyz, fu[i]) < -0.22 * fc[i].w && dot(transpose(rot) * n, fu[i]) < -0.45;      // unter dem Kinn sind Stuetzen erlaubt
        if (d < fc[i].w && g > fd[i].w && !chin) c = mix(c, vec3(1.0, 0.25, 0.62), 0.55);
        if (g > fd[i].w) edge = max(edge, 1.0 - smoothstep(0.9, 2.0, abs(d - fc[i].w) / max(fwidth(d), 1e-9)));
    }
    for (int i = 0; i < nthin; i++) if (length(v_m - th[i].xyz) < th[i].w) c = mix(c, vec3(1.0, 0.42, 0.0), 0.85);
    c = mix(c, vec3(1.0), glow);
    c = mix(c * inten, vec3(1.0), edge);
    if (under > 0.0 && n.z < -0.707 && v_w.z > 0.35) {         // zur Platte ausgerichtet: was gestuetzt wird, ist schraffiert
        float q = (gl_FragCoord.x + gl_FragCoord.y) / 5.0;
        c = mix(c, vec3(0.05), under * smoothstep(0.25, 0.75, abs(fract(q * 0.5) * 2.0 - 1.0)));
    }
    if (cap == 0 && sel > 0.0) {
        float w = max(fwidth(v_psi), 1e-9), d = abs(v_psi) / w;
        c = mix(c, vec3(0.05), 0.75 * (1.0 - smoothstep(2.0, 3.2, d)));
        c = mix(c, vec3(1.0), 1.0 - smoothstep(0.9, 1.9, d));
    }
    c = mix(c, vec3(0.5), dim);
    f = vec4(min(c, vec3(1.0)), alpha);
}
"""
FS_ID = """
#version 330
uniform vec3 eye; uniform vec3 fwd; uniform float nr;
in vec3 v_w;
layout(location = 0) out vec4 f;
layout(location = 1) out vec2 z;
void main() {
    int k = gl_PrimitiveID;
    f = vec4(float(k & 255), float((k >> 8) & 255), float((k >> 16) & 255), 255.0) / 255.0;
    z = vec2(nr, dot(v_w - eye, fwd));
}
"""


class Hit:
    """Was unter einem Bildpunkt liegt"""

    def __init__(self, uid, tri, pos, model):
        self.uid, self.tri, self.pos, self.model = uid, tri, pos, model      # tri: Dreieck in body.F oder -1 (Schnittflaeche)


class SepGL:
    def __init__(self, gpu, session):
        self.gpu, self.s = gpu, session
        c = self.ctx = gpu.ctx
        self.prog = c.program(vertex_shader=VS, fragment_shader=FS)
        self.pid = c.program(vertex_shader=VS, fragment_shader=FS_ID)
        self.fig = [None] * len(session.figs)
        self._fbo = None
        self._idkey = None
        self.version = 0
        self.hold = False                                         # die Sitzung rechnet gerade in einem anderen Faden: alles bleibt, wie es zuletzt war
        self._home = {}
        self.off = {}                                             # Teil -> Verschiebung (Modell-mm)
        self.rot = {}                                             # Teil -> Drehung (3x3) um die Mitte seines Kastens
        self.under = False                                        # Unterseiten schraffieren, die gestuetzt werden
        self.faces = {}                                           # Figur -> [(Mitte, Blickrichtung, Radius, Grenze, oben)], rosa gezeigt
        self.thin = {}                                            # Teil -> [(Mitte, Radius)]: duenne Stellen, die beim Drucken abbrechen koennen, orange
        self.extra = None                                         # lose Stifte auf der Platte: (Puffer, Zeichenliste, Ecken)
        self.hidden = set()
        self.sel = None                                           # (Figur, Teil, Staerke 0..1, Farbe) - psi mit set_psi
        self.marks = {}                                           # Figuren mit Markierungen des Magischen Pinsels (Farben in set_pre, Rand in set_psi)
        self.pre = 0.0                                            # Vorschau der Automatik (0..1), Farben mit set_pre
        self.own = 0.0                                            # Farben des Modells zeigen (0..1)
        self.glow = None                                          # hervorgehobenes Teil
        lo = np.min([g.V.min(0) for g in session.figs], 0)
        hi = np.max([g.V.max(0) for g in session.figs], 0)
        self.mid = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
        self._box = {}

    # ------------------------------------------------------------------ Puffer
    @staticmethod
    def _drop(*rs):
        for r in rs:
            if r is not None:
                try:
                    r.release()
                except Exception:   # noqa
                    pass

    def _drop_piece(self, p):
        self._drop(*p['vao'], p['ib'], *p['cvao'], p['cb'])

    def _drop_fig(self, i):
        f, self.fig[i] = self.fig[i], None
        if f is not None:
            for p in f['p'].values():
                self._drop_piece(p)
            self._drop(f['vb'], f['psi'], f['pre'], f['own'])

    def release(self):
        for i in range(len(self.fig)):
            self._drop_fig(i)
        self.set_extra(None)
        if self._fbo is not None:
            self._drop(*self._fbo[1:])
            self._fbo = None
        self._drop(self.prog, self.pid)
        self.prog = self.pid = None

    def sync(self):
        """Neue oder geaenderte Teile hochladen"""
        if self.hold:
            return
        for i, g in enumerate(self.s.figs):
            b, f = g.body if g.state in ('ready', 'find') and g.body is not None else None, self.fig[i]
            V, F = (g.V, g.F) if b is None else (b.V, b.F)
            lab = None if b is None else b.lab
            if f is None or f['V'] is not V or f['F'] is not F or f['lab'] is not lab:
                self._upload(i, V, F, lab, np.zeros(len(V)) if b is None else b.H)
                f = self.fig[i]
                f['ver'] = None
            if b is not None and f['ver'] != self.s.version:
                f['ver'] = self.s.version
                for pid, p in f['p'].items():
                    self._drop(*p['cvao'], p['cb'])
                    T = b.tris(pid)[1].astype('f4')
                    p['nc'], p['cvao'], p['cb'] = len(T) * 3, (), None
                    if len(T):
                        p['cb'] = self.ctx.buffer(T.tobytes())
                        p['cvao'] = tuple(self.ctx.vertex_array(q, [(p['cb'], '3f', 'in_pos')]) for q in (self.prog, self.pid))
                self.version += 1

    def _upload(self, i, V, F, lab, H):
        self._drop_fig(i)
        c = self.ctx
        d = np.empty((len(V), 4), 'f4')
        d[:, :3], d[:, 3] = V, H
        f = dict(V=V, F=F, lab=lab, vb=c.buffer(d), psi=c.buffer(reserve=len(V) * 4, dynamic=True), pre=c.buffer(reserve=len(V) * 4, dynamic=True),
                 own=c.buffer(self._own(i, len(V))), p={}, ver=None)
        f['psi'].write(np.full(len(V), -1, 'f4'))
        f['pre'].write(bytes(len(V) * 4))
        ids = [0] if lab is None else sorted(self.s.figs[i].body.pieces)
        box, F4 = bigmesh.boxes(V, F, lab, max(ids) + 1), F.astype('u4', order='C')
        for pid in ids:
            k = np.arange(len(F)) if lab is None else np.flatnonzero(lab == pid)
            ib = c.buffer(F4 if lab is None else F4[k])
            v1 = c.vertex_array(self.prog, [(f['vb'], '3f 1f', 'in_pos', 'in_h'), (f['psi'], '1f', 'in_psi'), (f['pre'], '4f1', 'in_pre'), (f['own'], '4f1', 'in_own')], ib)
            v2 = c.vertex_array(self.pid, [(f['vb'], '3f 4x', 'in_pos')], ib)
            f['p'][pid] = dict(vao=(v1, v2), ib=ib, tri=k, n=3 * len(k), cvao=(), cb=None, nc=0)
            u = i * STEP + pid
            old = self.pivot(u) if u in self.rot else None
            self._box[u] = tuple(box[pid]) if len(k) else (self.mid, self.mid)
            if old is not None:                                   # gedrehtes Teil mit neuer Mitte: es bleibt liegen, wo es ist
                R, n = self.rot[u], self.pivot(u)
                self.off[u] = np.asarray(self.offset(u)) + (old - R @ old) - (n - R @ n)
        self.fig[i] = f
        self.version += 1

    def _own(self, i, n):
        """Farbe des Modells je Punkt (n, 4) als Bytes; ohne Farben durchsichtig"""
        c = self.s.own_colors(i)
        if c is None or len(c) != n:
            return bytes(4 * n)
        return np.c_[np.rint(np.clip(c, 0, 1) * 255), np.full(n, 255)].astype(np.uint8).tobytes()

    def set_psi(self, fi, psi):
        f = self.fig[fi]
        if f is not None and len(psi) == len(f['V']):
            f['psi'].write(np.ascontiguousarray(psi, 'f4'))
            return True
        return False

    def set_pre(self, fi, rgba):
        """Vorschaufarbe je Punkt (n, 4) uint8"""
        f = self.fig[fi]
        if f is not None and len(rgba) == len(f['V']):
            f['pre'].write(np.ascontiguousarray(rgba, np.uint8))

    def home(self):
        """Zu welchem Teil gehoeren winzige Huellen und Einsaetze?"""
        if not self.hold:
            self._home = self.s.small_home()
        return self._home

    # ------------------------------------------------------------------ Lage
    def offset(self, uid):
        return self.off.get(uid, (0.0, 0.0, 0.0))

    def pivot(self, uid):
        a, b = self._box.get(uid, (self.mid, self.mid))
        return (np.asarray(a, float) + np.asarray(b, float)) / 2

    def to_world(self, X, uid):
        X, R = np.asarray(X, float), self.rot.get(uid)
        if R is not None:
            c = self.pivot(uid)
            X = (X - c) @ R.T + c
        return (X + self.offset(uid) - self.mid) * self.s.scale + self.mid

    def to_model(self, X, uid):
        X, R = (np.asarray(X, float) - self.mid) / self.s.scale + self.mid - self.offset(uid), self.rot.get(uid)
        if R is not None:
            c = self.pivot(uid)
            X = (X - c) @ R + c
        return X

    def shift_for(self, uid, R, t):
        """Verschiebung, mit der ein Punkt x (Modell) bei R (x * Groesse) + t in der Welt landet"""
        c = self.pivot(uid)
        return (np.asarray(t, float) - self.mid) / self.s.scale + self.mid + R @ c - c

    def set_extra(self, T):
        """Zusaetzliche Dreiecke (n, 3, 3) in Weltlage zeigen (lose Stifte) oder None"""
        if self.extra is not None:
            self._drop(self.extra[1], self.extra[0])
            self.extra = None
        if T is not None and len(T):
            b = self.ctx.buffer(((np.asarray(T, float) - self.mid) / self.s.scale + self.mid).astype('f4').tobytes())
            self.extra = b, self.ctx.vertex_array(self.prog, [(b, '3f', 'in_pos')]), len(T) * 3

    def _lay(self, p, uid):
        """Lage eines Teils an ein Programm geben"""
        R = self.rot.get(uid)
        p['off'].value = tuple(float(v) for v in self.offset(uid))
        p['rot'].write((np.eye(3) if R is None else R.T).astype('f4').tobytes())
        p['piv'].value = tuple(float(v) for v in (np.zeros(3) if R is None else self.pivot(uid)))

    def box(self):
        """Kasten um alles Sichtbare, mit den Verschiebungen (Welt)"""
        lo, hi = [], []
        for uid, _i, _p in self._pieces():
            a, b = self._box[uid]
            C = self.to_world([[x, y, z] for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])], uid)
            lo.append(C.min(0))
            hi.append(C.max(0))
        if not lo:
            return [0.0] * 3, [10.0] * 3
        return np.min(lo, 0), np.max(hi, 0)

    def points(self):
        """Stichprobe aller sichtbaren Punkte mit ihren Verschiebungen (Welt) - zum Einpassen der Ansicht"""
        out = []
        for uid, i, p in self._pieces():
            f = self.fig[i]
            k = p['tri'][:: max(1, len(p['tri']) // 1500)]
            a, b = self._box[uid]
            X = f['V'][f['F'][k][:, 0]]
            m = np.concatenate([X.argmin(0), X.argmax(0)])        # aeusserste Punkte bis zum Kasten hinausschieben
            X = np.concatenate([X, np.clip(X[m] + np.repeat([[-1.0], [1.0]], 3, 0) * 0.02 * (b - a), a, b)])
            out.append(self.to_world(X, uid))
        return np.concatenate(out) if out else np.zeros((1, 3))

    def _pieces(self, every=False):
        for i, f in enumerate(self.fig):
            if f is None:
                continue
            for pid, p in f['p'].items():
                u = i * STEP + pid
                if every or u not in self.hidden:
                    yield u, i, p

    # ------------------------------------------------------------------ Zeichnen (Haken in GPURenderer._draw_raw)
    def draw(self, gpu, alpha):
        import moderngl
        p, cam = self.prog, self._cam
        p['vp'].write(gpu._vp(cam))
        p['light'].value = tuple(cam.light)
        p['alpha'].value = alpha
        p['eye'].value = tuple(cam.eye)
        p['fwd'].value = tuple(cam.f)
        p['ortho'].value = int(bool(cam.ortho))
        p['mid'].value = (*[float(v) for v in self.mid], float(self.s.scale))
        p['pre'].value = float(self.pre)
        self.ctx.disable(moderngl.CULL_FACE)
        home = self.home()
        for u, i, q in self._pieces():
            h = home.get(i, u) if u % STEP == 0 else u            # winzige Huellen gehoeren zum naechsten Teil
            if h in self.hidden:
                continue
            b = self.s.figs[h // STEP].body
            pc = b.pieces.get(h % STEP) if b is not None else None
            p['col'].value = tuple(pc.color) if pc is not None and pc.color is not None else rgb(self.s.color)
            self._lay(p, h)
            p['under'].value = 0.75 if self.under else 0.0
            fs = self.faces.get(h // STEP, [])[:4]
            p['nface'].value = len(fs)
            if fs:
                fs = fs + [fs[-1]] * (4 - len(fs))
                p['fc'].write(np.array([[*c, r] for c, _f, r, *_m in fs], 'f4').tobytes())
                p['fd'].write(np.array([[*f, m] for _c, f, _r, m, *_up in fs], 'f4').tobytes())
                p['fu'].write(np.array([up[0] if up else (0, 0, 0) for _c, _f, _r, _m, *up in fs], 'f4').tobytes())
            th = self.thin.get(h, [])[:4]
            p['nthin'].value = len(th)
            if th:
                p['th'].write(np.array([[*c, r] for c, r in th + [th[-1]] * (4 - len(th))], 'f4').tobytes())
            s = self.sel if self.sel is not None and self.sel[0] * STEP + self.sel[1] == u else None
            mk = u // STEP in self.marks                          # Markierungen des Magischen Pinsels
            p['marks'].value = int(mk)
            p['sel'].value = float(s[2]) if s else 0.85 if mk else 0.0
            p['tint'].value = tuple(float(v) for v in s[3]) if s else (1.0, 1.0, 1.0)
            p['glow'].value = 0.22 if self.glow == h else 0.0
            p['dim'].value = 0.0
            p['own'].value = float(self.own) * (0.7 if h % STEP else 1.0)      # abgetrennte Teile behalten einen Hauch ihrer Teilfarbe
            p['cap'].value = 0
            q['vao'][0].render(moderngl.TRIANGLES)
            if q['nc']:
                p['cap'].value = 1
                q['cvao'][0].render(moderngl.TRIANGLES, vertices=q['nc'])
        if self.extra is not None:
            self._lay(p, None)
            p['nface'].value = p['nthin'].value = 0
            p['col'].value, p['cap'].value, p['sel'].value, p['glow'].value, p['under'].value = rgb(self.s.color), 1, 0.0, 0.0, 0.0
            self.extra[1].render(moderngl.TRIANGLES, vertices=self.extra[2])
        self.ctx.enable(moderngl.CULL_FACE)

    def render(self, cam, plane, step, grid=True, bg=None, raw=False, others=()):
        """Bild wie in der Hauptansicht (Bodennetz, Licht)"""
        g = self.gpu
        self._cam = cam
        self.sync()
        keep = {k: getattr(g, k) for k in ('raw', 'decals', 'vmode', 'xray', 'wire', 'overlay', 'backdrop', 'draw_edges', 'hole_alpha')}
        g.raw, g.decals, g.vmode, g.xray, g.wire, g.overlay, g.backdrop, g.draw_edges = [
            dict(name='separieren', key='separieren', draw=self.draw)], [], 0, False, False, None, None, False
        try:
            return g.render(cam, list(others), set(), plane, step, grid=grid and plane is not None, gizmo=False, bg=bg, raw=raw)
        finally:
            for k, v in keep.items():
                setattr(g, k, v)

    # ------------------------------------------------------------------ Was liegt wo?
    def _ids(self, cam, w, h):
        """Bild mit Teil, Dreieck und Tiefe zeichnen (nur wenn sich etwas geaendert hat)"""
        import moderngl
        self.sync()
        c = self.ctx
        off = tuple(sorted((k, *np.round(v, 5)) for k, v in self.off.items())), tuple(sorted((k, *np.round(v, 5).ravel()) for k, v in self.rot.items()))
        key = (w, h, tuple(cam.eye), tuple(cam.f), tuple(cam.u), cam.dist, cam.ortho, self.version, off, self.s.scale, tuple(sorted(self.hidden)))
        if self._fbo is None or self._fbo[0] != (w, h):
            if self._fbo is not None:
                self._drop(*self._fbo[1:])
            t1, t2 = c.texture((w, h), 4, dtype='f1'), c.texture((w, h), 2, dtype='f4')
            db = c.depth_renderbuffer((w, h))
            self._fbo = ((w, h), c.framebuffer([t1, t2], db), t1, t2, db)
            self._idkey = None
        fb = self._fbo[1]
        if key == self._idkey:
            return fb
        self._idkey = key
        fb.use()
        c.viewport = (0, 0, w, h)
        fb.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        c.enable(moderngl.DEPTH_TEST)
        c.disable(moderngl.CULL_FACE)
        c.disable(moderngl.BLEND)
        p = self.pid
        p['vp'].write(self.gpu._vp(cam))
        p['eye'].value = tuple(cam.eye)
        p['fwd'].value = tuple(cam.f)
        p['mid'].value = (*[float(v) for v in self.mid], float(self.s.scale))
        home = self.home()
        self._idx = []
        for u, i, q in self._pieces():
            h = home.get(i, u) if u % STEP == 0 else u
            if h in self.hidden:
                continue
            self._lay(p, h)
            for cap in (0, 1):
                if cap and not q['nc']:
                    continue
                self._idx.append((h, q['tri'] if not cap and h == u else None))
                p['nr'].value = float(len(self._idx))
                if cap:
                    q['cvao'][1].render(moderngl.TRIANGLES, vertices=q['nc'])
                else:
                    q['vao'][1].render(moderngl.TRIANGLES)
        c.enable(moderngl.CULL_FACE)
        return fb

    def pick(self, cam, x, y, reach=0):
        """Teil unter dem Bildpunkt -> Hit oder None. reach: so viele Bildpunkte daneben gelten auch"""
        w, h = int(cam.w), int(cam.h)
        x, y = int(x), int(y)
        if not (0 <= x < w and 0 <= y < h):
            return None
        fb = self._ids(cam, w, h)
        x0, y0 = max(0, x - reach), max(0, h - 1 - y - reach)
        nx, ny = min(w, x + reach + 1) - x0, min(h, h - y + reach) - y0
        a = np.frombuffer(fb.read(viewport=(x0, y0, nx, ny), components=4, attachment=0), np.uint8).reshape(-1, 4).astype(int)
        z = np.frombuffer(fb.read(viewport=(x0, y0, nx, ny), components=2, attachment=1, dtype='f4'), 'f4').reshape(-1, 2)
        on = np.flatnonzero(z[:, 0] > 0)
        if not len(on):
            return None
        X, Y = x0 + on % nx, h - 1 - (y0 + on // nx)
        k = int(np.argmin((X - x) ** 2 + (Y - y) ** 2))
        i = on[k]
        uid, tri = self._idx[int(round(float(z[i, 0]))) - 1]
        t = -1 if tri is None else int(tri[a[i, 0] | (a[i, 1] << 8) | (a[i, 2] << 16)])
        pos = self.at(cam, float(X[k]) + 0.5, float(Y[k]) + 0.5, float(z[i, 1]))
        return Hit(uid, t, pos, self.to_model(pos, uid))

    @staticmethod
    def at(cam, x, y, z):
        """Bildpunkt mit Tiefe z (entlang der Blickrichtung) -> Punkt im Raum"""
        f = 1.0 / cam.ok if cam.ortho else z / cam.k
        e, a, b, c = (np.asarray(q, float) for q in (cam.eye, cam.f, cam.r, cam.u))
        return e + a * z + b * (x - cam.w / 2.0) * f + c * (cam.h / 2.0 - y) * f

    @staticmethod
    def project(cam, X):
        """Punkte im Raum -> Bildpunkte (n, 2) und Tiefe"""
        d = np.asarray(X, float) - np.asarray(cam.eye, float)
        z = d @ np.asarray(cam.f, float)
        f = cam.ok if cam.ortho else cam.k / np.maximum(z, 1e-6)
        return np.stack([cam.w / 2.0 + (d @ np.asarray(cam.r, float)) * f, cam.h / 2.0 - (d @ np.asarray(cam.u, float)) * f], 1), z

    def image_ids(self, cam, w=None, h=None):
        """Ganzes Bild: (Teil je Bildpunkt oder -1, Dreieck oder -1, Tiefe)"""
        w, h = int(w or cam.w), int(h or cam.h)
        fb = self._ids(cam, w, h)
        a = np.frombuffer(fb.read(components=4, attachment=0), np.uint8).reshape(h, w, 4)[::-1].astype(np.int64)
        z = np.frombuffer(fb.read(components=2, attachment=1, dtype='f4'), 'f4').reshape(h, w, 2)[::-1]
        nr = np.rint(z[..., 0]).astype(int)
        U, T = np.full((h, w), -1), np.full((h, w), -1)
        k = a[..., 0] | (a[..., 1] << 8) | (a[..., 2] << 16)
        for i, (uid, tri) in enumerate(self._idx):
            m = nr == i + 1
            U[m] = uid
            if tri is not None:
                T[m] = tri[k[m]]
        return U, T, np.where(nr > 0, z[..., 1], np.inf)
