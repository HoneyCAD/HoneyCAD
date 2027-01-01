# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Stellen aus einer grossen Figur heraustrennen, ohne jedes Mal die ganze Figur zu rechnen (seit 0.192.0: alle Fenster einer Lampe auf einmal). Jede Stelle
bekommt einen kleinen, geschlossenen Ausschnitt. Der ist selbst ein Koerper (body.Body) und wird genauso gerechnet wie eine einzelne Stelle. Viele Stellen
teilen sich Hilfsprozesse (farm.py), denn die Volumenrechnung nutzt je Prozess nur einen Kern. Kommen sich danach zwei Fuesse zu nahe, wird der kleinere
noch einmal gerechnet und kennt dann den anderen (Foot). Am Ende kommt alles in einem Zug ins grosse Netz."""
import types

import numpy as np
from scipy.spatial import cKDTree

from hc import bigmesh

from . import cavity, cut as cu, farm, near

GROUP = 3                     # so viele Stellen teilen sich einen groben Ausschnitt (ein Auftrag)
CREW = 5                      # ab so vielen Stellen lohnen Hilfsprozesse
RIM = 4.5                     # mm: so weit bleiben Fuss und Tasche vom Rand des Ausschnitts weg, sonst ist er zu klein
THIN = 0.5                    # mm: weniger Wand zwischen den Taschen zweier Nachbarn: der kleinere muss ausweichen


def reach(deep):
    """Rand des Ausschnitts rund um eine Stelle in mm: Fuss, Weg beim Herausziehen und etwas Luft; der zweite gilt, wenn der erste nicht reicht"""
    return deep + 7.5, 3.0 * deep + 12.0


class Foot:
    """Was die Nachbarn von einer fertigen Stelle wissen muessen, alles in mm: Taschen, Wuerfel und das Teil als geschlossenes Netz"""
    def __init__(self, q, a):
        z = q.scale
        self.wells = [(np.concatenate([q.V[j.loop], j.caps['body'][0]]) * z, j.caps['body'][1]) for j in q.joints
                      if j.a == a and j.detail and not j.flat and j.caps is not None and j.caps['body'] is not None]
        self.cells, self.o, self.h = q.pieces[a].cells, q.grid.o, q.grid.h
        V, self.F = q.mesh(a)
        self.V = V * z
        self.box = self.V.min(0), self.V.max(0)

    def _dots(self):
        """Punkte auf den Taschen als Suchbaum"""
        if '_tree' not in vars(self):
            self._tree = cKDTree(np.concatenate([cavity.dense(X, T, 0.25) for X, T in self.wells] or [np.zeros((0, 3))]))
        return self._tree

    def close(self, f):
        """Bliebe zwischen den Taschen dieser und der Stelle f zu wenig Wand?"""
        if (self.box[0] > f.box[1] + 1.5).any() or (self.box[1] < f.box[0] - 1.5).any():
            return False
        a, b = self._dots(), f._dots()
        if not a.n or not b.n:
            return False
        Q = b.data[((b.data > a.mins - THIN) & (b.data < a.maxes + THIN)).all(1)]
        return len(Q) > 0 and bool(a.query(Q, distance_upper_bound=THIN)[0].min() < np.inf)


def _plain(x):
    """Verbindung, Verbinder oder Foot -> einfache Werte (Hilfsprozesse laden das Add-on unter einem anderen Namen)"""
    if isinstance(x, Foot):
        return {k: v for k, v in vars(x).items() if k != '_tree'}
    d = {k: getattr(x, k) for k in x.__slots__}
    d['plug'] = None if x.plug is None else vars(x.plug)
    return d


def _foot(d):
    f = Foot.__new__(Foot)
    vars(f).update(d)
    return f


def _joint(d):
    from .body import Joint
    j = Joint()
    for k, v in d.items():
        setattr(j, k, v)
    if j.plug is not None:
        j.plug = cu.Plug.__new__(cu.Plug)
        vars(j.plug).update(d['plug'])
    return j


# ---------------------------------------------------------------------------- Auftraege
class _Jobs:
    """Auftraege erst bauen, wenn einer gebraucht wird: Das Netz wird dafuer immer weiter halbiert (ein Schnitt je Haelfte), so geht nicht fuer jede Stelle
    die ganze Figur durch die Haende. Ein Auftrag = ein grober Ausschnitt mit bis zu GROUP Stellen"""
    def __init__(self, b, pid, M, spots, box, val, low, args, feet):
        self.b, self.pid, self.spots, self.box, self.val, self.low, self.args, self.feet = b, pid, spots, box, val, low, args, feet
        self.pad = reach(args[2])[1] / b.scale
        self.todo, self.keys = {(): M}, []
        self._halve((), sorted(spots))

    def _halve(self, key, ids):
        """Aufteilen, noch ohne zu rechnen: key = Weg durch die Haelften, je Schritt (Achse, Seite, Lage)"""
        if len(ids) <= GROUP:
            self.keys.append((key, ids))
            return
        lo, hi = np.array([self.box[i][0] for i in ids]), np.array([self.box[i][1] for i in ids])
        mid = (lo + hi) / 2
        k = int(np.argmax(np.ptp(mid, axis=0)))
        o = np.argsort(mid[:, k], kind='stable')
        a, c = o[:len(o) // 2], o[len(o) // 2:]
        self._halve(key + ((k, 1, float(hi[a, k].max() + self.pad)),), [ids[i] for i in a])
        self._halve(key + ((k, 0, float(lo[c, k].min() - self.pad)),), [ids[i] for i in c])

    def _mesh(self, key):
        if key not in self.todo:
            M, (k, up, x) = self._mesh(key[:-1]), key[-1]
            lo, hi = np.full(3, -np.inf), np.full(3, np.inf)
            (hi if up else lo)[k] = x
            self.todo[key] = near.crop(M[0], M[1], lo, hi, M[2:])
            for q in [q for q in self.todo if q and q != key[:len(q)]]:      # Haelften, die keiner mehr braucht
                if not any(w[:len(q)] == q for w, _i in self.keys[self.at:]):
                    del self.todo[q]
        return self.todo[key]

    def __len__(self):
        return len(self.keys)

    def __getitem__(self, n):
        self.at = n
        b, (key, ids) = self.b, self.keys[n]
        M = self._mesh(key)
        lo, hi = np.min([self.box[i][0] for i in ids], 0) - self.pad, np.max([self.box[i][1] for i in ids], 0) + self.pad
        V, F, vid, tid = near.crop(M[0], M[1], lo, hi, M[2:])
        own = np.where((vid >= 0) & (vid < len(b.V)), vid, 0)
        g, n_, more = b.grid, np.array(b.grid.G.shape), max(float((self.box[i][1] - self.box[i][0]).max()) for i in ids)
        s = np.clip(np.floor((lo - more - g.o) / g.h).astype(int), 0, n_ - 1)      # die Wuerfel reichen weiter als das Netz: so tief schaut die Rechnung
        e = np.clip(np.ceil((hi + more - g.o) / g.h).astype(int) + 1, s + 1, n_)
        w = tuple(slice(x, y) for x, y in zip(s, e))
        f = g.window(s, e)
        return dict(V=V, F=F.astype(np.int32), vid=vid, tid=tid.astype(np.int32), H=b.H[own], lb=b.lb[own], low=np.where(vid < len(b.V), self.low[own], -1e-3),
                    spots=[(i, *self.box[i], self.spots[i], self.val[i], [_plain(q) for q in self.feet.get(i, ())]) for i in ids], n=len(b.V), args=self.args,
                    G=f.G, E=f.E, o=f.o, h=f.h, at=s, phi=b.phi[0][w], phi_o=f.o + np.rint((b.phi[1] - g.o) / g.h) * g.h, cells=b.pieces[self.pid].cells[w],
                    scale=b.scale, size=b.skin.size)


def work(it):
    """Ein Auftrag, auch im Hilfsprozess -> je Stelle (Nummer, was sich aendert | Fehlertext | None: Ausschnitt zu klein, Foot)"""
    from .body import SepError
    out, M = [], (it['V'], it['F'].astype(np.int64), it['vid'], it['tid'].astype(np.int64))
    for i, lo, hi, P, val, feet in it['spots']:
        r = None, None
        for pad in reach(it['args'][2]):
            try:
                r = _one(it, M, lo - pad / it['scale'], hi + pad / it['scale'], P, val, [_foot(d) for d in feet])
            except SepError as ex:
                r = str(ex), None
            except (ValueError, IndexError, RuntimeError):        # unsauberes Netz am Rand des Ausschnitts: mit der ganzen Figur
                r = None, None
            if r[0] is not None:
                break
        out.append((i,) + r)
    return out


def _small(it, M, lo, hi, feet):
    """Kleiner Koerper aus dem geschlossenen Ausschnitt M; feet = fertige Nachbarstellen"""
    from .body import Body, Piece
    from .voxel import Grid
    V, F, _vid, _tid, of = M
    q, g = Body.__new__(Body), Grid.__new__(Grid)
    g.G, g.E, g.o, g.h = it['G'], it['E'], it['o'], it['h']
    n, more = np.array(g.G.shape), float((hi - lo).max())
    s = np.clip(np.floor((lo - more - g.o) / g.h).astype(int), 0, n - 1)
    e = np.clip(np.ceil((hi + more - g.o) / g.h).astype(int) + 1, s + 1, n)
    w = tuple(slice(x, y) for x, y in zip(s, e))
    q.grid, q.at, q.phi = g.window(s, e), it['at'] + s, (it['phi'][w], it['phi_o'] + s * g.h, g.h)
    q.V, q.F, q.H, q.lb, q.src, q.lab = V, F, it['H'][of], it['lb'][of], np.arange(len(F)), np.zeros(len(F), np.int32)
    q.joints, q.count, q.jcount, q.gcount, q.splits, q.scale, q.skin = [], 1, 0, 0, [], it['scale'], types.SimpleNamespace(size=it['size'])
    p = Piece()
    p.id, p.name, p.color, p.off, p.mesh, p.cells = 0, '', None, None, (V, F), it['cells'][w].copy()
    for f in feet:
        d = np.rint((f.o - q.grid.o) / g.h).astype(int)
        x, y = np.maximum(d, 0), np.minimum(d + np.array(f.cells.shape), np.array(p.cells.shape))
        if (x < y).all():
            p.cells[tuple(slice(i, j) for i, j in zip(x, y))] &= ~f.cells[tuple(slice(i, j) for i, j in zip(x - d, y - d))]
    q.pieces, q.undo, q.redo, q.parts, q.shown, q.fine, q.tell, q.missed, q.patch, q.others = {0: p}, [], [], [], [], {}, None, [], True, tuple(feet)
    return q


def _one(it, M, lo, hi, P, val, feet):
    """Eine Stelle (Punkte P, Werte val) im eigenen Ausschnitt heraustrennen"""
    vid = M[2]
    M = near.crop(M[0], M[1], lo, hi, (np.arange(len(vid)), M[3]))
    if M is None:
        return None, None
    V, F, of, tid = M
    vid = np.where(of >= 0, vid[of], -1)                          # Nummern in der grossen Figur: alte Punkte stehen vorn, aufsteigend
    M = V, F, vid, tid, np.maximum(of, 0)
    n = int((of >= 0).sum())
    x = np.where(of >= 0, it['low'][M[4]], -1e-3)
    k = np.flatnonzero(vid[:n] >= 0)
    at = np.searchsorted(vid[k], P)
    if (at >= len(k)).any() or (vid[k[at]] != P).any():
        return None, None
    x[k[at]] = val
    q = _small(it, M, lo, hi, feet)
    opt, name, deep, tol = it['args']
    a = q.cut_detail(x, 0, opt, name, deep, tol, clean=True)
    return _result(q, a, M, lo, hi, it['n']), _plain(Foot(q, a))


def _result(q, a, M, lo, hi, n):
    """Was der Schnitt im Ausschnitt veraendert hat, in der Zaehlung der grossen Figur (neue Punkte: ab n) oder None: reicht bis an seinen Rand"""
    m, z = len(M[0]), q.scale
    for j in q.joints:
        for side in ('part', 'body'):
            P = j.caps[side][0] if j.caps is not None and j.caps[side] is not None else np.zeros((0, 3))
            if len(P) and ((P.min(0) < lo + RIM / z).any() or (P.max(0) > hi - RIM / z).any()):
                return None
    hit = np.zeros(len(M[1]), bool)
    hit[q.src[(q.lab != 0) | (bigmesh.tri_count(q.F, np.arange(len(q.V)) >= m) > 0)]] = True
    k, old = hit[q.src], np.flatnonzero(hit)
    to = np.r_[np.where(M[2] < n, M[2], -1), n + np.arange(len(q.V) - m)]
    F, J = to[q.F[k]], []
    for j in q.joints:
        d = _plain(j)
        d['loop'], d['move'] = to[j.loop], None if j.move is None else (to[j.move[0]], j.move[1])
        J.append(d)
    if (M[3][old] < 0).any() or (F < 0).any() or any((d['loop'] < 0).any() or d['move'] is not None and (d['move'][0] < 0).any() for d in J):
        return None
    return dict(was=M[3][old], F=F, up=q.lab[k] != 0, src=M[3][q.src[k]], V=q.V[m:], H=q.H[m:], lb=q.lb[m:], splits=[(to[s], to[e], t) for s, e, t in q.splits],
                joints=J, cells=q.pieces[a].cells, at=q.at, bulk=q.bulk(a), lost=[to[i] for i in q.missed])


def _run(crew, jobs, n, tell):
    """Auftraege rechnen: in den Hilfsprozessen crew oder gleich hier"""
    if crew is not None and crew.procs:
        try:
            return sum(crew.map(None, 'spots', jobs, lambda x: tell(int(round(x * n)))), [])
        except (OSError, RuntimeError):                           # keine Hilfsprozesse mehr: dann eben nacheinander
            crew.close()
    out = []
    for i in range(len(jobs)):
        out += work(jobs[i])
        tell(len(out))
    return out


# ---------------------------------------------------------------------------- Alles zusammen
def cut(b, psi, c, order, pid, opt, name, deep, tol, tell=None):
    """Stellen order (Nummer je Punkt in c, markiert psi > 0; die groesste zuerst) als EIN neues Teil aus dem Teil pid der grossen Figur b loesen
    -> (Nummer oder None, nicht herausgegangen [(Punkte, Fehler)], mit der ganzen Figur zu rechnen [Stelle])"""
    from .body import CRUMB, SepError
    fi = np.flatnonzero(b.lab == pid)
    old = [(j, 'part' if j.a == pid else 'body') for j in b.joints if pid in (j.a, j.b)]
    on = np.flatnonzero(psi > 0)
    at = on[np.argsort(c[on], kind='stable')]
    st, en = np.searchsorted(c[at], order), np.searchsorted(c[at], order, 'right')
    spots = {i: at[s:e] for i, (s, e) in enumerate(zip(st, en))}
    seam = {int(k) for j, _s in old for k in np.unique(c[j.loop[psi[j.loop] > 0]])}      # laeuft ueber eine vorhandene Naht: mit der ganzen Figur
    todo = [i for i, k in enumerate(order) if int(k) not in seam]
    V, F = b._close(b.V, b.F[fi], [], old, False)
    M = V, F, np.arange(len(V)), np.r_[fi, np.full(len(F) - len(fi), -1)]
    low, val, done, feet = np.minimum(psi, -1e-3), {i: psi[P] for i, P in spots.items()}, {}, {}
    box, gap = {i: (b.V[P].min(0), b.V[P].max(0)) for i, P in spots.items()}, (2.0 * deep + 2.0) / b.scale

    def around(i):
        """Fertige Stellen, deren Fuss dem der Stelle i nahe kommen kann"""
        return [k for k in sorted(feet) if k != i and (box[k][0] < box[i][1] + gap).all() and (box[k][1] > box[i][0] - gap).all()]
    crew = farm.Farm(min(farm.count(), -(-len(todo) // GROUP))) if len(todo) >= CREW and farm.count() > 1 else None
    known = {}                                                    # {Stelle: Fuesse, auf die sie schon Ruecksicht nimmt}
    try:
        for _turn in range(4):
            if not todo:
                break
            known.update((i, [feet[k] for k in around(i)]) for i in todo)
            jobs = _Jobs(b, pid, M, {i: spots[i] for i in todo}, box, val, low, (opt, name, deep, tol), known)
            for i, r, f in _run(crew, jobs, len(todo), lambda n, m=len(todo): tell and tell(len(order) - m + n, len(order))):
                done[i] = r
                feet.pop(i, None)
                if f is not None and isinstance(r, dict):
                    feet[i] = _foot(f)
            todo = []
            for i in sorted(feet):                                # zu wenig Wand zum groesseren Nachbarn: die kleinere Stelle noch einmal, jetzt mit ihm
                if any(k not in todo and not any(feet[k] is f for f in known[i]) and feet[k].close(feet[i]) for k in around(i) if k < i):
                    todo.append(i)
    finally:
        if crew is not None:
            crew.close()
    most = max((r['bulk'] for r in done.values() if isinstance(r, dict)), default=0.0)
    done = {i: 'Diese Stelle ist zu klein.' if isinstance(r, dict) and r['bulk'] < min(CRUMB[0], CRUMB[1] * most) else r for i, r in done.items()}
    again = [order[i] for i in range(len(order)) if i in todo or done.get(i) is None]
    miss = [(spots[i], SepError(r)) for i, r in done.items() if isinstance(r, str)]
    return _join(b, pid, name, [done[i] for i in sorted(done) if isinstance(done[i], dict) and i not in todo], miss) + (miss, again)


def _join(b, pid, name, good, miss):
    """Die Aenderungen aller Stellen in einem Zug ins grosse Netz -> (Nummer des neuen Teils oder None,)"""
    from .body import COLORS, Piece, SepError
    if not good:
        return (None,)
    dead, n0, n, new = np.zeros(len(b.F), bool), len(b.V), len(b.V), b.count
    Fs, labs, joints, splits, cells = [], [], [], [], np.zeros(b.grid.G.shape, bool)
    for r in good:
        def far(i, d=n - n0):
            return np.where(i >= n0, i + d, i)
        dead[r['was']] = True
        Fs.append(far(r['F']))
        labs.append(np.where(r['up'], new, pid).astype(np.int32))
        splits += [(far(p), far(q), t) for p, q, t in r['splits']]
        group = {}
        for d in r['joints']:
            j = _joint(d)
            if j.group not in group:
                b.gcount += 1
                group[j.group] = b.gcount
            b.jcount += 1
            j.id, j.group, j.a, j.b, j.loop = b.jcount, group[j.group], new, pid, far(j.loop)
            j.move = None if j.move is None else (far(j.move[0]), j.move[1])
            j.main = j.main and not joints
            joints.append(j)
        cells[tuple(slice(x, x + y) for x, y in zip(r['at'], r['cells'].shape))] |= r['cells']
        miss += [(i[i < n0], SepError('')) for i in r['lost']]
        n += len(r['V'])
    b.V, b.H, b.lb = (np.concatenate([x] + [r[k] for r in good]) for k, x in (('V', b.V), ('H', b.H), ('lb', b.lb)))
    b.F, b.lab, b.src = np.concatenate([b.F[~dead]] + Fs), np.concatenate([b.lab[~dead]] + labs), np.concatenate([b.src[~dead]] + [b.src[r['src']] for r in good])
    b.splits, b.count = b.splits + splits, b.count + 1
    b.joints += joints
    p, q = Piece(), b.pieces[pid]
    p.id, p.name, p.color, p.off, p.cells, p.mesh = new, name or '', COLORS[(new - 1) % len(COLORS)], None, cells & q.cells, None
    b.pieces[new] = p
    q.cells, q.mesh = q.cells & ~cells, None
    return (new,)
