# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Netze schnell schreiben und lesen (STL, OBJ, Teile von 3MF), seit 0.191.0.

Vorher entstand beim Export je Dreieck eine Handvoll Python-Objekte: Die Gothic-Lampe (2.26 Mio. Dreiecke) hielt das Fenster 7.7 s an und
brauchte 2.8 GB. Jetzt laufen die Felder in Stuecken durch einen Kern (hc/biti) direkt in die Datei - Zeichen fuer Zeichen dieselbe Datei,
kaum zusaetzlicher Speicher. Ohne Rust-Modul bzw. Biti-DLL rechnen numpy und Python dasselbe."""
import os
import re
import shutil
import struct
import zlib

import numpy as np

from . import biti, busy, csg, kerne, npmesh, rustcore, worker
from .i18n import T

R = rustcore.R if rustcore.R is not None and hasattr(rustcore.R, 'obj_text') else None
STEP = 1 << 17                         # so viele Dreiecke je Stueck
EINS = np.eye(3, 4)


# ------------------------------------------------------------------ Koerper sammeln
def placement(o):
    """Lage eines Objekts als (3, 4)-Matrix: Welt = M · (Einheitskoordinaten, 1)"""
    M = np.empty((3, 4))
    M[:, :3] = np.asarray(o.rot_mat(), dtype=np.float64) * [o.size[i] * o.flip[i] for i in range(3)]
    M[:, 3] = o.pos
    return M


def unit(o):
    """Dreiecke eines Objekts in Einheitskoordinaten, wie das Objekt gezeigt wird -> (Feld (n, 3, 3), Lage); gespiegelte mit umgekehrtem
    Umlaufsinn. Grosse Netze liefern ihr eigenes Feld, nichts wird kopiert."""
    base = o.base_polys()
    back = o.flip[0] * o.flip[1] * o.flip[2] < 0
    if npmesh._arr_ok(base):
        return (base._U[:, ::-1] if back else base._U), placement(o)
    return npmesh.fan(base, back), placement(o)


def world(o, datei=False):
    """Dreiecke eines Objekts in Welt-mm (n, 3, 3) float64 in voller Feinheit. datei: aus den Zahlen, die auch in der Projektdatei stehen
    (float32) - dann rechnet ein frisch gebautes Teil genau wie dasselbe Teil nach dem Oeffnen"""
    U, M = unit(o)
    U = np.asarray(U, np.float32) if datei else U
    return biti.kern('in_die_welt')(ecken=U, lage=M).welt.view(np.float64).reshape(-1, 3, 3)


def bodies(objs, apply_holes=True):
    """Zu schreibende Koerper: [(Name, Feld (n, 3, 3), Lage)]. Freie Loecher werden abgezogen, wo sie einen Koerper beruehren."""
    objs = [o for o in objs if not o.hidden and o.kind != 'image']
    holes = [[o, None] for o in objs if o.hole] if apply_holes else []
    out = []
    for s in (o for o in objs if not o.hole):
        hit = [h for h in holes if csg._overlap(s.aabb(), h[0].aabb())]
        if not hit:
            out.append((s.name,) + unit(s))
            continue
        for h in hit:
            if h[1] is None:
                h[1] = world(h[0])
        A = world(s)
        r = csg.array_evaluate([(A, np.zeros(len(A), np.int64))], [(B, np.zeros(len(B), np.int64)) for _o, B in hit])
        if r is None:                                                  # Netz nicht geschlossen: der alte Weg kommt auch damit zurecht
            polys = csg.polys_from(s.world_polys())
            for h, _B in hit:
                polys = csg.subtract(polys, csg.polys_from(h.world_polys()))
            r = [npmesh.fan([(p.v, None) for p in polys])]
        out.append((s.name, r[0], EINS))
    return out


def _runs(U):
    """Feld in Stuecken (zusammenhaengend im Speicher)"""
    for a in range(0, len(U), STEP):
        busy.check()
        yield np.ascontiguousarray(U[a:a + STEP])


class _File:
    """Datei erst fertig schreiben, dann an ihren Platz: bei Abbruch oder Fehler bleibt die alte unversehrt"""

    def __init__(self, path):
        self.path, self.tmp = path, path + '.tmp'

    def __enter__(self):
        self.f = open(self.tmp, 'wb')
        return self.f

    def __exit__(self, typ, *_):
        halb = False                                         # steht in der alten Datei erst ein Teil der neuen?
        try:
            self.f.close()                                   # (eine volle Platte meldet sich manchmal erst hier)
            if typ is None:
                try:
                    os.replace(self.tmp, self.path)
                except PermissionError:                      # ein anderes Programm hat die alte Datei offen: hineinschreiben
                    with open(self.tmp, 'rb') as a, open(self.path, 'wb') as b:
                        halb = True
                        shutil.copyfileobj(a, b, 1 << 20)
                    halb = False
        except OSError as ex:
            if not halb:
                raise
            raise OSError(T('Schreiben abgebrochen (%s). Der neue Stand liegt vollständig in %s') % (ex.strerror or ex, self.tmp)) from ex
        finally:
            try:
                if not halb and os.path.exists(self.tmp):
                    worker.geduldig(os.remove, self.tmp)
            except OSError:
                pass


# ------------------------------------------------------------------ STL und OBJ
def export_stl(path, objs, apply_holes=True):
    """Binaeres STL -> Zahl der Dreiecke"""
    parts = bodies(objs, apply_holes)
    n = sum(len(U) for _n, U, _M in parts)
    k = biti.kern('stl_saetze')
    buf = np.empty((min(n, STEP), 50), dtype=np.uint8)
    with _File(path) as f:
        f.write(b'HoneyCAD binary STL'.ljust(80) + struct.pack('<I', n))
        for _n, U, M in parts:
            for A in _runs(U):
                f.write(k(ecken=A, lage=M, _ziel={'satz': buf[:len(A)]}).satz)
    return n


def obj_text(A, first):
    """Dreiecke (n, 3, 3) als OBJ-Zeilen (y nach oben); first = Nummer der ersten Ecke"""
    if R is not None:
        return R.obj_text(A, first)
    V = np.stack([A[..., 0], A[..., 2], -A[..., 1]], -1).reshape(-1, 9)
    row = []
    for i, v in enumerate(V.tolist()):
        row.append('v %.5f %.5f %.5f\nv %.5f %.5f %.5f\nv %.5f %.5f %.5f\n' % tuple(v) + 'f %d %d %d\n' % (first + 3 * i, first + 3 * i + 1, first + 3 * i + 2))
    return ''.join(row).encode()


def export_obj(path, objs, apply_holes=True):
    """OBJ (Y nach oben), je Koerper ein "o" -> Zahl der Dreiecke"""
    n, k = 0, biti.kern('in_die_welt')
    with _File(path) as f:
        f.write(b'# HoneyCAD\n')
        for name, U, M in bodies(objs, apply_holes):
            f.write(('o %s\n' % name.replace(' ', '_')).encode('utf-8'))
            for A in _runs(U):
                f.write(obj_text(k(ecken=A, lage=M).welt.view(np.float64).reshape(-1, 3, 3), 3 * n + 1))
                n += len(A)
    return n


# ------------------------------------------------------------------ Text fuer 3MF
def _num(a):
    s = np.char.mod('%.5f', a)
    s = np.char.rstrip(np.char.rstrip(s, '0'), '.')
    s[s == '-0'] = '0'
    s[s == ''] = '0'
    return s


def verts_xml(V, short=True):
    """Punkte (n, 3) als Zeilen <vertex .../>; short: Zahlen ohne Nullen am Ende"""
    V = np.ascontiguousarray(V, dtype=np.float64)
    if R is not None:
        return R.verts_xml(V, short)
    if short:
        return ''.join('<vertex x="%s" y="%s" z="%s"/>\n' % tuple(r) for r in _num(V).tolist()).encode()
    return ''.join('<vertex x="%.5f" y="%.5f" z="%.5f"/>\n' % tuple(r) for r in V.tolist()).encode()


def tris_xml(T, tag=None, tags=()):
    """Dreiecke (n, 3) als Zeilen <triangle .../>, dahinter der Zusatz tags[tag[i]]"""
    T = np.ascontiguousarray(T, dtype=np.int64)
    tag = np.zeros(0, np.int64) if tag is None else np.ascontiguousarray(tag, dtype=np.int64)
    if R is not None:
        return R.tris_xml(T, tag, list(tags))
    ex = [tags[k] for k in tag.tolist()] if len(tag) else [''] * len(T)
    return ''.join('<triangle v1="%d" v2="%d" v3="%d"%s/>\n' % (*r, e) for r, e in zip(T.tolist(), ex)).encode()


class Deflate:
    """Packen auf allen Kernen (gleiche Schnittstelle wie zlib.compressobj): Stuecke zu 1 MB, jedes kennt die letzten 32 KB davor. Das
    Ergebnis ist ein gewoehnlicher Deflate-Strom und haengt nicht von der Zahl der Kerne ab."""
    BLOCK = 1 << 20

    def __init__(self, level=6):
        self.level, self.rest, self.dict, self.jobs = level, bytearray(), b'', []

    def _pack(self, data, d, last):
        c = zlib.compressobj(self.level, zlib.DEFLATED, -15, 9, zdict=d) if d else zlib.compressobj(self.level, zlib.DEFLATED, -15, 9)
        return c.compress(data) + c.flush(zlib.Z_FINISH if last else zlib.Z_SYNC_FLUSH)

    def _put(self, data, last=False):
        self.jobs.append(kerne.pool().submit(self._pack, data, self.dict, last))
        self.dict = data[-32768:]

    def _get(self, keep):
        out = []
        while len(self.jobs) > keep:
            out.append(self.jobs.pop(0).result())
        return b''.join(out)

    def compress(self, data):
        self.rest += data
        k = len(self.rest) // self.BLOCK
        for i in range(k):
            self._put(bytes(self.rest[i * self.BLOCK:(i + 1) * self.BLOCK]))
        del self.rest[:k * self.BLOCK]
        return self._get(4 * kerne.anzahl())

    def flush(self, *_):
        self._put(bytes(self.rest), True)
        return self._get(0)


def zip_write(z, info, level=6):
    """Eintrag einer ZIP-Datei zum Schreiben oeffnen, gepackt wird auf allen Kernen"""
    f = z.open(info, 'w')
    if getattr(f, '_compressor', None) is not None and not kerne._inside():
        f._compressor = Deflate(level)
    return f


# ------------------------------------------------------------------ Lesen
def read_obj(path):
    """OBJ -> Dreiecke (n, 3, 3)"""
    with open(path, 'rb') as f:
        d = f.read()
    if R is not None:
        V, F = R.obj_read(d)
        return V[F]
    vs, tris = [], []
    for line in d.decode('utf-8', 'ignore').splitlines():
        if line.startswith('v '):
            p = line.split()
            vs.append((float(p[1]), float(p[2]), float(p[3])))
        elif line.startswith('f '):
            idx = []
            for t in line.split()[1:]:
                i = int(t.split('/')[0])
                idx.append(i - 1 if i > 0 else len(vs) + i)
            for k in range(1, len(idx) - 1):
                tris.append([vs[idx[0]], vs[idx[k]], vs[idx[k + 1]]])
    return np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)


NAMEN = rb'(?im)^[ \t]*(?:end)?solid\b[^\r\n]*'            # Namenszeilen einer Text-STL


def _ecken(d):
    """Text-STL -> Ecken (n, 3)"""
    if R is not None:
        return R.stl_verts(d)
    vs = re.findall(r'(?i)vertex\s+(\S+)\s+(\S+)\s+(\S+)', d.decode('utf-8', 'ignore'))
    return np.array(vs, dtype=object).reshape(-1, 3).astype(np.float64) if vs else np.zeros((0, 3))


def read_stl(path):
    """STL, binaer oder als Text -> Dreiecke (n, 3, 3)"""
    with open(path, 'rb') as f:
        d = f.read()
    if len(d) >= 84:
        n = struct.unpack('<I', d[80:84])[0]
        if 84 + n * 50 == len(d):
            rec = np.frombuffer(d, dtype=np.dtype([('f', '<f4', (12,)), ('a', '<u2')]), count=n, offset=84)
            return rec['f'][:, 3:12].astype(np.float64).reshape(-1, 3, 3)
    m = re.match(NAMEN, d)
    if m and b'vertex' in m.group().lower():                 # der Koerper heisst wie das Schluesselwort der Ecken ("solid Vertex 10")
        d = re.sub(NAMEN, b'', d)
    try:
        V = _ecken(d)
    except ValueError:                                       # vielleicht heisst erst ein spaeterer Koerper so
        V = _ecken(re.sub(NAMEN, b'', d))
    m = len(V) // 3 * 3
    return V[:m].reshape(-1, 3, 3)
