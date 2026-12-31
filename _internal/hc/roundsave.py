# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""round_save: das Gedaechtnis der selektiven Rundung je Teil (seit 0.172.0, Idee des Nutzers).

Selektives Glaetten rechnet jeden Klick vom SCHARFEN Koerper mit der ganzen Auswahl - nur so treffen sich alte und neue Rundungen
sauber. Dieses Wissen hing bis 0.171.1 nur im Arbeitsspeicher am Objekt (Obj.sel_base) und war weg nach: Projekt oeffnen, Teil
verschieben oder drehen, Kantenerkennung umstellen. Danach galt das schon gerundete Netz als scharf, und an den Nahtstellen
blieben Kloetze und Mini-Kanten.

Jetzt steht es im Projekt beim Teil, Schluessel 'round_save' (packen/auspacken): der scharfe Koerper (viel kleiner als der gerundete,
gepackt), je gerundeter Kante Endpunkte, Radius und Schritte, dazu Ecken, rund auslaufende Enden und - falls vorhanden - die
Grundformen, aus denen der Koerper besteht. Der Verlauf wird nicht gebraucht.

basis(o, sb, thr) liefert das Ausgangsnetz passend zur JETZIGEN Lage des Teils (verschoben, gedreht, gespiegelt, gleichmaessig
skaliert) und zur gewuenschten Kantenerkennung; None, wenn es nicht mehr passt (ungleich gestreckt, danach gebogen oder gemustert)."""
import base64
import math
import zlib

import numpy as np

from . import bigmesh

VERSION = 1
RASTER = 1e-6             # mm: so genau stehen die Punkte in der Datei
MAX_ZEICHEN = 4000000     # groesser wird es nicht mitgespeichert (Netze an der Obergrenze von 80000 Flaechen liegen weit darunter)
MAX_QUELLE = 400000       # Grundformen als Text: bis hier
PUNKTE = ('enden', 'stumpf')   # Rundungsenden: laeuft rund aus (hc.auslauf) / bleibt gerade abgeschnitten (hc.rueckbau)


def _pack(A):
    """Ganzzahlfeld -> Text: Unterschiede spaltenweise, Bytes gleicher Wertigkeit beieinander (packt sich viel besser), base64"""
    A = np.asarray(A, dtype=np.int64)
    A = A.reshape(len(A), -1) if A.size else A.reshape(0, 1)
    d = np.diff(A, axis=0, prepend=np.zeros((1, A.shape[1]), dtype=np.int64)).T.reshape(-1)
    z = ((d << 1) ^ (d >> 63)).astype('<u8')                 # (Vorzeichen ins letzte Bit: kleine Zahlen bleiben klein)
    b = z.view(np.uint8).reshape(-1, 8)
    n = max([1] + [i + 1 for i in range(8) if b[:, i].any()])
    return '%d,%d,%d;' % (A.shape[0], A.shape[1], n) + base64.b64encode(zlib.compress(b[:, :n].T.tobytes(), 9)).decode('ascii')


def _unpack(t):
    kopf, _s, daten = t.partition(';')
    m, k, n = (int(x) for x in kopf.split(','))
    if not m:
        return np.zeros((0, k), dtype=np.int64)
    b = np.frombuffer(zlib.decompress(base64.b64decode(daten)), dtype=np.uint8).reshape(n, -1).T
    v = np.zeros((len(b), 8), dtype=np.uint8)
    v[:, :n] = b
    z = v.reshape(-1).view('<u8')
    d = (z >> np.uint64(1)).astype(np.int64) ^ -(z & np.uint64(1)).astype(np.int64)
    return np.cumsum(d.reshape(k, m).T, axis=0)


def _netz_packen(polys):
    pts = np.asarray([p for pl in polys for p in pl.v], dtype=np.float64).reshape(-1, 3)
    q = np.rint(pts / RASTER).astype(np.int64)
    mitte = q.min(0) if len(q) else np.zeros(3, dtype=np.int64)
    first, inv = bigmesh.uniq3(q - mitte)
    d = dict(m=[int(x) for x in mitte], p=_pack((q - mitte)[first]), i=_pack(inv.reshape(-1, 1)))
    ne = np.asarray([len(pl.v) for pl in polys], dtype=np.int64)
    if len(ne) and (ne != 3).any():
        d['n'] = _pack(ne.reshape(-1, 1))
    pal = {}
    fa = np.asarray([pal.setdefault(pl.col, len(pal)) for pl in polys], dtype=np.int64)
    d['pal'] = list(pal)
    if len(pal) > 1:
        d['f'] = _pack(fa.reshape(-1, 1))
    return d


def _netz_auspacken(d):
    from . import csg
    P = (_unpack(d['p']) + np.asarray(d['m'], dtype=np.int64)) * RASTER
    X = P[_unpack(d['i']).reshape(-1)]
    ne = _unpack(d['n']).reshape(-1) if d.get('n') else np.full(len(X) // 3, 3, dtype=np.int64)
    fa = _unpack(d['f']).reshape(-1).tolist() if d.get('f') else [0] * len(ne)
    pts = list(map(tuple, X.tolist()))
    aus, a = [], 0
    for n, f in zip(ne.tolist(), fa):
        aus.append((pts[a:a + n], d['pal'][f]))
        a += n
    return csg.polys_from(aus)


def packen(sb):
    """Gedaechtnis eines Teils (Obj.sel_base) -> dict fuer die Projektdatei oder None"""
    if isinstance(sb, Gespeichert) and sb.roh is not None:
        return sb.roh
    if '_roh' in sb:
        return sb['_roh']
    try:
        bs = sb['base']
        E = bs['edges']
        d = dict(v=VERSION, state=[[float(v) for v in x] for x in sb['state']], thr=float(bs['thr']))
        folge = [x for x in bs.get('order', ()) if x[0] == 'e' and x[1] in bs['chosen'] or x[0] == 'c' and x[1] in bs['corners']]
        folge += [('e', j) for j in bs['chosen'] if ('e', j) not in set(folge)] + [('c', P) for P in bs['corners'] if ('c', P) not in set(folge)]
        d['rund'] = [([round(float(x), 6) for x in (*E[j]['C0'], *E[j]['C1'], bs['chosen'][j][0])] + [int(bs['chosen'][j][1])]) if a == 'e' else
                     ([round(float(x), 6) for x in (*j, bs['corners'][j][0])] + [int(bs['corners'][j][1])]) for a, j in folge]
        for k in PUNKTE:
            if bs.get(k):
                d[k] = [[round(float(x), 6) for x in P] for P in bs[k]]
        # (das gepackte Netz haengt am Ausgangsnetz: es ist fuer alle Klicks dasselbe)
        nz = bs.get('_netz')
        if nz is None or nz[0] is not bs['polys']:
            nz = bs['_netz'] = (bs['polys'], _netz_packen(bs['polys']))
        d['netz'] = nz[1]
        import json
        for k in ('bsrc', 'src'):
            if bs.get(k) is not None:
                q = bs[k].to_dict()
                if len(json.dumps(q)) <= MAX_QUELLE:
                    d[k] = q
        if sum(len(x) for x in nz[1].values() if isinstance(x, str)) > MAX_ZEICHEN:
            d = None
    except Exception as ex:   # noqa - das Speichern des Projekts darf daran nie scheitern
        import sys
        print('round_save:', repr(ex), file=sys.stderr)
        d = None
    sb['_roh'] = d
    return d


class Gespeichert(dict):
    """Aus der Datei gelesenes Gedaechtnis: verhaelt sich wie Obj.sel_base, wird aber erst ausgepackt, wenn es jemand braucht"""

    def __init__(self, roh):
        super().__init__(state=tuple([float(v) for v in x] for x in roh['state']))
        self.roh = roh

    def __missing__(self, k):
        if k != 'base':
            raise KeyError(k)
        self['base'] = b = _basis_aus(self.roh)
        return b

    def get(self, k, default=None):
        if k == 'base':
            try:
                return self['base']
            except Exception:   # noqa
                return default
        return super().get(k, default)


def auspacken(d):
    """dict aus der Projektdatei -> Obj.sel_base (ausgepackt wird erst beim ersten Zugriff) oder None"""
    try:
        if not isinstance(d, dict) or int(d.get('v', 0)) != VERSION or 'netz' not in d or len(d['state']) != 3:
            return None
        return Gespeichert(d)
    except Exception:   # noqa
        return None


def _basis_aus(d):
    from . import fillet
    polys = _netz_auspacken(d['netz'])
    thr = float(d['thr'])
    k = [x for x in d['rund'] if len(x) == 8]
    bs = dict(polys=polys, edges=fillet.find_sharp_edges(polys, thr), chosen={}, corners={}, thr=thr, order=[])
    bs['_netz'] = (polys, d['netz'])
    _waehlen(bs, [(x[0:3], x[3:6], float(x[6]), int(x[7])) for x in k], 1e-4)
    e = iter(list(bs['chosen']))
    je = {}
    for x in d['rund']:
        if len(x) == 8:
            j = next(e, None)
            if j is not None:
                bs['order'].append(('e', j))
        else:
            P = _ecke(bs['edges'], x[0:3])
            bs['corners'][P] = (float(x[3]), int(x[4]))
            bs['order'].append(('c', P))
    for k in PUNKTE:
        if d.get(k):
            bs[k] = [tuple(P) for P in d[k]]
    for q in ('bsrc', 'src'):
        if d.get(q):
            from .scene import Obj
            je[q] = Obj.from_dict(d[q])
    bs.update(je)
    return bs


def _ecke(edges, P):
    """Schluessel einer Ecke, wie ihn die Oberflaeche benutzt: auf Tausendstel gerundeter Endpunkt einer Kante"""
    P = np.asarray(P, dtype=np.float64)
    best = None
    for e in edges:
        for Q in (e['C0'], e['C1']):
            w = math.dist(Q, P)
            if best is None or w < best[0]:
                best = (w, (round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)))
    return best[1] if best is not None and best[0] < 2e-3 else tuple(round(float(x), 3) for x in P)


def _waehlen(bs, kanten, tol):
    """Gerundete Kanten [(C0, C1, Radius, Schritte)] in den Kanten des Ausgangsnetzes wiederfinden -> bs['chosen'] in dieser Folge.
    Kanten, die die jetzige Kantenerkennung nicht zeigt (Knick unter ihrer Schwelle), kommen aus einer feineren Suche dazu"""
    E = bs['edges']

    def suche(E):
        if not E:
            return None
        A = np.asarray([e['C0'] for e in E], dtype=np.float64)
        B = np.asarray([e['C1'] for e in E], dtype=np.float64)

        def f(P, Q):
            w = np.minimum(np.maximum(((A - P) ** 2).sum(1), ((B - Q) ** 2).sum(1)), np.maximum(((A - Q) ** 2).sum(1), ((B - P) ** 2).sum(1)))
            i = int(w.argmin())
            return i if w[i] < tol * tol else None
        return f
    f = suche(E)
    fein = None
    for P, Q, r, st in kanten:
        P, Q = np.asarray(P, dtype=np.float64), np.asarray(Q, dtype=np.float64)
        j = f(P, Q) if f else None
        if j is None:
            if fein is None:
                from . import fillet
                E2 = fillet.find_sharp_edges(bs['polys'], 2.0)
                fein = (E2, suche(E2))
            i = fein[1](P, Q) if fein[1] else None
            if i is None:
                continue
            E.append(fein[0][i])
            j = len(E) - 1
        bs['chosen'][j] = (float(r), int(st))


def _drehung(o, state):
    """Lage seit dem Runden -> (R 3x3 mit Spiegelung, Faktor) oder None (ungleich gestreckt)"""
    k = np.asarray(o.size, dtype=np.float64) / np.maximum(np.abs(np.asarray(state[1], dtype=np.float64)), 1e-12)
    if float(k.max() - k.min()) > 1e-6 * float(k.max()):
        return None
    t = o.clone()
    R1 = np.asarray(t.rot_mat(), dtype=np.float64) @ np.diag([float(x) for x in o.flip])
    t.rot = list(state[2])
    R0 = np.asarray(t.rot_mat(), dtype=np.float64)
    return R1 @ R0.T, float(k.mean())


def basis(o, sb, thr):
    """Ausgangsnetz mit Auswahl fuer das Teil o in seiner jetzigen Lage und mit der Schwelle thr der Kantenerkennung oder None"""
    try:
        from .offset import FEATURE_KEYS
        if any(o.params.get(k) for k in FEATURE_KEYS):       # nach dem Runden gebogen, gemustert ...: der scharfe Koerper weiss davon nichts
            return None
        gleich = sb['state'] == (list(o.pos), list(o.size), list(o.rot)) and all(float(x) > 0 for x in o.flip)
        lage = None
        if not gleich:
            lage = _drehung(o, sb['state'])
            if lage is None:
                return None
            if np.abs(lage[0] - np.eye(3)).max() < 1e-12 and abs(lage[1] - 1.0) < 1e-12 and math.dist(o.pos, sb['state'][0]) < 1e-9:
                lage, gleich = None, True
        bs = sb['base']
        if gleich and abs(bs['thr'] - thr) < 1e-9:
            return bs
        from . import csg, fillet
        E0 = bs['edges']
        ch = [(E0[j]['C0'], E0[j]['C1'], v[0], v[1], j) for j, v in bs['chosen'].items()]
        neu = {k: v for k, v in bs.items() if k in (*PUNKTE, 'bsrc', 'src', '_netz', 'polys', 'tri', 'quelle')}
        X = lambda P: np.asarray(P, dtype=np.float64)
        f = 1.0
        if lage is not None:
            R, f = lage
            p0, p1 = X(sb['state'][0]), X(o.pos)
            X = lambda P: (np.asarray(P, dtype=np.float64) - p0) @ R.T * f + p1
            dreht = np.linalg.det(R) < 0
            paare = []
            for pl in bs['polys']:
                v = list(map(tuple, X(pl.v).tolist()))
                paare.append((v[::-1] if dreht else v, pl.col))
            for k in ('_netz', 'tri', 'quelle'):
                neu.pop(k, None)
            neu['polys'] = csg.polys_from(paare)
            for k in PUNKTE:
                if neu.get(k):
                    neu[k] = [tuple(X(P).tolist()) for P in neu[k]]
            q = {k: neu.pop(k, None) for k in ('bsrc', 'src')}
            if not dreht and q['bsrc'] is not None:          # die Grundformen wandern mit, in einer Hilfsgruppe
                from .techdraw import _wrap
                neu['bsrc'] = _wrap(q['bsrc'], R, f, sb['state'][0], o.pos, o.name)
        neu['edges'] = fillet.find_sharp_edges(neu['polys'], thr)
        neu.update(chosen={}, corners={}, thr=thr, order=[])
        _waehlen(neu, [(X(a), X(b), r * f, st) for a, b, r, st, _j in ch], 2e-4 * max(1.0, f))
        if len(neu['chosen']) != len(ch):                    # (eine gerundete Kante nicht wiedergefunden: lieber nichts behaupten)
            return None
        nr = dict(zip([c[4] for c in ch], neu['chosen']))
        ek = {}
        for P, v in bs['corners'].items():
            ek[P] = _ecke(neu['edges'], X(P))
            neu['corners'][ek[P]] = (v[0] * f, v[1])
        neu['order'] = [('e', nr[j]) if a == 'e' else ('c', ek[j]) for a, j in bs.get('order', ()) if (j in nr if a == 'e' else j in ek)]
        return neu
    except Exception as ex:   # noqa
        import sys
        print('round_save:', repr(ex), file=sys.stderr)
        return None
