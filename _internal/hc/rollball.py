# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung als echte Rollkugel (morphologisches Oeffnen / Schliessen) mit manifold3d.

Das ist die mathematische Definition der Fillet-Operation in CAD-Kernen (Fusion 360, Blender-Bevel auf glatten
Flaechen): eine Kugel mit Radius r rollt innen an der Oberflaeche entlang; alles, was die Kugel nicht erreicht, wird
abgetragen.
    Oeffnen   (konvexe Kanten, Ecken, Spitzen):  O = (S - B) + B      (Minkowski-Differenz, dann -Summe)
    Schliessen (konkave Kanten):                  C = (S + B) - B
Ebene Flaechen bleiben exakt erhalten, Kanten werden zu Zylinderstreifen, Ecken zu Kugelstuecken, Spitzen werden
automatisch zurueckgenommen - ohne Booleans an Beruehrflaechen (keine Haarlinien) und ohne Ketten-/Knoten-Sonderfaelle.

Die Berechnung laeuft in einem eigenen Prozess (Zeitlimit), damit eine zu schwere Aufgabe die Oberflaeche nicht
einfriert; dann wird ein anderes Verfahren genommen.
"""
import math
import os
import subprocess
import sys
import tempfile
import time

import numpy as np

from . import csg

if csg.HAVE_MANIFOLD:
    mf = csg._mf

MAX_TRIS = 12000            # darueber: zu langsam, Aufrufer nimmt ein anderes Verfahren
COST_BUDGET = 6e6           # Dreiecke * Kugelsegmente^2  (~18 s)
MIN_SEG = 16
MAX_SEG = 64            # 'Sehr fein' (16 Schritte) = 64 Kugelsegmente
TIMEOUT = 40.0              # Sekunden; danach Abbruch und anderes Verfahren
LAST = {'seg': 0, 'time': 0.0, 'info': ''}
CORNER_MODE = 'auto'
EDGE_EXT = 0.01          # Ueberstand der Kantenschneidkoerper an senkrechten Enden
FIN_TAU = 1.5          # Laenge der auslaufenden Rampe an nicht gewaehlten Kanten (in Radien)


def _seg_for(tris, steps):
    seg = min(MAX_SEG, 4 * int(steps))
    seg = min(seg, int(math.sqrt(COST_BUDGET / max(tris, 1))))
    return max(MIN_SEG, seg - seg % 4)


def _expected_loss(edges, r):
    tot = 0.0
    for e in edges:
        if not e['convex']:
            continue
        ph = e['phi']
        tot += math.dist(e['C0'], e['C1']) * r * r * (math.tan(ph / 2.0) - ph / 2.0)
    return tot


def _open(A, ball):
    E = A.minkowski_difference(ball)
    if E.is_empty() or E.status() != mf.Error.NoError:
        return None
    O = E.minkowski_sum(ball)
    if O.is_empty() or O.status() != mf.Error.NoError:
        return None
    return O


def _close(A, ball):
    D = A.minkowski_sum(ball)
    if D.is_empty() or D.status() != mf.Error.NoError:
        return None
    C = D.minkowski_difference(ball)
    if C.is_empty() or C.status() != mf.Error.NoError:
        return None
    return C


def _colorize(verts, tv, polys, colidx):
    """Minkowski verliert die Farb-Eigenschaft: Farbe je Dreieck vom naechsten Originaldreieck."""
    P = verts[tv]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-12
    n = n / np.where(keep, ln, 1.0)[:, None]
    w = np.einsum('ij,ij->i', n, P.mean(axis=1))
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    if len(colors) <= 1:
        ci = np.zeros(len(tv), dtype=int)
    else:
        src = np.asarray([[sum(v[k] for v in p.v) / len(p.v) for k in range(3)] for p in polys], dtype=np.float64)
        scol = np.asarray([colidx.get(p.col, 0) for p in polys], dtype=int)
        cen = P.mean(axis=1)
        ci = np.zeros(len(tv), dtype=int)
        for lo in range(0, len(cen), 512):
            d = ((cen[lo:lo + 512, None, :] - src[None, :, :]) ** 2).sum(-1)
            ci[lo:lo + 512] = scol[np.argmin(d, axis=1)]
    out = []
    Pl, nl, wl = P.tolist(), n.tolist(), w.tolist()
    for i in np.nonzero(keep)[0]:
        t = Pl[i]
        out.append(csg.CPoly([tuple(t[0]), tuple(t[1]), tuple(t[2])], colors[ci[i]], tuple(nl[i]), wl[i]))
    return out


def _compute(vp, tv, r, seg, has_concave, exp_coef, tube, tube_k=1.0):
    """Rechenkern (laeuft in einem eigenen Prozess). -> (verts, tris, genutzter Radius) oder (None, info, 0)."""
    # (Kopie: Felder direkt aus einem Manifold sind schreibgeschuetzt, damit scheitert mf.Mesh - in der EXE ging deshalb der direkte Weg nie)
    mesh = mf.Mesh(vert_properties=np.array(vp, dtype=np.float32), tri_verts=np.array(tv, dtype=np.uint32))
    A = mf.Manifold(mesh)
    if A.status() != mf.Error.NoError or A.is_empty():
        return None, 'Eingabe ungueltig', 0.0
    v0 = A.volume()
    r_use = r
    O = None
    info = ''
    for _try in range(4):
        S = A
        try:
            ball = mf.Manifold.sphere(r_use, seg)
            if has_concave and tube is None:
                S = _close(A, ball) or A
            O = _open(S, ball)
        except Exception as ex:     # noqa
            info = 'Fehler %r' % (ex,)
            O = None
        if O is not None:
            loss = S.volume() - O.volume()
            lim = 3.0 * exp_coef * r_use * r_use + 0.004 * v0
            if loss <= lim and O.volume() > 0.5 * v0:
                break
            info = 'zu viel abgetragen (%.2f > %.2f), Radius kleiner' % (loss, lim)
            O = None
        r_use *= 0.75
        if r_use < 0.05:
            return None, info, 0.0
    if O is None:
        return None, info, 0.0
    if tube is not None:
        # nur in der Naehe der gewaehlten Kanten: abgetragenes Material (A - O) ausserhalb der Roehren wieder zufuegen
        pieces = []
        rad = (1.5 if len(tube) > 1 else 1.15) * tube_k * r_use + 0.05
        sph = np.asarray(mf.Manifold.sphere(rad, 16).to_mesh().vert_properties)[:, :3]
        ang = np.linspace(0.0, 2.0 * math.pi, 24, endpoint=False)
        for (c0, c1) in np.asarray(tube, dtype=np.float64).reshape(-1, 2, 3):
            ax = c1 - c0
            L = float(np.linalg.norm(ax))
            if L < 1e-9:
                continue
            ax = ax / L
            h = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            u = np.cross(ax, h)
            u /= np.linalg.norm(u)
            v = np.cross(ax, u)
            if len(tube) > 1:
                # Kette: Kapseln (Huelle zweier Kugeln) - keine Luecken an den Knicken der Kette
                cap = mf.Manifold.hull_points(np.vstack([sph + c0, sph + c1]))
            else:
                ring = np.asarray([rad * (math.cos(a) * u + math.sin(a) * v) for a in ang])
                cap = mf.Manifold.hull_points(np.vstack([ring + c0, ring + c1]))
            pieces.append(cap)
        if not pieces:
            return None, 'keine Kanten', 0.0
        T = mf.Manifold.batch_boolean(pieces, mf.OpType.Add) if hasattr(mf.Manifold, 'batch_boolean') and hasattr(mf, 'OpType') else None
        if T is None:
            T = pieces[0]
            for q in pieces[1:]:
                T = T + q
        O = A - ((A - O) ^ T)
        if O.status() != mf.Error.NoError or O.is_empty():
            return None, 'Roehren-Schnitt fehlgeschlagen', 0.0
    try:
        O = O.simplify(0.0005 * max(1.0, r_use))
    except Exception:       # noqa
        pass
    m = O.to_mesh()
    return np.asarray(m.vert_properties, dtype=np.float64)[:, :3], np.asarray(m.tri_verts, dtype=np.int64), r_use


def _npz(path, **kw):
    """npz-Datei lesen und SOFORT schließen (0.143.0): np.load hält sie sonst offen, unter Windows scheitert dann das Löschen
    still und die Temp-Ordner der Hilfsprozesse bleiben liegen (beim Nutzer über 17 000 Ordner, 3,8 GB)."""
    with np.load(path, **kw) as z:
        return {k: z[k] for k in z.files}


def _cli(inp, outp):
    d = _npz(inp, allow_pickle=True)
    tube = d['tube'] if bool(d['has_tube']) else None
    res = _compute(d['vp'], d['tv'], float(d['r']), int(d['seg']), bool(d['has_concave']), float(d['exp_coef']), tube,
                   float(d['tube_k']))
    if res[0] is None:
        np.savez(outp, ok=False, info=str(res[1]))
    else:
        np.savez(outp, ok=True, verts=res[0], tris=res[1], r=res[2], info='')


def _run(payload, in_process=False):
    """-> (verts, tris, r) oder None."""
    if in_process:
        res = _compute(payload['vp'], payload['tv'], payload['r'], payload['seg'], payload['has_concave'],
                       payload['exp_coef'], payload['tube'], payload['tube_k'])
        if res[0] is None:
            LAST['info'] = res[1]
            return None
        return res
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp = tempfile.mkdtemp(prefix='hc_roll_')
    fin, fout = os.path.join(tmp, 'in.npz'), os.path.join(tmp, 'out.npz')
    try:
        tube = payload['tube']
        np.savez(fin, vp=payload['vp'], tv=payload['tv'], r=payload['r'], seg=payload['seg'],
                 has_concave=payload['has_concave'], exp_coef=payload['exp_coef'],
                 has_tube=tube is not None, tube_k=payload['tube_k'],
                 tube=np.asarray(tube if tube is not None else [0.0], dtype=np.float64))
        # (bis 0.171.0 mit "-c Programmtext": das kennt nur python.exe, nicht die EXE)
        cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(root, 'honeycad.py')])
        cmd += ['--hc-worker', 'rollball', fin, fout]
        kw = {}
        if os.name == 'nt':
            kw['creationflags'] = 0x08000000        # kein Konsolenfenster
        try:
            from . import busy, worker
            with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw) as p:
                worker.binde(p)
                try:
                    # (seit 0.185.1 nicht mehr blockierend: Anzeige und "Abbrechen" wirken, waehrend gerechnet wird)
                    ende = time.perf_counter() + TIMEOUT
                    while p.poll() is None:
                        if time.perf_counter() > ende:
                            raise subprocess.TimeoutExpired(cmd, TIMEOUT)
                        if busy.tick():
                            raise busy.Cancelled()
                        time.sleep(0.02)
                    if p.returncode != 0:
                        raise OSError('Rueckgabe %s' % p.returncode)
                except BaseException:
                    p.kill()
                    raise
        except subprocess.TimeoutExpired:
            LAST['info'] = 'Zeitueberschreitung (%d s)' % TIMEOUT
            return None
        except Exception as ex:     # noqa
            LAST['info'] = 'Prozess: %r' % (ex,)
            return None
        if not os.path.exists(fout):
            return None
        d = _npz(fout, allow_pickle=True)
        if not bool(d['ok']):
            LAST['info'] = str(d['info'])
            return None
        return d['verts'], d['tris'], float(d['r'])
    finally:
        for f in (fin, fout):
            try:
                os.remove(f)
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass


def round_edges_opening(polys, r, steps=8, min_deg=22.0, progress=None, tube=None):
    """-> (CPoly-Liste, Anzahl Kanten) oder None.
    tube: Liste von Strecken (C0, C1) - dann wird nur dort gerundet (selektive Rundung)."""
    if not csg.HAVE_MANIFOLD or not polys:
        return None
    from . import fillet as F
    t0 = time.time()
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    tris = A.num_tri()
    if tris > MAX_TRIS:
        LAST['info'] = 'zu viele Dreiecke'
        return None
    edges = F.find_sharp_edges(polys, min_deg)
    if not edges:
        return list(polys), 0
    seg = _seg_for(tris, steps)
    LAST['seg'] = seg
    tube_k = max([math.tan(min(e['phi'], math.radians(150)) / 2.0) for e in edges] + [1.0]) if tube is not None else 1.0
    mesh = A.to_mesh()
    payload = dict(vp=np.asarray(mesh.vert_properties, dtype=np.float32), tv=np.asarray(mesh.tri_verts, dtype=np.uint32),
                   r=float(r), seg=int(seg), has_concave=any(not e['convex'] for e in edges),
                   exp_coef=_expected_loss(edges, 1.0), tube=tube, tube_k=tube_k)
    if progress:
        progress(1, 4)
    res = _run(payload)                                     # (seit 0.171.1 auch in der EXE im Hilfsprozess, mit Zeitgrenze)
    if res is None:
        return None
    verts, tv, r_use = res
    out = _colorize(verts, tv, polys, colidx)
    F.LAST['r'] = r_use
    F.LAST['clamped'] = r_use < 0.99 * r
    F.LAST['min_deg'] = min_deg
    LAST['time'] = time.time() - t0
    if progress:
        progress(4, 4)
    return out, len(edges)


def _slerp_dirs(a, b, n):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ang = math.acos(max(-1.0, min(1.0, float(np.dot(a, b)))))
    if ang < 1e-9:
        return [a for _ in range(n + 1)]
    s = math.sin(ang)
    return [(math.sin((1 - k / n) * ang) * a + math.sin(k / n * ang) * b) / s for k in range(n + 1)]


def isolated_edges(edges):
    """True, wenn keine zwei der Kanten einen Endpunkt teilen (einzelne Kanten, keine Kette)."""
    seen = {}
    for e in edges:
        for P in (e['C0'], e['C1']):
            k = (round(P[0], 3), round(P[1], 3), round(P[2], 3))
            seen[k] = seen.get(k, 0) + 1
    return all(v == 1 for v in seen.values())


def round_edges_prisms(polys, r, steps, chosen):
    """Einzelne gerade Kanten exakt runden: je Kante ein Schneidkoerper (Profil = Rollkugel-Kreisbogen, ueber die
    Kantenlaenge gezogen, an den Enden buendig). Die Ecken an den Kantenenden bleiben unveraendert.
    -> (CPoly-Liste, Anzahl) oder None (dann anderes Verfahren)."""
    if not csg.HAVE_MANIFOLD or not polys or not chosen:
        return None
    from . import fillet as F
    if any(not e['convex'] for e in chosen):
        return None
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    v0 = A.volume()
    col = chosen[0].get('col') or polys[0].col
    ci = colidx.setdefault(col, len(colidx))
    cutters = None
    r_use = r
    for _try in range(6):
        cutters = []
        ok = True
        for e in chosen:
            ph = e['phi']
            t = r_use * math.tan(ph / 2.0)
            L = math.dist(e['C0'], e['C1'])
            if 2.0 * t > 0.98 * L:           # Kante zu kurz fuer den Radius
                ok = False
                break
            n1, n2, u1, u2 = (np.asarray(e[k], dtype=float) for k in ('n1', 'n2', 'u1', 'u2'))
            dc = np.asarray(e['dc'], dtype=float)
            T1, T2 = u1 * t, u2 * t
            Cc = T1 - n1 * r_use
            nseg = max(2, int(round(steps * ph / (math.pi / 2.0))))
            arc = [Cc + r_use * d_ for d_ in _slerp_dirs(n1, n2, nseg)]
            dl = 0.05 * r_use + 0.05
            poly = arc + [T2 + n2 * dl, (n1 + n2) * dl, T1 + n1 * dl]
            b1 = u1 / np.linalg.norm(u1)
            b2 = np.cross(dc, b1)
            pts = np.array([(float(np.dot(p, b1)), float(np.dot(p, b2))) for p in poly])
            area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
            if abs(area) < 1e-10:
                ok = False
                break
            if area < 0:
                pts = pts[::-1]
            ext = 0.01
            m = mf.CrossSection([pts]).extrude(L + 2 * ext)
            o = np.asarray(e['C0'], dtype=float) - dc * ext
            M = np.array([[b1[0], b2[0], dc[0], o[0]], [b1[1], b2[1], dc[1], o[1]], [b1[2], b2[2], dc[2], o[2]]])
            m = m.transform(M)
            if m.is_empty():
                ok = False
                break
            mesh = m.to_mesh()
            vp = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3]
            vp4 = np.empty((len(vp), 4), dtype=np.float32)
            vp4[:, :3] = vp
            vp4[:, 3] = ci
            cutters.append(mf.Manifold(mf.Mesh(vert_properties=vp4, tri_verts=np.asarray(mesh.tri_verts, dtype=np.uint32))))
        if ok:
            break
        r_use *= 0.8
        if r_use < 0.05:
            return None
    if not cutters or not ok:
        return None
    U = cutters[0]
    for c in cutters[1:]:
        U = U + c
    B = A - U
    if B.status() != mf.Error.NoError or B.is_empty() or not (0.5 * v0 < B.volume() < v0):
        return None
    try:
        B = B.simplify(0.0005 * max(1.0, r_use))
    except Exception:       # noqa
        pass
    colors = [None] * len(colidx)
    for c_, i in colidx.items():
        colors[i] = c_
    F.LAST['r'] = r_use
    F.LAST['clamped'] = r_use < 0.99 * r
    return csg._from_manifold(B, colors), len(chosen)


def components(edges):
    """Zusammenhaengende Gruppen (ueber gemeinsame Endpunkte) der Kanten -> Liste von Kantenlisten."""
    par = list(range(len(edges)))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    ends = {}
    for i, e in enumerate(edges):
        for P in (e['C0'], e['C1']):
            k = (round(P[0], 3), round(P[1], 3), round(P[2], 3))
            if k in ends:
                par[find(i)] = find(ends[k])
            else:
                ends[k] = i
    groups = {}
    for i, e in enumerate(edges):
        groups.setdefault(find(i), []).append(e)
    return list(groups.values())


def is_smooth_loop(comp, max_turn_deg=25.0):
    """Geschlossener Kantenzug mit sanften Knicken (z.B. facettierter Rand eines runden Lochs)."""
    if len(comp) < 3:
        return False
    cnt = {}
    for e in comp:
        for P in (e['C0'], e['C1']):
            k = (round(P[0], 3), round(P[1], 3), round(P[2], 3))
            cnt[k] = cnt.get(k, 0) + 1
    if any(v != 2 for v in cnt.values()):
        return False
    by = {}
    for e in comp:
        for P in (e['C0'], e['C1']):
            by.setdefault((round(P[0], 3), round(P[1], 3), round(P[2], 3)), []).append(e)
    cm = math.cos(math.radians(max_turn_deg))
    for lst in by.values():
        a, b = lst
        if abs(sum(a['dc'][i] * b['dc'][i] for i in range(3))) < cm:
            return False
    return True


def _with_prop(m, ci):
    mesh = m.to_mesh()
    vp = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3]
    vp4 = np.empty((len(vp), 4), dtype=np.float32)
    vp4[:, :3] = vp
    vp4[:, 3] = ci
    return mf.Manifold(mf.Mesh(vert_properties=vp4, tri_verts=np.asarray(mesh.tri_verts, dtype=np.uint32)))


def _fin(e, V, third, r, steps, ci):
    """Auslaufende Rampe entlang einer Ecken-Kante: der Querschnitt der Kantenrundung wird ab der Wand des Eckenwuerfels
    ueber ~2 r linear auf null verjuengt - so gibt es an unbearbeiteten Kanten keine Stufe. Wird die Kante spaeter
    ebenfalls gerundet, liegt die Rampe vollstaendig im Kantenschneidkoerper (Endergebnis unveraendert)."""
    ph = e['phi']
    t = r * math.tan(ph / 2.0)
    L = math.dist(e['C0'], e['C1'])
    P0, P1 = np.asarray(e['C0'], dtype=float), np.asarray(e['C1'], dtype=float)
    V = np.asarray(V, dtype=float)
    a = (P1 - V) / max(np.linalg.norm(P1 - V), 1e-12) if np.linalg.norm(P0 - V) < 1e-3 else (P0 - V) / max(np.linalg.norm(P0 - V), 1e-12)
    n1, n2, u1, u2 = (np.asarray(e[k], dtype=float) for k in ('n1', 'n2', 'u1', 'u2'))
    s0 = r / max(abs(float(np.dot(third, a))), 0.2)
    tau = min(FIN_TAU * r, 0.45 * L - s0)
    if tau < 0.2 * r:
        return None
    T1, T2 = u1 * t, u2 * t
    Cc = T1 - n1 * r
    nseg = max(2, int(round(steps * ph / (math.pi / 2.0))))
    arc = [Cc + r * d_ for d_ in _slerp_dirs(n1, n2, nseg)]
    dl = 0.05 * r + 0.05
    poly = arc + [T2 + n2 * dl, (n1 + n2) * dl, T1 + n1 * dl]
    b1 = u1 / np.linalg.norm(u1)
    b2 = np.cross(a, b1)
    pts = np.array([(float(np.dot(p, b1)), float(np.dot(p, b2))) for p in poly])
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if abs(area) < 1e-10:
        return None
    if area < 0:
        pts = pts[::-1]
    m = mf.CrossSection([pts]).extrude(tau, 0, 0.0, (0.002, 0.002))
    # Ursprung der Querschnittskoordinaten = Punkt auf der Kante; Lage: ab dem Wuerfel s0 von der Ecke entlang der Kante
    ref = np.asarray(e['C0'], dtype=float)
    o = V + a * s0
    M = np.array([[b1[0], b2[0], a[0], o[0]], [b1[1], b2[1], a[1], o[1]], [b1[2], b2[2], a[2], o[2]]])
    m = m.transform(M)
    if m.is_empty():
        return None
    return _with_prop(m, ci)


def _corner_dome(P, inc, r, seg, ci):
    """Ecke allein (keine angrenzende Kantenrundung): Kuppel ohne Absaetze an den drei scharfen Kanten. Die Kugel laeuft durch
    die drei Kantenpunkte im Abstand 1.8 r von der Ecke; die Ecke selbst wird entlang der Raumdiagonale um etwa 0.6 r
    zurueckgenommen (die exakte Eckenkugel nimmt 0.73 r zurueck) - der Rand der Kuppel liegt auf den Kanten, nichts steht ab."""
    ns = []
    for e in inc:
        for k in ('n1', 'n2'):
            nv = np.asarray(e[k], dtype=float)
            if not any(float(np.dot(nv, q)) > 0.999 for q in ns):
                ns.append(nv)
    if len(ns) != 3:
        return None
    P = np.asarray(P, dtype=float)
    u = -(ns[0] + ns[1] + ns[2])
    if np.linalg.norm(u) < 1e-6:
        return None
    u = u / np.linalg.norm(u)
    L = 1.8 * r
    dl = 0.05 * r + 0.05
    Es, Eo = [], []
    for e in inc:
        o_ = np.asarray(e['C1'], dtype=float) if math.dist(e['C0'], P) < 1e-3 else np.asarray(e['C0'], dtype=float)
        a = (o_ - P) / np.linalg.norm(o_ - P)
        E = P + a * L
        Es.append(E)
        Eo.append(E + dl * (np.asarray(e['n1'], dtype=float) + np.asarray(e['n2'], dtype=float)))
    g = float(np.mean([np.dot(E - P, u) for E in Es]))
    rho = float(np.mean([np.linalg.norm((E - P) - u * np.dot(E - P, u)) for E in Es]))
    delta = 0.6 * r
    if g <= delta + 1e-6:
        return None
    s = (g * g + rho * rho - delta * delta) / (2.0 * (g - delta))
    Cc = P + u * s
    R = max(s - delta, max(float(np.linalg.norm(E - Cc)) for E in Es)) * 1.0005
    Vo = P + dl * (ns[0] + ns[1] + ns[2])
    tet = mf.Manifold.hull_points(np.asarray([Vo] + Eo))
    ball = mf.Manifold.sphere(R, seg).translate([float(Cc[0]), float(Cc[1]), float(Cc[2])])
    cut = tet - ball
    if cut.is_empty():
        return None
    return _with_prop(cut, ci)


def _corner_cutter(P, inc, r, seg, ci, steps=6, fin_edges=()):
    """Ecke (Punkt P, inc = die dort zusammentreffenden Kanten): abgetragen wird der Bereich zwischen den drei Flaechen und
    den drei um r nach innen verschobenen Parallelebenen, abzueglich der Kugel (Radius r), die alle drei Flaechen
    beruehrt - genau das Kugelstueck, das beim Runden aller drei Kanten mit r entsteht (passt zu den Kantenrundungen)."""
    ns = []
    for e in inc:
        for k in ('n1', 'n2'):
            nv = np.asarray(e[k], dtype=float)
            if not any(float(np.dot(nv, q)) > 0.999 for q in ns):
                ns.append(nv)
    if len(ns) != 3:
        return None
    N = np.array(ns)
    if abs(np.linalg.det(N)) < 1e-3:
        return None
    P = np.asarray(P, dtype=float)
    Cc = P + np.linalg.solve(N, -r * np.ones(3))      # Abstand r zu allen drei Flaechen (innen)
    dl = 0.05 * r + 0.05
    pts = []
    for a in (-dl, r):
        for b in (-dl, r):
            for c in (-dl, r):
                pts.append(P + np.linalg.solve(N, -np.array([a, b, c])))
    box = mf.Manifold.hull_points(np.asarray(pts))
    ball = mf.Manifold.sphere(r * 1.0, seg).translate([float(Cc[0]), float(Cc[1]), float(Cc[2])])
    cut = box - ball
    if cut.is_empty():
        return None
    cut = _with_prop(cut, ci)
    for e in fin_edges:
        third = next((nv for nv in ns if float(np.dot(nv, np.asarray(e['n1']))) < 0.999 and float(np.dot(nv, np.asarray(e['n2']))) < 0.999), None)
        if third is None:
            continue
        f = _fin(e, P, third, r, steps, ci)
        if f is not None:
            cut = cut + f
    return cut


def _edge_cutter(e, r, steps, ci, endcuts=(None, None)):
    ph = e['phi']
    t = r * math.tan(ph / 2.0)
    L = math.dist(e['C0'], e['C1'])
    if 2.0 * t > 0.98 * L and not (endcuts[0] is not None and endcuts[1] is not None) and not e.get('_chain'):
        return None
    n1, n2, u1, u2 = (np.asarray(e[k], dtype=float) for k in ('n1', 'n2', 'u1', 'u2'))
    dc = np.asarray(e['dc'], dtype=float)
    T1, T2 = u1 * t, u2 * t
    sg = 1.0 if e.get('convex', True) else -1.0         # konkav: Fuellkoerper (Kugel liegt ausserhalb des Materials)
    Cc = T1 - sg * n1 * r
    nseg = max(2, int(round(steps * ph / (math.pi / 2.0))))
    arc = [Cc + r * d_ for d_ in _slerp_dirs(sg * n1, sg * n2, nseg)]
    dl = 0.05 * r + 0.05
    poly = arc + [T2 + sg * n2 * dl, sg * (n1 + n2) * dl, T1 + sg * n1 * dl]
    b1 = u1 / np.linalg.norm(u1)
    b2 = np.cross(dc, b1)
    pts = np.array([(float(np.dot(p, b1)), float(np.dot(p, b2))) for p in poly])
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if abs(area) < 1e-10:
        return None
    if area < 0:
        pts = pts[::-1]
    # Enden: an einer schraegen Endflaeche (z.B. Sechskant) wird der Schneidkoerper verlaengert und an der Ebene dieser
    # Flaeche beschnitten, sonst bliebe am Ende ein Keil stehen; senkrechte Endflaeche: leicht verlaengert (0.01)
    ext = [EDGE_EXT * max(1.0, r), EDGE_EXT * max(1.0, r)]
    for k in (0, 1):
        if endcuts[k] is not None:
            ext[k] = 4.0 * r
    m = mf.CrossSection([pts]).extrude(L + ext[0] + ext[1])
    o = np.asarray(e['C0'], dtype=float) - dc * ext[0]
    M = np.array([[b1[0], b2[0], dc[0], o[0]], [b1[1], b2[1], dc[1], o[1]], [b1[2], b2[2], dc[2], o[2]]])
    m = m.transform(M)
    if m.is_empty():
        return None
    for k in (0, 1):
        if endcuts[k] is not None:
            n3, Q = endcuts[k]
            m = m.trim_by_plane((-float(n3[0]), -float(n3[1]), -float(n3[2])), -(float(np.dot(n3, Q)) + 0.002))
            if m.is_empty():
                return None
    return _with_prop(m, ci)


def _end_cuts(e, all_edges):
    """Je Kantenende: (Normale der dritten Flaeche, Endpunkt), wenn dort genau eine dritte Flaeche anschliesst und sie
    nicht senkrecht zur Kante steht - sonst None."""
    if not e.get('convex', True):
        return (None, None)
    dc = np.asarray(e['dc'], dtype=float)
    n1, n2 = np.asarray(e['n1'], dtype=float), np.asarray(e['n2'], dtype=float)
    out = []
    for Q in (e['C0'], e['C1']):
        thirds = []
        for f in all_edges or []:
            if f is e:
                continue
            if min(math.dist(f['C0'], Q), math.dist(f['C1'], Q)) > 1e-3:
                continue
            if not f.get('convex', True):
                thirds = None
                break
            if joint_is_reflex(e, f, Q):
                thirds = None          # einspringender Knick: Ende buendig, der Keil kommt aus _joint_wedge
                break
            for k in ('n1', 'n2'):
                nv = np.asarray(f[k], dtype=float)
                if float(np.dot(nv, n1)) > 0.999 or float(np.dot(nv, n2)) > 0.999:
                    continue
                if not any(float(np.dot(nv, q)) > 0.999 for q in thirds):
                    thirds.append(nv)
        if thirds is None or len(thirds) != 1 or abs(float(np.dot(thirds[0], dc))) > 0.999:
            out.append(None)
        else:
            out.append((thirds[0], np.asarray(Q, dtype=float)))
    return tuple(out)


def _joint_wedge(V, e1, e2, a, r, steps, ci):
    """Einspringender Knick (Lochrand, z.B. Sechskant- oder Rundloch): zwei gerundete Randkanten e1, e2 treffen sich an V und
    knicken dort nach aussen weg (Material ausserhalb des Knicks). Zwischen den beiden Schneidkoerpern bleibt ein Keil stehen; er
    wird durch Drehen des Rundungsprofils um die Achse a (Schnittgerade der beiden Wandebenen) durch V entfernt - wie die
    Rollkugel um die Lochecke. -> Manifold | None"""
    V = np.asarray(V, dtype=float)
    a = np.asarray(a, dtype=float)
    a = a / max(np.linalg.norm(a), 1e-12)
    hs = []
    for e in (e1, e2):
        dc = np.asarray(e['dc'], dtype=float)
        if abs(float(np.dot(a, dc))) > 0.35:
            return None
        h = np.asarray(e['u1'], dtype=float) + np.asarray(e['u2'], dtype=float)
        h = h - a * float(np.dot(h, a))
        nh = np.linalg.norm(h)
        if nh < 1e-9:
            return None
        hs.append(h / nh)
    h1, h2 = hs
    cs_ = float(np.clip(np.dot(h1, h2), -1.0, 1.0))
    theta = math.degrees(math.acos(cs_))
    if theta < 1.0 or theta > 175.0:
        return None
    sg = 1.0 if float(np.dot(np.cross(h1, h2), a)) > 0 else -1.0
    ph = e1['phi']
    t = r * math.tan(ph / 2.0)
    n1, n2, u1, u2 = (np.asarray(e1[k], dtype=float) for k in ('n1', 'n2', 'u1', 'u2'))
    T1, T2 = u1 * t, u2 * t
    Cc = T1 - n1 * r
    nseg = max(2, int(round(steps * ph / (math.pi / 2.0))))
    arc = [Cc + r * d_ for d_ in _slerp_dirs(n1, n2, nseg)]
    dl = 0.05 * r + 0.05
    poly = arc + [T2 + n2 * dl, (n1 + n2) * dl, T1 + n1 * dl]
    pts = np.array([(float(np.dot(p_, h1)), float(sg * np.dot(p_, a))) for p_ in poly])
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if abs(area) < 1e-10:
        return None
    if area < 0:
        pts = pts[::-1]
    segs = max(8, int(round(360.0 / theta * max(2, steps * theta / 90.0))))
    m = mf.Manifold.revolve(mf.CrossSection([pts]), segs, theta + 0.0)
    if m.is_empty():
        return None
    zl = sg * a
    yl = np.cross(zl, h1)
    M = np.array([[h1[0], yl[0], zl[0], V[0]], [h1[1], yl[1], zl[1], V[1]], [h1[2], yl[2], zl[2], V[2]]])
    m = m.transform(M)
    if m.is_empty():
        return None
    return _with_prop(m, ci)


def _shared_face(e1, e2):
    """(Schluessel der gemeinsamen Flaeche in e1, in e2) oder None."""
    for k1 in ('n1', 'n2'):
        for k2 in ('n1', 'n2'):
            if float(np.dot(np.asarray(e1[k1], dtype=float), np.asarray(e2[k2], dtype=float))) > 0.999:
                return k1, k2
    return None


def _far_end(e, V):
    return e['C1'] if math.dist(e['C0'], V) < 1e-3 else e['C0']


def joint_is_reflex(e1, e2, V):
    """True, wenn die Kanten e1, e2 an V an einer gemeinsamen Flaeche einen einspringenden (nach aussen weg knickenden) Knick
    bilden (Lochrand): der andere Endpunkt liegt auf der Aussenseite der jeweils anderen Kante."""
    sf = _shared_face(e1, e2)
    if sf is None:
        return False
    uf1 = np.asarray(e1['u1'] if sf[0] == 'n1' else e1['u2'], dtype=float)
    uf2 = np.asarray(e2['u1'] if sf[1] == 'n1' else e2['u2'], dtype=float)
    q = np.asarray(V, dtype=float)
    d12 = float(np.dot(np.asarray(_far_end(e2, V), dtype=float) - q, uf1))
    d21 = float(np.dot(np.asarray(_far_end(e1, V), dtype=float) - q, uf2))
    return d12 < -1e-6 or d21 < -1e-6


def _reflex_vertices(chosen, all_edges, same):
    """Punkte, an denen genau zwei gewaehlte konvexe Kanten einer Flaeche einspringend zusammenstossen -> [(V, e1, e2, Achse)]."""
    def vk(P):
        return (round(P[0], 3), round(P[1], 3), round(P[2], 3))
    inc = {}
    for c in chosen:
        if not c.get('convex', True):
            continue
        for Q in (c['C0'], c['C1']):
            inc.setdefault(vk(Q), []).append(c)
    out = []
    for q, lst in inc.items():
        if len(lst) != 2:
            continue
        e1, e2 = lst
        if not joint_is_reflex(e1, e2, q):
            continue
        sf = _shared_face(e1, e2)
        w1 = np.asarray(e1['n2'] if sf[0] == 'n1' else e1['n1'], dtype=float)
        w2 = np.asarray(e2['n2'] if sf[1] == 'n1' else e2['n1'], dtype=float)
        ax = np.cross(w1, w2)
        if np.linalg.norm(ax) < 1e-6:
            continue
        out.append((q, e1, e2, ax))
    return out


def round_exact(polys, r, steps, chosen, corners=(), all_edges=None):
    """Gewaehlte gerade Kanten (Schneidkoerper mit Rollkugel-Profil, Enden buendig) und Ecken (Kugelstueck bzw. Kuppel) in
    EINEM Durchgang aus dem scharfen Netz schneiden: Reihenfolge der Auswahl spielt keine Rolle, Kanten und Ecken passen
    zusammen. Jede Kante (e['_r'], e['_steps']) und jede Ecke ((P, r, steps)) kann ihren eigenen Radius haben.
    -> (CPoly-Liste, Anzahl) oder None."""
    if not csg.HAVE_MANIFOLD or not polys or not (chosen or corners):
        return None
    from . import fillet as F
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    v0 = A.volume()
    col = (chosen[0].get('col') if chosen else None) or polys[0].col
    ci = colidx.setdefault(col, len(colidx))
    items = []
    for c_ in corners:
        if len(c_) == 3 and not isinstance(c_[0], (int, float)):
            items.append((tuple(c_[0]), float(c_[1]), int(c_[2])))
        else:
            items.append((tuple(c_), float(r), int(steps)))
    inc_of = {}
    for P, rc, sc_ in items:
        inc = [e for e in (all_edges or []) if min(math.dist(e['C0'], P), math.dist(e['C1'], P)) < 1e-3]
        if len(inc) != 3:
            return None
        if any(not e['convex'] for e in inc):
            if sum(1 for e in inc if not e['convex']) == 1:
                continue            # einspringende Ecke: Keil (_joint_wedge) an den beiden gerundeten Randkanten
            return None
        inc_of[P] = (inc, rc, sc_)

    def same(e, f):
        return min(math.dist(e['C0'], f['C0']) + math.dist(e['C1'], f['C1']),
                   math.dist(e['C0'], f['C1']) + math.dist(e['C1'], f['C0'])) < 2e-3
    cutters, fillers, fac, ok = [], [], 1.0, False
    for _try in range(6):
        cutters, fillers = [], []
        ok = True
        for e in chosen:
            c = _edge_cutter(e, e.get('_r', r) * fac, e.get('_steps', steps), ci, _end_cuts(e, all_edges))
            if c is None:
                ok = False
                break
            (cutters if e.get('convex', True) else fillers).append(c)
        if ok:
            for V_, w1, w2, w3 in _reflex_vertices(chosen, all_edges, same):
                if abs(w1.get('_r', r) - w2.get('_r', r)) > 1e-6:
                    ok = False
                    break
                wc = _joint_wedge(V_, w1, w2, w3, w1.get('_r', r) * fac, w1.get('_steps', steps), ci)
                if wc is None:
                    ok = False
                    break
                cutters.append(wc)
        if ok:
            for P, (inc, rc, sc_) in inc_of.items():
                rr = rc * fac
                seg = max(16, 4 * int(sc_))
                minlen = min(math.dist(e['C0'], e['C1']) for e in inc)
                if rr > 0.9 * minlen:
                    ok = False
                    break
                adj_r = [f.get('_r', r) for e in inc for f in chosen if same(e, f)]
                adj = bool(adj_r) and CORNER_MODE != 'dome'
                if adj:
                    # angrenzende gewaehlte Kanten bestimmen den Eckenradius (sonst Stufen/Dornen am Uebergang)
                    rr = (max(adj_r) if CORNER_MODE == 'max' else min(adj_r)) * fac
                    seg = max(16, 4 * int(sc_))
                if not adj and rr * 1.8 > 0.45 * minlen:
                    ok = False
                    break
                fin_e = [e for e in inc if not any(same(e, f) for f in chosen)]
                c = (_corner_cutter(P, inc, rr, seg, ci, sc_, fin_e) if adj else _corner_dome(P, inc, rr, seg, ci))
                if c is None:
                    ok = False
                    break
                cutters.append(c)
        if ok:
            break
        fac *= 0.8
        if fac < 0.05:
            return None
    if not ok or not (cutters or fillers):
        return None
    base = A
    if fillers:
        Fm = fillers[0]
        for c in fillers[1:]:
            Fm = Fm + c
        base = A + Fm
    B = base
    if cutters:
        U = cutters[0]
        for c in cutters[1:]:
            U = U + c
        B = base - U
    if B.status() != mf.Error.NoError or B.is_empty() or not (0.5 * v0 < B.volume() < 1.05 * v0):
        return None
    r_ref = max([e.get('_r', r) for e in chosen] + [v[1] for v in items] + [0.05])
    colors = [None] * len(colidx)
    for c_, i in colidx.items():
        colors[i] = c_
    out = None
    for k_ in (0.0005, 0.003, 0.01, 0.03, 0.06):
        # Ergebnis muss als Polygonliste wieder ein geschlossener Koerper sein (entartete Winzigdreiecke fallen sonst weg)
        try:
            Bs = B.simplify(k_ * max(1.0, r_ref * fac)) if k_ > 0 else B
        except Exception:       # noqa
            continue
        cand = csg._from_manifold(Bs, colors)
        if csg._to_manifold(cand, {}) is not None:
            out = cand
            break
    if out is None:
        return None
    F.LAST['r'] = r_ref * fac
    F.LAST['clamped'] = fac < 0.99
    return out, len(chosen) + len(inc_of)

