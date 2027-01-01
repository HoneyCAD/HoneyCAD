# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - Rechenteil (ohne Tk).

Farben aus duennen Schichten von Cyan, Magenta, Gelb und Weiss (oder Schwarz), von oben gesehen im normalen Licht (ohne Licht
von hinten wie bei einer Lithophanie). Fuer flache mehrfarbige Objekte, z. B. aus dem SVG Generator.

Verfahren (Recherche 2026-12-13; Quellen in Claude-Context/WISSEN/CYMK_Mischer.md):
  * Jeder von oben sichtbare Farbbereich bekommt einen eigenen Stapel aus N Farbschichten (je eine Druckschicht dick) auf einer
    deckenden Unterlage (Weiss; im Schwarz-Modus waehlbar). Liegen in einer Druckschicht verschiedene Filamente, kostet das
    Filamentwechsel - darum sucht der Planer Stapel, die sich je Druckschicht moeglichst wenige Filamente teilen (Regler).
  * Farbe eines Stapels: Kubelka-Munk je Farbkanal (lineares RGB). Jedes Filament hat R_unendlich (seine Farbe, dick gedruckt)
    und eine Streuung S. S folgt aus dem TD-Wert (HueForge "Transmission Distance"): EINE Schicht der Dicke h verdeckt die
    Helligkeit des Untergrunds zu sqrt(h / (TD/10)) - die HueForge-Faustregel (volle Deckung im Auflicht bei etwa TD/10),
    wie AutoForge sie nutzt. Uebereinander: R = R1 + T1^2 R2 / (1 - R1 R2); das mischt subtraktiv (Cyan ueber Gelb = Gruen).
  * Abweichung als CIEDE2000. Ohne schwarzes Filament bleibt das dunkelste Grau bei etwa L* 30 (Brunton u. a. 2015 messen
    mit CMY+Weiss L* 32) - Schwarz wird dann nur angenaehert (Warnung).
