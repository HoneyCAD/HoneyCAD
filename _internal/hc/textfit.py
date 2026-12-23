# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Auto-Anpassung: Text schmiegt sich an die Oberflaeche anderer Objekte (wie "Text auf Flaeche" in Slicern).

Ablauf (alles numpy):
1. Surface: Dreiecke der Zielobjekte (Weltkoordinaten), auf die Umgebung des Ankers beschnitten; Strahltest vieler Strahlen zugleich.
2. fit_grid: vom Ankerpunkt aus wird die Flaeche abgelaufen - erst entlang der Leserichtung (nach links und rechts), dann von jedem
   dieser Punkte nach oben und unten. Jeder Schritt geht ein Stueck in der Tangentialebene und faellt dann entlang der Normale auf
   die Flaeche zurueck (Bogenlaenge bleibt erhalten: der Text wickelt sich z. B. sauber um einen Zylinder). Hindernisse voraus
   (Innenecke) und Kanten (Aussenecke, z. B. Quaderkante) werden mitgenommen; wo die Flaeche endet, laeuft der Text gerade weiter.
3. wrap: Das in Rasterzellen geschnittene Textnetz (textbend.sliced) wird bilinear auf das Raster gelegt; die Dicke steht entlang
   der Flaechennormale, 'depth' mm tief im Objekt.
