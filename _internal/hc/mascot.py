# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Maskottchen: die HoneyCAD-Biene als kleine animierte 3D-Figur in der Ecke der Ansicht (seit 0.77.0).

Die Figur (assets/honeycad_bee/blender_save_and_export/HoneyCAD_Biene.glb: Netz, Skelett, Gesichts-Formen, sechs Idle-Animationen)
wird mit einem eigenen kleinen Leser geladen (GLB = JSON + Binaerblock, keine Bibliothek noetig) und von der Grafikkarte in einen
eigenen kleinen Puffer gezeichnet - im Grafik-Kontext, den HoneyCAD schon hat. Die Knochen verformen das Netz im Vertex-Shader.
Das Bild liegt wie der Ansichtswuerfel ueber der Ansicht und dreht mit der Kamera mit.

Ein eigener Zeitgeber erneuert NUR dieses Bild (nie die Szene); beim Ziehen, waehrend die Szene neu gezeichnet wird und wenn das
Fenster nicht vorn ist, ruht die Biene. Ohne Grafikkarten-Renderer gibt es keine Biene.

Einstellungen: mascot_on (an/aus), mascot_swap (Biene oben links, Wuerfel unten links), mascot_size (Kantenlaenge des Bildes in px)."""
import json
import math
import os
import random
import struct
import time

try:
    import numpy as np
except Exception:   # noqa
    np = None

FPS = 24.0
SIZE_MIN, SIZE_MAX, SIZE_DEFAULT = 100, 420, 220
TICK_MS = 40                     # Zeitgeber der Animation
TURN_S = 0.10                    # waehrend die Ansicht gedreht wird, folgt die Biene hoechstens so oft (Sekunden je Bild; 0.163.0: 0,03 ->
#                                  0,10 - bei 4K kostete jedes Bienenbild 4-9 ms, die Bildrate zaehlt mehr)
BUSY_S = 0.15                    # so lange nach einem Neuzeichnen der Szene ruht die Biene (der Nutzer arbeitet gerade)
NEUTRAL = 'Idle_00_Neutral'
GLASS_ALPHA = 0.26               # Brillenglas (im GLB deckend abgelegt, in Blender durchsichtig)
_CT = {5126: 'f4', 5123: 'u2', 5125: 'u4', 5121: 'u1', 5120: 'i1', 5122: 'i2'}
_NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}

VS = """
#version 330
uniform mat4 vp;
uniform mat4 bones[64];
in vec3 in_pos; in vec3 in_nrm; in vec4 in_col; in vec3 in_emi; in vec4 in_j; in vec4 in_w;
out vec3 v_n; out vec4 v_col; out vec3 v_emi;
void main() {
    mat4 m = in_w.x * bones[int(in_j.x)] + in_w.y * bones[int(in_j.y)] + in_w.z * bones[int(in_j.z)] + in_w.w * bones[int(in_j.w)];
    gl_Position = vp * (m * vec4(in_pos, 1.0));
    v_n = mat3(m) * in_nrm;
    v_col = in_col;
    v_emi = in_emi;
}
"""
# Comic-Stil ohne Schatten: viel Grundlicht, weicher Verlauf, Glanzlicht und heller Rand - farbenfroh und gut beleuchtet
FS = """
#version 330
uniform vec3 light; uniform vec3 eye;
in vec3 v_n; in vec4 v_col; in vec3 v_emi;
out vec4 f;
void main() {
    vec3 n = normalize(v_n);
    if (!gl_FrontFacing) n = -n;
    float d = 0.5 + 0.5 * dot(n, light);
    vec3 c = v_col.rgb * (0.62 + 0.70 * d * d) + v_emi * 0.55;
    float rim = pow(1.0 - max(dot(n, eye), 0.0), 3.0);
    c += rim * 0.09 * (0.4 + v_col.rgb);
    c += pow(max(dot(n, normalize(light + eye)), 0.0), 48.0) * 0.20;
    f = vec4(pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2)), v_col.a);
}
"""
# Der Rand der Figur ist mit dem (schwarzen, durchsichtigen) Hintergrund gemischt: Farbe wieder durch die Deckkraft teilen, dabei auf den Kopf
# stellen (Bilder beginnen oben). Bis 0.190.1 rechnete das die CPU, mehr als die Haelfte der Arbeit je Bild
VS_AUS = """
#version 330
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0, 0.0, 1.0); }
"""
FS_AUS = """
#version 330
uniform sampler2D bild;
out vec4 f;
void main() {
    vec4 c = texelFetch(bild, ivec2(gl_FragCoord.x, textureSize(bild, 0).y - 1 - int(gl_FragCoord.y)), 0);
    f = c.a > 0.0 ? vec4(min(c.rgb / c.a, 1.0), c.a) : vec4(0.0);
}
"""



GLB_NAME = 'HoneyCAD_Biene.glb'


def asset_path():
    """Datei der Figur: in der EXE liegt sie in assets/honeycad_bee (exe_tool.py legt sie dort bereit), im Quellordner im
    Speicherordner von Blender darunter. -> der erste Pfad, den es gibt (sonst der Pfad im Quellordner)."""
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bases = [b for b in (getattr(sys, '_MEIPASS', None), here) if b]
    cands = []
    for b in bases:
        cands.append(os.path.join(b, 'assets', 'honeycad_bee', GLB_NAME))
        cands.append(os.path.join(b, 'assets', 'honeycad_bee', 'blender_save_and_export', GLB_NAME))
    for c in cands:
        if os.path.isfile(c):
            return c
    return cands[-1]


def _quat_mats(Q):
    """Quaternionen (n,4) als (x, y, z, w) -> Drehmatrizen (n,3,3)"""
    x, y, z, w = Q[:, 0], Q[:, 1], Q[:, 2], Q[:, 3]
    M = np.empty((len(Q), 3, 3))
    M[:, 0, 0] = 1 - 2 * (y * y + z * z); M[:, 0, 1] = 2 * (x * y - z * w); M[:, 0, 2] = 2 * (x * z + y * w)   # noqa: E702
    M[:, 1, 0] = 2 * (x * y + z * w); M[:, 1, 1] = 1 - 2 * (x * x + z * z); M[:, 1, 2] = 2 * (y * z - x * w)   # noqa: E702
    M[:, 2, 0] = 2 * (x * z - y * w); M[:, 2, 1] = 2 * (y * z + x * w); M[:, 2, 2] = 1 - 2 * (x * x + y * y)   # noqa: E702
    return M


class Model:
    """Die Figur aus einer GLB-Datei: Netz, Skelett, Formschluessel, Animationen (auf 24 Bilder/s gerastert)."""

    def __init__(self, path=None):
        d = open(path or asset_path(), 'rb').read()
        if d[:4] != b'glTF':
            raise ValueError('keine GLB-Datei')
        n = struct.unpack('<I', d[12:16])[0]
        j = json.loads(d[20:20 + n].decode('utf-8'))
        bin0 = 20 + n + 8
        acc, bv = j['accessors'], j['bufferViews']

        def arr(i):
            a = acc[i]
            nc = _NC[a['type']]
            dt = np.dtype('<' + _CT[a['componentType']])
            if 'bufferView' not in a or 'sparse' in a:           # duenn besetzt (Formschluessel): Nullen + einzelne Werte
                out = arr_dense(a, nc, dt).copy() if 'bufferView' in a else np.zeros((a['count'], nc), dt)
                sp = a.get('sparse')
                if sp:
                    vi, vv = bv[sp['indices']['bufferView']], bv[sp['values']['bufferView']]
                    it = np.dtype('<' + _CT[sp['indices']['componentType']])
                    ii = np.frombuffer(d, it, sp['count'], bin0 + vi.get('byteOffset', 0) + sp['indices'].get('byteOffset', 0))
                    out[ii.astype(np.int64)] = np.frombuffer(d, dt, sp['count'] * nc, bin0 + vv.get('byteOffset', 0)
                                                             + sp['values'].get('byteOffset', 0)).reshape(sp['count'], nc)
                return out
            return arr_dense(a, nc, dt)

        def arr_dense(a, nc, dt):
            v = bv[a['bufferView']]
            off = bin0 + v.get('byteOffset', 0) + a.get('byteOffset', 0)
            st = v.get('byteStride')
            if st and st != dt.itemsize * nc:
                raw = np.frombuffer(d, np.uint8, st * (a['count'] - 1) + dt.itemsize * nc, off)
                idx = (np.arange(a['count'])[:, None] * st + np.arange(dt.itemsize * nc)[None]).ravel()
                return np.frombuffer(raw[idx].tobytes(), dt).reshape(a['count'], nc)
            return np.frombuffer(d, dt, a['count'] * nc, off).reshape(a['count'], nc)

        nodes = j['nodes']
        nn = len(nodes)
        self.names = [nd.get('name', '') for nd in nodes]
        self.parent = [-1] * nn
        for i, nd in enumerate(nodes):
            for c in nd.get('children', []):
                self.parent[c] = i
        order, seen = [], set()

        def visit(i):
            if i in seen:
                return
            if self.parent[i] >= 0:
                visit(self.parent[i])
            seen.add(i)
            order.append(i)
        for i in range(nn):
            visit(i)
        self.order = order
        self.T0 = np.array([nd.get('translation', (0, 0, 0)) for nd in nodes], dtype=np.float64)
        self.R0 = np.array([nd.get('rotation', (0, 0, 0, 1)) for nd in nodes], dtype=np.float64)
        self.S0 = np.array([nd.get('scale', (1, 1, 1)) for nd in nodes], dtype=np.float64)
        skin = j['skins'][0]
        self.joints = np.array(skin['joints'], dtype=np.int64)
        if len(self.joints) > 64:
            raise ValueError('zu viele Knochen (%d, hoechstens 64)' % len(self.joints))
        self.ibm = arr(skin['inverseBindMatrices']).astype(np.float64).reshape(-1, 4, 4).transpose(0, 2, 1)
        # ---- Netze: alles in ein Feld; Farbe je Material als Punktfarbe
        mats = j.get('materials', [])
        P, N, C, E, J, W, I_op, I_bl = [], [], [], [], [], [], [], []
        self.morph, self.morph_node, self.ntargets = [], None, 0
        base = 0
        for ni, nd in enumerate(nodes):
            if 'mesh' not in nd:
                continue
            mesh = j['meshes'][nd['mesh']]
            for pr in mesh['primitives']:
                at = pr['attributes']
                p = arr(at['POSITION']).astype(np.float32)
                k = len(p)
                m = mats[pr['material']] if 'material' in pr else {}
                pbr = m.get('pbrMetallicRoughness', {})
                col = list(pbr.get('baseColorFactor', (1, 1, 1, 1)))
                emi = list(m.get('emissiveFactor', (0, 0, 0)))
                es = m.get('extensions', {}).get('KHR_materials_emissive_strength', {}).get('emissiveStrength', 1.0)
                emi = [v * es for v in emi]
                blend = m.get('alphaMode') == 'BLEND'
                if blend and col[3] > 0.99:
                    col[3] = GLASS_ALPHA
                if max(col[:3]) < 0.02 and min(emi) > 0.9:       # schwarzes Auge mit "Leuchten" (in Blender nur der Glanz): dunkel lassen
                    emi = [0.0, 0.0, 0.0]
                P.append(p)
                N.append(arr(at['NORMAL']).astype(np.float32) if 'NORMAL' in at else np.tile(np.float32([0, 0, 1]), (k, 1)))
                C.append(np.tile(np.float32(col), (k, 1)))
                E.append(np.tile(np.float32(emi), (k, 1)))
                J.append(arr(at['JOINTS_0']).astype(np.float32) if 'JOINTS_0' in at else np.zeros((k, 4), np.float32))
                W.append(arr(at['WEIGHTS_0']).astype(np.float32) if 'WEIGHTS_0' in at else np.tile(np.float32([1, 0, 0, 0]), (k, 1)))
                idx = (arr(pr['indices']).ravel().astype(np.uint32) if 'indices' in pr else np.arange(k, dtype=np.uint32)) + base
                (I_bl if blend else I_op).append(idx)
                for ti, tg in enumerate(pr.get('targets', [])):
                    if 'POSITION' not in tg:
                        continue
                    dl = arr(tg['POSITION']).astype(np.float32)
                    nz = np.nonzero(np.abs(dl).max(axis=1) > 1e-7)[0]
                    if len(nz):
                        self.morph.append((ti, nz + base, dl[nz]))
                    self.morph_node = ni
                    self.ntargets = max(self.ntargets, ti + 1)
                base += k
        self.P0 = np.concatenate(P)
        self.static = np.hstack([np.concatenate(N), np.concatenate(C), np.concatenate(E), np.concatenate(J), np.concatenate(W)]).astype('f4')
        wsum = self.static[:, 14:18].sum(axis=1, keepdims=True)
        self.static[:, 14:18] /= np.where(wsum > 1e-9, wsum, 1.0)
        self.idx_opaque = np.concatenate(I_op) if I_op else np.zeros(0, np.uint32)
        self.idx_blend = np.concatenate(I_bl) if I_bl else np.zeros(0, np.uint32)
        self.n_tris = (len(self.idx_opaque) + len(self.idx_blend)) // 3
        # ---- Animationen: jede Spur auf ein festes Raster (24 Bilder/s)
        self.anims = {}
        for a in j.get('animations', []):
            smp = [(arr(s['input']).ravel().astype(np.float64), arr(s['output']).astype(np.float64), s.get('interpolation', 'LINEAR'))
                   for s in a['samplers']]
            t0 = min(float(s[0][0]) for s in smp)
            t1 = max(float(s[0][-1]) for s in smp)
            F = max(2, int(round((t1 - t0) * FPS)) + 1)
            grid = t0 + np.arange(F) / FPS
            T = np.tile(self.T0, (F, 1, 1))
            R = np.tile(self.R0, (F, 1, 1))
            S = np.tile(self.S0, (F, 1, 1))
            Wt = np.zeros((F, max(1, self.ntargets)))
            for ch in a['channels']:
                inp, out, ip = smp[ch['sampler']]
                node, path = ch['target'].get('node'), ch['target']['path']
                if node is None:
                    continue
                if path == 'weights':
                    out = out.reshape(len(inp), -1)
                if ip == 'CUBICSPLINE':
                    out = out.reshape(len(inp), 3, -1)[:, 1]
                if ip == 'STEP':
                    k = np.clip(np.searchsorted(inp, grid, side='right') - 1, 0, len(inp) - 1)
                    val = out[k]
                else:
                    if path == 'rotation':                       # kuerzester Weg: Vorzeichen fortlaufend angleichen
                        out = out.copy()
                        flip = np.cumprod(np.where((out[1:] * out[:-1]).sum(axis=1) < 0, -1.0, 1.0))
                        out[1:] *= flip[:, None]
                    val = np.stack([np.interp(grid, inp, out[:, c]) for c in range(out.shape[1])], axis=1)
                if path == 'translation':
                    T[:, node] = val
                elif path == 'rotation':
                    R[:, node] = val / np.maximum(np.linalg.norm(val, axis=1, keepdims=True), 1e-12)
                elif path == 'scale':
                    S[:, node] = val
                elif path == 'weights':
                    Wt[:, :val.shape[1]] = val[:, :Wt.shape[1]]
            self.anims[a.get('name', 'anim%d' % len(self.anims))] = dict(F=F, T=T, R=R, S=S, W=Wt, dur=(F - 1) / FPS)
        # ---- Rahmen: Mitte der Figur in Ruhe, Radius so, dass sie in jeder Pose und aus jeder Richtung ins Bild passt
        lo, hi = self.P0.min(axis=0), self.P0.max(axis=0)
        self.center = (lo + hi) / 2.0
        rest = float(np.linalg.norm(self.P0 - self.center, axis=1).max())
        far = rest
        for an in self.anims.values():
            for f in range(0, an['F'], max(1, an['F'] // 40)):
                G = self.globals(an['T'][f], an['R'][f], an['S'][f])
                far = max(far, float(np.linalg.norm(G[self.joints][:, :3, 3] - self.center, axis=1).max()) + 0.05 * rest)
        self.radius = far

    # ------------------------------------------------------------------ Pose
    def globals(self, T, R, S):
        """Lage aller Knoten in der Welt (nn,4,4) aus ihren eigenen Verschiebungen / Drehungen / Groessen."""
        nn = len(T)
        L = np.zeros((nn, 4, 4))
        L[:, :3, :3] = _quat_mats(R) * S[:, None, :]
        L[:, :3, 3] = T
        L[:, 3, 3] = 1.0
        G = np.empty_like(L)
        par = self.parent
        for i in self.order:
            G[i] = L[i] if par[i] < 0 else G[par[i]] @ L[i]
        return G

    def pose(self, name, t):
        """Animation name zur Zeit t (Sekunden) -> (Knochen-Matrizen (n,4,4), Gewichte der Formschluessel)"""
        an = self.anims[name]
        f = min(max(t, 0.0), an['dur']) * FPS
        i0 = min(int(f), an['F'] - 2)
        a = f - i0
        T = an['T'][i0] * (1 - a) + an['T'][i0 + 1] * a
        S = an['S'][i0] * (1 - a) + an['S'][i0 + 1] * a
        q0, q1 = an['R'][i0], an['R'][i0 + 1]
        q1 = np.where((q0 * q1).sum(axis=1, keepdims=True) < 0, -q1, q1)
        R = q0 * (1 - a) + q1 * a
        R /= np.maximum(np.linalg.norm(R, axis=1, keepdims=True), 1e-12)
        G = self.globals(T, R, S)
        return G[self.joints] @ self.ibm, an['W'][i0] * (1 - a) + an['W'][i0 + 1] * a

    def positions(self, weights):
        """Punkte des Netzes mit den Formschluesseln (Gesicht)"""
        P = self.P0.copy()
        for ti, idx, dl in self.morph:
            w = float(weights[ti]) if ti < len(weights) else 0.0
            if abs(w) > 1e-4:
                P[idx] += dl * w
        return P


class Renderer:
    """Zeichnet die Figur im vorhandenen Grafik-Kontext in einen eigenen kleinen Puffer -> PIL-Bild mit Alpha."""

    def __init__(self, ctx, model):
        import moderngl
        self.gl = moderngl
        self.ctx, self.model = ctx, model
        self.prog = ctx.program(vertex_shader=VS, fragment_shader=FS)
        self.vbo_pos = ctx.buffer(model.P0.astype('f4').tobytes(), dynamic=True)
        self.vbo = ctx.buffer(model.static.tobytes())
        fmt = [(self.vbo_pos, '3f', 'in_pos'), (self.vbo, '3f 4f 3f 4f 4f', 'in_nrm', 'in_col', 'in_emi', 'in_j', 'in_w')]
        self.vao_op = ctx.vertex_array(self.prog, fmt, ctx.buffer(model.idx_opaque.tobytes())) if len(model.idx_opaque) else None
        self.vao_bl = ctx.vertex_array(self.prog, fmt, ctx.buffer(model.idx_blend.tobytes())) if len(model.idx_blend) else None
        self.p_aus = ctx.program(vertex_shader=VS_AUS, fragment_shader=FS_AUS)
        self.vao_aus = ctx.vertex_array(self.p_aus, [])
        self.size = None
        self.fbo_ms = self.fbo = self.fbo_aus = None
        self._w = None

    def _buffers(self, s):
        if self.size == s:
            return
        from .glrender import drop_fbo
        for f in (self.fbo_ms, self.fbo, self.fbo_aus):
            drop_fbo(f)
        ctx = self.ctx
        self.tex = ctx.texture((s, s), 4)
        self.fbo = ctx.framebuffer([self.tex])
        self.fbo_aus = ctx.framebuffer([ctx.renderbuffer((s, s), 4)])
        self.fbo_ms = None
        for ms in (8, 4):
            try:
                self.fbo_ms = ctx.framebuffer([ctx.renderbuffer((s, s), 4, samples=ms)], ctx.depth_renderbuffer((s, s), samples=ms))
                break
            except Exception:   # noqa
                self.fbo_ms = None
        if self.fbo_ms is None:
            self.fbo_ms = ctx.framebuffer([ctx.renderbuffer((s, s), 4)], ctx.depth_renderbuffer((s, s)))
        self.size = s

    def render(self, r, u, e, size, bones, weights):
        """r, u, e: rechts / oben / zum Betrachter in HoneyCAD-Koordinaten (z oben). -> PIL-Bild RGBA (size x size)"""
        from PIL import Image
        gl, ctx, m = self.gl, self.ctx, self.model
        s = int(size)
        self._buffers(s)
        wk = tuple(round(float(v), 3) for v in weights)
        if wk != self._w:                                        # Gesicht hat sich bewegt: Punkte neu hochladen
            self.vbo_pos.write(m.positions(weights).astype('f4').tobytes())
            self._w = wk
        # glTF (y oben) -> HoneyCAD (z oben): (x, y, z) -> (x, -z, y); Richtungen dafuer zurueckrechnen
        def g(v):
            return np.array([v[0], v[2], -v[1]], dtype=np.float64)
        rg, ug, eg = g(r), g(u), g(e)
        c, R = m.center, m.radius * 1.03
        vp = np.eye(4)
        vp[0, :3], vp[0, 3] = rg / R, -float(rg @ c) / R
        vp[1, :3], vp[1, 3] = ug / R, -float(ug @ c) / R
        vp[2, :3], vp[2, 3] = -eg / (2.2 * R), float(eg @ c) / (2.2 * R)
        light = -0.40 * rg + 0.55 * ug + 0.74 * eg
        light /= np.linalg.norm(light)
        B = np.tile(np.eye(4, dtype='f4'), (64, 1, 1))
        B[:len(bones)] = bones
        self.prog['vp'].write(vp.T.astype('f4').tobytes())
        self.prog['bones'].write(B.transpose(0, 2, 1).astype('f4').tobytes())
        self.prog['light'].value = tuple(float(v) for v in light)
        self.prog['eye'].value = tuple(float(v) for v in eg)
        self.fbo_ms.use()
        ctx.viewport = (0, 0, s, s)
        ctx.clear(0.0, 0.0, 0.0, 0.0)
        ctx.enable(gl.DEPTH_TEST)
        ctx.disable(gl.CULL_FACE)
        ctx.disable(gl.BLEND)
        if self.vao_op is not None:
            self.vao_op.render(gl.TRIANGLES)
        if self.vao_bl is not None:
            ctx.enable(gl.BLEND)
            ctx.blend_func = (gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
            self.fbo_ms.depth_mask = False
            self.vao_bl.render(gl.TRIANGLES)
            self.fbo_ms.depth_mask = True
            ctx.disable(gl.BLEND)
            ctx.blend_func = gl.DEFAULT_BLENDING
        ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        self.fbo_aus.use()
        ctx.viewport = (0, 0, s, s)
        ctx.disable(gl.DEPTH_TEST)
        self.tex.use(0)
        self.p_aus['bild'].value = 0
        self.vao_aus.render(gl.TRIANGLES, vertices=3)
        ctx.enable(gl.DEPTH_TEST)
        return Image.frombuffer('RGBA', (s, s), self.fbo_aus.read(components=4), 'raw', 'RGBA', 0, 1)


class MascotMixin:
    """Die Biene in der Ansicht der App: laden, Platz, Zeitgeber, Einstellungen."""

    def _bee_init(self):
        st = self.settings
        self.bee_on = bool(st.get('mascot_on', True))
        self.bee_swap = bool(st.get('mascot_swap', False))
        try:
            self.bee_size = int(min(SIZE_MAX, max(SIZE_MIN, float(st.get('mascot_size', SIZE_DEFAULT)))))
        except (TypeError, ValueError):
            self.bee_size = SIZE_DEFAULT
        self._bee_model = self._bee_r = None
        self._bee_fail = None
        self._bee_photo = None
        self._bee_key = None
        self._bee_anim, self._bee_t, self._bee_last = NEUTRAL, 0.0, None
        self._bee_clock = time.perf_counter()
        self._bee_busy = 0.0
        self._bee_job = None
        self._bee_cost = 0.0
        self._bee_drawn = 0.0        # wann das Bild zuletzt neu gerechnet wurde
        self._bee_stale = False      # das gezeigte Bild passt nicht mehr zur Blickrichtung
        self._bee_pose = None        # (Animation, Zeit) -> Knochen, Gewichte: beim Drehen der Ansicht bleibt die Pose gleich
        self._bee_apply_place()
        self._bee_schedule()

    # ------------------------------------------------------------------ laden
    def _bee_load(self):
        """Figur und Zeichner anlegen (einmal). -> True, wenn die Biene gezeichnet werden kann."""
        if self._bee_r is not None:
            return True
        if self._bee_fail is not None:
            return False
        try:
            gpu = getattr(self, 'gpu', None)
            if np is None or gpu is None or getattr(gpu, 'ctx', None) is None:
                raise RuntimeError('kein Grafikkarten-Renderer')
            if not os.path.isfile(asset_path()):
                raise RuntimeError('Datei der Biene fehlt')
            self._bee_model = Model()
            self._bee_r = Renderer(gpu.ctx, self._bee_model)
            if NEUTRAL not in self._bee_model.anims:
                self._bee_anim = sorted(self._bee_model.anims)[0]
            return True
        except Exception as ex:   # noqa
            self._bee_fail = repr(ex)[:160]
            self._bee_model = self._bee_r = None
            return False

    def _bee_visible(self):
        return bool(self.bee_on and self._bee_r is not None)

    def _bee_apply_place(self):
        """Wer steht wo: Biene unten links und Wuerfel oben links - getauscht umgekehrt; ohne Biene der Wuerfel unten links."""
        try:
            self.cam.vc_top = bool(self.bee_on and not self.bee_swap and self._bee_fail is None)
        except Exception:   # noqa
            pass

    def _bee_origin(self):
        from . import viewcube
        m = viewcube.MARGIN
        return (m, m + 2) if self.bee_swap else (m, self.cam.h - m - self._bee_px())

    # ------------------------------------------------------------------ zeichnen
    def _bee_image(self):
        cam = self.cam
        t0 = time.perf_counter()
        pk = (self._bee_anim, self._bee_t)
        if self._bee_pose is None or self._bee_pose[0] != pk:
            self._bee_pose = (pk, self._bee_model.pose(self._bee_anim, self._bee_t))
        bones, w = self._bee_pose[1]
        img = self._bee_r.render(cam.r, cam.u, tuple(-v for v in cam.f), self._bee_px(), bones, w)
        self._bee_cost = time.perf_counter() - t0
        return img

    def _bee_draw(self, scene=True):
        """Biene auf die Ansicht legen. scene=True: Aufruf nach einem Neuzeichnen der Szene (dann ruht die Animation kurz)."""
        c = getattr(self, 'canvas', None)
        if c is None:
            return
        if scene:
            self._bee_busy = time.perf_counter() + BUSY_S
        if self.bee_on and self._bee_r is None and self._bee_fail is None:      # erstes Zeichnen: Figur laden (einige ms)
            self._bee_load()
            self._bee_apply_place()
            self._vc_photo = None
            self._vc_draw()                                      # der Wuerfel wechselt sofort den Platz (nicht erst beim naechsten Bild)
        if not self._bee_visible():
            c.delete('mascot')
            return
        from PIL import ImageTk
        cam = self.cam
        key = (round(cam.yaw, 2), round(cam.pitch, 2), self._bee_px(), self._bee_anim, round(self._bee_t, 4))
        now = time.perf_counter()
        if scene and self._bee_photo is not None and key != self._bee_key and now - self._bee_drawn < TURN_S:
            self._bee_stale = True                               # Ansicht dreht schnell: die Biene folgt gleich (kostet die Szene nichts)
        elif self._bee_photo is None or key != self._bee_key:
            try:
                self._bee_photo, self._bee_key = ImageTk.PhotoImage(self._bee_image()), key
                self._bee_drawn, self._bee_stale = now, False
            except Exception as ex:   # noqa
                self._bee_fail = repr(ex)[:160]
                self._bee_r = None
                self._bee_apply_place()
                c.delete('mascot')
                return
        x, y = self._bee_origin()
        if c.find_withtag('mascot'):
            c.coords('mascot', x, y)
            c.itemconfigure('mascot', image=self._bee_photo)
        else:
            c.create_image(x, y, anchor='nw', image=self._bee_photo, tags='mascot')
        if c.find_withtag('viewcube'):
            c.tag_raise('viewcube')

    # ------------------------------------------------------------------ Zeitgeber
    def _bee_schedule(self):
        try:
            self._bee_job = self.after(TICK_MS, self._bee_tick)
        except Exception:   # noqa
            self._bee_job = None

    def _bee_resting(self):
        """Ruht die Biene gerade? (Nutzer zieht / Szene wird gezeichnet / Fenster nicht vorn)"""
        if getattr(self, 'drag', None) or time.perf_counter() < self._bee_busy:
            return True
        try:
            return self.focus_displayof() is None or self.state() == 'iconic'
        except Exception:   # noqa
            return True

    def _bee_tick(self):
        self._bee_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:   # noqa
            return
        now = time.perf_counter()
        dt, self._bee_clock = min(0.1, now - self._bee_clock), now
        try:
            if self._bee_visible() and not self._bee_resting():
                self._bee_advance(dt)
                self._bee_draw(scene=False)
            elif self._bee_visible() and self._bee_stale:        # Ansicht wurde gedreht: Blickrichtung nachziehen (Pose bleibt)
                self._bee_draw(scene=False)
        except Exception:   # noqa
            pass
        self._bee_schedule()

    def _bee_advance(self, dt):
        an = self._bee_model.anims[self._bee_anim]
        self._bee_t += dt
        if self._bee_t >= an['dur']:
            self._bee_t = 0.0
            self._bee_anim = self._bee_pick()

    def _bee_pick(self):
        """Naechste Animation: zwischen zwei Idles ruht die Biene meist kurz in der Ausgangspose; welche Idle kommt, ist Zufall."""
        names = sorted(self._bee_model.anims)
        idles = [n for n in names if n != NEUTRAL] or names
        if self._bee_anim != NEUTRAL and NEUTRAL in names:
            return NEUTRAL
        if NEUTRAL in names and random.random() < 0.35:
            return NEUTRAL
        pool = [n for n in idles if n != self._bee_last] or idles
        self._bee_last = random.choice(pool)
        return self._bee_last

    # ------------------------------------------------------------------ Einstellungen
    def _bee_save(self):
        try:
            from . import ui
            ui.save_settings(self.settings)
        except Exception:   # noqa
            pass

    def _bee_refresh(self):
        self._bee_save()
        self._bee_apply_place()
        self._bee_photo = None
        self._vc_photo = None
        try:
            self.request_redraw()
        except Exception:   # noqa
            pass

    def bee_set_on(self, on):
        self.bee_on = bool(on)
        self.settings['mascot_on'] = self.bee_on
        if self.bee_on and not self._bee_load():
            self.hint('Die Biene braucht den Grafikkarten-Renderer - hier nicht verfügbar')
        elif self.bee_on:
            self.hint('Biene eingeschaltet (Optionen: ausschalten, Platz tauschen, Größe)')
        else:
            self.hint('Biene ausgeschaltet - der Ansichtswürfel steht wieder unten links')
        self._bee_refresh()

    def bee_set_swap(self, swap):
        self.bee_swap = bool(swap)
        self.settings['mascot_swap'] = self.bee_swap
        self._bee_refresh()

    def _bee_px(self):
        """gezeichnete Groesse: Einstellung mal Faktor fuer Bildschirm-DPI und UI-Groesse (0.161.1, ui.ui_factor)"""
        from .ui import ui_factor
        return int(round(self.bee_size * ui_factor(self)))

    def bee_set_size(self, px):
        self.bee_size = int(min(SIZE_MAX, max(SIZE_MIN, round(float(px)))))
        self.settings['mascot_size'] = self.bee_size
        self._bee_save()
        self._bee_photo = None
        self._bee_draw(scene=False)

    def cmd_bee_size(self):
        """Fenster mit Schieberegler: wie gross die Biene sein darf."""
        import tkinter as tk
        from . import ui
        win = tk.Toplevel(self)
        win.title('Größe der Biene')
        win.configure(bg=ui.PANEL)
        win.transient(self)
        win.resizable(False, False)
        tk.Label(win, text='Größe der Biene (Kantenlänge des Bildes in Pixeln)', bg=ui.PANEL, fg=ui.FG).pack(padx=14, pady=(12, 4), anchor='w')
        var = tk.IntVar(value=self.bee_size)
        sc = tk.Scale(win, from_=SIZE_MIN, to=SIZE_MAX, orient='horizontal', variable=var, length=ui.px(self, 320), resolution=10,
                      bg=ui.PANEL, fg=ui.FG, highlightthickness=0, troughcolor=ui.PANEL2, command=lambda v: self.bee_set_size(v))
        sc.pack(padx=14, pady=4)
        from .hollowmode import aero_scale, theme_follow
        aero_scale(sc)                                           # Aero: Glasrinne, heller Schieber (Hell/Dunkel: unveraendert)
        theme_follow(self, sc, lambda: aero_scale(sc))           # Designwechsel bei offenem Fenster
        row = tk.Frame(win, bg=ui.PANEL)
        row.pack(fill='x', padx=14, pady=(6, 12))
        ui.Btn(row, 'Standard', lambda: (var.set(SIZE_DEFAULT), self.bee_set_size(SIZE_DEFAULT)), 'Größe der Biene auf den Standard zurücksetzen',
               self, bg=ui.PANEL2, pady=3).pack(side='left')
        ui.Btn(row, 'Schließen', win.destroy, 'Fenster schließen', self, bg=ui.HONEY, fg='#1b1d23', pady=3).pack(side='right')
        if not self._bee_visible():
            tk.Label(win, text='Die Biene ist gerade ausgeschaltet (Optionen: Biene anzeigen).', bg=ui.PANEL, fg=ui.FG).pack(padx=14, pady=(0, 10))
        self._bee_size_win = win
        return win
