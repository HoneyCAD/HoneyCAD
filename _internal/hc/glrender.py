# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""GPU-Renderer (OpenGL ueber moderngl, Offscreen). Zeichnet volle Detailstufe mit Z-Buffer und 8x MSAA
und liefert ein PIL-Bild - ersetzt den Software-Painter, wenn moderngl verfuegbar ist."""
import math
import os
import sys

try:
    _libs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs')
    if os.path.isdir(_libs) and _libs not in sys.path:
        sys.path.append(_libs)
    import numpy as np
    import moderngl
    from PIL import Image, ImageDraw
    HAVE_GL = True
except Exception:   # pragma: no cover
    HAVE_GL = False

from . import render as R
from . import stapel

VS_TRI = """
#version 330
uniform mat4 vp;
uniform mat4 model;
uniform vec3 nskal; uniform vec3 eye;     // nskal: 1 / Groesse^2, wenn die Groesse in der Matrix steckt
in vec3 in_pos; in vec3 in_nrm; in vec4 in_col;
out vec4 v_col; out vec3 v_n; out vec3 v_p;
void main() {
    vec4 w = model * vec4(in_pos, 1.0);
    gl_Position = vp * w;
    v_p = w.xyz - eye;
    v_n = mat3(model) * (in_nrm * nskal);
    v_col = in_col;
}
"""
FS_TRI = """
#version 330
uniform vec3 light; uniform float sel; uniform float alpha; uniform vec3 hole_col; uniform float is_hole;
uniform float vmode;      // 0 normal, 1 einfarbig (Ton), 2 Ueberhang-Analyse, 3 Rueckseiten rot
uniform float eben;       // 1: Flaechennormale aus der Lage der Nachbarbildpunkte (grosse Netze bringen keine Normalen mit)
uniform vec4 farbe;       // Objektfarbe: a = 1 ueberall, a = 0 nur wo das Netz keine eigene mitbringt (v_col.a = 0)
in vec4 v_col; in vec3 v_n; in vec3 v_p;
out vec4 f;
void main() {
    vec3 n = normalize(eben > 0.5 ? cross(dFdx(v_p), dFdy(v_p)) * (gl_FrontFacing ? 1.0 : -1.0) : v_n);
    float diff = max(dot(n, light), 0.0);
    float inten = 0.34 + 0.56 * diff + 0.12 * (0.5 + 0.5 * n.z);
    vec3 base = is_hole > 0.5 ? hole_col : (farbe.a < 0.5 && v_col.a > 0.5 ? v_col.rgb : farbe.rgb);
    if (is_hole < 0.5) {
        if (vmode > 0.5 && vmode < 1.5) {
            base = vec3(0.80, 0.82, 0.86);
        } else if (vmode > 1.5 && vmode < 2.5) {
            base = vec3(0.80, 0.82, 0.86);
            float dn = -n.z;
            if (dn > 0.7065) base = mix(vec3(0.98, 0.45, 0.12), vec3(0.90, 0.10, 0.10), clamp((dn - 0.7071) / 0.2929, 0.0, 1.0));
            else if (dn > 0.5005) base = vec3(0.98, 0.85, 0.25);
        }
    }
    vec3 c = base * inten;
    if (is_hole < 0.5 && vmode > 2.5 && !gl_FrontFacing) c = vec3(0.92, 0.10, 0.10);
    if (sel > 0.5) c = c + (vec3(1.0, 205.0 / 255.0, 110.0 / 255.0) - c) * 0.18;
    f = vec4(min(c, vec3(1.0)), alpha);
}
"""
VS_FLAT = """
#version 330
uniform mat4 vp; uniform mat4 model; uniform float bias; uniform float sel;
in vec3 in_pos; in vec3 in_col;
out vec3 v_col;
void main() {
    gl_Position = vp * (model * vec4(in_pos, 1.0));
    gl_Position.z -= bias * gl_Position.w;
    v_col = sel > 0.5 ? mix(in_col, vec3(1.0, 0.8, 0.43), 0.55) : in_col;
}
"""
FS_FLAT = """
#version 330
uniform float alpha; in vec3 v_col; out vec4 f;
void main() { f = vec4(v_col, alpha); }
"""

VS_TEX = """
#version 330
uniform mat4 vp;
in vec3 in_pos; in vec2 in_uv;
out vec2 v_uv;
void main() { gl_Position = vp * vec4(in_pos, 1.0); v_uv = in_uv; }
"""
FS_TEX = """
#version 330
uniform sampler2D tex;
in vec2 v_uv; out vec4 f;
void main() { f = texture(tex, v_uv); }
"""

FS_IMG = """
#version 330
uniform sampler2D tex;
uniform float alpha;
in vec2 v_uv; out vec4 f;
void main() {
    vec4 c = texture(tex, v_uv);
    if (c.a * alpha < 0.02) discard;
    f = vec4(c.rgb, c.a * alpha);
}
"""

VS_OV = """
#version 330
uniform vec2 scr;
in vec2 in_pos; in vec4 in_col;
out vec4 v_col;
void main() { gl_Position = vec4(in_pos.x / scr.x * 2.0 - 1.0, 1.0 - in_pos.y / scr.y * 2.0, 0.0, 1.0); v_col = in_col; }
"""
FS_OV = """
#version 330
in vec4 v_col; out vec4 f;
void main() { f = v_col; }
"""

VS_MASK = """
#version 330
uniform mat4 model; uniform vec4 box;     // x0, y1 (Welt-mm), 2 ppm / Breite, 2 ppm / Hoehe
in vec3 in_pos;
void main() {
    vec4 w = model * vec4(in_pos, 1.0);
    gl_Position = vec4((w.x - box.x) * box.z - 1.0, 1.0 - (box.y - w.y) * box.w, 0.0, 1.0);
}
"""
FS_MASK = """
#version 330
out vec4 f;
void main() { f = vec4(1.0); }
"""

# Hintergrundbild der Hauptansicht (Design Frutiger Aero): EIN Dreieck ueber den ganzen Bildschirm (Ecken (-1,-1), (3,-1), (-1,3)).
# uvr = (u0, v0, du, dv): sichtbarer Ausschnitt des Bilds - 'cover' (Seitenverhaeltnis bleibt, mittig beschnitten) allein ueber
# die UV-Koordinaten. v = 0 ist die oberste Bildzeile (PIL), oben im Bildschirm ist y = +1.
VS_BD = """
#version 330
uniform vec4 uvr;
in vec2 in_pos;
out vec2 v_uv;
void main() {
    gl_Position = vec4(in_pos, 0.0, 1.0);
    v_uv = uvr.xy + vec2(0.5 + 0.5 * in_pos.x, 0.5 - 0.5 * in_pos.y) * uvr.zw;
}
"""
FS_BD = """
#version 330
uniform sampler2D tex; uniform vec3 bgc;
in vec2 v_uv; out vec4 f;
void main() { vec4 c = texture(tex, v_uv); f = vec4(mix(bgc, c.rgb, c.a), 1.0); }
"""
MASK_MAX_PX = 8000000       # groessere Masken nicht auf der Grafikkarte (Speicher)

FAR = 14000.0
NEAR = 1.0


def _rgb(c):
    return tuple(v / 255.0 for v in R._hex(c))


def _linien(r):
    """Kanten von fastedges (oder None) als Linienpunkte (2m, 3)"""
    P = np.empty((0 if r is None else 2 * len(r[0]), 3), dtype='f4')
    if r is not None:
        P[0::2], P[1::2] = r[0], r[1]
    return P


SMOOTH_DEG = 35.0          # glatte Schattierung: Flaechen, die weniger als so viel abknicken, teilen sich die Normale (Blender: Auto Smooth)
SMOOTH_MAX = 1500000       # darueber flach schattieren (Rechenzeit)
GEO_NP_MIN = 1500          # ab so vielen Flaechen: ein Puffer je Netz, Groesse und Farbe erst beim Zeichnen
EDGE_SLOW_MAX = 6000       # bis hierher sucht scene.feature_edges die Kanten bei offenen Raendern (T-Stoesse) und Vielecken mit Buchten
EDGE_MAX_TRIS = 800000     # darueber keine Kantenlinien (Rechenzeit)
EDGE_MAX_LINES = 250000    # mehr Striche als das: nichts zeichnen (Reliefs, verrauschte Netze - nur Gewirr)


def smooth_normals(P, crease=SMOOTH_DEG):
    """Normalen je Dreiecksecke (T,3,3) fuer glatte Schattierung: gleiche Punkte werden verschmolzen, je Ecke das Mittel der Flaechen,
    die weniger als `crease` Grad abknicken - runde Flaechen wirken weich, harte Kanten bleiben hart. None = flach lassen."""
    from . import deform as df
    P = np.asarray(P, dtype=np.float64)
    T = len(P)
    if T == 0 or T > SMOOTH_MAX:
        return None
    X = P.reshape(-1, 3)
    span = float(np.abs(X).max()) or 1.0
    q = np.ascontiguousarray(np.round(X * (1e5 / span)).astype(np.int64))
    _u, first, inv = np.unique(q.view(np.dtype((np.void, 24))).ravel(), return_index=True, return_inverse=True)
    F = np.asarray(inv).reshape(-1, 3)
    N = df.corner_normals(X[first], F, crease)
    flat = (F[:, 0] == F[:, 1]) | (F[:, 1] == F[:, 2]) | (F[:, 0] == F[:, 2])
    if flat.any():
        n = np.cross(P[flat, 1] - P[flat, 0], P[flat, 2] - P[flat, 0])
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        N[flat] = (n / np.where(ln > 1e-30, ln, 1.0))[:, None, :]
    return N


def _scaled_normals(NU, sz):
    """Normalen aus Einheitskoordinaten auf die Groesse sz umrechnen (inverse Transponierte der Skalierung)."""
    n = NU / np.asarray(sz, dtype=np.float64)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    return n / np.where(ln > 1e-30, ln, 1.0)


def drop_fbo(f):
    """Bildspeicher samt seinen Flaechen freigeben (0.191.0). moderngl gibt mit dem Framebuffer nur die Huelle frei: die Farb- und
    Tiefenflaechen eines simple_framebuffer blieben im Grafiktreiber liegen - 165 MB je Vorschaubild, ebenso je Fenstergroesse."""
    if f is None:
        return
    teile = [*f.color_attachments, f.depth_attachment]
    f.release()
    for t in teile:
        if t is not None:
            t.release()


KLEIN_PX = 600000          # Bilder bis hierher (Vorschaubild, Kacheln) haben ihren eigenen Bildspeicher neben dem der Ansicht


class GPURenderer:
    def __init__(self):
        self.ctx = moderngl.create_standalone_context(require=330)
        c = self.ctx
        self.p_tri = c.program(vertex_shader=VS_TRI, fragment_shader=FS_TRI)
        self.p_flat = c.program(vertex_shader=VS_FLAT, fragment_shader=FS_FLAT)
        self.p_tex = c.program(vertex_shader=VS_TEX, fragment_shader=FS_TEX)
        self.p_ov = c.program(vertex_shader=VS_OV, fragment_shader=FS_OV)
        self.p_mask = c.program(vertex_shader=VS_MASK, fragment_shader=FS_MASK)
        self.p_img = c.program(vertex_shader=VS_TEX, fragment_shader=FS_IMG)      # Bild-Ebenen (imgplane)
        self._itex = {}                                                            # id(Objekt) -> [Bild, Textur, Lage, VBO, VAO]
        self._mask_vaos = {}   # id(vbo) -> (vbo, vao nur mit dem Ort) fuer top_mask
        self._mask_fbo = None
        # Zeichnungen in Bildpunkten ueber allem (z. B. das Drehrad): (Dreiecke (n,3,2) x/y wie auf dem Canvas, Farben (n,4) 0..1)
        # - zuletzt, ohne Tiefe, durchsichtig, mit derselben Kantenglaettung (8x MSAA) wie die Ansicht. Gilt nur fuer EIN render().
        self.overlay = None
        self.raw = []         # Roh-Netze fuer Echtzeit-Vorschauen: dict(key, P (T,3,3) Welt, C (T,3) oder (3,) Farbe 0..1, sel)
        #                       oder statt P/C fertig gepackt: data = float32, je Dreieck 3 Ecken zu je 9 Zahlen (Ort, Normale, Farbe)
        self._raw = {}
        self.decals = []      # Bilder auf der Platte (Schatten, Umriss): dict(key, img (PIL RGBA), rect (x0, y0, x1, y1), z)
        self._dtex = {}
        self.info = c.info.get('GL_RENDERER', '?')
        self.draw_edges = True
        self.hole_alpha = 255
        self.wire = False
        self._wires = {}
        self.auto_hide_minor = True
        self._size = None
        self._fbos = {}      # klein? -> (Groesse, fbo_ms, fbo)
        self._art = None     # zuletzt gesetzte Werte (eben, farbe) im Dreiecksprogramm
        self.stapel = stapel.Stapel(self)      # viele kleine Teile in einem Puffer
        self._geo = {}       # (id(base), farbe, size, flip) -> (base, vao, vbo, n); grosse Netze: (id(base), 'np') -> (..., (1, 1, 1), eben, eine Farbe)
        self._edges = {}     # (id(base), size, flip) -> (base, vao, vbo, n) | None
        self._tri_src = {}   # (id(base), farbe) -> (base, P, C)
        self._grid = None
        self.interacting = False
        self.vmode = 0          # 0 normal, 1 einfarbig, 2 Ueberhang, 3 Rueckseiten
        self.smooth = False     # glatte Schattierung (Menue Ansicht); Standard flach: Facetten/Kanten bleiben sichtbar
        self.xray = False
        self._seen = {}         # id(base) -> Nummer des Bilds, in dem das Netz zuletzt gezeichnet wurde (fuer trim)
        self._frame = 0
        self._viele = 0         # die meisten Teile in einem Bild seit dem letzten Aufraeumen
        ident = np.eye(4, dtype='f4')
        self._ident = ident.tobytes()
        # Hintergrundbild (nur die Hauptansicht im Design Frutiger Aero): ui._redraw_main setzt es unmittelbar vor render() und
        # danach wieder auf None - Kacheln, Projektbilder, Vorschauen und Tests zeichnen also nie damit. PIL-Bild oder None.
        self.backdrop = None
        self.backdrop_uv = None  # (u0, v0, du, dv) Ausschnitt statt 'cover' (Aero-Milchglas, 0.141.0: Bild ueber die ganze Flaeche)
        self._bd = None          # (Bild, Groesse, Textur) des zuletzt gezeigten Hintergrunds - die Textur bleibt, bis ein anderes kommt
        self._bd_prog = None     # (Programm, Puffer, VAO) - erst beim ersten Hintergrund angelegt
        self._bd_bad = None      # Bild, mit dem es schon einmal scheiterte: nicht je Bild neu versuchen
        self._bd_warned = False

    # ------------------------------------------------------------ Puffer
    def _ensure_fbo(self, w, h):
        if self._size == (w, h):
            return
        c, k = self.ctx, w * h <= KLEIN_PX
        e = self._fbos.get(k)
        if e is None or e[0] != (w, h):
            for f in (e or ())[1:]:
                drop_fbo(f)
            # 8-fache Kantenglaettung; ab 3 Mio. Bildpunkten (4K) 4-fach - kaum zu sehen, aber deutlich weniger Arbeit fuer aeltere Grafikkarten
            e = self._fbos[k] = ((w, h), c.simple_framebuffer((w, h), samples=8 if w * h <= 3000000 else 4), c.simple_framebuffer((w, h)))
        self._size, self.fbo_ms, self.fbo = e

    def _evict(self, d):
        """Hoechstens 3000 Puffer, bei mehr Teilen im Bild dreimal so viele wie Teile (0.191.0; vorher fest: ab 3001 verschiedenen Teilen
        entstanden in jedem Bild alle neu). Was niemand mehr zeigt, gibt trim kurz darauf ohnehin frei"""
        limit = max(3000, 3 * self._viele)
        while len(d) > limit:
            k = next(iter(d))
            e = d.pop(k)
            if e and len(e) > 2:
                for r in (e[1], e[2]):
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass

    def _draw_raw(self, alpha):
        """Roh-Netze (numpy, Weltkoordinaten) zeichnen - z. B. das gerade verformte Objekt im Deformer-Modus. Der Puffer wird nur
        neu gefuellt, wenn sich der Schluessel aendert."""
        names = set()
        for i, rm in enumerate(self.raw):
            name = rm.get('name', i)
            names.add(name)
            if rm.get('draw') is not None:               # zeichnet sich selbst (seit 0.152.0, Add-on Colorierer: eigene Puffer)
                rm['draw'](self, alpha)
                continue
            e = self._raw.get(name)
            if e is None or e[0] != rm['key']:
                data = rm.get('data')
                if data is not None:                     # schon gepackt (Rust)
                    data = np.ascontiguousarray(data, dtype='f4').reshape(-1)
                    T = len(data) // 27
                else:
                    P = np.asarray(rm['P'], dtype='f4')
                    T = len(P)
                    if T:
                        Nc = rm.get('N') if self.smooth else None
                        if Nc is None and self.smooth:
                            Nc = smooth_normals(P)
                        data = np.empty((T, 3, 9), dtype='f4')
                        data[:, :, 0:3] = P
                        if Nc is not None:
                            data[:, :, 3:6] = Nc
                        else:
                            n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
                            ln = np.linalg.norm(n, axis=1)
                            keep = ln > 1e-12
                            n[keep] /= ln[keep, None]
                            data[:, :, 3:6] = n[:, None, :]
                        C = np.asarray(rm['C'], dtype='f4')
                        data[:, :, 6:9] = C[:, None, :] if C.ndim == 2 else C
                        data = data.reshape(-1)
                if T == 0:
                    if e is not None:
                        for r in e[1:3]:
                            try:
                                r.release()
                            except Exception:   # noqa
                                pass
                    self._raw.pop(name, None)
                    continue
                nb = int(data.nbytes)
                if e is not None and e[1].size >= nb:
                    # Puffer und Zuordnung behalten, nur den Inhalt tauschen (neuer Speicher: kein Warten auf die Grafikkarte)
                    vbo, vao = e[1], e[2]
                    vbo.orphan()
                    vbo.write(data)
                else:
                    if e is not None:
                        for r in e[1:3]:
                            try:
                                r.release()
                            except Exception:   # noqa
                                pass
                    vbo = self.ctx.buffer(reserve=nb + nb // 4 + 108, dynamic=True)      # etwas Luft: das Netz waechst beim Ziehen
                    vbo.write(data)
                    vao = self.ctx.vertex_array(self.p_tri, [(vbo, '3f 3f 3f', 'in_pos', 'in_nrm', 'in_col')])
                e = (rm['key'], vbo, vao, T * 3)
                self._raw[name] = e
            pt = self.p_tri
            pt['model'].write(self._ident)
            self._look()
            pt['sel'].value = 1.0 if rm.get('sel') else 0.0
            pt['alpha'].value = alpha
            pt['is_hole'].value = 0.0
            e[2].render(moderngl.TRIANGLES, vertices=e[3])
        for name in [k for k in self._raw if k not in names]:
            e = self._raw.pop(name)
            for r in e[1:3]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass

    def set_smooth(self, on):
        """Glatte/flache Schattierung umschalten: alle Geometrie-Puffer neu aufbauen (Normalen-Cache bleibt erhalten)."""
        on = bool(on)
        if on == self.smooth:
            return
        self.smooth = on
        for d in (self._geo, self._raw):
            for e in list(d.values()):
                for r in e[1:3]:
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass
            d.clear()
        self._mask_sweep()

    def trim(self, keep=(), frames=1, teile=None):
        """Puffer und Felder aller Netze freigeben, die in den letzten `frames` Bildern nicht gezeichnet wurden und nicht in keep
        (Menge von id(base)) stehen - alte Fassungen (Verlauf, Rueckgaengig), geloeschte Objekte. Bis 0.130.1 blieben sie, bis 400
        bis 3000 andere Netze dazukamen: gemessen je Netz mit 300 000 Dreiecken rund 100 MB Arbeitsspeicher und Grafikspeicher,
        der nie frei wurde (auch nicht beim Leeren des Verlaufs). teile: so viele zeigt die Ansicht. -> Menge der behaltenen id(base)"""
        live = set(keep) | {k for k, f in self._seen.items() if f > self._frame - frames}
        for d in (self._geo, self._edges, self._wires):
            for k in [k for k in d if k[0] not in live]:
                e = d.pop(k)
                if e and len(e) > 2:
                    for r in (e[1], e[2]):
                        try:
                            r.release()
                        except Exception:   # noqa
                            pass
        for k in [k for k in self._tri_src if k[0] not in live]:
            del self._tri_src[k]
        nrm = self.__dict__.get('_nrm')
        for k in [k for k in (nrm or {}) if k not in live]:
            del nrm[k]
        for k in [k for k in self._seen if k not in live]:
            del self._seen[k]
        self._viele = 0
        if frames:
            self.stapel.trim(teile)
            self._itex_weg([k for k, t in self._itex.items() if t[5] <= self._frame - frames])
        self._mask_sweep()
        return live

    def _itex_weg(self, namen):
        """Texturen dieser Bild-Ebenen freigeben"""
        for k in namen:
            e = self._itex.pop(k)
            for r in e[1:2] + e[3:5]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass

    def _mask_sweep(self):
        """Schatten-Masken (top_mask) zu freigegebenen Netz-Puffern loeschen. Ein Vertex-Array haelt nach den OpenGL-Regeln die
        Daten seines Puffers fest, auch wenn der Puffer selbst freigegeben ist - bis 0.130.1 blieben so bis zu 200 alte Netze im
        Grafiktreiber (gemessen rund 30 MB je Schritt mit einem neuen Netz von 150 000 Dreiecken, bei eingeschaltetem Schatten)."""
        alive = {id(e[2]): e[2] for e in self._geo.values() if e and len(e) > 2}
        for k in [k for k, v in self._mask_vaos.items() if alive.get(k) is not v[0]]:
            try:
                self._mask_vaos.pop(k)[1].release()
            except Exception:   # noqa
                pass

    def forget(self, base):
        """GPU-Daten eines nicht mehr benutzten Netzes freigeben (z. B. alter Stand beim Biegen/Anschmiegen von Text)."""
        for d in (self._geo, self._edges, self._wires):
            for k in [k for k, e in d.items() if e is not None and e[0] is base]:
                e = d.pop(k)
                for r in (e[1], e[2]):
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass
        for k in [k for k, e in self._tri_src.items() if e[0] is base]:
            self._tri_src.pop(k)
        self._mask_sweep()

    def held(self):
        """Alle id(base), zu denen der Renderer gerade Puffer oder Felder haelt (Netz, Kanten, Draht, Quelle, Normalen, Ziehen,
        gesehen). Fuer Zwischenbilder (Aero-Kacheln, 0.140.0): vorher merken, danach trim(held, frames=0) - das gibt genau das wieder
        frei, was fuer das Zwischenbild dazukam; alles, was die Ansicht vorher hielt, bleibt."""
        s = {k[0] for d in (self._geo, self._edges, self._wires, self._tri_src) for k in d}
        s.update(self.__dict__.get('_nrm') or ())
        s.update(self._seen)
        return s

    # ------------------------------------------------------------ Geometrie
    @staticmethod
    def _face_cols(base, n):
        """Farben eines Netzes -> (Nummer je Dreieck (n,), Farben) oder None: alle in der Objektfarbe"""
        from . import npmesh
        fc = npmesh.face_colors(base)
        return fc if fc is not None and len(fc[0]) == n else None

    def _tri_source(self, o):
        base = o.base_polys()
        key = (id(base), o.color)
        e = self._tri_src.get(key)
        if e is not None and e[0] is base:
            return e
        memo = {}

        def rgb(c):
            v = memo.get(c)
            if v is None:
                v = memo[c] = _rgb(c or o.color)
            return v
        P, C = [], []
        for verts, col in base:
            cc = rgb(col)
            a = verts[0]
            for i in range(1, len(verts) - 1):
                P.append((a, verts[i], verts[i + 1]))
                C.append(cc)
        e = (base, np.asarray(P, dtype='f8').reshape(-1, 3, 3), np.asarray(C, dtype='f4').reshape(-1, 3))
        if len(self._tri_src) > 400:
            self._tri_src.pop(next(iter(self._tri_src)))
        self._tri_src[key] = e
        return e

    def _unit_normals(self, base, P, sz, o=None):
        """Glatte Ecknormalen eines Netzes, abgelegt in Einheitskoordinaten - je Netz (base) einmal berechnet (Knickwinkel in mm bei
        der ersten Groesse), fuer jede weitere Groesse nur umgerechnet. Parametrisch importierte Netze bringen die exakten Normalen
        ihrer erkannten Flaechen mit (gebogene Flaechen glatt, Kanten scharf) - die gelten auch bei flacher Schattierung."""
        rc_ = getattr(o, 'recon', None) if o is not None else None
        if rc_ is not None and rc_.get('N') is not None and len(rc_['N']) == len(P):
            return rc_['N']
        if not self.smooth:
            return None                                  # flach schattieren (Standard)
        c = self.__dict__.setdefault('_nrm', {})
        e = c.get(id(base))
        if e is not None and e[0] is base and len(e[1]) == len(P):
            return e[1]
        s = np.abs(np.asarray(sz, dtype=np.float64))
        s = np.where(s > 1e-9, s, 1.0)
        N = smooth_normals(np.asarray(P, dtype=np.float64) * s)
        if N is None:
            return None
        N = N * s
        N /= np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-30)
        if len(c) > 600:
            c.pop(next(iter(c)))
        c[id(base)] = (base, N.astype('f4'))
        return c[id(base)][1]

    def _geometry_np(self, o, base, sz):
        """Grosse Netze (0.191.0): EIN Puffer je Netz, in Einheitskoordinaten, so wie das Feld im Speicher liegt. Groesse, Drehung,
        Spiegeln und Farbe kommen erst beim Zeichnen dazu (Modellmatrix, Farbwert), die Flaechennormale rechnet die Grafikkarte. Umfaerben
        und Strecken laden darum nichts mehr hoch, Duplikate teilen sich den Puffer, und er braucht ein Drittel des Platzes (36 statt 108
        Byte je Dreieck). Bis 0.190.1 lag je Groesse und Farbe ein eigener Puffer da; zwei Duplikate verdraengten sich in jedem Bild."""
        from . import npmesh
        key = (id(base), 'np')
        e = self._geo.get(key)
        if e is not None and e[0] is base:
            return e
        A = npmesh.tri_array(base)
        T = len(A)
        if T == 0:
            return None
        NU, fc = self._unit_normals(base, A, sz, o), self._face_cols(base, T)
        teile = [(A, ('p', 'f4', 3), '3f', 'in_pos')]
        if NU is not None:                                          # glatte Schattierung, parametrischer Import
            teile.append((np.pad(np.asarray(NU, dtype='f4'), ((0, 0), (0, 0), (0, 1))), ('n', 'f2', 4), '3f2 2x', 'in_nrm'))
        if fc is not None:                                          # eigene Farbe je Flaeche; Deckkraft 0 = Objektfarbe
            pal = np.asarray([(*R._hex(c), 255) if c else (0, 0, 0, 0) for c in fc[1]], dtype='u1')
            teile.append((pal[fc[0]][:, None], ('c', 'u1', 4), '4f1', 'in_col'))
        D = A
        if len(teile) > 1:
            D = np.empty((T, 3), dtype=[t[1] for t in teile])
            for t in teile:
                D[t[1][0]] = t[0]
        vbo = self.ctx.buffer(np.ascontiguousarray(D))
        vao = self.ctx.vertex_array(self.p_tri, [(vbo, ' '.join(t[2] for t in teile), *(t[3] for t in teile))])
        e = self._geo[key] = (base, vao, vbo, T * 3, (1.0, 1.0, 1.0), float(NU is None), float(fc is None))
        return e

    def _geometry(self, o):
        base = o.base_polys()
        self._seen[id(base)] = self._frame
        sz = tuple(o.size[i] * o.flip[i] for i in range(3))
        if len(base) > GEO_NP_MIN:
            return self._geometry_np(o, base, sz)
        key = (id(base), o.color, sz)
        e = self._geo.get(key)
        if e is not None and e[0] is base:
            return e
        data = self.flaechen_feld(o, base, sz)
        if data is None:
            return None
        vbo = self.ctx.buffer(data.tobytes())
        vao = self.ctx.vertex_array(self.p_tri, [(vbo, '3f 3f 3f', 'in_pos', 'in_nrm', 'in_col')])
        e = (base, vao, vbo, len(data) * 3)
        self._geo[key] = e
        self._evict(self._geo)
        return e

    def flaechen_feld(self, o, base, sz):
        """Kleines Netz als Dreiecke (T, 3, 9) in seiner Groesse, nicht gedreht: Ort, Normale, Farbe; None: leer"""
        _, P, C = self._tri_source(o)
        if len(P) == 0:
            return None
        NU = self._unit_normals(base, P, sz, o)
        P = P * np.asarray(sz)
        Nn = _scaled_normals(NU, sz) if NU is not None else None
        if sz[0] * sz[1] * sz[2] < 0:
            P = P[:, [0, 2, 1], :]
            Nn = Nn[:, [0, 2, 1], :] if Nn is not None else None
        T = len(P)
        data = np.empty((T, 3, 9), dtype='f4')
        data[:, :, 0:3] = P
        if Nn is not None:
            data[:, :, 3:6] = Nn
        else:
            n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            ln = np.linalg.norm(n, axis=1)
            keep = ln > 1e-12
            n[keep] /= ln[keep, None]
            data[:, :, 3:6] = n[:, None, :]
        data[:, :, 6:9] = C[:, None, :]
        return data

    def vorbereiten(self, o):
        """Puffer fuer Flaechen und Kanten eines Teils schon vor dem naechsten Bild anlegen (App._union_weiter)"""
        if self.stapel.plaene:
            self.stapel.vorbereiten(o)
            return
        self._geometry(o)
        if self.draw_edges:
            self._edge_geo(o)

    def _wire_geo(self, o):
        base = o.base_polys()
        self._seen[id(base)] = self._frame
        if o.kind in ('mesh', 'group') and len(base) > 200000:
            return None                    # Drahtgitter bei mehreren Hunderttausend Flaechen nicht sinnvoll
        sz = tuple(o.size[i] * o.flip[i] for i in range(3))
        key = (id(base), o.color, sz, o.hole)
        e = self._wires.get(key)
        if e is not None and e[0] is base:
            return e
        seg, cols = [], []
        for verts, col in base:
            cc = _rgb(R.HOLE_COL if o.hole else (col or o.color))
            k = len(verts)
            for i in range(k):
                seg.append(verts[i])
                seg.append(verts[(i + 1) % k])
                cols.append(cc)
                cols.append(cc)
        if not seg:
            return None
        arr = np.empty((len(seg), 6), dtype='f4')
        arr[:, :3] = np.asarray(seg, dtype='f8') * np.asarray(sz)
        arr[:, 3:] = np.asarray(cols, dtype='f4')
        vbo = self.ctx.buffer(arr.tobytes())
        vao = self.ctx.vertex_array(self.p_flat, [(vbo, '3f 3f', 'in_pos', 'in_col')])
        e = (base, vao, vbo, len(arr))
        self._wires[key] = e
        self._evict(self._wires)
        return e

    def _gleiche_linien(self, base, sz):
        """Nur umgefaerbt? Dann sind die Linien schon da: Punkte (2m, 3) oder None"""
        for k, e in self._edges.items():
            if e is not None and e[0] is base and k[1] == sz:
                return np.frombuffer(e[2].read(), dtype='f4').reshape(-1, 6)[:, :3]
        return None

    @staticmethod
    def _kanten_suchen(o, base, sz):
        """Scharfe Kanten eines Netzes -> Linienpunkte (2m, 3). Netze mit offenen Raendern (T-Stoesse) oder Vielecken mit Buchten sucht
        scene.feature_edges ab, alles andere fastedges (seit 0.191.0 auch Teile bis 6000 Flaechen: 1 statt 20 bis 100 ms)"""
        from . import fastedges, npmesh
        klein = len(base) <= EDGE_SLOW_MAX
        if not klein or npmesh.faecherbar(base):
            r = fastedges.feature_edges(npmesh.tri_array(base), max_edges=EDGE_MAX_LINES, size=sz, dicht=klein)
            if r is not None or not klein:
                return _linien(r)
        tmp = o.clone()
        tmp.pos = [0.0, 0.0, 0.0]
        tmp.rot = [0.0, 0.0, 0.0]
        tmp.touch()
        return np.asarray([p for e in tmp.feature_edges() for p in e[:2]], dtype='f4').reshape(-1, 3)

    def _edge_geo(self, o):
        """Dezente Umrisslinien eines Objekts (scharfe Kanten). Die Linienfarbe richtet sich nach der Flaeche: auf dunklen
        Farben hell, sonst dunkel - ein schwarzes Teil bleibt so auch unausgewaehlt lesbar."""
        base = o.base_polys()
        self._seen[id(base)] = self._frame
        if len(base) > EDGE_MAX_TRIS or (o.params or {}).get('no_edges'):
            return None                    # Kantenlinien bei Millionen Dreiecken nutzlos und sehr langsam
        sz = tuple(o.size[i] * o.flip[i] for i in range(3))
        key = (id(base), sz, o.color, R.EDGE)
        if key in self._edges:
            e = self._edges[key]
            if e is None or e[0] is base:
                return e
        if self.interacting:
            return None            # waehrend des Ziehens keine neue (teure) Kantensuche
        arr, e = self.kanten_feld(o, base, sz), None
        if arr is not None:
            vbo = self.ctx.buffer(arr.tobytes())
            vao = self.ctx.vertex_array(self.p_flat, [(vbo, '3f 3f', 'in_pos', 'in_col')])
            e = (base, vao, vbo, len(arr))
        self._edges[key] = e
        self._evict(self._edges)
        return e

    def kanten_feld(self, o, base, sz, linien=None):
        """Kantenlinien eines Netzes in seiner Groesse, nicht gedreht: Punkte (2m, 6) mit Ort und Farbe oder None. linien: Punkte
        (2m, 3), wenn sie schon bekannt sind (nur umgefaerbt)"""
        from . import fastedges, npmesh
        nb = len(base)
        if (o.params or {}).get('no_edges'):
            return None
        ecol = _rgb(R.EDGE)
        P = lum = None                     # Linienpunkte (2m, 3), Helligkeit der dunkelsten und hellsten Flaeche daneben
        fc = self._face_cols(base, len(npmesh.tri_array(base))) if nb > EDGE_SLOW_MAX else None
        if fc is not None and len(fc[1]) > 1:
            # grosses Netz mit eigenen Farben: je Kante aus den angrenzenden Flaechen, auch an Farbgrenzen eine Linie
            C = np.asarray([_rgb(c or o.color) for c in fc[1]], dtype='f4')[fc[0]]
            r = fastedges.feature_edges(npmesh.tri_array(base), C, max_edges=EDGE_MAX_LINES, size=sz)
            if r is not None:
                P, lum = _linien(r), np.repeat(np.asarray(r[2:]), 2, axis=1)
        else:                                               # eine Linienfarbe fuer das ganze Teil
            teil = getattr(o, 'kanten', None)               # vereinigte Teile (App._union_display): Kanten haengen nicht von der Auswahl ab
            P = linien if linien is not None else teil.get('fe') if teil is not None else self._gleiche_linien(base, sz)
            if P is None:
                P = self._kanten_suchen(o, base, sz)
                if teil is not None:
                    teil['fe'] = P
            try:
                farben = fc[1] if fc is not None else [None] if nb > EDGE_SLOW_MAX else {c for _v, c in base}
                lum = [float(fastedges.luminance(_rgb(c or o.color))) for c in farben]
                lum = np.asarray([[min(lum)], [max(lum)]])
            except Exception:   # noqa
                lum = np.asarray([[0.5], [0.5]])
        arr = None
        if P is not None and len(P):
            arr = np.empty((len(P), 6), dtype='f4')
            arr[:, :3], arr[:, 3:] = P, fastedges.edge_colors(lum[0], lum[1], ecol)
        return arr

    # ------------------------------------------------------------ Kamera
    @staticmethod
    def _vp(cam):
        w, h = cam.w, cam.h
        V = np.eye(4)
        V[0, :3], V[1, :3], V[2, :3] = cam.r, cam.u, cam.f
        V[0, 3] = -np.dot(cam.r, cam.eye)
        V[1, 3] = -np.dot(cam.u, cam.eye)
        V[2, 3] = -np.dot(cam.f, cam.eye)
        P = np.zeros((4, 4))
        if cam.ortho:
            P[0, 0] = cam.ok / (w / 2.0)
            P[1, 1] = cam.ok / (h / 2.0)
            P[2, 2] = 1.0 / FAR
            P[3, 3] = 1.0
        else:
            P[0, 0] = cam.k / (w / 2.0)
            P[1, 1] = cam.k / (h / 2.0)
            P[2, 2] = (FAR + NEAR) / (FAR - NEAR)
            P[2, 3] = -2.0 * FAR * NEAR / (FAR - NEAR)
            P[3, 2] = 1.0
        return (P @ V).T.astype('f4').tobytes()

    def _grid_geo(self, plane, step, minor):
        key = (tuple(plane) if isinstance(plane, (list, tuple)) else plane, step, minor, R.PLANE_FILL, R.GRID_MINOR)
        if self._grid and self._grid[0] == key:
            return self._grid
        w, d = R.Renderer.plane_wd(plane)
        hx, hy = w / 2.0, d / 2.0
        cols = {'minor': _rgb(R.GRID_MINOR), 'major': _rgb(R.GRID_MAJOR), 'axx': (168 / 255., 72 / 255., 63 / 255.),
                'axy': (63 / 255., 154 / 255., 88 / 255.), 'border': _rgb(R.HONEY)}
        pf = _rgb(R.PLANE_FILL)
        quad = [(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0)]
        qa = np.asarray([list(p) + list(pf) for p in quad], dtype='f4')
        lines = []
        for p0, p1, kind in R.Renderer.grid_lines(plane, step, minor):
            c = cols[kind]
            lines.append(list(p0) + list(c))
            lines.append(list(p1) + list(c))
        la = np.asarray(lines, dtype='f4')
        if self._grid:
            for r in self._grid[1:5]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass
        qv = self.ctx.buffer(qa.tobytes())
        qvao = self.ctx.vertex_array(self.p_flat, [(qv, '3f 3f', 'in_pos', 'in_col')])
        lv = self.ctx.buffer(la.tobytes())
        lvao = self.ctx.vertex_array(self.p_flat, [(lv, '3f 3f', 'in_pos', 'in_col')])
        self._grid = (key, qv, qvao, lv, lvao, len(qa), len(la))
        return self._grid

    # ------------------------------------------------------------ Zeichnen
    def render(self, cam, objs, sel_ids, plane=200, step=10, grid=True, gizmo=True, bg=None, raw=False):
        """-> PIL-Bild; mit raw=True stattdessen ('raw', Breite, Hoehe, RGBA-Bytes von unten nach oben) fuer present.Presenter;
        raw = direct.Direct: das Bild liegt danach in dessen Speicher."""
        ctx = self.ctx
        self._frame += 1
        self._viele = max(self._viele, len(objs))
        W, H = cam.w, cam.h
        self._ensure_fbo(W, H)
        self.fbo_ms.use()
        ctx.viewport = (0, 0, W, H)
        b = _rgb(bg or R.BG)
        ctx.clear(b[0], b[1], b[2], 1.0, depth=1.0)
        vp = self._vp(cam)
        for p in (self.p_tri, self.p_flat):
            p['vp'].write(vp)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        if self.backdrop is not None:
            self._draw_backdrop(W, H, b)               # Aero: Bild hinter allem, vor der Platte (ohne Tiefe, ohne Mischen)
        self.p_flat['model'].write(self._ident)
        self.p_flat['bias'].value = 0.0
        self.p_flat['sel'].value = 0.0
        self.p_flat['alpha'].value = 1.0
        if grid and plane:
            minor = (not self.auto_hide_minor) or R.Renderer.minor_visible(cam, step)
            g = self._grid_geo(plane, step, minor)
            g[2].render(moderngl.TRIANGLES, vertices=g[5])
            g[4].render(moderngl.LINES, vertices=g[6])
        if self.wire:
            pf = self.p_flat
            ctx.disable(moderngl.DEPTH_TEST)
            for o in objs:
                e = self._wire_geo(o)
                if e is None:
                    continue
                pf['model'].write(self._model(o))
                pf['sel'].value = 1.0 if o.id in sel_ids else 0.0
                e[1].render(moderngl.LINES, vertices=e[3])
            pf['sel'].value = 0.0
            self._draw_overlay(W, H)
            return self._finish(cam, W, H, gizmo, raw)
        ctx.enable(moderngl.DEPTH_TEST)
        if self.xray or self.vmode == 3:
            ctx.disable(moderngl.CULL_FACE)           # Rueckseiten sichtbar (Roentgen / Rueckseiten pruefen)
        else:
            ctx.enable(moderngl.CULL_FACE)
        ctx.front_face = 'ccw'
        decals_late = not self.xray               # Decals nach den Objekten: Teile unter der Platte werden vom Boden/Schatten ueberdeckt
        if not decals_late:
            self._draw_decals(cam)
        pt = self.p_tri
        pt['vmode'].value = float(self.vmode)
        pt['light'].value = tuple(cam.light)
        pt['eye'].value = tuple(cam.eye)
        pt['hole_col'].value = _rgb(R.HOLE_COL)
        solids = [o for o in objs if not o.hole]
        holes = [o for o in objs if o.hole]
        self.interacting = bool(getattr(self, 'interacting', False))
        edge_objs = []
        if self.xray and solids:
            ctx.enable(moderngl.BLEND)                 # Roentgen: durchsichtig, ohne Tiefe -> Inneres sichtbar
            ctx.depth_mask = False
            ctx.disable(moderngl.DEPTH_TEST)
        images = []
        plan = None if self.xray else self.stapel.plan(solids, sel_ids, bool(self.draw_edges), self.interacting)      # viele kleine Teile
        if plan is not None:
            edge_objs = plan.kanten
        for o in solids if plan is None else plan.flaechen:
            if type(o) is tuple:
                self._draw_stapel(*o)
                continue
            if plan is None:
                edge_objs.append(o)
            if o.kind == 'image':                      # Bild-Ebene: statt des Quaders das Bild (unten, nach den Koerpern)
                images.append(o)
                continue
            self._draw_obj(o, o.id in sel_ids, 0.30 if self.xray else 1.0, 0.0)
        self._draw_raw(0.30 if self.xray else 1.0)
        if self.xray and solids:
            ctx.disable(moderngl.BLEND)
            ctx.depth_mask = True
            ctx.enable(moderngl.DEPTH_TEST)
        if images:
            self._draw_images(cam, images)
        pt['vmode'].value = 0.0
        if holes:
            holes.sort(key=lambda q: bool(getattr(q, 'ghost', False)))      # Hervorhebungen zuletzt
            opaque = self.hole_alpha >= 255 and not any(getattr(q, 'ghost', False) for q in holes)
            if not opaque:
                ctx.enable(moderngl.BLEND)
                ctx.depth_mask = False
            ghost_on = False
            for o in holes:
                gh = getattr(o, 'ghost', False)
                if gh != ghost_on:
                    pt['hole_col'].value = _rgb(R.GHOST_COL if gh else R.HOLE_COL)
                    ghost_on = gh
                    if gh:
                        ctx.enable(moderngl.BLEND)
                        ctx.depth_mask = False
                        ctx.disable(moderngl.DEPTH_TEST)      # Hervorhebung auch im Inneren zusammengefuegter Objekte sichtbar
                self._draw_obj(o, o.id in sel_ids, (R.GHOST_ALPHA if gh else self.hole_alpha) / 255.0, 1.0)
            pt['hole_col'].value = _rgb(R.HOLE_COL)
            ctx.enable(moderngl.DEPTH_TEST)
            ctx.depth_mask = True
            ctx.disable(moderngl.BLEND)
        if grid and plane and not self.xray and any(o.aabb()[0][2] < -0.01 for o in objs):
            self._draw_floor_overlay(cam, plane, step)
        if decals_late:
            self._draw_decals(cam)
        if self.draw_edges:
            ctx.disable(moderngl.CULL_FACE)
            if self.xray:
                ctx.disable(moderngl.DEPTH_TEST)       # alle Kanten, auch verdeckte
            pf = self.p_flat
            pf['bias'].value = 2.5e-5 if not cam.ortho else 1e-4
            for o in edge_objs:
                if type(o) is tuple:
                    pf['model'].write(self._verschoben(o[3]))
                    self.stapel.kanten.vao.render(moderngl.LINES, vertices=o[1], first=o[0])
                    continue
                e = self._edge_geo(o)
                if e is None:
                    continue
                pf['model'].write(self._model(o))
                e[1].render(moderngl.LINES, vertices=e[3])
        self._draw_overlay(W, H)
        return self._finish(cam, W, H, gizmo, raw)

    def _draw_backdrop(self, W, H, bgc):
        """self.backdrop bildschirmfuellend zeichnen ('cover'). Die Textur wird EINMAL je Hintergrundbild hochgeladen (Mipmaps,
        linear gefiltert); danach kostet jedes Bild der Ansicht nur ein Dreieck - die CPU skaliert nie. Darf NIE eine Ausnahme
        nach aussen geben: ui._redraw_main schaltete sonst die Grafikkarte fuer die ganze Sitzung ab (0.139.2: 37 -> 14,5
        Bilder/s). Darum hier abgefangen, einmal gemeldet, und es geht ohne Hintergrund weiter (Flaeche in der Farbe von clear)."""
        img = self.backdrop
        if img is self._bd_bad or W < 1 or H < 1:
            return
        try:
            ctx = self.ctx
            if self._bd_prog is None:
                prog = ctx.program(vertex_shader=VS_BD, fragment_shader=FS_BD)
                vbo = ctx.buffer(np.asarray([-1.0, -1.0, 3.0, -1.0, -1.0, 3.0], dtype='f4').tobytes())
                vao = ctx.vertex_array(prog, [(vbo, '2f', 'in_pos')])
                self._bd_prog = (prog, vbo, vao)
                prog['tex'].value = 0
            prog, _vbo, vao = self._bd_prog
            e = self._bd
            if e is None or e[0] is not img or e[1] != img.size:        # neues Bild: alte Textur freigeben, neue einmal hochladen
                self._bd_free()
                self._bd = e = (img, img.size, self._bd_texture(img))
            tex = e[2]
            iw, ih = tex.size
            uv = self.backdrop_uv
            if uv is not None:                                          # Ausschnitt eines Bildes ueber die ganze Arbeitsflaeche
                prog['uvr'].value = tuple(float(v) for v in uv)
            else:
                s = max(W / float(iw), H / float(ih))                   # 'cover': die knappere Seite fuellt, die andere wird beschnitten
                du, dv = W / (s * iw), H / (s * ih)
                prog['uvr'].value = ((1.0 - du) * 0.5, (1.0 - dv) * 0.5, du, dv)
            prog['bgc'].value = tuple(bgc)
            tex.use(0)
            vao.render(moderngl.TRIANGLES)
        except Exception as ex:   # noqa - Hintergrund ist Zierde: nie das Zeichnen der Ansicht gefaehrden
            self._bd_bad = img
            self._bd_free(prog=True)
            if not self._bd_warned:
                self._bd_warned = True
                print('Hintergrundbild der Ansicht aus:', ex, file=sys.stderr)

    def _bd_texture(self, img):
        """Textur fuer das Hintergrundbild: RGB oder RGBA (Durchsichtiges ueber der Grundfarbe), Mipmaps + linear (kleine Fenster
        ohne Flimmern), am Rand nicht wiederholt. Ein Bild ueber GL_MAX_TEXTURE_SIZE wird vorher verkleinert (Seitenverhaeltnis
        bleibt, 'cover' rechnet mit der Groesse der Textur): moderngl wirft dort keine Ausnahme, es bliebe nur ein GL-Fehler und
        die Ansicht waere schwarz. Meldet die Grafikkarte beim Hochladen trotzdem einen Fehler (z. B. kein Speicher), folgt eine
        Ausnahme - _draw_backdrop zeigt dann die Grundfarbe."""
        if img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGBA' if 'A' in img.mode or img.mode == 'P' else 'RGB')
        ctx = self.ctx
        try:
            mx = int(ctx.info.get('GL_MAX_TEXTURE_SIZE') or 0)
        except Exception:   # noqa
            mx = 0
        if mx > 0 and max(img.size) > mx:
            f = float(mx) / max(img.size)
            img = img.resize((max(1, min(mx, int(round(img.width * f)))), max(1, min(mx, int(round(img.height * f))))),
                             Image.LANCZOS)
        for _i in range(8):                          # alte Fehlermeldungen abholen - was danach kommt, gehoert zu dieser Textur
            if ctx.error == 'GL_NO_ERROR':
                break
        tex = ctx.texture(img.size, len(img.mode), img.tobytes())
        try:
            err = ctx.error
            if err != 'GL_NO_ERROR':
                raise RuntimeError('Textur %d x %d: %s' % (img.width, img.height, err))
            tex.repeat_x = tex.repeat_y = False
            try:
                tex.build_mipmaps()
                tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                if ctx.error != 'GL_NO_ERROR':       # Mipmaps gescheitert: ohne (sonst waere die Textur unvollstaendig = schwarz)
                    tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            except Exception:   # noqa
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        except Exception:
            tex.release()
            raise
        return tex

    def _bd_free(self, prog=False):
        """Textur des Hintergrunds freigeben (mit prog=True auch Programm, Puffer und VAO)."""
        rel = []
        if self._bd is not None:
            rel.append(self._bd[2])
            self._bd = None
        if prog and self._bd_prog is not None:
            rel.extend(self._bd_prog[::-1])
            self._bd_prog = None
        for r in rel:
            try:
                r.release()
            except Exception:   # noqa
                pass

    def top_mask(self, o, x0, y1, w, h, ppm):
        """Draufsicht (senkrecht von oben) eines Objekts als Maske: PIL-Bild 'L' (w x h, 255 = bedeckt), Bildpunkt (0, 0) liegt
        bei Welt (x0, y1), ppm Bildpunkte je mm, Zeile 0 = groesstes y - wie die Masken in ui._sil_mask. Die Grafikkarte
        zeichnet dafuer die ohnehin geladenen Dreiecke des Objekts: beim Drehen gerundeter Teile (Zehntausende Dreiecke) ein
        bis zwei Millisekunden statt 40 und mehr fuer das Zeichnen jedes Dreiecks mit PIL (gemessen 0.109.1). -> Bild oder None."""
        if w * h > MASK_MAX_PX or w < 1 or h < 1:
            return None
        g = self._geometry(o)
        if g is None:
            return None
        ctx = self.ctx
        vbo = g[2]
        e = self._mask_vaos.get(id(vbo))
        if e is None or e[0] is not vbo:
            x = vbo.size // g[3] - 12                                # was je Ecke noch dahinter liegt (Normale, Farbe)
            e = (vbo, ctx.vertex_array(self.p_mask, [(vbo, '3f %dx' % x if x else '3f', 'in_pos')]))
            for k in [k for k, v in self._mask_vaos.items() if v[0] is vbo or len(self._mask_vaos) > 200]:
                try:
                    self._mask_vaos.pop(k)[1].release()
                except Exception:   # noqa
                    pass
            self._mask_vaos[id(vbo)] = e
        mf = self._mask_fbo
        if mf is None or mf[0][0] < w or mf[0][1] < h:
            if mf is not None:
                for r in (mf[1], mf[2]):
                    r.release()
            W2, H2 = max(w, 256, (mf[0][0] if mf else 0)), max(h, 256, (mf[0][1] if mf else 0))
            rb = ctx.renderbuffer((W2, H2), components=1)
            mf = self._mask_fbo = ((W2, H2), ctx.framebuffer(color_attachments=[rb]), rb)
        fbo = mf[1]
        fbo.use()
        ctx.viewport = (0, 0, w, h)
        fbo.clear(0.0, 0.0, 0.0, 0.0, viewport=(0, 0, w, h))
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        pm = self.p_mask
        pm['model'].write(self._model_scaled(o, g[4]) if len(g) > 4 else self._model(o))
        pm['box'].value = (float(x0), float(y1), 2.0 * ppm / w, 2.0 * ppm / h)
        e[1].render(moderngl.TRIANGLES, vertices=g[3])
        # dazu die Raender als Linien: so werden auch die Bildpunkte bedeckt, die eine Kante nur streifen - wie beim Fuellen mit
        # PIL (sonst fielen duenne Teile wie Schriftzuege oder Ringe um einen halben Bildpunkt je Seite schmaler aus)
        ctx.wireframe = True
        try:
            e[1].render(moderngl.TRIANGLES, vertices=g[3])
        finally:
            ctx.wireframe = False
        data = fbo.read(viewport=(0, 0, w, h), components=1, alignment=1)
        ctx.enable(moderngl.DEPTH_TEST)
        return Image.frombytes('L', (w, h), data, 'raw', 'L', 0, -1)

    def _draw_overlay(self, W, H):
        """self.overlay (Bildpunkt-Dreiecke mit Farbe und Deckkraft) ueber das fertige Bild legen."""
        ov = self.overlay
        if ov is None or not len(ov[0]):
            return
        ctx = self.ctx
        T, C = ov
        data = np.empty((len(T), 3, 6), dtype='f4')
        data[:, :, 0:2] = T
        data[:, :, 2:6] = np.asarray(C, dtype='f4')[:, None, :]
        vbo = ctx.buffer(data.tobytes())
        vao = ctx.vertex_array(self.p_ov, [(vbo, '2f 4f', 'in_pos', 'in_col')])
        try:
            self.p_ov['scr'].value = (float(W), float(H))
            ctx.disable(moderngl.DEPTH_TEST)
            ctx.disable(moderngl.CULL_FACE)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            vao.render(moderngl.TRIANGLES)
        finally:
            ctx.disable(moderngl.BLEND)
            ctx.enable(moderngl.DEPTH_TEST)
            vao.release()
            vbo.release()

    def _img_geo(self, o):
        """Bild-Ebene -> (Textur, VAO): Textur je Bild (Mipmaps), zwei Rechtecke (Vorder-/Rueckseite des Quaders) in
        Weltkoordinaten je Lage. Zwischengespeichert je Objekt."""
        img = o.params.get('img')
        if not img:
            return None
        tkey = (len(img), img[:48], img[-48:])
        te = self._itex.get(id(o))
        if te is None or te[0] != tkey:
            if te is not None:
                for r in te[1:2] + te[3:5]:
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass
            try:
                from . import imgplane
                im = imgplane.pil_of(o)
            except Exception:   # noqa - kaputtes Bild: Ebene bleibt unsichtbar (Kanten zeigen sie)
                return None
            tex = self.ctx.texture(im.size, 4, im.tobytes())
            tex.repeat_x = tex.repeat_y = False
            try:
                tex.build_mipmaps()
                tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                tex.anisotropy = 8.0
            except Exception:   # noqa
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            te = [tkey, tex, None, None, None, self._frame]
            self._itex[id(o)] = te
            # alte (geloeschte) Ebenen freigeben, gezeigte nie (0.191.0; vorher war bei 24 Schluss: ab 25 Bildern lud jedes Bild alle neu)
            self._itex_weg([k for k, t in self._itex.items() if t[5] < self._frame - 1][:-4])
        te[5] = self._frame
        gkey = (tuple(o.pos), tuple(o.size), tuple(o.rot), tuple(o.flip))
        if te[2] != gkey:
            for r in te[3:5]:
                if r is not None:
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass
            R = np.asarray(o.rot_mat(), dtype=np.float64)
            s = np.array([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
            c = np.asarray(o.pos, dtype=np.float64)
            q = ((-0.5, 0.5, 0.0, 0.0), (0.5, 0.5, 1.0, 0.0), (0.5, -0.5, 1.0, 1.0), (-0.5, -0.5, 0.0, 1.0))   # Bildzeile 0 = oben
            V = []
            for z in (0.5, -0.5):
                pts = [(c + R @ (np.array([x, y, z]) * s), u, v) for x, y, u, v in q]
                for i in (0, 1, 2, 0, 2, 3):
                    p, u, v = pts[i]
                    V.append((p[0], p[1], p[2], u, v))
            vbo = self.ctx.buffer(np.asarray(V, dtype='f4').tobytes())
            vao = self.ctx.vertex_array(self.p_img, [(vbo, '3f 2f', 'in_pos', 'in_uv')])
            te[2:5] = [gkey, vbo, vao]
        return te[1], te[4]

    def _draw_images(self, cam, imgs):
        """Bild-Ebenen: das Bild auf beiden Seiten, mit Deckkraft (params 'opacity') und der Durchsichtigkeit des Bilds;
        ganz deckende schreiben die Tiefe und verdecken, was dahinter liegt."""
        ctx = self.ctx
        ctx.disable(moderngl.CULL_FACE)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.enable(moderngl.BLEND)
        pi = self.p_img
        pi['vp'].write(self._vp(cam))
        for o in imgs:
            e = self._img_geo(o)
            if e is None:
                continue
            a = float(o.params.get('opacity', 1.0)) * (0.3 if self.xray else 1.0)
            ctx.depth_mask = a >= 0.999
            e[0].use(0)
            pi['tex'].value = 0
            pi['alpha'].value = a
            e[1].render(moderngl.TRIANGLES)
        ctx.depth_mask = True
        ctx.disable(moderngl.BLEND)
        if not (self.xray or self.vmode == 3):
            ctx.enable(moderngl.CULL_FACE)

    def _decal_geo(self, d):
        """Textur + Rechteck fuer ein Decal (gecacht nach Schluessel; wird bei geaendertem Bild ersetzt)."""
        key = d['key']
        e = self._dtex.get(key)
        if e is not None and e[0] is d['img']:
            return e
        if e is not None:
            for r in e[1:4]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass
        img = d['img']
        w, h = img.size
        tex = self.ctx.texture((w, h), 4, img.tobytes())
        tex.repeat_x = tex.repeat_y = False
        try:                                   # Mipmaps + Anisotropie: duenne Linien bleiben auch schraeg/entfernt sauber
            tex.build_mipmaps()
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            tex.anisotropy = 8.0
        except Exception:   # noqa
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        x0, y0, x1, y1 = d['rect']
        z = d.get('z', 0.03)
        # Bildzeile 0 = oben (y1)  ->  v = 0
        v = np.asarray([(x0, y0, z, 0, 1), (x1, y0, z, 1, 1), (x1, y1, z, 1, 0),
                        (x0, y0, z, 0, 1), (x1, y1, z, 1, 0), (x0, y1, z, 0, 0)], dtype='f4')
        vbo = self.ctx.buffer(v.tobytes())
        vao = self.ctx.vertex_array(self.p_tex, [(vbo, '3f 2f', 'in_pos', 'in_uv')])
        e = (d['img'], tex, vbo, vao)
        self._dtex[key] = e
        while len(self._dtex) > 12:
            k0 = next(iter(self._dtex))
            old = self._dtex.pop(k0)
            for r in old[1:4]:
                try:
                    r.release()
                except Exception:   # noqa
                    pass
        return e

    def _draw_floor_overlay(self, cam, plane, step):
        """Durchsichtiger Boden wie bei Tinkercad: Teile unter der Platte scheinen gedaempft durch, das Raster liegt darueber
        (tiefengeprueft: Objekte ueber der Platte verdecken den Boden)."""
        ctx = self.ctx
        minor = (not self.auto_hide_minor) or R.Renderer.minor_visible(cam, step)
        g = self._grid_geo(plane, step, minor)
        pf = self.p_flat
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.enable(moderngl.BLEND)
        ctx.depth_mask = False
        pf['model'].write(self._ident)
        pf['sel'].value = 0.0
        pf['bias'].value = 0.0
        pf['alpha'].value = 0.35
        g[2].render(moderngl.TRIANGLES, vertices=g[5])
        pf['alpha'].value = 1.0
        ctx.disable(moderngl.BLEND)
        pf['bias'].value = 2e-5
        g[4].render(moderngl.LINES, vertices=g[6])
        pf['bias'].value = 0.0
        ctx.depth_mask = True
        if not (self.xray or self.vmode == 3):
            ctx.enable(moderngl.CULL_FACE)

    def _draw_decals(self, cam):
        """Durchsichtige Bilder auf der Platte (weicher Schatten, hellblauer Umriss) - tiefengeprueft: Objekte verdecken sie."""
        if not self.decals or cam.eye[2] < 0.05:
            return
        ctx = self.ctx
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.enable(moderngl.BLEND)
        ctx.depth_mask = False
        self.p_tex['vp'].write(self._vp(cam))
        for d in self.decals:
            e = self._decal_geo(d)
            e[1].use(0)
            self.p_tex['tex'].value = 0
            e[3].render(moderngl.TRIANGLES)
        for d in self.decals:                    # Linien (z.B. Rand des Umrisses): 1 Pixel breit, wie die Rasterlinien
            if d.get('lines'):
                self._draw_decal_lines(d)
        ctx.depth_mask = True
        ctx.disable(moderngl.BLEND)
        if not (self.xray or self.vmode == 3):
            ctx.enable(moderngl.CULL_FACE)

    def _draw_decal_lines(self, d):
        key = ('lines', d['key'])
        sig = (tuple(tuple(map(tuple, l)) for l in d['lines']), d.get('line_color'), d.get('z', 0.03))
        e = self._dtex.get(key)
        if e is None or e[0] != sig:
            if e is not None:
                for r in e[1:3]:
                    try:
                        r.release()
                    except Exception:   # noqa
                        pass
            z = d.get('z', 0.03) + 0.01
            col = d.get('line_color', (0.2, 0.6, 0.9))
            seg = []
            for loop in d['lines']:
                for i in range(len(loop)):
                    a, b = loop[i], loop[(i + 1) % len(loop)]
                    seg.append((a[0], a[1], z) + tuple(col))
                    seg.append((b[0], b[1], z) + tuple(col))
            arr = np.asarray(seg, dtype='f4')
            vbo = self.ctx.buffer(arr.tobytes())
            vao = self.ctx.vertex_array(self.p_flat, [(vbo, '3f 3f', 'in_pos', 'in_col')])
            e = (sig, vbo, vao, len(arr))
            self._dtex[key] = e
        pf = self.p_flat
        pf['model'].write(self._ident)
        pf['bias'].value = 0.0
        pf['sel'].value = 0.0
        self.ctx.line_width = 1.0
        e[2].render(moderngl.LINES, vertices=e[3])

    def _read_bgra(self, buf):
        """Bild in buf (H, W, 4) uint8 als BGRA, unterste Zeile zuerst - ohne Umrechnen und ohne neuen Speicher (0.190.0)"""
        import ctypes
        H, W = buf.shape[:2]
        self.fbo.use()
        if self._gl is None:
            self._gl = ctypes.WinDLL('opengl32')
            self._gl.glReadPixels.argtypes = [ctypes.c_int] * 4 + [ctypes.c_uint] * 2 + [ctypes.c_void_p]
        self._gl.glReadPixels(0, 0, W, H, 0x80E1, 0x1401, buf.ctypes.data)

    _gl = None

    def _finish(self, cam, W, H, gizmo, raw=False):
        ctx = self.ctx
        ctx.copy_framebuffer(self.fbo, self.fbo_ms)
        if raw and not gizmo:
            if getattr(raw, 'bgra', False):               # direct.Direct: die Grafikkarte schreibt geradewegs in seinen Speicher
                self._read_bgra(raw.buffer(W, H))
                return ('raw', W, H, raw)
            return ('raw', W, H, self.fbo.read(components=4))
        data = self.fbo.read(components=3)
        # die Grafikkarte liefert die Zeilen von unten nach oben: gleich beim Entpacken umdrehen (spart ein zweites Bild)
        img = Image.frombytes('RGB', (W, H), data, 'raw', 'RGB', 0, -1)
        if gizmo:
            d = ImageDraw.Draw(img)
            ox, oy = 52, H - 52
            for axis, col in (((1, 0, 0), (224, 88, 79)), ((0, 1, 0), (92, 194, 106)), ((0, 0, 1), (90, 155, 240))):
                dx = sum(axis[i] * cam.r[i] for i in range(3)) * 32
                dy = -sum(axis[i] * cam.u[i] for i in range(3)) * 32
                d.line((ox, oy, ox + dx, oy + dy), fill=col, width=2)
        return img

    def _model(self, o):
        key = (o.version, tuple(o.pos), tuple(o.rot))
        c = o._cache.get('glmodel')
        if c is not None and c[0] == key:
            return c[1]
        Rm = o.rot_mat()
        M = np.eye(4, dtype='f4')
        for i in range(3):
            for j in range(3):
                M[i, j] = Rm[i][j]
            M[i, 3] = o.pos[i]
        b = M.T.tobytes()
        o._cache['glmodel'] = (key, b)
        return b

    def _model_scaled(self, o, sz_geo):
        key = (sz_geo, *o.pos, *o.rot, *o.size, *o.flip)
        c = o._cache.get('glmodel_s')                            # (je Bild und Teil gefragt)
        if c is None or c[0] != key:
            c = o._cache['glmodel_s'] = key, self._model_neu(o, sz_geo)
        return c[1]

    @staticmethod
    def _model_neu(o, sz_geo):
        Rm = o.rot_mat()
        cur = [o.size[i] * o.flip[i] for i in range(3)]
        M = np.eye(4, dtype='f4')
        for i in range(3):
            r = cur[i] / sz_geo[i] if abs(sz_geo[i]) > 1e-12 else 1.0
            for j in range(3):
                M[i, j] = Rm[i][j] * (cur[j] / sz_geo[j] if abs(sz_geo[j]) > 1e-12 else 1.0)
            M[i, 3] = o.pos[i]
        return M.T.tobytes()

    def _verschoben(self, weg):
        """Modellmatrix, die nur verschiebt (None: gar nicht)"""
        if not weg:
            return self._ident
        M = np.eye(4, dtype='f4')
        M[3, :3] = weg
        return M.tobytes()

    def _draw_stapel(self, erste, anzahl, sel, weg):
        """Lauf im Sammelpuffer (hc.stapel): viele kleine Teile auf einmal"""
        pt = self.p_tri
        pt['model'].write(self._verschoben(weg))
        self._look()
        pt['sel'].value = 1.0 if sel else 0.0
        pt['alpha'].value = 1.0
        pt['is_hole'].value = 0.0
        self.stapel.flaechen.vao.render(moderngl.TRIANGLES, vertices=anzahl, first=erste)

    def _look(self, eben=0.0, farbe=(0.0, 0.0, 0.0, 0.0), nskal=(1.0, 1.0, 1.0)):
        """Woher das Dreiecksprogramm Normale und Farbe nimmt (nur setzen, wenn es sich aendert)"""
        if self._art != (eben, farbe, nskal):
            self._art = (eben, farbe, nskal)
            for k, v in zip(('eben', 'farbe', 'nskal'), self._art):
                self.p_tri[k].value = v

    def _draw_obj(self, o, sel, alpha, is_hole):
        g = self._geometry(o)
        if g is None:
            return
        pt = self.p_tri
        cw = False
        if len(g) > 4:                                       # Netz in Einheitskoordinaten: Groesse und Farbe von hier
            pt['model'].write(self._model_scaled(o, g[4]))
            self._look(g[5], (*_rgb(o.color), g[6]), (1.0, 1.0, 1.0) if g[5] else tuple(1.0 / max(v * v, 1e-18) for v in o.size))
            cw = o.flip[0] * o.flip[1] * o.flip[2] < 0        # gespiegelt: Umlaufsinn dreht sich um
        else:
            pt['model'].write(self._model(o))
            self._look()
        if cw:
            self.ctx.front_face = 'cw'
        pt['sel'].value = 1.0 if sel else 0.0
        pt['alpha'].value = alpha
        pt['is_hole'].value = is_hole
        g[1].render(moderngl.TRIANGLES, vertices=g[3])
        if cw:
            self.ctx.front_face = 'ccw'