"""
import math

import numpy as np

from . import textbend

INF = 1e30


def world_tris(o):
    """Dreiecke eines Objekts in Weltkoordinaten als Feld (T, 3, 3); je Objektstand gecacht."""
    c = o._cache.get('np_tris')
    if c is not None:
        return c
    A = None
    if o.kind in ('mesh', 'group'):
        from . import npmesh
        base = o.base_polys()
        if len(base) > npmesh.NP_LIMIT:
            U = npmesh.tri_array(base).astype(np.float64)
            s = np.asarray([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
            R = np.asarray(o.rot_mat(), dtype=np.float64)
            A = (U * s) @ R.T + np.asarray(o.pos, dtype=np.float64)
    if A is None:
        tris = o.pick_tris()
        A = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3) if tris else np.zeros((0, 3, 3))
    o._cache['np_tris'] = A
    return A


class Surface:
    def __init__(self, objs=(), tris=None):
        if tris is None:
            parts = [world_tris(o) for o in objs]
            parts = [p for p in parts if len(p)]
            tris = np.concatenate(parts) if parts else np.zeros((0, 3, 3))
        A = tris
        self.A = A
        self.v0 = A[:, 0]
        self.e1 = A[:, 1] - A[:, 0]
        self.e2 = A[:, 2] - A[:, 0]
        n = np.cross(self.e1, self.e2)
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-14
        self.v0, self.e1, self.e2, n, ln = self.v0[ok], self.e1[ok], self.e2[ok], n[ok], ln[ok]
        self.n = n / ln[:, None]
        self.A = self.A[ok]
        self.count = len(self.v0)
        self.lo = self.A.min(1) if self.count else np.zeros((0, 3))
        self.hi = self.A.max(1) if self.count else np.zeros((0, 3))

    def near(self, center, radius):
        """Nur die Dreiecke in der Umgebung (Huellquader naeher als radius) - fuer das schnelle Ablaufen der Flaeche."""
        if not self.count:
            return self
        c = np.asarray(center, dtype=np.float64)
        keep = np.all((self.lo - radius <= c) & (self.hi + radius >= c), axis=1)
        return Surface(tris=self.A[keep])

    def cast(self, O, D, tmax, tmin=1e-7):
        """Strahlen O + t*D (D normiert). -> (t (m,), Normale (m,3) dem Strahl entgegen); t = INF ohne Treffer.
        Schnell auch bei vielen Dreiecken: erst Huellquader-Test (Strahlstueck gegen Dreieck), der genaue Test nur fuer die
        wenigen verbleibenden Paare."""
        O = np.asarray(O, dtype=np.float64).reshape(-1, 3)
        D = np.asarray(D, dtype=np.float64).reshape(-1, 3)
        m = len(O)
        t_out = np.full(m, INF)
        n_out = np.zeros((m, 3))
        if self.count == 0 or m == 0:
            return t_out, n_out
        tmax = np.broadcast_to(np.asarray(tmax, dtype=np.float64), (m,))
        E = O + D * np.minimum(tmax, 1e7)[:, None]
        smin = np.minimum(O, E) - 1e-6
        smax = np.maximum(O, E) + 1e-6
        cand = np.nonzero(np.all((self.lo <= smax.max(0)) & (self.hi >= smin.min(0)), axis=1))[0]
        if not len(cand):
            return t_out, n_out
        lo, hi = self.lo[cand], self.hi[cand]
        chunk = max(1, int(3000000 // len(cand)))
        for a in range(0, m, chunk):
            b = min(m, a + chunk)
            mask = np.all((smin[a:b, None, :] <= hi[None, :, :]) & (smax[a:b, None, :] >= lo[None, :, :]), axis=2)
            ri, ti = np.nonzero(mask)
            if not len(ri):
                continue
            ri += a
            ti = cand[ti]
            d = D[ri]
            e1, e2 = self.e1[ti], self.e2[ti]
            px = d[:, 1] * e2[:, 2] - d[:, 2] * e2[:, 1]
            py = d[:, 2] * e2[:, 0] - d[:, 0] * e2[:, 2]
            pz = d[:, 0] * e2[:, 1] - d[:, 1] * e2[:, 0]
            det = e1[:, 0] * px + e1[:, 1] * py + e1[:, 2] * pz
            good = np.abs(det) > 1e-14
            inv = np.where(good, 1.0 / np.where(good, det, 1.0), 0.0)
            S = O[ri] - self.v0[ti]
            u = (S[:, 0] * px + S[:, 1] * py + S[:, 2] * pz) * inv
            qx = S[:, 1] * e1[:, 2] - S[:, 2] * e1[:, 1]
            qy = S[:, 2] * e1[:, 0] - S[:, 0] * e1[:, 2]
            qz = S[:, 0] * e1[:, 1] - S[:, 1] * e1[:, 0]
            v = (d[:, 0] * qx + d[:, 1] * qy + d[:, 2] * qz) * inv
            t = (e2[:, 0] * qx + e2[:, 1] * qy + e2[:, 2] * qz) * inv
            e = 1e-7
            hit = good & (u >= -e) & (v >= -e) & (u + v <= 1 + e) & (t > tmin) & (t < tmax[ri])
            if not hit.any():
                continue
            ri, ti, t = ri[hit], ti[hit], t[hit]
            np.minimum.at(t_out, ri, t)
            first = t <= t_out[ri]
            n_out[ri[first]] = self.n[ti[first]]
        flip = np.einsum('ij,ij->i', n_out, D) > 0
        n_out[flip] = -n_out[flip]
        return t_out, n_out


def _norm(v):
    ln = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(ln > 1e-12, ln, 1.0)


def _transport(t, n, n2):
    """Richtung t von der Tangentialebene (Normale n) in die neue (Normale n2) drehen (kuerzeste Drehung n -> n2)."""
    k = np.cross(n, n2)
    s = np.linalg.norm(k, axis=1, keepdims=True)
    c = np.einsum('ij,ij->i', n, n2)[:, None]
    ks = k / np.where(s > 1e-9, s, 1.0)
    rot = t * c + np.cross(ks, t) * s + ks * np.einsum('ij,ij->i', ks, t)[:, None] * (1 - c)
    out = np.where(s > 1e-9, rot, t)
    out = out - n2 * np.einsum('ij,ij->i', out, n2)[:, None]
    return _norm(out)


def _step(surf, p, n, t, h):
    """Ein Schritt der Laenge h ueber die Flaeche fuer viele Laeufer zugleich. -> (p2, n2, t2)"""
    t = _norm(t - n * np.einsum('ij,ij->i', t, n)[:, None])
    m = len(p)
    lift = h * 1.5 + 0.3
    drop = h * 3.0 + 1.0
    p2 = p + t * h                         # ohne Flaeche: gerade weiter
    n2 = n.copy()
    done = np.zeros(m, dtype=bool)
    # 1) Hindernis voraus (Innenecke / ansteigende Flaeche): Strahl knapp ueber der Flaeche entlang t
    d0 = min(0.25 * h, 0.2)
    tt, nn = surf.cast(p + n * d0, t, h)
    hit = tt < INF
    if hit.any():
        p2[hit] = (p + n * d0 + t * tt[:, None])[hit]
        n2[hit] = nn[hit]
        done |= hit
    # 2) Normalfall: ein Stueck voraus von oben auf die Flaeche fallen
    todo = ~done
    if todo.any():
        O = p[todo] + t[todo] * h + n[todo] * lift
        tt, nn = surf.cast(O, -n[todo], lift + drop)
        hit = tt < INF
        idx = np.nonzero(todo)[0][hit]
        p2[idx] = (O - n[todo] * tt[:, None])[hit]
        n2[idx] = nn[hit]
        done[idx] = True
    # 3) Aussenkante (z. B. Quaderkante): von unterhalb der Kante zurueck auf die Seitenwand
    todo = ~done
    if todo.any():
        O = p[todo] + t[todo] * h - n[todo] * min(h, 1.0)
        tt, nn = surf.cast(O, -t[todo], h * 2.0)
        hit = tt < INF
        idx = np.nonzero(todo)[0][hit]
        p2[idx] = (O - t[todo] * tt[:, None])[hit]
        n2[idx] = nn[hit]
    return p2, n2, _transport(t, n, n2)


def frame(N, rot_deg=0.0):
    """Leserichtung U und Buchstaben-Oben V zur Flaechennormale N: an Waenden waagrecht/senkrecht, auf Decken/Boeden entlang X.
    rot_deg dreht den Text auf der Flaeche."""
    N = _norm(np.asarray(N, dtype=np.float64).reshape(1, 3))[0]
    if abs(N[2]) < 0.95:
        U = np.cross((0.0, 0.0, 1.0), N)
    else:
        U = np.asarray((1.0, 0.0, 0.0)) - N * N[0]
    U = U / max(1e-12, np.linalg.norm(U))
    a = math.radians(rot_deg)
    if abs(a) > 1e-12:
        U = U * math.cos(a) + np.cross(N, U) * math.sin(a)
    V = np.cross(N, U)
    return N, U, V


def fit_grid(surf, P, N, U, w, h, g):
    """Raster von Flaechenpunkten und Normalen unter dem Text: P[i, j], Nn[i, j] mit i = 0..nx (entlang der Leserichtung),
    j = 0..ny (Buchstabenhoehe); der Anker liegt in der Mitte."""
    nx = 2 * max(1, int(math.ceil(w / 2.0 / g)))
    ny = 2 * max(1, int(math.ceil(h / 2.0 / g)))
    gx, gy = w / nx, h / ny
    P = np.asarray(P, dtype=np.float64)
    N = _norm(np.asarray(N, dtype=np.float64).reshape(1, 3))[0]
    U = np.asarray(U, dtype=np.float64)
    U = U - N * float(np.dot(U, N))
    U = U / max(1e-12, np.linalg.norm(U))
    cx = nx // 2
    Px = np.zeros((nx + 1, 3))
    Nx = np.zeros((nx + 1, 3))
    Ux = np.zeros((nx + 1, 3))
    Px[cx], Nx[cx], Ux[cx] = P, N, U
    p = np.stack([P, P])
    n = np.stack([N, N])
    t = np.stack([U, -U])
    for k in range(1, cx + 1):
        p, n, t = _step(surf, p, n, t, gx)
        Px[cx + k], Nx[cx + k], Ux[cx + k] = p[0], n[0], t[0]
        Px[cx - k], Nx[cx - k], Ux[cx - k] = p[1], n[1], -t[1]
    cy = ny // 2
    G = np.zeros((nx + 1, ny + 1, 3))
    Gn = np.zeros((nx + 1, ny + 1, 3))
    G[:, cy], Gn[:, cy] = Px, Nx
    Vx = _norm(np.cross(Nx, Ux))
    p = np.concatenate([Px, Px])
    n = np.concatenate([Nx, Nx])
    t = np.concatenate([Vx, -Vx])
    for k in range(1, cy + 1):
        p, n, t = _step(surf, p, n, t, gy)
        G[:, cy + k], Gn[:, cy + k] = p[:nx + 1], n[:nx + 1]
        G[:, cy - k], Gn[:, cy - k] = p[nx + 1:], n[nx + 1:]
    return G, Gn


def grid_step(w, h):
    return max(0.6, min(4.0, max(w, h) / 48.0))


def wrap_points(V, d0, surf, P, N, U, depth=0.3, g=None):
    """Punkte V (n,3) des geraden Textes (mm, Mitte im Ursprung) genauso auf die Flaeche legen wie wrap() den Text selbst -
    fuer die gerundete Fassung des Textes (Kanten vorher hoechstens grid_step lang teilen). -> Weltpunkte (n,3)"""
    w, h, t = (float(v) for v in d0)
    g = g or grid_step(w, h)
    G, Gn = fit_grid(surf, P, N, U, w, h, g)
    nx, ny = G.shape[0] - 1, G.shape[1] - 1
    V = np.asarray(V, dtype=np.float64)
    fx = np.clip((V[:, 0] + w / 2.0) / (w / nx), 0.0, nx)
    fy = np.clip((V[:, 1] + h / 2.0) / (h / ny), 0.0, ny)
    i = np.minimum(fx.astype(np.int64), nx - 1)
    j = np.minimum(fy.astype(np.int64), ny - 1)
    a = (fx - i)[:, None]
    b = (fy - j)[:, None]

    def bil(A):
        return (A[i, j] * (1 - a) * (1 - b) + A[i + 1, j] * a * (1 - b) + A[i, j + 1] * (1 - a) * b + A[i + 1, j + 1] * a * b)
    return bil(G) + _norm(bil(Gn)) * (V[:, 2] + t / 2.0 - float(depth))[:, None]


def wrap(unit, d0, surf, P, N, U, depth=0.3, g=None):
    """Text (Einheitsnetz `unit`, gerade Masse d0) am Punkt P auf die Flaeche legen.
    -> (V_welt (N,3), counts) - Polygone wie textbend.to_polys."""
    w, h, t = (float(v) for v in d0)
    g = g or grid_step(w, h)
    G, Gn = fit_grid(surf, P, N, U, w, h, g)
    nx, ny = G.shape[0] - 1, G.shape[1] - 1
    V, counts = textbend.sliced(unit, d0, nx, ny)
    fx = np.clip((V[:, 0] + w / 2.0) / (w / nx), 0.0, nx)
    fy = np.clip((V[:, 1] + h / 2.0) / (h / ny), 0.0, ny)
    i = np.minimum(fx.astype(np.int64), nx - 1)
    j = np.minimum(fy.astype(np.int64), ny - 1)
    a = (fx - i)[:, None]
    b = (fy - j)[:, None]

    def bil(A):
        return (A[i, j] * (1 - a) * (1 - b) + A[i + 1, j] * a * (1 - b) + A[i, j + 1] * (1 - a) * b + A[i + 1, j + 1] * a * b)
    Pb = bil(G)
    Nb = _norm(bil(Gn))
    out = Pb + Nb * (V[:, 2] + t / 2.0 - float(depth))[:, None]
    return out, counts