"""
import math
import os

import numpy as np

from hc.filaments import (LUM, M_XYZ, OLD_SETS, ROLE_DE, ROLES, SETS, WP, choices, de2000, filaments, hex_rgb, lab_hex, lab_of_lin,  # noqa: F401
                          lin_hex, lin_of, migrate, rgb_hex, roles_of, set_by_key, short_name, srgb_of)      # seit 0.193.0 im Programm

NMAX = 9                      # hoechstens so viele Farbschichten (4**9 = 262144 Stapel)
NMAX5 = 8                     # mit 5 Rollen (0.5.0): 5**8 = 390625 Stapel, 5**9 waeren 2 Mio.
BLACK_L, BLACK_C = 25.0, 15.0  # so dunkle, fast farblose Ziele gelten als Schwarz: mit 5 Rollen echtes Schwarz obenauf (0.5.0)
BLACK_COVER = 0.98            # ... so viele reine schwarze Schichten, dass nichts mehr durchscheint
COV_MAX = 0.995               # Deckung einer Schicht hoechstens (sonst wird S unendlich)
RMIN = 0.03                   # kleinster Rueckstrahlwert je Kanal (Hex #000000 ist kein echtes Filament)
G_PER_SWAP = (0.3, 0.9)       # Spuelabfall je Wechsel in g (Bambu P1S, PLA; Recherche: 190-670 mm3 + 45 mm3 Turm)
SKIN_GAP = 0.001              # mm: jede Schichtflaeche so viel kleiner (0.138.1) - Flaechen desselben Filaments, die sich nur
                              # in einem Punkt / an einer Kante beruehren, hielt manifold3d mit doppelten Punkten auseinander;
                              # das Verschweissen beim Uebernehmen ins Projekt (1e-5 mm) zog sie zusammen und riss Loecher
                              # (Nutzer-Frieren: 42 mm3 im Weiss). 2 um Fuge zwischen den Koerpern schliesst jeder Slicer.
RUN_PEN = 0.15                # Aufschlag (dE) je Filamentwechsel INNERHALB eines Stapels: bei fast gleicher Farbe ruhigere
                              # Stapel - weniger Streifen, weniger Dreiecke (gemessen an Frieren, siehe WISSEN/CYMK_Mischer.md)

# Duesen: (Durchmesser, kleinste, groesste Schichthoehe, Farbschicht-Vorschlag, erste Schicht, Standard-Schicht, Linie, Quelle)
NOZZLES = [
    (0.15, 0.03, 0.11, 0.04, 0.08, 0.08, 0.17, 'Faustregel'),
    (0.2, 0.04, 0.14, 0.06, 0.10, 0.10, 0.22, 'Bambu Studio'),
    (0.25, 0.05, 0.19, 0.06, 0.12, 0.12, 0.27, 'Faustregel'),
    (0.3, 0.06, 0.22, 0.08, 0.15, 0.15, 0.32, 'Faustregel'),
    (0.4, 0.08, 0.28, 0.08, 0.20, 0.20, 0.42, 'Bambu Studio'),
    (0.5, 0.10, 0.35, 0.10, 0.25, 0.25, 0.52, 'Faustregel'),
    (0.6, 0.12, 0.42, 0.12, 0.30, 0.30, 0.62, 'Bambu Studio'),
    (0.8, 0.16, 0.56, 0.16, 0.40, 0.40, 0.82, 'Bambu Studio'),
    (1.0, 0.20, 0.70, 0.20, 0.50, 0.50, 1.02, 'Faustregel'),
    (1.2, 0.24, 0.84, 0.24, 0.60, 0.60, 1.22, 'Faustregel'),
]


def nmax(nf):
    """hoechste Zahl der Farbschichten bei nf Filamenten"""
    return NMAX if nf <= 4 else NMAX5


def nozzle(d):
    """Zeile der Duese mit Durchmesser d (naechstliegende)"""
    return min(NOZZLES, key=lambda r: abs(r[0] - float(d)))


# ------------------------------------------------------------------ Licht in den Schichten
def layer_cover(lh, td):
    """Anteil des Untergrunds (Helligkeit), den EINE Schicht der Dicke lh verdeckt (HueForge-Faustregel, wie AutoForge)"""
    return float(min(math.sqrt(max(lh, 1e-9) / max(td / 10.0, 1e-9)), COV_MAX))


def km_rt(Rinf, S, d):
    """Kubelka-Munk: Rueckstrahlung R und Durchlass T einer Schicht der Dicke d (je Kanal, numerisch stabil)"""
    ks = (1 - Rinf) ** 2 / (2 * Rinf)
    a = 1 + ks
    b = np.sqrt(a * a - 1)
    e = np.exp(-b * S * d)
    e2 = e * e
    den = (a + b) - (a - b) * e2
    return (1 - e2) / den, 2 * b * e / den


def optics(fils, lh):
    """je Filament: Rinf, S (1/mm) und R, T einer Schicht der Dicke lh"""
    out = []
    for f in fils:
        Rinf = np.clip(lin_hex(f['hex']), RMIN, 1 - RMIN)
        want = layer_cover(lh, f['td'])
        lo, hi = 1e-4, 1e7
        for _ in range(120):
            S = math.sqrt(lo * hi)
            R, T = km_rt(Rinf, S, lh)
            if 1 - float(LUM @ (T * T / (1 - R))) < want:
                lo = S
            else:
                hi = S
        R, T = km_rt(Rinf, S, lh)
        out.append(dict(Rinf=Rinf, S=S, R=R, T=T, cover=want))
    return out


def stack_lin(opt, digits, base):
    """Farbe (linear) EINES Stapels: digits = Filament je Schicht von oben, darunter dicke Unterlage base"""
    acc = opt[base]['Rinf'].copy()
    for f in reversed(list(digits)):
        R, T = opt[f]['R'], opt[f]['T']
        acc = R + T * T * acc / (1 - R * acc)
    return acc


class Table:
    """Alle nf**N Stapel: idx (N, S) Filament je Schicht (0 = oben), lin (S, 3), lab (S, 3)"""

    def __init__(self, opt, N, base):
        nf = len(opt)
        self.N, self.base, self.nf = N, base, nf
        self.idx = np.indices((nf,) * N, dtype=np.uint8).reshape(N, -1)
        Rl = np.array([o['R'] for o in opt])
        Tl = np.array([o['T'] for o in opt])
        acc = np.tile(opt[base]['Rinf'], (self.idx.shape[1], 1))
        for k in range(N - 1, -1, -1):
            R, T = Rl[self.idx[k]], Tl[self.idx[k]]
            acc = R + T * T * acc / (1 - R * acc)
        self.lin = acc
        self.lab = lab_of_lin(acc)


_TABLES = {}


def table(fils, lh, N, base):
    key = (tuple((f['hex'], round(f['td'], 4)) for f in fils), round(lh, 5), N, base)
    t = _TABLES.get(key)
    if t is None:
        if len(_TABLES) > 6:
            _TABLES.clear()
        t = _TABLES[key] = Table(optics(fils, lh), N, base)
    return t


# ------------------------------------------------------------------ mehrere Kerne (0.4.0)
# Nutzer: „es läd aber sehr langsam … vielleicht gibt es eine möglichkeit, das das ganze etwas schneller läd“. numpy gibt bei großen
# Feldern die Sperre (GIL) frei: der Farbabstand je Bereich läuft auf mehreren Kernen echt parallel (Platte, 8 Schichten: 2,0 s ->
# 0,24 s mit 12 Fäden; Ergebnis bitgleich). Alle Kerne (Nutzer: „Grundsätzlich sollten wir alle rechenkerne nutzen die wir zur
# verfügung haben“, i7-13700KF = 24 Fäden); mehr als etwa 12 bringen beim Farbabstand wenig, er hängt dann am Speicher.
_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _POOL = ThreadPoolExecutor(max_workers=max(1, os.cpu_count() or 1), thread_name_prefix='cymk')
    return _POOL


def _each(fn, n):
    """fn(0..n-1) auf mehreren Kernen; Fehler (auch Abbruch aus progress) kommen beim Aufrufer an"""
    if n <= 1:
        for i in range(n):
            fn(i)
        return
    for _r in _pool().map(fn, range(n)):
        pass


def _top_order(de, KC):
    """je Zeile die KC kleinsten Spalten aufsteigend, bei Gleichstand der kleinere Index zuerst - genau wie
    np.argsort(de, axis=1, kind='stable')[:, :KC], aber ohne alles zu sortieren (9 Schichten: 1,4 s -> 0,1 s)"""
    R, S = de.shape
    if KC >= S:
        return np.argsort(de, axis=1, kind='stable')
    out = np.empty((R, KC), np.int64)

    def one(i):
        row = de[i]
        part = np.argpartition(row, KC - 1)[:KC]
        v = row[part].max()
        lt = np.nonzero(row < v)[0]
        eq = np.nonzero(row == v)[0][:KC - len(lt)]
        cand = np.concatenate([lt, eq])
        if not np.isfinite(v) or len(cand) < KC:       # NaN/unendlich (nur über kaputte Lab-Werte): wie früher sortieren
            out[i] = np.argsort(row, kind='stable')[:KC]
            return
        out[i] = cand[np.lexsort((cand, row[cand]))]
    _each(one, R)
    return out


# ------------------------------------------------------------------ Filamentwechsel
def swap_plan(used, nf):
    """used: Bitmasken je Druckschicht (von unten). -> (kleinste Zahl der Wechsel, Reihenfolge je Schicht). Wie Bambu Studio:
    eine Schicht beginnt moeglichst mit dem zuletzt benutzten Filament."""
    INF = 1 << 40
    prev, back = None, []
    for u in used:
        fs = [f for f in range(nf) if u >> f & 1]
        if not fs:
            back.append(None)
            continue
        cur, bk = [INF] * nf, [None] * nf
        for first in fs:
            if prev is None:
                c0, pl = 0, -1
            else:
                pl = min(range(nf), key=lambda l, fi=first: prev[l] + (l != fi))
                c0 = prev[pl] + (pl != first)
            for last in ([first] if len(fs) == 1 else [x for x in fs if x != first]):
                c = c0 + len(fs) - 1
                if c < cur[last]:
                    cur[last], bk[last] = c, (first, pl)
        back.append((fs, bk))
        prev = cur
    orders = [[] for _ in used]
    if prev is None:
        return 0, orders
    last = min(range(nf), key=lambda l: prev[l])
    total = int(prev[last])
    for zi in range(len(used) - 1, -1, -1):
        if back[zi] is None:
            continue
        fs, bk = back[zi]
        first, pl = bk[last]
        mid = [f for f in fs if f not in (first, last)]
        orders[zi] = [first] + mid + ([last] if last != first else [])
        if pl < 0:
            break
        last = pl
    return total, orders


def swap_count(used, nf, start):
    """nur die Zahl (schnell): used ab der ersten Farbschicht, darunter nur Filament start"""
    INF = 1 << 40
    prev = [INF] * nf
    prev[start] = 0
    for u in used:
        fs = [f for f in range(nf) if u >> f & 1]
        if not fs:
            continue
        cur = [INF] * nf
        for first in fs:
            c0 = min(prev[l] + (l != first) for l in range(nf))
            c = c0 + len(fs) - 1
            for last in ([first] if len(fs) == 1 else [x for x in fs if x != first]):
                if c < cur[last]:
                    cur[last] = c
        prev = cur
    return int(min(prev))


# ------------------------------------------------------------------ Planer
class Plan:
    """Ergebnis: je Bereich Oberkante (Druckschicht T), Stapel (Filament je Farbschicht von oben), vorhergesagte Farbe"""


def grid_top(k, h1, lh):
    """Oberkante der Druckschicht k (1 = erste Schicht)"""
    return 0.0 if k <= 0 else h1 + (k - 1) * lh


def plan(regions, fils, lh, h1, N=8, lam=0.2, flat=False, base_min=1.0, base=None, progress=None, solid=False, low=None):
    """regions: [dict(name, color, area, top[, stack])] (top in mm ab Unterkante; stack = feste Filamentfolge von oben, Länge N -
    Farbtest-Platte 0.3.0: der Planer hält sie fest, sie zählt nicht zur Farbabweichung). fils: Filamente in Steckplatz-Reihenfolge.
    base: Index des Unterlage-Filaments (None: Weiss, sonst das hellste). lam: Wechsel-Strafe in dE je Wechsel.
    solid (0.5.1, nur mit Weiss UND Schwarz - Nutzer: „Sollte ja in schwarz gedruckt werden was auch schwarz ist“): schwarze Bereiche sind
    von unten bis oben Schwarz. low = Farbe der Grundplatte des Originals: ist sie schwarz, ist auch der Unterbau schwarz; unter den
    Farben bleibt base_min dick Weiss, damit nichts durchscheint."""
    nf = len(fils)
    N = int(max(2, min(nmax(nf), N)))
    if base is None:
        roles = [f['role'] for f in fils]
        if 'W' in roles:
            base = roles.index('W')
        else:
            base = max(range(nf), key=lambda i: float(lab_hex(fils[i]['hex'])[0]))
    tab = table(fils, lh, N, base)
    R = len(regions)
    tl = np.array([lab_hex(r['color']) for r in regions]).reshape(R, 3)
    fixed = {}
    for i, r in enumerate(regions):
        st_ = r.get('stack')
        if st_ is not None and len(st_) == N:
            c = 0
            for d in st_:
                c = c * nf + int(d)                            # Spalte in Table.idx (oberste Schicht = hoechste Stelle)
            fixed[i] = c
    blk, ik = [], next((i for i, f in enumerate(fils) if f['role'] == 'K'), None)
    if R:
        S = tab.lab.shape[0]
        de = np.empty((R, S), np.float32)
        for i, c in fixed.items():                             # nur dieser Stapel ist erlaubt
            de[i] = np.float32(1e4)
            de[i, c] = 0.0
        free = [i for i in range(R) if i not in fixed]
        # in Blöcken, die im Prozessor-Cache bleiben (9 Schichten = 262144 Stapel: sonst bremst der Speicher), je Block und
        # Bereich eine Aufgabe für alle Kerne; jedes Element wird genau wie vorher gerechnet (bitgleich)
        CH = 8192
        jobs = [(a, i) for a in range(0, S, CH) for i in free]

        def one(j):
            if progress:
                progress(-1)                                   # Abbruch möglich (Fenster: neue Eingabe)
            a, i = jobs[j]
            de[i, a:a + CH] = de2000(tab.lab[a:a + CH], tl[i][None, :]).astype(np.float32)
        _each(one, len(jobs))
        blk = _black(tl, free, fils) if solid else []
        for i in blk:                                          # nur der Stapel ganz aus Schwarz
            c = ik * sum(nf ** q for q in range(N))
            v = de[i, c]
            de[i] = np.float32(1e4)
            de[i, c] = v
        _pure_black(de, tab, tl, [i for i in free if i not in blk], fils, lh, N)
    else:
        de = np.zeros((0, 1), np.float32)
    nruns = 1 + (tab.idx[1:] != tab.idx[:-1]).sum(0) + (tab.idx[-1] != base)          # Laeufe im Stapel (+ Uebergang zur Unterlage)
    dep = (de + np.float32(RUN_PEN) * nruns.astype(np.float32)[None, :]) if R else de
    a = np.array([max(float(r['area']), 1.0) for r in regions])
    wa = a ** (1.0 / 3.0)                                    # kleine Bereiche (Augen ...) zaehlen mehr als ihre Flaeche
    w = wa / wa.sum() if R else wa
    T = [max(1, int(math.floor((float(r['top']) - h1) / lh + 0.5)) + 1) for r in regions]
    if flat and T:
        T = [max(T)] * R
    B = 1 + max(0, int(math.ceil((base_min - h1) / lh - 1e-9)))
    raise_n = max([0] + [N + B - t for t in T])
    T = [t + raise_n for t in T]
    under = [ik if i in blk else base for i in range(R)]      # Filament unter den Farbschichten je Bereich
    z_low = 0                                                # Unterbau bis zu dieser Schicht ganz schwarz
    if solid and ik is not None and low is not None and _is_black(lab_hex(low)) and 'W' in [f['role'] for f in fils]:
        bw = max(1, int(math.ceil(base_min / lh - 1e-9)))
        z_low = max(0, min([T[i] - N - bw for i in range(R) if i not in blk] or [max(T) if T else 0]))
    ch, F = _optimize(dep, tab.idx, T, N, under, lam, w, nf, progress, base) if R else ([], None)
    p = Plan()
    p.fils, p.lh, p.h1, p.N, p.base, p.lam, p.flat = fils, lh, h1, N, base, lam, flat
    p.under, p.z_low, p.low = under, z_low, (ik if z_low else base)
    zc = max(1, min(t - N + 1 for t in T)) if T else 1
    p.first = z_low + 1 if z_low else (1 if blk else zc)      # ab hier liegt mehr als ein Filament in der Schicht
    p.T, p.raise_n, p.raise_mm = T, raise_n, raise_n * lh
    p.choice = ch
    p.stacks = [[int(v) for v in tab.idx[:, c]] for c in ch]
    p.de = [float(de[i, c]) for i, c in enumerate(ch)]
    p.lin = [tab.lin[c] for c in ch]
    p.pred = [rgb_hex(srgb_of(tab.lin[c])) for c in ch]
    p.weights = list(w)
    p.fixed = set(fixed)
    free = [i for i in range(R) if i not in fixed]
    ws = float(sum(w[i] for i in free))
    p.de_mean = float(sum(w[i] * p.de[i] for i in free) / ws) if free and ws > 0 else 0.0
    p.de_max = max([p.de[i] for i in free] or [0.0])
    Z = max(T) if T else 0
    p.Z = Z
    p.used = layer_sets(p)
    p.swaps, p.orders = swap_plan(p.used, nf)
    p.height = grid_top(Z, h1, lh)
    p.warnings = warnings(p, regions, tl)
    return p


def _is_black(L):
    return L[0] < BLACK_L and math.hypot(L[1], L[2]) < BLACK_C


def _black(tl, free, fils):
    """schwarze Bereiche, wenn Weiss und Schwarz eingelegt sind"""
    roles = [f['role'] for f in fils]
    return [i for i in free if _is_black(tl[i])] if 'K' in roles and 'W' in roles else []


def _pure_black(de, tab, tl, free, fils, lh, N):
    """Mit 5 Rollen (Weiß UND Schwarz) wird Schwarz gedruckt, nicht gemischt (0.5.0, Nutzer: „Danach wird echtes schwarz gedruckt und
    nicht gemischt“): für schwarze Bereiche sind nur Stapel erlaubt, deren oberste Schichten reines Schwarz sind - so viele, dass
    nichts durchscheint (mindestens 2). Die Schichten darunter bleiben frei (weniger Wechsel)."""
    roles = [f['role'] for f in fils]
    if 'K' not in roles or 'W' not in roles:
        return
    k = roles.index('K')
    c = min(layer_cover(lh, fils[k]['td']), 0.999)
    m = int(min(N, max(2, math.ceil(math.log(1 - BLACK_COVER) / math.log(1 - c) - 1e-9))))
    bad = ~(tab.idx[:m] == k).all(0)
    for i in free:
        if tl[i][0] < BLACK_L and math.hypot(tl[i][1], tl[i][2]) < BLACK_C:
            de[i, bad] += np.float32(50.0)


def layer_sets(p):
    """Bitmaske der Filamente je Druckschicht 1..Z"""
    u = [0] * p.Z
    for i, t in enumerate(p.T):
        for z in range(1, t + 1):
            k = t - z
            f = (p.low if z <= p.z_low else p.under[i]) if k >= p.N else p.stacks[i][k]
            u[z - 1] |= 1 << f
    return u


def layer_filament(p, i, z):
    """Filament des Bereichs i in Druckschicht z (1-basiert) oder None (ueber dem Bereich)"""
    t = p.T[i]
    if z < 1 or z > t:
        return None
    k = t - z
    return (p.low if z <= p.z_low else p.under[i]) if k >= p.N else p.stacks[i][k]


def _optimize(de, idx, T, N, under, lam, w, nf, progress=None, base=0):
    """Gierige Suche ueber die erlaubten Filamente je Druckschicht: jeder Bereich nimmt den besten Stapel, der in jeder seiner
    Schichten ein erlaubtes Filament hat; ein Schritt nimmt ein Filament aus einer Schicht heraus oder fuegt eines hinzu,
    solange Farbabweichung + lam * Wechsel kleiner wird."""
    R, S = de.shape
    Z = max(T)
    zc0 = max(1, min(t - N + 1 for t in T))
    KC = min(S, 4096)
    order = _top_order(de, KC)
    # je Kandidat die Bits seiner Filamente: Schicht k belegt die Bits nf*k ... nf*k+nf-1 (0.4.0: ein Vergleich je Kandidat statt
    # N Verschiebungen und einer Und-Verknüpfung über alle Schichten - Ergebnis gleich, choose etwa 5x schneller)
    want = dig = None
    shN = np.arange(N, dtype=np.int64) * nf
    if N * nf <= 63:
        sh = np.arange(N, dtype=np.uint64)[:, None] * np.uint64(nf)
        want = np.empty((R, KC), np.uint64)
        for i in range(R):
            want[i] = np.bitwise_or.reduce(np.uint64(1) << (idx[:, order[i]].astype(np.uint64) + sh), axis=0)
    else:                                              # passt nicht in 64 Bit (über das Fenster nie: 4 Filamente, N <= 9)
        dig = np.stack([idx[:, order[i]] for i in range(R)]).astype(np.int64)
    full = (1 << nf) - 1
    F = np.full(Z + 1, full, dtype=np.int64)
    zs = [np.array([T[i] - k for k in range(N)], dtype=np.int64) for i in range(R)]

    def allowed(Fz):
        """alle Stapel, deren Schichten nur erlaubte Filamente haben, aufsteigend (Spalte = Ziffern von oben, Basis nf)"""
        c = np.zeros(1, np.int64)
        for k in range(N):
            al = np.array([f for f in range(nf) if int(Fz[k]) >> f & 1], np.int64)
            if not len(al):
                return c[:0]
            c = (c[:, None] * nf + al[None, :]).ravel()
        return c

    def choose(i, Fv):
        if want is not None:
            A = np.uint64(int(np.bitwise_or.reduce(Fv[zs[i]] << shN)))     # erlaubte Filamente je Schicht als Bits
            ok = (want[i] & A) == want[i]
        else:
            ok = ((Fv[zs[i]][:, None] >> dig[i]) & 1).all(0)
        j = int(np.argmax(ok))
        if ok[j]:
            return int(order[i, j])
        cand = allowed(Fv[zs[i]])                         # keiner der besten erlaubt: nur die erlaubten Stapel ansehen (0.4.0,
        if not len(cand):                                 # vorher alle nf**N - 9 Schichten: 10 ms je Suche, 558 Suchen)
            return -1
        return int(cand[np.argmin(de[i, cand])])

    base_lo = [t - N for t in T]                         # Bereich i hat Unterlage in den Schichten 1 .. t-N

    def used_of(chs):
        u = [0] * (Z - zc0 + 1)
        for i in range(R):
            if chs[i] < 0:
                continue
            t = T[i]
            for k in range(N):
                u[t - k - zc0] |= 1 << int(idx[k, chs[i]])
            for z in range(zc0, base_lo[i] + 1):
                u[z - zc0] |= 1 << under[i]
        return u

    def cost(chs):
        if min(chs) < 0:
            return 1e18, 0
        e = float(sum(w[i] * de[i, chs[i]] for i in range(R)))
        s = swap_count(used_of(chs), nf, base)
        return e + lam * s, s

    ch = [choose(i, F) for i in range(R)]
    J, _s = cost(ch)
    cover = {z: [i for i in range(R) if T[i] - N < z <= T[i]] for z in range(zc0, Z + 1)}
    for it in range(400):
        if progress:
            progress(it)
        best = None
        for z in range(zc0, Z + 1):
            regs = cover[z]
            if not regs:
                continue
            cnt = bin(int(F[z])).count('1')
            moves = []
            for f in range(nf):
                on = F[z] >> f & 1
                if on and cnt <= 1:
                    continue
                if on:                                       # Filament f aus der Schicht nehmen
                    aff = [i for i in regs if int(idx[T[i] - z, ch[i]]) == f]
                    if aff:
                        moves.append((F[z] ^ (1 << f), aff))
                else:                                        # Filament f dazunehmen
                    moves.append((F[z] | (1 << f), regs))
                if on and cnt > 2:                           # ganze Schicht nur noch mit f (Sprung zu wenigen Wechseln)
                    moves.append((1 << f, regs))
            for newF, aff in moves:
                G = F.copy()
                G[z] = newF
                ch2 = list(ch)
                for i in aff:
                    ch2[i] = choose(i, G)
                J2, _s2 = cost(ch2)
                if J2 < J - 1e-9 and (best is None or J2 < best[0]):
                    best = (J2, G, ch2)
        if best is None:
            break
        J, F, ch = best
    return ch, F


def warning_text(w, tr=None):
    T = tr or (lambda x: x)
    kind, text, arg = w
    return T(text) % arg if arg is not None else T(text)


def _names(lst, k=8):
    """höchstens k Namen, dann die Anzahl der übrigen (Farbtest-Platte: sonst über 60 Namen in einer Warnung)"""
    return ', '.join(lst[:k]) + (' … (+%d)' % (len(lst) - k) if len(lst) > k else '')


def warnings(p, regions, tl):
    """Hinweise [(Art 'warn'/'info', deutscher Text mit %s, Einsetzung)]: Schwarz ohne K, Weiss ohne W, schwer erreichbare
    Farben, Erhoehung, geschaetzte Filamentwerte"""
    out = []
    roles = [f['role'] for f in p.fils]
    dark = [regions[i]['name'] for i in range(len(regions)) if tl[i][0] < 30 and p.de[i] > 10]
    light = [regions[i]['name'] for i in range(len(regions)) if tl[i][0] > 80 and abs(tl[i][1]) + abs(tl[i][2]) < 25
             and p.de[i] > 10]
    if dark and 'K' not in roles:
        out.append(('warn', 'Ohne schwarzes Filament wird Schwarz nur als dunkles Grau gemischt (etwa L* 30): %s',
                    _names(dark)))
    if light and 'W' not in roles:
        out.append(('warn', 'Ohne weißes Filament sind Weiß und helle Farben nicht erreichbar: %s', _names(light)))
    seen = set(dark) | set(light)
    bad = [regions[i]['name'] for i in range(len(regions)) if p.de[i] > 15 and regions[i]['name'] not in seen]
    if bad:
        out.append(('warn', 'Schwer erreichbar (Abweichung über 15): %s', _names(bad)))
    if p.raise_n:
        out.append(('info', 'Für die Farbschichten wurde das Objekt um %s mm erhöht.', ('%.2f' % p.raise_mm)))
    mats = []
    for f in p.fils:
        if f.get('mat') and f['mat'] not in mats:
            mats.append(f['mat'])
    if len(mats) > 1:
        out.append(('warn', 'Verschiedene Materialien (%s): PLA und PETG haften schlecht aneinander – möglichst ein Material.',
                    ' + '.join(mats)))
    weak = [f['name'] for f in p.fils if f['role'] in 'CMY' and f['td'] > 12]
    if weak:
        out.append(('info', 'Sehr durchscheinend (TD über 12), Farben mit viel davon werden blass: %s', ', '.join(weak)))
    est = [f['name'] for f in p.fils if f.get('est')]
    if est:
        out.append(('info', 'Geschätzte Werte (bitte prüfen): %s', ', '.join(est)))
    return out


# ------------------------------------------------------------------ Bereiche aus Objekten
def regions_from_objects(objs, min_area=0.05, simplify=0.01):
    """Sichtbare Farbbereiche von oben: dict(regions=[dict(name, color, area, top, cs)], foot, cav, z0, box, parts)
    (cs = manifold3d.CrossSection in Welt-XY; top/Hoehen ab Unterkante z0). Teile wie beim 3MF-Export (Loecher abgezogen,
    Ueberschneidungen geloest)."""
    import manifold3d as m
    from hc import threemf
    from hc import svggen
    obs = threemf.collect(objs, apply_holes=True)
    parts = [p for ob in obs for p in ob['parts']]
    if not parts:
        raise ValueError('Nichts Sichtbares ausgewählt.')
    box = np.array([p['box'] for p in parts])
    z0 = float(box[:, 2].min())
    items = []
    for p in parts:
        M = p['M']
        bb = M.bounding_box()
        items.append(dict(name=p['name'] or '', color=p['color'], M=M, top=float(bb[5]) - z0, bot=float(bb[2]) - z0,
                          proj=svggen._clean(M.project())))
    items.sort(key=lambda d: -d['top'])
    cover = m.CrossSection()
    raw = []
    for it in items:
        vis = svggen._clean(it['proj'] - cover)
        if simplify and not vis.is_empty():                  # dichte Kurven ausduennen (weit unter der Duese; Spalt schliesst der Slicer)
            vis = svggen._clean(vis.simplify(simplify))
        cover = cover + it['proj']
        if vis.is_empty() or vis.area() < min_area:
            continue
        raw.append(dict(name=it['name'], color=it['color'], top=it['top'], cs=vis))
    merged = {}
    for r in raw:                                            # gleiche Farbe + gleiche Hoehe = ein Bereich
        k = (r['color'], round(r['top'], 3))
        if k in merged:
            merged[k]['cs'] = merged[k]['cs'] + r['cs']
            merged[k]['names'].append(r['name'])
        else:
            merged[k] = dict(r, names=[r['name']])
    regions = []
    for r in merged.values():
        names = [n for n in dict.fromkeys(r['names']) if n]
        regions.append(dict(name=' + '.join(names) if names else r['color'], color=r['color'], top=r['top'],
                            cs=r['cs'], area=float(r['cs'].area())))
    regions.sort(key=lambda r: -r['area'])
    foot = svggen._clean(cover)
    if simplify:
        regions = _partition(regions, foot, simplify)
    O = items[0]['M']
    if len(items) > 1:
        O = m.Manifold.batch_boolean([it['M'] for it in items], m.OpType.Add)
    O = O.translate((0.0, 0.0, -z0))
    zlow = min(r['top'] for r in regions) if regions else 0.0
    cav = None
    if zlow > 0.02:                                          # Taschen von unten (z. B. Magnete): bleiben im Ergebnis frei
        from hc.svgimport import extrude_pieces
        C = extrude_pieces(foot, zlow - 0.01) - O
        # nur echte Taschen (0.138.1): dazu kamen sonst hunderte Splitter ohne Volumen, wo Waende von Original und Bereichen
        # aufeinanderliegen - abgezogen liessen sie die Koerper beim Uebernehmen ins Projekt 2-5 mm3 verlieren (Wichtel)
        keep = [c for c in (C.decompose() if not C.is_empty() else [])
                if c.volume() > 0.5 and not c.project().offset(-0.1, m.JoinType.Round, 2.0, 16).is_empty()]
        if keep:
            cav = keep[0] if len(keep) == 1 else m.Manifold.batch_boolean(keep, m.OpType.Add)
    fa = max(float(foot.area()), 1e-9)                       # Grundplatte: ein Teil von ganz unten, das (fast) alles traegt
    low = next((it['color'] for it in items if it['bot'] < 0.02 and float(it['proj'].area()) > 0.9 * fa), None)
    return dict(regions=regions, low=low, foot=foot, cav=cav, z0=z0, box=(box[:, :3].min(0), box[:, 3:].max(0)),
                parts=[dict(name=it['name'], color=it['color'], top=it['top'], bot=it['bot']) for it in items])


def _partition(regions, foot, tol):
    """Gemeinsame Kanten (0.138.1): jeder Bereich wurde fuer sich ausgeduennt - zwischen Nachbarn klafften dabei haarfeine
    Schlitze oder sie ueberlappten um bis zu tol. Beim Uebernehmen ins Projekt (Netz, Speichern/Laden) fielen die Schlitze in
    sich zusammen und rissen Loecher (Nutzer-Frieren: bis 2,7 mm2 in den Farbschichten, schraege Gruben unten). Darum: die
    Bereiche der Groesse nach voneinander abziehen (der kleinere uebernimmt die Kante des groesseren) und die uebrigen Schlitze
    in der Grundflaeche dem anliegenden Bereich geben. Danach teilen sich Nachbarn genau dieselbe Kante."""
    import manifold3d as m
    from hc import svggen
    placed = m.CrossSection()
    out = []
    for r in regions:                                        # groesste zuerst
        cs = svggen._clean(r['cs'] - placed) if not placed.is_empty() else r['cs']
        placed = placed + cs
        out.append(dict(r, cs=cs))
    gaps = svggen._clean(foot - placed)
    if not gaps.is_empty():
        J = m.JoinType.Miter
        for r in out:
            if gaps.is_empty():
                break
            take = svggen._clean(gaps ^ r['cs'].offset(3.0 * tol, J, 2.0))
            if not take.is_empty():
                r['cs'] = svggen._clean(r['cs'] + take)
                gaps = svggen._clean(gaps - take)
    out = [r for r in out if not r['cs'].is_empty()]
    for r in out:
        r['area'] = float(r['cs'].area())
    return out


def original_swaps(parts, lh, h1):
    """Wechsel beim Druck mit einem Filament je Farbe (Vergleich): parts = [dict(color, bot, top)]"""
    from hc.threemf import assign_filaments
    ob = [dict(parts=[dict(color=p['color']) for p in parts])]
    fil = assign_filaments(ob)
    nf = len(fil)
    if nf <= 1:
        return 0, nf
    Z = max(1, int(math.floor((max(p['top'] for p in parts) - h1) / lh + 0.5)) + 1)
    used = [0] * Z
    for p, q in zip(parts, ob[0]['parts']):
        for z in range(1, Z + 1):
            lo, hi = grid_top(z - 1, h1, lh), grid_top(z, h1, lh)
            mid = (lo + hi) / 2
            if p['bot'] - 1e-6 <= mid <= p['top'] + 1e-6:
                used[z - 1] |= 1 << (q['filament'] - 1)
    return swap_plan(used, nf)[0], nf


# ------------------------------------------------------------------ Koerper bauen
def runs(p, i):
    """Bereich i: [(Filament, erste Schicht, letzte Schicht)] von unten"""
    out = []
    t = p.T[i]
    z = 1
    while z <= t:
        f = layer_filament(p, i, z)
        z2 = z
        while z2 + 1 <= t and layer_filament(p, i, z2 + 1) == f:
            z2 += 1
        out.append((f, z, z2))
        z = z2 + 1
    return out


def bodies(p, regions, cav=None):
    """Ein Koerper je Filament (manifold3d.Manifold, Welt-XY, z ab 0): {Filament-Index: Manifold}.
    Seit 0.138.1 Schicht fuer Schicht: je Filament und Druckschicht die Flaeche aller Bereiche mit diesem Filament (2D
    vereinigt, um SKIN_GAP kleiner), gleiche Folgeschichten als ein Prisma; die Prismen liegen nur noch uebereinander.
    Grund (Nutzer-Frieren, 0.138.1): Beruehrten sich Flaechen eines Filaments nur in Punkten/Kanten, ueberstand der Koerper
    das Verschweissen beim Uebernehmen ins Projekt nicht (Loecher bis 2,7 mm2 je Schicht, 42 mm3 im Weiss)."""
    import manifold3d as m
    from hc.svgimport import extrude_pieces
    from hc import svggen
    nf = len(p.fils)
    R = len(regions)
    lay = [[layer_filament(p, i, z) for i in range(R)] for z in range(1, p.Z + 1)]
    union = {}

    def cs_of(ids):
        k = tuple(ids)
        if k not in union:
            cs = regions[ids[0]]['cs'] if len(ids) == 1 else m.CrossSection.batch_boolean(
                [regions[i]['cs'] for i in ids], m.OpType.Add)
            union[k] = svggen._clean(svggen._clean(cs).offset(-SKIN_GAP, m.JoinType.Miter, 2.0))
        return union[k]

    per = {}
    for f in range(nf):
        prev, start = None, 1
        for z in range(1, p.Z + 2):
            ids = tuple(i for i in range(R) if lay[z - 1][i] == f) if z <= p.Z else None
            if ids != prev:
                if prev:
                    cs = cs_of(prev)
                    lo, hi = grid_top(start - 1, p.h1, p.lh), grid_top(z - 1, p.h1, p.lh)
                    if not cs.is_empty() and hi - lo > 1e-6:
                        per.setdefault(f, []).append(extrude_pieces(cs, hi - lo).translate((0.0, 0.0, lo)))
                prev, start = ids, z
    out = {}
    for f, ms in per.items():
        M = ms[0] if len(ms) == 1 else m.Manifold.batch_boolean(ms, m.OpType.Add)
        if cav is not None:
            M = M - cav
        if not M.is_empty() and M.volume() > 1e-6:
            out[f] = M
    return out


def tri_array(M):
    """Manifold -> Dreiecksfeld (n, 3, 3) float64 (to_mesh64: ohne Umweg ueber float32)"""
    mesh = M.to_mesh64()
    V = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    Tr = np.asarray(mesh.tri_verts, dtype=np.int64)
    return V[Tr]


def caps(p, regions):
    """Oberseiten der Bereiche als Dreiecke mit vorhergesagter Farbe (fuer die 3D-Vorschau): (A (n,3,3), Farben)"""
    import manifold3d as m
    A, cols = [], []
    for i, r in enumerate(regions):
        z = grid_top(p.T[i], p.h1, p.lh)
        try:
            M = m.Manifold.extrude(r['cs'], 0.001)
        except Exception:   # noqa
            continue
        X = tri_array(M)
        if not len(X):
            continue
        nz = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])[:, 2]
        X = X[(nz > 0) & (X[:, :, 2].min(1) > 0.0005)]
        X[:, :, 2] = z + 0.03                       # sichtbar ueber der Oberseite (sonst Flimmern in der Vorschau)
        A.append(X)
        cols.extend([p.pred[i]] * len(X))
    if not A:
        return np.zeros((0, 3, 3)), []
    return np.concatenate(A), cols


def layer_rows(p, regions):
    """Tabelle fuer PDF/Fenster: je Druckschicht ab der ersten Farbschicht dict(z (1-basiert), lo, hi, order [Filament-
    Indizes in Druckreihenfolge], regions {Filament: [Bereich-Indizes]}, swaps (Wechsel in dieser Schicht inkl. Uebergang))"""
    rows = []
    last = None
    zc0 = p.first
    for z in range(1, p.Z + 1):
        order = p.orders[z - 1]
        n = max(0, len(order) - 1) + (1 if last is not None and order and order[0] != last else 0)
        if order:
            last = order[-1]
        if z < zc0:
            continue
        regs = {}
        for i in range(len(regions)):
            f = layer_filament(p, i, z)
            if f is not None:
                regs.setdefault(f, []).append(i)
        rows.append(dict(z=z, lo=grid_top(z - 1, p.h1, p.lh), hi=grid_top(z, p.h1, p.lh), order=order, regions=regs, swaps=n))
    return rows


def recipe(p, i, fils=None):
    """Stapel als Text von oben, z. B. 'M M Y C W W W W'"""
    fils = fils or p.fils
    return ' '.join(fils[f]['role'] for f in p.stacks[i])
