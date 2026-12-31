# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - eine Bemalung in Arbeit (ohne Tk): Netz, Farbe je Dreieck, Werkzeuge, Rueckgaengig, Uebernehmen. Fenster (window.py) und KI
(mcp.py) benutzen dieselben Aufrufe."""
import base64
import json
import zlib

import numpy as np

from . import meshcore as mc
from . import surface as sf

UNDO_MAX = 60
CRUMB = 0.05                 # mm2: kleinere Farbkruemel neben einem geschnittenen Rand (0,25 mm) verschwinden
BLUR = 0.2                   # mm: ueber diese Laenge wird ein Farbrand beim Schneiden geglaettet (halbe Duese)
KEY_SRC = 'paint_src'        # params: was vor dem Malen da war (fuer "Gemaltes loeschen")
SRC_MAX = 3000000            # Zeichen: groessere Urformen werden nicht mitgefuehrt (dann werden nur die Farben entfernt)
TRI_MAX = 6000000            # mehr Dreiecke entstehen durch Teilen nie


class PaintError(ValueError):
    pass


def hex_ok(c):
    import re
    c = str(c or '').strip().lower()
    if re.fullmatch(r'#?[0-9a-f]{3}', c):
        c = c.lstrip('#')
        c = ''.join(x * 2 for x in c)
    c = '#' + c.lstrip('#')
    return c if re.fullmatch(r'#[0-9a-f]{6}', c) else None


def rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


class Session:
    project = None                                                 # Nummer des Projekts, zu dem o gehoert (api.project)

    def __init__(self, o, mesh=None):
        self.o = o
        self.name = o.name
        self.base_color = o.color
        U, cols = mc.unit_tris(o)
        if len(U) < 1:
            raise PaintError('Das Objekt hat keine Oberfläche.')
        R = np.asarray(o.rot_mat(), dtype=np.float64)
        s = np.array([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
        self.mesh = mesh or mc.PaintMesh(U, R * s, np.asarray(o.pos, dtype=np.float64))
        self.pal = [None]                                         # 0 = nicht bemalt (Farbe des Objekts)
        self.ci = np.zeros(self.mesh.n, np.uint16)
        if cols is not None:
            num = {None: 0}
            self.ci = np.fromiter((num.setdefault(c, len(num)) for c in cols), dtype=np.int64, count=len(cols)).astype(np.uint16)
            self.pal = [None] + [hex_ok(c) or o.color for c in num if c is not None]
        self.had_colors = cols is not None
        self.ci0, self.pal0 = self.ci.copy(), list(self.pal)
        self.n_start = self.mesh.n
        self.undo_stack, self.redo_stack = [], []
        self._smooth = None                                       # Farben nach dem letzten glatten Schneiden der Raender
        self.gen = 0                                              # zaehlt jede Aenderung der Farben (Anzeige)
        self.sf = None
        self._seg = {}                                            # (level, hard, gap) -> (Nummer je Dreieck, Stand n, Flaechen)
        self._tree = None
        self.level = 8.0
        self.gap = sf.GAP
        self.dirty = False

    # ------------------------------------------------------------------ Farben
    @property
    def n(self):
        return self.mesh.n

    def color_index(self, c):
        """Nummer einer Farbe (hex; None oder '' = nicht bemalt), neu angelegt, wenn noetig"""
        if not c:
            return 0
        h = hex_ok(c)
        if h is None:
            raise PaintError('Ungültige Farbe: %s' % c)
        if h in self.pal:
            return self.pal.index(h)
        if len(self.pal) >= 65000:
            raise PaintError('Zu viele Farben.')
        self.pal.append(h)
        return len(self.pal) - 1

    def hexes(self):
        return [c or self.base_color for c in self.pal]

    def usage(self):
        """[(Farbe hex oder None, Flaeche mm2)] der benutzten Farben, groesste zuerst"""
        a = np.bincount(self.ci, weights=self.mesh.areas(), minlength=len(self.pal))
        k = [i for i in np.argsort(-a, kind='stable') if a[i] > 0]
        return [(self.pal[i], float(a[i])) for i in k]

    # ------------------------------------------------------------------ Rueckgaengig
    def _snap(self, name):
        return dict(name=name, n=self.n, z=zlib.compress(self.ci.tobytes(), 1))

    def begin(self, name):
        """Vor jedem Arbeitsschritt (ein Pinselstrich = ein Schritt)"""
        self.undo_stack.append(self._snap(name))
        if len(self.undo_stack) > UNDO_MAX:
            self.undo_stack.pop(0)
        self.redo_stack = []

    def cancel_begin(self):
        """Schritt ohne Wirkung: wieder vergessen"""
        if self.undo_stack:
            self.undo_stack.pop()

    def _restore(self, s):
        a = np.frombuffer(zlib.decompress(s['z']), dtype=np.uint16)
        self.ci = self.mesh.carry(a, s['n'])
        self._touch()

    def undo(self):
        if not self.undo_stack:
            return None
        s = self.undo_stack.pop()
        self.redo_stack.append(self._snap(s['name']))
        self._restore(s)
        return s['name']

    def redo(self):
        if not self.redo_stack:
            return None
        s = self.redo_stack.pop()
        self.undo_stack.append(self._snap(s['name']))
        self._restore(s)
        return s['name']

    def _touch(self):
        self.gen += 1
        self.dirty = True

    def _fit(self):
        """Nach dem Teilen: Teilstuecke erben die Farbe"""
        if len(self.ci) < self.mesh.n:
            self.ci = self.mesh.carry(self.ci, len(self.ci))

    def split(self, idx, lmin):
        if self.mesh.n > TRI_MAX:
            return np.zeros(0, np.int64)
        r = self.mesh.split(idx, lmin)
        if len(r):
            self._fit()
        return r

    # ------------------------------------------------------------------ Oberflaeche (Grenzen, Relief, Teilflaechen)
    def surface(self, stop=None, frozen=None):
        if self.sf is None:
            self.sf = sf.Surface(frozen or mc.Frozen(self.mesh), stop)
        return self.sf

    def segments(self, level=None, gap=None, hard=None, stop=None, carry=True):
        """Teilflaechen fuer alle heutigen Dreiecke -> (Nummer je Dreieck, Flaeche je Nummer). carry=False: nur rechnen (Hintergrund)"""
        level = self.level if level is None else float(level)
        gap = self.gap if gap is None else float(gap)
        hard = sf.HARD if hard is None else float(hard)
        k = (round(level, 2), round(gap, 3), round(hard, 1))
        e = self._seg.get(k)
        if e is None:
            s = self.surface(stop)
            lb, ar = sf.segments(s, level, hard, 0.15, gap, stop)
            if len(self._seg) > 6:
                self._seg.pop(next(iter(self._seg)))
            e = self._seg[k] = (lb, s.n, ar)
        lb, n, ar = e
        if carry and n != self.mesh.n:
            lb = self.mesh.carry(lb, n)
            self._seg[k] = (lb, self.mesh.n, ar)
        return lb, ar

    def has_segments(self, level=None, gap=None):
        k = (round(self.level if level is None else level, 2), round(self.gap if gap is None else gap, 3), round(sf.HARD, 1))
        return k in self._seg

    def relief(self, scale=None):
        s = self.surface()
        r = s.relief(scale or sf.RELIEF)
        return r if s.n == self.mesh.n else self.mesh.carry(r, s.n)

    # ------------------------------------------------------------------ Symmetrie
    def mirror_point(self, p, axis='x'):
        k = 'xyz'.index(axis)
        lo, hi = self.mesh.box()
        q = np.array(p, dtype=np.float64)
        q[..., k] = lo[k] + hi[k] - q[..., k]
        return q

    def tree(self):
        if self._tree is None or self._tree[0] < self.mesh.n * 0.8:
            from scipy.spatial import cKDTree
            self._tree = (self.mesh.n, cKDTree(self.mesh.centers()))
        return self._tree[1]

    def mirror_regions(self, ids, axis='x', level=None, gap=None):
        """Teilflaechen, die der gespiegelten Auswahl entsprechen (mindestens zur Haelfte ueberdeckt)"""
        lb, ar = self.segments(level, gap)
        ids = np.unique(np.asarray(ids, dtype=np.int64))
        idx = np.nonzero(np.isin(lb, ids))[0]
        if not len(idx):
            return []
        C = self.mesh.centers()
        pick = idx if len(idx) < 60000 else idx[np.linspace(0, len(idx) - 1, 60000).astype(np.int64)]
        t = self.tree()
        d, j = t.query(self.mirror_point(C[pick], axis), distance_upper_bound=1.5, workers=-1)
        ok = np.isfinite(d)
        cand = np.unique(lb[j[ok]])
        out = []
        sel = np.zeros(len(ar), bool)
        sel[ids] = True
        for c in cand.tolist():                                   # Gegenprobe: liegt c gespiegelt in der Auswahl?
            q = np.nonzero(lb == c)[0]
            q = q if len(q) < 4000 else q[np.linspace(0, len(q) - 1, 4000).astype(np.int64)]
            d2, j2 = t.query(self.mirror_point(C[q], axis), distance_upper_bound=1.5, workers=-1)
            g = np.isfinite(d2)
            if g.any() and float(sel[lb[j2[g]]].sum()) / len(q) >= 0.5:
                out.append(c)
        return out

    # ------------------------------------------------------------------ Malen
    def mask(self, idx, only=None, relief=None, region=None):
        """Teil von idx, der bemalt werden darf: only = nur ueber dieser Farbnummer, relief = 'raised'/'recessed' oder (von, bis) in mm,
        region = nur diese Teilflaechen-Nummern"""
        if only is not None:
            idx = idx[self.ci[idx] == only]
        if relief is not None and len(idx):
            r = self.relief()[idx]
            lo, hi = {'raised': (0.0, np.inf), 'recessed': (-np.inf, 0.0)}[relief] if isinstance(relief, str) else relief
            idx = idx[(r >= lo) & (r <= hi)]
        if region is not None and len(idx):
            idx = idx[np.isin(self.segments()[0][idx], region)]
        return idx

    def put(self, idx, k):
        """Dreiecke faerben (ohne Rueckgaengig-Schritt) -> Zahl der wirklich geaenderten"""
        idx = idx[self.ci[idx] != k]
        if len(idx):
            self.ci[idx] = k
            self._touch()
        return len(idx)

    @staticmethod
    def edge_limit(r):
        return float(np.clip(r / 5.0, 0.05, 0.2))

    def brush(self, p0, p1, r, shape='sphere', axis=None, seed=None, fine=True):
        """Dreiecke unter dem Pinsel von p0 nach p1 (Welt-mm), Radius r. shape 'sphere' = Kugel, 'circle' = Kreis quer zur Blickrichtung axis
        (nur zugewandte Flaechen). seed = Dreieck unter der Maus: nur was mit ihm zusammenhaengt (duenne Waende: nicht die Rueckseite)"""
        m = self.mesh
        n0 = m.n
        p0, p1 = np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
        d = p1 - p0
        L = float(np.linalg.norm(d))
        k = max(1, int(np.ceil(L / max(r * 0.5, 1e-6))))
        k = min(k, 200)
        S = p0 + d * (np.arange(k + 1) / k)[:, None]
        if shape == 'circle' and axis is not None:
            ax = np.asarray(axis, dtype=np.float64)
            ax = ax / np.linalg.norm(ax)
            flat = lambda X: X - (X @ ax)[..., None] * ax
            depth = r * 1.5
        else:
            ax, flat, depth = None, (lambda X: X), 0.0
        lo, hi = np.minimum(p0, p1) - r - depth, np.maximum(p0, p1) + r + depth
        Sf = flat(S)
        a, b = Sf[0], Sf[-1]
        ab = b - a
        ll = float(ab @ ab)

        def dist(X):                                              # Abstand von Punkten zur Strecke
            X = flat(X)
            t = np.clip(((X - a) @ ab) / ll, 0, 1) if ll > 1e-18 else np.zeros(X.shape[:-1])
            return np.linalg.norm(X - (a + t[..., None] * ab), axis=-1)
        lim = self.edge_limit(r)
        idx = m.near(lo, hi)
        if ax is not None:
            idx = idx[m.N[idx, :3] @ ax < -0.02]                  # nur was zur Kamera schaut
        # grob ueber Mitte und Umkreis: sicher innen, sicher aussen - genau gerechnet wird nur der Rand
        dc, rb = dist(m.C[idx]), m.R[idx]
        inner = [idx[dc + rb <= r]]
        idx = idx[(dc + rb > r) & (dc - rb <= r)]
        for _ in range(40):
            if not len(idx):
                break
            A = m.tris(idx)
            D = dist(A)
            alli = (D <= r).all(1)
            hit = D.min(1) <= r
            q = np.nonzero(~hit)[0]
            if len(q):                                            # keine Ecke innen: beruehrt der Pinsel das Dreieck trotzdem?
                Aq = flat(A[q])
                best = np.full(len(q), np.inf)
                for s in Sf:
                    best = np.minimum(best, np.linalg.norm(mc.closest_on_tris(s, Aq) - s, axis=1))
                hit[q] = best <= r
            e = idx[hit & ~alli]
            ch = self.split(e, lim) if fine and len(e) else e[:0]
            if not len(ch):
                cen = dist(m.C[idx]) <= r
                inner.append(idx[alli | (hit & cen)])
                if seed is not None and hit.any() and not any(len(x) for x in inner):      # Pinsel kleiner als ein Dreieck
                    inner.append(idx[hit & (idx == seed)])
                break
            old = np.setdiff1d(idx, ch)                           # ungeteilt: schon fertig beurteilt
            keep = np.isin(idx, old)
            inner.append(idx[keep & alli])
            rest = idx[keep & hit & ~alli]
            inner.append(rest[dist(m.C[rest]) <= r])
            if ax is not None:
                ch = ch[m.N[ch, :3] @ ax < -0.02]
            dc, rb = dist(m.C[ch]), m.R[ch]
            inner.append(ch[dc + rb <= r])
            idx = ch[(dc + rb > r) & (dc - rb <= r)]
        done = np.unique(np.concatenate(inner))
        # durch Nachbarn mitgeteilte Dreiecke koennen schon beurteilt gewesen sein: ihre Teilstuecke nachpruefen
        done = done[dist(m.C[done]) <= r + 1e-9]
        if self.mesh.n > n0:
            new = np.arange(n0, self.mesh.n)
            if ax is not None:
                new = new[m.N[new, :3] @ ax < -0.02]
            done = np.union1d(done, new[dist(m.C[new]) <= r])
        if seed is not None and len(done):
            seeds = [seed] if np.isin(seed, done) else None
            if seeds is None:                                     # das Dreieck unter der Maus wurde geteilt: das naechste nehmen
                seeds = [int(done[np.argmin(((m.C[done] - p1) ** 2).sum(1))])]
            start = [int(done[np.argmin(((m.C[done] - p0) ** 2).sum(1))])] if L > r else []
            done = m.connected(done, np.array(seeds + start))
        return done

    def refine_by(self, fn, idx, lim, rounds=24, cls=None):
        """Dreiecke von idx, die ueber die Grenze von fn (Punkte -> bool) laufen, teilen -> heutige Dreiecke der Auswahl mit Mitte innen.
        cls (Punkte -> Zahl: davor, darin, dahinter) statt fn zum Erkennen: faengt auch Dreiecke, die ein schmales Band ganz ueberspannen"""
        for _ in range(rounds):
            A = self.mesh.tris(idx)
            if cls is not None:
                k = cls(A.reshape(-1, 3)).reshape(-1, 3)
                mix = (k != k[:, :1]).any(1)
            else:
                ins = fn(A.reshape(-1, 3)).reshape(-1, 3)
                mix = ins.any(1) & ~ins.all(1)
            ch = self.split(idx[mix], lim) if mix.any() else np.zeros(0, np.int64)
            if not len(ch):
                break
            idx = np.union1d(idx, ch)
        return idx[fn(self.mesh.centers(idx))]

    def band(self, lo, hi, axis='z', lim=0.2):
        """Alle Dreiecke zwischen lo und hi (Welt-mm) entlang axis, Raender geteilt"""
        k = 'xyz'.index(axis)
        bmin, bmax = self.mesh.box()
        a, b = bmin.copy() - 1, bmax.copy() + 1
        a[k], b[k] = lo, hi
        idx = self.mesh.near(a, b)
        A = self.mesh.tris(idx)[:, :, k]
        idx = idx[(A.max(1) >= lo) & (A.min(1) <= hi)]
        return self.refine_by(lambda X: (X[:, k] >= lo) & (X[:, k] <= hi), idx, lim, cls=lambda X: (X[:, k] >= lo).astype(np.int8) + (X[:, k] > hi))

    def box_tris(self, lo, hi, lim=0.2):
        """Alle Dreiecke im Kasten lo..hi (Welt-mm), Raender geteilt"""
        lo, hi = np.asarray(lo, dtype=np.float64), np.asarray(hi, dtype=np.float64)
        idx = self.mesh.near(lo, hi)
        f = lambda X: ((X >= lo) & (X <= hi)).all(1)
        for k in range(3):                                        # Achse fuer Achse: nur was den Kasten wirklich beruehrt, wird geteilt
            A = self.mesh.tris(idx)
            idx = idx[((A.max(1) >= lo) & (A.min(1) <= hi)).all(1)]
            n = self.mesh.n
            self.refine_by(f, idx, lim, cls=lambda X, k=k: (X[:, k] >= lo[k]).astype(np.int8) + (X[:, k] > hi[k]))
            if self.mesh.n > n:
                idx = np.union1d(idx, np.arange(n, self.mesh.n))
        return idx[f(self.mesh.centers(idx))]

    def region_of(self, tri, level=None, gap=None):
        return int(self.segments(level, gap)[0][tri])

    def region_tris(self, ids, level=None, gap=None):
        lb, ar = self.segments(level, gap)
        ids = np.atleast_1d(np.asarray(ids, dtype=np.int64))
        bad = ids[(ids < 0) | (ids >= len(ar))]
        if len(bad):
            raise PaintError('Teilfläche %d gibt es nicht (0 bis %d).' % (int(bad[0]), len(ar) - 1))
        return np.nonzero(np.isin(lb, ids))[0]

    def same_color(self, tri):
        """Zusammenhaengende Flaeche gleicher Farbe um das Dreieck"""
        return self.mesh.connected(np.nonzero(self.ci == self.ci[tri])[0], np.array([tri]))

    def polygon(self, cam, pts, depth=None, lim=0.2, tol=0.35):
        """Dreiecke im Bildvieleck pts (Pixel der Kamera cam). depth = Tiefenbild (H, W) in mm: nur Sichtbares; None = ganz hindurch"""
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        if len(pts) < 3:
            raise PaintError('Ein Vieleck braucht mindestens drei Punkte.')
        E, R, Up, Fw = (np.asarray(v, dtype=np.float64) for v in (cam.eye, cam.r, cam.u, cam.f))

        def proj(X):
            d = X - E
            z = d @ Fw
            s = np.full(len(X), cam.ok) if cam.ortho else cam.k / np.maximum(z, 1e-6)
            return np.stack([cam.w / 2.0 + (d @ R) * s, cam.h / 2.0 - (d @ Up) * s], 1), z

        def inside(X):
            q, z = proj(X)
            return in_poly(q, pts) & ((z > 0) | cam.ortho)
        m = self.mesh
        mnp, mxp = pts.min(0), pts.max(0)
        N = m.N[:m.n]
        if cam.ortho:
            face = N[:, :3] @ Fw < 0
        else:
            face = ((m.P[m.F[:m.n, 0]] - E) * N[:, :3]).sum(1) < 0
        idx = np.nonzero(face)[0] if depth is not None else np.arange(m.n)
        q, z = proj(m.P[:m.nv])
        Q = q[m.F[idx]]
        ok = ((Q.max(1) >= mnp) & (Q.min(1) <= mxp)).all(1) & ((z[m.F[idx]] > 0).all(1) | cam.ortho)
        idx = idx[ok]
        size = float((mxp - mnp).max())
        for _ in range(16):                                       # kleines Vieleck auf grossem Dreieck: erst passend verkleinern
            if not len(idx):
                return idx
            A = m.tris(idx)
            q, _z = proj(A.reshape(-1, 3))
            Q = q.reshape(-1, 3, 2)
            ext = (Q.max(1) - Q.min(1)).max(1)
            near = ((Q.max(1) >= mnp) & (Q.min(1) <= mxp)).all(1)
            big = near & (ext > max(size / 6.0, 4.0))
            if not big.any():
                idx = idx[near]
                break
            ch = self.split(idx[big], lim)
            if not len(ch):
                idx = idx[near]
                break
            idx = np.union1d(idx[near], ch)
        idx = self.refine_by(inside, idx, lim)
        if depth is not None and len(idx):
            idx = idx[m.N[idx, 3] > 0]
            idx = self.visible(cam, idx, depth, tol)
        return idx

    def visible(self, cam, idx, depth, tol=0.35):
        """Teil von idx, den man im Tiefenbild (mm entlang der Blickrichtung) wirklich sieht"""
        C = self.mesh.centers(idx)
        d = C - np.asarray(cam.eye)
        z = d @ np.asarray(cam.f)
        s = cam.ok if cam.ortho else cam.k / np.maximum(z, 1e-6)
        H, W = depth.shape
        x = (cam.w / 2.0 + (d @ np.asarray(cam.r)) * s) * W / cam.w
        y = (cam.h / 2.0 - (d @ np.asarray(cam.u)) * s) * H / cam.h
        ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        ok = (ix >= 0) & (iy >= 0) & (ix < W) & (iy < H)
        near = np.full(len(idx), -np.inf)
        for dx in (-1, 0, 1):                                     # 3 x 3 Bildpunkte: Raender schraeger Flaechen nicht verlieren
            for dy in (-1, 0, 1):
                jx, jy = np.clip(ix + dx, 0, W - 1), np.clip(iy + dy, 0, H - 1)
                near[ok] = np.maximum(near[ok], depth[jy[ok], jx[ok]])
        return idx[ok & (z <= near + tol)]

    def snap(self, idx, seen=None, share=0.55):
        """Auswahl auf ganze Teilflaechen einrasten: Teilflaechen, die mindestens zu share in idx liegen. seen = sichtbare Dreiecke (bool),
        dann zaehlt nur der sichtbare Teil -> Nummern der Teilflaechen"""
        lb, ar = self.segments()
        A = self.mesh.areas()
        w = A if seen is None else A * seen[:len(A)]
        tot = np.bincount(lb, weights=w, minlength=len(ar))
        got = np.bincount(lb[idx], weights=w[idx], minlength=len(ar))
        return np.nonzero((got > 0) & (got >= share * np.maximum(tot, 1e-9)))[0].tolist()

    def smooth_borders(self, s=0.3):
        """Ausgefranste Farbraender glaetten (ueber s mm); an Rillen bleibt die Grenze liegen -> geaenderte Dreiecke"""
        f = self.surface()
        if f.n != self.mesh.n:
            f = sf.Surface(mc.Frozen(self.mesh))
        new = sf.smooth_labels(f, self.ci, float(s)).astype(np.uint16)
        ch = int((new != self.ci).sum())
        if ch:
            self.ci = new
            self._touch()
        return ch

    def cut_borders(self, blur=BLUR):
        """Farbraender glatt schneiden: Dreiecke, durch die die geglaettete Grenze laeuft, werden genau an ihr geteilt (die Form bleibt gleich).
        Vorher konnte eine Grenze nur auf vorhandenen Dreieckskanten laufen und blieb deshalb gezackt. -> Zahl der geschnittenen Dreiecke"""
        m, n0 = self.mesh, self.mesh.n
        if n0 > TRI_MAX:
            return 0
        only = None
        if self._smooth is not None:                              # seit dem letzten Mal: nur, wo sich etwas geaendert hat
            only = np.nonzero(m.carry(self._smooth, len(self._smooth)) != self.ci)[0]
            if not len(only):
                return 0
        f = self.surface()
        if f.n != n0:
            f = sf.Surface(mc.Frozen(m))
        r = sf.border_field(f, self.ci, float(blur), only=only)
        if r is None or not r[2].any():
            return 0
        u, X, ok = r
        for k in range(len(u) if len(u) > 2 else 1):
            Y = X.copy()
            Y[:, k] = -1.0
            _ch, lo, hi, w = m.cut(X[:, k] - Y.max(1), ok)
            if len(lo):
                X = np.vstack([X, X[lo] * (1.0 - w[:, None]) + X[hi] * w[:, None]])
                ok = np.r_[ok, np.ones(len(lo), bool)]
        F = m.F[:m.n]
        new = m.carry(self.ci, n0)
        q = np.nonzero(ok[F].all(1))[0]
        s = X[F[q]].mean(1)
        good = s.max(1) > 0
        new[q[good]] = u[s[good].argmax(1)]
        self.ci = new.astype(np.uint16)
        self.tidy(CRUMB, np.nonzero(ok[F].any(1))[0])             # Kruemel, die an Spitzen abgeschnitten wurden
        self._touch()
        self._smooth = self.ci.copy()
        return m.n - n0

    def settle_borders(self, dry=False, rounds=2):
        """Farbgrenzen in die Mitte ihrer Rille legen (surface.settle) -> Flaeche (mm2), die die Farbe wechselt. dry: nur messen"""
        f = self.surface()
        if f.n != self.mesh.n:
            f = sf.Surface(mc.Frozen(self.mesh))
        new = self.ci
        for _ in range(1 if dry else rounds):
            new = sf.settle(f, new).astype(np.uint16)
        ch = new != self.ci
        a = float(self.mesh.areas()[ch].sum())
        if not dry and ch.any():
            self.ci = new
            self._touch()
        return a

    def tidy(self, min_area, only=None):
        """Farbflecken unter min_area mm2 an die Nachbarfarbe geben (Luecken fuellen; only = nur diese Dreiecke) -> geaenderte Dreiecke"""
        from hc import texcolor as tx
        m = self.mesh
        t1, t2, e = m.pairs()
        ln = np.linalg.norm(m.P[m.F[t1, (e + 1) % 3]] - m.P[m.F[t1, e]], axis=1)
        new = tx.clean(self.ci, (t1, t2, ln), m.areas(), min_area).astype(np.uint16)
        if only is not None:
            c, new = new, self.ci.copy()
            new[only] = c[only]
        ch = int((new != self.ci).sum())
        if ch:
            self.ci = new
            self._touch()
        return ch

    def forgotten(self, base=(0,), max_area=8.0, axis='x'):
        """Stellen, die beim Malen wahrscheinlich uebersehen wurden (0.1.1; Nutzer fand am Anubis eine braune Stelle im goldenen Streifen):
        kleine, ringsum von anderen Farben umgebene Flecken, die (a) noch die Grundfarbe tragen (base = Farbnummern, 0 = unbemalt) oder
        (b) bei einem sonst gleichseitig bemalten Modell auf der Gegenseite kein Gegenstueck haben.
        -> [dict(area, color, center, tri, around=[(Farbe, Anteil)], why)], groesste zuerst"""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        m, ci = self.mesh, self.ci.astype(np.int64)
        t1, t2, e = m.pairs()
        ln = np.linalg.norm(m.P[m.F[t1, (e + 1) % 3]] - m.P[m.F[t1, e]], axis=1)
        k = ci[t1] == ci[t2]
        n, lb = connected_components(coo_matrix((np.ones(int(k.sum()), np.int8), (t1[k], t2[k])), shape=(m.n, m.n)), directed=False)
        A, C = m.areas(), m.centers()
        ar = np.bincount(lb, weights=A, minlength=n)
        first = np.zeros(n, np.int64)
        first[lb] = ci
        tot = np.bincount(ci, weights=A, minlength=len(self.pal))
        edge = np.bincount(lb[t1[~k]], minlength=n) + np.bincount(lb[t2[~k]], minlength=n)
        cand = np.nonzero((ar >= 0.02) & (ar <= max_area) & (edge > 0) & (ar < 0.2 * tot[first]))[0]
        if not len(cand):
            return []
        rng = np.random.default_rng(0)

        def mirrored(tris, count):
            """Anteil zufaelliger Flaechenpunkte der Dreiecke, deren Spiegelbild auf der Oberflaeche liegt und dieselbe Farbe hat"""
            t = rng.choice(tris, count, p=A[tris] / A[tris].sum())
            b = rng.dirichlet((1.0, 1.0, 1.0), count)
            X = self.mirror_point((m.tris(t) * b[:, :, None]).sum(1), axis)
            hit = [m.closest(x, 0.6) for x in X]
            return sum(1 for h, q in zip(hit, t) if h is not None and ci[h[0]] == ci[q]) / float(count)
        sym = mirrored(np.nonzero(A > 0)[0], 300) > 0.85              # ist das Modell sonst links und rechts gleich bemalt?
        out = []
        isb = np.isin(first, np.asarray(list(base), dtype=np.int64))
        o = np.argsort(lb, kind='stable')
        st = np.searchsorted(lb[o], np.arange(n + 1))
        for c in cand[np.argsort(-ar[cand])].tolist():
            q = o[st[c]:st[c + 1]]
            why = 'Grundfarbe' if isb[c] else None
            if why is None and sym:
                if mirrored(q[A[q] > 0], 12) < 0.34:
                    why = 'kein Gegenstück auf der anderen Seite'
            if why is None:
                continue
            x, y = ~k & (lb[t1] == c), ~k & (lb[t2] == c)
            nb = np.bincount(np.r_[ci[t2[x]], ci[t1[y]]], weights=np.r_[ln[x], ln[y]], minlength=len(self.pal))
            i = int(q[np.argmin(((C[q] - np.average(C[q], axis=0, weights=np.maximum(A[q], 1e-12))) ** 2).sum(1))])
            out.append(dict(area=float(ar[c]), color=self.pal[first[c]], center=C[i].copy(), tri=i, why=why,
                            around=[(self.pal[z], float(nb[z] / nb.sum())) for z in np.argsort(-nb) if nb[z] > 0]))
        return out

    def drop_dust(self, limit=0.2):
        """Farben, die insgesamt weniger als limit mm2 bedecken (kleiner als eine Druckbahn: unsichtbar, kosten aber eine Rolle oder
        Mischung), an ihre Nachbarfarbe geben -> Zahl der entfernten Farben"""
        a = np.bincount(self.ci, weights=self.mesh.areas(), minlength=len(self.pal))
        bad = (a > 0) & (a < limit)
        if not bad.any() or bad.sum() >= (a > 0).sum():
            return 0
        lb = self.ci.astype(np.int64)
        lb[bad[lb]] = -1
        t1, t2, _e = self.mesh.pairs()
        lb = sf._grow(lb, t1, t2, np.zeros(len(t1)), (1.0,))
        left = lb < 0
        lb[left] = int(np.argmax(np.where(bad, 0, a)))
        self.ci = lb.astype(np.uint16)
        self._touch()
        return int(bad.sum())

    def recolor(self, k_old, k_new):
        return self.put(np.nonzero(self.ci == k_old)[0], k_new)

    # ------------------------------------------------------------------ Uebernehmen
    def arrays(self):
        """(Dreiecke in Einheitskoordinaten, Farbe je Dreieck als Liste (None = Objektfarbe) oder None)"""
        m = self.mesh
        F = m.F[:m.n]
        if m.mirror:
            F = F[:, ::-1]
        U = m.V[F]
        cols = np.array(self.pal, dtype=object)[self.ci].tolist() if self.ci.any() else None
        return U, cols

    def source_text(self):
        """Was vor dem ersten Malen da war, als Text fuer params[KEY_SRC]"""
        o = self.o
        old = (o.params or {}).get(KEY_SRC)
        n = self.mesh.n
        if old:
            try:
                d = json.loads(old)
                if d.get('n') == self.n_start:
                    d['n'] = n
                    if 'ci' in d:
                        a = np.frombuffer(zlib.decompress(base64.b64decode(d['ci'])), dtype=np.uint16)
                        d['ci'] = _pack(self.mesh.carry(a, self.n_start))
                    return json.dumps(d, separators=(',', ':'))
            except (ValueError, KeyError, zlib.error):
                pass
        if (o.params or {}).get('painted'):                       # schon bemalt, aber ohne gemerkten Stand: davor war es einfach unbemalt -
            return None                                           # die erste Bemalung ist nicht der "Stand vor dem Malen" (0.1.1)
        if self.had_colors and o.kind == 'mesh':
            return json.dumps(dict(v=1, n=n, pal=self.pal0, ci=_pack(self.mesh.carry(self.ci0, self.n_start))), separators=(',', ':'))
        own = ('painted', KEY_SRC, 'cymk_mix', 'ams', 'ams_hex')
        if (o.kind != 'mesh' or self.mesh.n != self.n_start or any(k not in own for k in o.params or {}) or o.fillet_src is not None
                or o.merge_members or o.wrap or getattr(o, 'recon', None)):
            try:
                t = json.dumps(dict(v=1, n=n, obj=o.to_dict()), separators=(',', ':'))
            except (TypeError, ValueError):
                return None
            return t if len(t) <= SRC_MAX else None
        return None


def _pack(a):
    return base64.b64encode(zlib.compress(np.asarray(a, dtype=np.uint16).tobytes(), 6)).decode('ascii')


def in_poly(q, pts):
    """Punkte (n, 2) im Vieleck (gerade-ungerade)"""
    x, y = q[:, 0], q[:, 1]
    out = np.zeros(len(q), bool)
    m = (x >= pts[:, 0].min()) & (x <= pts[:, 0].max()) & (y >= pts[:, 1].min()) & (y <= pts[:, 1].max())
    k = np.nonzero(m)[0]
    if not len(k):
        return out
    xk, yk = x[k], y[k]
    r = np.zeros(len(k), bool)
    x2, y2 = pts[-1]
    for x1, y1 in pts:
        if y1 != y2:
            c = (y1 > yk) != (y2 > yk)
            r ^= c & (xk < (x2 - x1) * (yk - y1) / (y2 - y1) + x1)
        x2, y2 = x1, y1
    out[k] = r
    return out
