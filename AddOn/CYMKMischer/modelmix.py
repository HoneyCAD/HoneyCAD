# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer fuer Modelle (0.5.0) - Rechenteil ohne Tk.

Figuren und andere Modelle mit Farben (Textur-Import, mehrfarbige Gruppen) aus fuenf Rollen: Cyan, Magenta, Gelb, Weiss, Schwarz.
Gemischt wird im Slicer: Bambu Studio (ab 2.9.2) druckt ein "gemischtes Filament", indem es jede Schicht in duenne Unterschichten
der beteiligten Rollen teilt (z. B. 0,2 mm = 0,08 Cyan + 0,12 Gelb); von der Seite verschwimmen die Streifen zu einer Farbe.
HoneyCAD sucht die passenden Mischungen, faerbt jedes Dreieck mit einer davon und schreibt eine 3MF-Datei mit Bemalung und
Mischtabelle (hc/threemf.py export_mixed; gelesen und geprueft an Bambu Studio 2.9.2, Quellen in WISSEN/CYMK_Mischer.md).

Farbe einer Mischung: gewichtetes geometrisches Mittel der Rollenfarben je Kanal (lineares RGB), Gewicht = Anteil x Faerbekraft der
Rolle. Rollenfarben von der Seite und Faerbekraft sind an gemessenen Drucken angepasst (Bambu PLA Basic 473, PLA Palette 290
Mischungen): mittlere Abweichung dE 3,8 bzw. 2,7 in der Gegenprobe. Andere Hersteller: aus Hex und TD geschaetzt."""
import itertools
import math

import numpy as np

from . import mixer as mx

ORDER = 'CMYWK'                      # Vorgabe: Platz 4 Weiss, Platz 5 Schwarz (Nutzer)
MIN_SUB = 0.028                      # mm: duennste Unterschicht - Bambus gemessene Mischungen gehen bis 15 % von 0,2 mm = 0,03 mm
STEP = 5                             # Anteile in 5-%-Schritten
MAX_MIX = 48                         # hoechstens so viele Mischungen (Bambu Studio kann 64)
EXTRA_DE = {1: 0.0, 2: 0.25, 3: 0.8}     # Aufschlag je Zahl der Rollen: bei fast gleicher Farbe die einfachere Mischung
# von der Seite gemessen (an Bambus gedruckten Mischungen angepasst): Farbe und Faerbekraft (Schwarz = 1)
FIT = {
    'bambu_pla': dict(C=('#118fc6', 0.60), M=('#c85596', 1.45), Y=('#d4c522', 0.86), W=('#f9f2ff', 0.40)),
    'bambu_palette': dict(C=('#1a80b2', 0.68), M=('#c03e6b', 1.54), Y=('#ebcd1e', 0.87), W=('#f2f0f5', 0.58), K=('#373e40', 1.0)),
}
POWER = dict(C=0.64, M=1.5, Y=0.87, W=0.5, K=1.0)
TD_REF = dict(C=3.5, M=3.0, Y=6.0, W=5.0, K=0.6)


def side(f):
    """Filament von der Seite (senkrechte Wand): (Farbe linear, Faerbekraft, an Drucken gemessen?)"""
    r = f['role']
    e = FIT.get(f.get('set'), {}).get(r)
    s0 = mx.set_by_key(f.get('set'))['fil'][r]
    if e is not None and f['name'] == s0[0] and f['hex'] == s0[1].lower():
        return np.clip(mx.lin_hex(e[0]), 0.004, 0.97), e[1] * _td(f['td'], s0[2]), True
    c = mx.lin_hex(f['hex'])
    if r == 'K':
        c = np.maximum(c, 0.045)                         # schwarzes Filament ist von der Seite dunkelgrau (gemessen #373e40)
    elif r == 'W':
        c = c * 0.93
    else:
        c = np.maximum(c * (1.0 if 'gemessen' in (f.get('src') or '') else 0.78), 0.012)
    return np.clip(c, 0.004, 0.97), POWER[r] * _td(f['td'], TD_REF[r]), False


def _td(td, ref):
    """staerker durchscheinend = weniger Faerbekraft (Schaetzung)"""
    return float(min(1.6, max(0.5, math.sqrt(ref / max(td, 1e-6)))))


def min_share(lh):
    """kleinster Anteil in % bei Schichthoehe lh (Unterschicht mindestens MIN_SUB), 5-%-Schritte"""
    return int(min(45, max(10, math.ceil(100.0 * MIN_SUB / max(lh, 1e-6) / STEP - 1e-9) * STEP)))


class Recipes:
    """Alle Mischungen: w (R, 5) Anteile 0..1 je Platz, lin/lab (R, 3), n = Zahl der Rollen"""

    def __init__(self, fils, share):
        nf = len(fils)
        sd = [side(f) for f in fils]
        self.measured = all(s[2] for s in sd)
        W = [tuple(100 if i == k else 0 for i in range(nf)) for k in range(nf)]
        for a, b in itertools.combinations(range(nf), 2):
            for p in range(share, 101 - share, STEP):
                w = [0] * nf
                w[a], w[b] = p, 100 - p
                W.append(tuple(w))
        if share * 3 <= 100:
            for a, b, c in itertools.combinations(range(nf), 3):
                for p in range(share, 101 - 2 * share, STEP):
                    for q in range(share, 101 - p - share, STEP):
                        w = [0] * nf
                        w[a], w[b], w[c] = p, q, 100 - p - q
                        W.append(tuple(w))
        self.pct = np.array(W, dtype=np.int64)
        self.n = (self.pct > 0).sum(1)
        g = self.pct * np.array([s[1] for s in sd])[None, :]
        g = g / g.sum(1, keepdims=True)
        self.lin = np.exp(g @ np.log(np.array([s[0] for s in sd])))
        self.lab = mx.lab_of_lin(self.lin)


class ModelPlan:
    """Ergebnis: rec = Mischungen (Zeilen von Recipes) in Filament-Nummern-Reihenfolge, label = Mischung je Farbe des Modells"""


def plan(colors, area, fils, lh, K=20, progress=None, share=None):
    """colors = Farben des Modells (hex), area = mm2 je Farbe. Hoechstens K Mischungen (reine Rollen zaehlen nicht mit). -> ModelPlan"""
    share = int(share or min_share(lh))
    R = Recipes(fils, share)
    roles = [f['role'] for f in fils]
    L = mx.lab_of_lin(mx.lin_of(np.array([mx.hex_rgb(c) for c in colors], dtype=float)))
    area = np.asarray(area, dtype=float)
    de = mx.de2000(R.lab[None, :, :], L[:, None, :])
    cost = de + np.array([EXTRA_DE[int(k)] for k in R.n])[None, :]
    if 'K' in roles:                                     # Schwarz wird gedruckt, nicht gemischt (Nutzer)
        k = roles.index('K')
        dark = (L[:, 0] < mx.BLACK_L) & (np.hypot(L[:, 1], L[:, 2]) < mx.BLACK_C)
        cost[np.ix_(dark, np.arange(len(R.n)) != k)] += 50.0
    w = np.maximum(area, 1e-6) ** 0.5                    # kleine Flaechen (Augen) zaehlen mehr als ihre Flaeche
    w = w / w.sum()
    chosen = list(range(len(fils)))                      # reine Rollen gibt es immer
    best = cost[:, chosen].min(1)
    C = cost.astype(np.float32)
    K = int(max(0, min(MAX_MIX, K)))
    for it in range(K):                                  # gierig: die Mischung, die am meisten bringt
        if progress:
            progress(it)
        gain = (w[:, None] * np.maximum(best[:, None] - C, 0)).sum(0)
        j = int(np.argmax(gain))
        if gain[j] < 0.01:
            break
        chosen.append(j)
        best = np.minimum(best, cost[:, j])
    for it in range(4):                                  # nachbessern: jede Mischung gegen eine bessere tauschen
        changed = False
        for q in range(len(fils), len(chosen)):
            if progress:
                progress(q)
            rest = chosen[:q] + chosen[q + 1:]
            b = cost[:, rest].min(1)
            gain = (w[:, None] * np.maximum(b[:, None] - C, 0)).sum(0)
            j = int(np.argmax(gain))
            if gain[j] > gain[chosen[q]] + 1e-4:
                chosen[q], changed = j, True
        if not changed:
            break
    lab_ = np.argmin(cost[:, chosen], axis=1)
    used = sorted(set(int(v) for v in lab_) | set(range(len(fils))))
    mixes = [c for c in used if c >= len(fils)]
    use_area = {c: float(area[lab_ == c].sum()) for c in used}
    mixes.sort(key=lambda c: -use_area[c])
    order = list(range(len(fils))) + mixes               # Filament-Nummer = Stelle + 1
    pos = {c: i for i, c in enumerate(order)}
    p = ModelPlan()
    p.fils, p.lh, p.share, p.measured = fils, lh, share, R.measured
    p.pct = [tuple(int(v) for v in R.pct[chosen[c]]) for c in order]
    p.lin = np.array([R.lin[chosen[c]] for c in order])
    p.pred = []
    for v in p.lin:                                      # jede Nummer eine eigene Farbe: daran erkennt der 3MF-Export sie wieder
        c = [int(x) for x in mx.hex_rgb(mx.rgb_hex(mx.srgb_of(v)))]
        q = 0
        while mx.rgb_hex(c) in p.pred:
            c[q % 3] += 1 if c[q % 3] < 255 else -3
            q += 1
        p.pred.append(mx.rgb_hex(c))
    p.label = np.array([pos[int(v)] for v in lab_], dtype=np.int64)
    p.de = np.array([de[i, chosen[int(lab_[i])]] for i in range(len(colors))])
    p.area = np.array([use_area[c] for c in order])
    p.colors = list(colors)
    s = max(float(area.sum()), 1e-9)
    p.de_mean = float((p.de * area).sum() / s)
    p.de_max = float(p.de[area > 0.002 * s].max()) if (area > 0.002 * s).any() else float(p.de.max())
    p.n_mix = len(mixes)
    return p


def recipe_text(p, i, names=None):
    """'40 % Cyan + 60 % Gelb' (names = Uebersetzung der Rollen)"""
    N = names or (lambda r: mx.ROLE_DE[r])
    w = [(v, p.fils[k]['role']) for k, v in enumerate(p.pct[i]) if v]
    return N(w[0][1]) if len(w) == 1 else ' + '.join('%d %% %s' % (v, N(r)) for v, r in w)


def swaps(p, lb, Z, lh):
    """Filamentwechsel (Schaetzung): je Druckschicht alle Rollen, die dort gebraucht werden, in Platz-Reihenfolge. lb = Mischung je
    Dreieck, Z = (n, 2) kleinste/groesste Hoehe. -> (Wechsel, Schichten, Rollen je Schicht im Mittel)"""
    H = float(Z[:, 1].max()) if len(Z) else 0.0
    n = max(1, int(math.ceil(H / lh - 1e-6)))
    a = np.clip((Z[:, 0] / lh).astype(np.int64), 0, n - 1)
    b = np.clip(np.ceil(Z[:, 1] / lh - 1e-6).astype(np.int64) - 1, 0, n - 1)
    b = np.maximum(a, b)
    used = np.zeros((len(p.fils), n), bool)
    for m in np.unique(lb):
        s = lb == m
        d = np.bincount(a[s], minlength=n + 1) - np.bincount(b[s] + 1, minlength=n + 1)
        on = np.cumsum(d)[:n] > 0
        for k, v in enumerate(p.pct[int(m)]):
            if v:
                used[k] |= on
    tot, last = 0, None
    for z in range(n):
        ks = np.nonzero(used[:, z])[0]
        if not len(ks):
            continue
        if last is not None and last != ks[0]:
            tot += 1
        tot += len(ks) - 1
        last = int(ks[-1])
    return tot, n, float(used.sum() / n)


def mesh_of(objs):
    """Modell aus Objekten: (A (n, 3, 3) Welt-mm, Nummer der Farbe je Dreieck, Farben (hex)). Mehrere Objekte werden ein Netz."""
    from hc import scene as sc
    As, Cs = [], []
    for o in objs:
        if o.hidden or o.hole or o.kind == 'image':
            continue
        A, cols = sc.world_tri_array(o)
        A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
        if not len(A):
            continue
        As.append(A)
        Cs.append([cols] * len(A) if isinstance(cols, str) or cols is None else list(cols))
    if not As:
        raise ValueError('Nichts Sichtbares ausgewählt.')
    names = {}
    lb = np.fromiter((names.setdefault(c or '#808080', len(names)) for cs in Cs for c in cs), dtype=np.int64)
    return np.concatenate(As), lb, list(names)
