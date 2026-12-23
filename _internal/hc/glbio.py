# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""GLB / glTF 2.0 lesen: -> Dreiecke in Millimetern, z nach oben; seit 0.151.0 auf Wunsch mit Farben (read_textured).

glTF rechnet in Metern und mit y nach oben; HoneyCAD in Millimetern und mit z nach oben. Gelesen werden alle Netze der
Szene mit ihren Knoten-Verschiebungen/-Drehungen/-Groessen (auch verschachtelt), Dreiecke, Dreiecksstreifen und -faecher,
mit oder ohne Index, auch ganzzahlig gespeicherte Punkte (KHR_mesh_quantization) und "sparse"-Felder.
Farben (read_textured): Grundfarbe und Textur der Materialien (PNG, JPG, WebP; KHR_texture_transform) und Farben je Punkt, je
Dreieck als eine Farbe (hc/texcolor.py). Nicht gelesen: Glanz-/Relief-Texturen, Animationen, Skelette; Draco- und meshopt-verdichtete Dateien werden mit einer klaren
Meldung abgelehnt. Ohne fremde Pakete (json, struct, base64, numpy).
"""
import base64
import json
import math
import os
import struct

import numpy as np

from .i18n import T

FIT_ABOVE = 1000.0                  # groesser als das (mm) ist kein Druckteil: dann stimmt die Einheit der Datei nicht
FIT_TO = 100.0                      # ... und die groesste Seite wird auf dieses Mass gebracht
MAX_DEPTH = 64
LAST_NOTE = ['']                    # Hinweis zum letzten Lesen (z. B. "Groesse angepasst"), fuer Fenster und MCP

_COMP = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
_NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT2': 4, 'MAT3': 9, 'MAT4': 16}
_NORM = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}
_BAD_EXT = ('KHR_draco_mesh_compression', 'EXT_meshopt_compression')


class GlbError(ValueError):
    pass


def _load(path):
    """-> (JSON als dict, Liste der Puffer als bytes)"""
    data = open(path, 'rb').read()
    if data[:4] == b'glTF':
        if len(data) < 20:
            raise GlbError(T('Die GLB-Datei ist unvollständig.'))
        ver, total = struct.unpack_from('<II', data, 4)
        if ver != 2:
            raise GlbError(T('GLB-Version %d wird nicht gelesen (nur Version 2).') % ver)
        pos, js, bins = 12, None, []
        end = min(total, len(data))
        while pos + 8 <= end:
            ln, typ = struct.unpack_from('<II', data, pos)
            chunk = data[pos + 8:pos + 8 + ln]
            if len(chunk) < ln:
                raise GlbError(T('Die GLB-Datei ist unvollständig.'))
            if typ == 0x4E4F534A and js is None:
                js = chunk
            elif typ == 0x004E4942:
                bins.append(chunk)
            pos += 8 + ln
        if js is None:
            raise GlbError(T('Die GLB-Datei enthält keine Beschreibung (JSON).'))
        g = json.loads(js.decode('utf-8'))
        emb = bins[0] if bins else b''
    else:
        try:
            g = json.loads(data.decode('utf-8-sig'))
        except Exception:   # noqa
            raise GlbError(T('Das ist keine GLB- oder glTF-Datei.'))
        emb = b''
    if not isinstance(g, dict):
        raise GlbError(T('Das ist keine GLB- oder glTF-Datei.'))
    folder = os.path.dirname(os.path.abspath(path))
    bufs = []
    for i, b in enumerate(g.get('buffers') or []):
        uri = b.get('uri')
        if uri is None:
            bufs.append(emb if i == 0 else b'')
        elif uri.startswith('data:'):
            bufs.append(base64.b64decode(uri.split(',', 1)[1]) if ',' in uri else b'')
        else:
            from urllib.parse import unquote
            name = unquote(uri)
            full = os.path.abspath(os.path.join(folder, name))
            if os.path.dirname(full) != folder or not os.path.isfile(full):    # nur Dateien direkt neben der glTF-Datei
                raise GlbError(T('Die zugehörige Datei „%s“ fehlt neben der glTF-Datei.') % os.path.basename(name))
            bufs.append(open(full, 'rb').read())
    return g, bufs


def _view(g, bufs, vi, offset, dtype, count, ncomp):
    bv = g['bufferViews'][vi]
    buf = bufs[bv['buffer']]
    start = int(bv.get('byteOffset', 0)) + int(offset)
    item = np.dtype(dtype).itemsize * ncomp
    stride = int(bv.get('byteStride') or 0) or item
    if count <= 0:
        return np.zeros((0, ncomp), dtype=dtype)
    need = start + stride * (count - 1) + item
    if start < 0 or stride < item or need > len(buf):
        raise GlbError(T('Die Datei ist beschädigt (Daten reichen über das Ende hinaus).'))
    if stride == item:
        return np.frombuffer(buf, dtype=dtype, count=count * ncomp, offset=start).reshape(count, ncomp)
    raw = np.frombuffer(buf, dtype='u1', count=stride * (count - 1) + item, offset=start)
    idx = (np.arange(count)[:, None] * stride + np.arange(item)[None, :]).ravel()
    return np.frombuffer(raw[idx].tobytes(), dtype=dtype).reshape(count, ncomp)


def _accessor(g, bufs, ai):
    """-> Feld (count, Komponenten) als float64 (Punkte) bzw. int64 (Index)"""
    a = g['accessors'][ai]
    ct = int(a['componentType'])
    if ct not in _COMP or a.get('type') not in _NCOMP:
        raise GlbError(T('Die Datei enthält ein unbekanntes Zahlenformat.'))
    n, count = _NCOMP[a['type']], int(a['count'])
    if count < 0 or count > 200000000:
        raise GlbError(T('Die Datei ist beschädigt (Daten reichen über das Ende hinaus).'))
    if a.get('bufferView') is not None:
        arr = np.array(_view(g, bufs, a['bufferView'], a.get('byteOffset', 0), _COMP[ct], count, n))
    else:
        arr = np.zeros((count, n), dtype=_COMP[ct])
    sp = a.get('sparse')
    if sp and int(sp.get('count', 0)) > 0:
        k = int(sp['count'])
        ii = _view(g, bufs, sp['indices']['bufferView'], sp['indices'].get('byteOffset', 0), _COMP[int(sp['indices']['componentType'])], k, 1)
        vv = _view(g, bufs, sp['values']['bufferView'], sp['values'].get('byteOffset', 0), _COMP[ct], k, n)
        ii = ii.ravel().astype(np.int64)
        if len(ii) and (ii.min() < 0 or ii.max() >= count):
            raise GlbError(T('Die Datei ist beschädigt (Daten reichen über das Ende hinaus).'))
        arr[ii] = vv
    if ct == 5126:
        return arr.astype(np.float64)
    if a.get('normalized') and ct in _NORM:
        out = arr.astype(np.float64) / _NORM[ct]
        return np.maximum(out, -1.0) if ct in (5120, 5122) else out
    return arr.astype(np.int64)


def _node_matrix(nd):
    if nd.get('matrix') is not None:
        m = np.asarray(nd['matrix'], dtype=np.float64)
        if m.size != 16:
            raise GlbError(T('Die Datei ist beschädigt (Knoten mit falscher Matrix).'))
        return m.reshape(4, 4).T                                 # glTF speichert spaltenweise
    M = np.eye(4)
    s = nd.get('scale') or (1.0, 1.0, 1.0)
    x, y, z, w = (float(v) for v in (nd.get('rotation') or (0.0, 0.0, 0.0, 1.0)))
    ln = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / ln, y / ln, z / ln, w / ln
    Rm = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                   [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                   [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M[:3, :3] = Rm * np.asarray([float(v) for v in s])[None, :]
    M[:3, 3] = [float(v) for v in (nd.get('translation') or (0.0, 0.0, 0.0))]
    return M


def _primitive(g, bufs, pr, attrs=False):
    """-> Dreiecke (n, 3, 3) in Datei-Koordinaten oder None; mit attrs dazu (UV (n, 3, 2)|None, Farbe je Ecke (n, 3, 3) linear|None,
    Nummer des Materials oder -1)"""
    if any(e in (pr.get('extensions') or {}) for e in _BAD_EXT):
        raise GlbError(T('Die Datei ist verdichtet gespeichert (Draco/meshopt) - das wird nicht gelesen. Bitte ohne Verdichtung exportieren.'))
    mode = int(pr.get('mode', 4))
    pa = (pr.get('attributes') or {}).get('POSITION')
    if mode not in (4, 5, 6) or pa is None:
        return None                                              # Punkte und Linien haben keine Flaeche
    P = _accessor(g, bufs, pa).astype(np.float64)
    if P.shape[1] != 3:
        return None
    if pr.get('indices') is not None:
        I = _accessor(g, bufs, pr['indices']).ravel().astype(np.int64)
    else:
        I = np.arange(len(P), dtype=np.int64)
    if len(I) and (I.min() < 0 or I.max() >= len(P)):
        raise GlbError(T('Die Datei ist beschädigt (Daten reichen über das Ende hinaus).'))
    if mode == 4:
        F = I[:len(I) // 3 * 3].reshape(-1, 3)
    elif len(I) < 3:
        return None
    elif mode == 5:                                              # Streifen: jedes zweite Dreieck andersherum
        k = np.arange(len(I) - 2)
        F = np.stack([I[k], I[k + 1], I[k + 2]], axis=1)
        odd = (k % 2) == 1
        F[odd] = F[odd][:, [1, 0, 2]]
    else:                                                        # Faecher
        k = np.arange(1, len(I) - 1)
        F = np.stack([np.full(len(k), I[0]), I[k], I[k + 1]], axis=1)
    if not len(F):
        return None
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    if not attrs:
        return P[F] if len(F) else None
    if not len(F):
        return None
    at, mi = pr.get('attributes') or {}, pr.get('material')
    mi = -1 if mi is None else int(mi)
    uv = vc = None
    t = _base_texture(g, mi)
    if t is not None:
        ua = at.get('TEXCOORD_%d' % t[1])
        if ua is not None:
            U = _accessor(g, bufs, ua).astype(np.float64)
            if len(U) == len(P) and U.shape[1] == 2:
                uv = U[F]
    if at.get('COLOR_0') is not None:
        a = g['accessors'][at['COLOR_0']]
        C = _accessor(g, bufs, at['COLOR_0']).astype(np.float64)
        if int(a['componentType']) != 5126 and not a.get('normalized'):      # Ganzzahlen ohne "normalized" (unsauber, kommt vor)
            C = C / _NORM.get(int(a['componentType']), 255.0)
        if len(C) == len(P) and C.shape[1] >= 3:
            vc = np.clip(C[:, :3], 0, 1)[F]
    return P[F], uv, vc, mi


# ------------------------------------------------------------------ Farben und Texturen (seit 0.151.0)
def _pbr(g, mi):
    """(Grundfarbe, Textur-Verweis) eines Materials"""
    ms = g.get('materials') or []
    m = ms[mi] if 0 <= mi < len(ms) else {}
    p = m.get('pbrMetallicRoughness') or {}
    sg = (m.get('extensions') or {}).get('KHR_materials_pbrSpecularGlossiness') or {}
    if sg and not p.get('baseColorTexture') and (sg.get('diffuseTexture') or sg.get('diffuseFactor')):
        return sg.get('diffuseFactor') or (1, 1, 1, 1), sg.get('diffuseTexture')
    return p.get('baseColorFactor') or (1, 1, 1, 1), p.get('baseColorTexture')


def _base_texture(g, mi):
    """-> (Bild-Nummer, UV-Satz, 2x3-Matrix oder None, (Wrap S, Wrap T)) oder None"""
    ref = _pbr(g, mi)[1]
    texs = g.get('textures') or []
    if not ref or not (0 <= int(ref.get('index', -1)) < len(texs)):
        return None
    t = texs[int(ref['index'])]
    src = t.get('source')
    for e in ('EXT_texture_webp', 'EXT_texture_avif'):
        s = ((t.get('extensions') or {}).get(e) or {}).get('source')
        src = s if s is not None else src
    if src is None or not (0 <= int(src) < len(g.get('images') or [])):
        return None
    tc = int(ref.get('texCoord', 0))
    M = None
    tr = (ref.get('extensions') or {}).get('KHR_texture_transform')
    if tr:
        tc = int(tr.get('texCoord', tc))
        ox, oy = tr.get('offset') or (0.0, 0.0)
        sx, sy = tr.get('scale') or (1.0, 1.0)
        r = float(tr.get('rotation', 0.0))
        c, s = math.cos(r), math.sin(r)
        M = np.array([[c * sx, -s * sy, ox], [s * sx, c * sy, oy]], dtype=np.float64)
    sm = g.get('samplers') or []
    sm = sm[int(t['sampler'])] if t.get('sampler') is not None and int(t['sampler']) < len(sm) else {}
    w = {33071: 'c', 33648: 'm'}
    return int(src), tc, M, (w.get(sm.get('wrapS'), 'r'), w.get(sm.get('wrapT'), 'r'))


def _image(g, bufs, ii, folder):
    """Bild ii als PIL-Bild (noch nicht entpackt) oder None"""
    import io
    from PIL import Image
    im = g['images'][ii]
    try:
        if im.get('bufferView') is not None:
            bv = g['bufferViews'][im['bufferView']]
            a = int(bv.get('byteOffset', 0))
            return Image.open(io.BytesIO(bufs[bv['buffer']][a:a + int(bv['byteLength'])]))
        uri = im.get('uri') or ''
        if uri.startswith('data:'):
            return Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1])))
        from urllib.parse import unquote
        full = os.path.abspath(os.path.join(folder, unquote(uri)))
        if uri and os.path.commonpath([full, folder]) == folder and os.path.isfile(full):    # nur neben/unter der glTF-Datei
            return Image.open(full)
    except Exception:   # noqa - unbekanntes Bildformat (z. B. KTX2): dann ohne Textur
        pass
    return None


def color_info(path):
    """Hat die Datei Farben? -> None oder dict(tex=(Breite, Hoehe) oder None, materials=Anzahl, vertex=True/False) - schnell, ohne
    die Dreiecke zu lesen (Haken "Mit Textur" im Import-Fenster)."""
    try:
        g, bufs = _load(path)
        folder = os.path.dirname(os.path.abspath(path))
        used, vertex, tex = set(), False, None
        for m in g.get('meshes') or []:
            for pr in m.get('primitives') or []:
                used.add(-1 if pr.get('material') is None else int(pr['material']))
                vertex = vertex or (pr.get('attributes') or {}).get('COLOR_0') is not None
        cols = set()
        for mi in used:
            cols.add(tuple(round(float(v), 3) for v in list(_pbr(g, mi)[0])[:3]))
            t = _base_texture(g, mi)
            im = _image(g, bufs, t[0], folder) if t is not None else None
            if im is not None and (tex is None or im.size[0] > tex[0]):
                tex = tuple(im.size)
        if tex is None and not vertex and (len(cols) < 2 and (not cols or min(next(iter(cols))) > 0.999)):
            return None
        return dict(tex=tex, materials=len(used), vertex=vertex)
    except Exception:   # noqa
        return None


def read_textured(path, k=96, max_tex=4096, scale=1.0):
    """GLB/glTF mit Farben -> (Dreiecke (n, 3, 3) in mm, Hinweis, Nummer der Farbe je Dreieck, Farben ['#rrggbb', ...]). scale: so viel
    groesser wird das Modell danach - Farbgrenzen sind erst dann texcolor.LINE fein."""
    from PIL import Image
    from . import texcolor as tx
    at = []
    A, note = read(path, at)
    g, bufs = at.pop()
    folder = os.path.dirname(os.path.abspath(path))
    n = [len(a[0]) for a in at]
    M = np.concatenate([np.full(c, a[3], np.int64) for c, a in zip(n, at)])
    has_uv, has_vc = any(a[1] is not None for a in at), any(a[2] is not None for a in at)
    UV = np.concatenate([a[1] if a[1] is not None else np.zeros((c, 3, 2)) for c, a in zip(n, at)]) if has_uv else None
    VC = np.concatenate([a[2] if a[2] is not None else np.ones((c, 3, 3)) for c, a in zip(n, at)]) if has_vc else None
    mats = {}
    for mi in np.unique(M):
        mi = int(mi)
        tex, t = None, _base_texture(g, mi)
        im = _image(g, bufs, t[0], folder) if t is not None and has_uv else None
        if im is not None:
            if max(im.size) > max_tex:
                im.thumbnail((max_tex, max_tex), Image.LANCZOS)
            tex = np.asarray(im.convert('RGB'), dtype=np.uint8)
        mats[mi] = tx.Material([float(v) for v in list(_pbr(g, mi)[0])[:3]], tex, t[2] if t else None, t[3] if t else ('r', 'r'))
    A, lb, pal = tx.bake(A, mats, M, UV, VC, k, tx.LINE / max(float(scale), 1e-6))
    return A, note, lb, ['#%02x%02x%02x' % tuple(int(v) for v in c) for c in pal]


def read(path, attrs=None):
    """GLB/glTF -> (Dreiecke (n, 3, 3) float64 in mm, z oben; Hinweistext oder ''). attrs = Liste: bekommt je Netzteil (Dreiecke, UV,
    Eckfarben, Material) in derselben Reihenfolge und am Ende (g, bufs) - fuer read_textured."""
    LAST_NOTE[0] = ''
    g, bufs = _load(path)
    if any(e in (g.get('extensionsRequired') or []) for e in _BAD_EXT):
        raise GlbError(T('Die Datei ist verdichtet gespeichert (Draco/meshopt) - das wird nicht gelesen. Bitte ohne Verdichtung exportieren.'))
    meshes, nodes = g.get('meshes') or [], g.get('nodes') or []
    cache, out = {}, []

    def mesh_tris(mi):
        if mi not in cache:
            if attrs is not None:
                cache[mi] = [t for t in (_primitive(g, bufs, pr, True) for pr in (meshes[mi].get('primitives') or [])) if t is not None]
                return cache[mi]
            parts = [t for t in (_primitive(g, bufs, pr) for pr in (meshes[mi].get('primitives') or [])) if t is not None]
            cache[mi] = np.concatenate(parts) if parts else None
        return cache[mi]

    def walk(ni, M, depth, seen):
        if depth > MAX_DEPTH or ni in seen or not (0 <= ni < len(nodes)):
            return
        nd = nodes[ni]
        W = M @ _node_matrix(nd)
        mi = nd.get('mesh')
        if mi is not None and 0 <= int(mi) < len(meshes):
            A = mesh_tris(int(mi))
            for q in ([] if A is None else [A] if attrs is None else A):
                tri = q if attrs is None else q[0]
                B = tri.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]
                B = B.reshape(-1, 3, 3)
                flip = np.linalg.det(W[:3, :3]) < 0              # gespiegelter Knoten: Umlaufsinn wieder nach aussen
                if flip:
                    B = B[:, [0, 2, 1], :]
                out.append(B)
                if attrs is not None:
                    attrs.append((B,) + tuple(x[:, [0, 2, 1]] if flip and x is not None else x for x in q[1:3]) + (q[3],))
        for c in nd.get('children') or []:
            walk(int(c), W, depth + 1, seen | {ni})

    try:
        scenes = g.get('scenes') or []
        if scenes:
            si = int(g.get('scene', 0))
            roots = scenes[si if 0 <= si < len(scenes) else 0].get('nodes') or []
        else:
            kids = {int(c) for nd in nodes for c in (nd.get('children') or [])}
            roots = [i for i in range(len(nodes)) if i not in kids]
        for r in roots:
            walk(int(r), np.eye(4), 0, frozenset())
        if not out and not nodes:                                # nur Netze, keine Knoten
            out = [t for t in (mesh_tris(i) for i in range(len(meshes))) if t is not None]
            if attrs is not None:
                attrs.extend(q for ps in out for q in ps)
                out = [q[0] for ps in out for q in ps]
    except GlbError:
        raise
    except (KeyError, IndexError, TypeError, ValueError) as ex:
        raise GlbError(T('Die Datei ist beschädigt (%s).') % type(ex).__name__)
    if not out:
        raise GlbError(T('Keine Dreiecke gefunden'))
    A = np.concatenate(out)
    if not np.isfinite(A).all():
        raise GlbError(T('Die Datei ist beschädigt (ungültige Zahlen).'))
    A = np.stack([A[..., 0], -A[..., 2], A[..., 1]], axis=-1) * 1000.0      # y oben -> z oben, Meter -> Millimeter
    ext = float((A.reshape(-1, 3).max(0) - A.reshape(-1, 3).min(0)).max())
    note = ''
    if ext > FIT_ABOVE:                                          # z. B. KI-Modelle "1 Einheit gross": als Meter waeren das 1000 mm
        A = A * (FIT_TO / ext)
        note = T('Die Datei gibt %s mm als größte Seite an - das Modell wurde auf %d mm gebracht. Die Größe lässt sich beim Import ändern.') % (
            ('%.0f' % ext), int(FIT_TO))
    LAST_NOTE[0] = note
    if attrs is not None:
        attrs.append((g, bufs))
    return A, note
