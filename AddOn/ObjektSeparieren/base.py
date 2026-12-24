# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Figur auf einem Sockel: Unter dem Bauch erreichen die Stuetzen den Koerper nicht. Der Koerper soll deshalb vom Sockel
herunter, die Beine duerfen daran bleiben (Vorgabe des Nutzers). Beine und Sockel bilden zusammen Henkel, darum findet die gewoehnliche Suche
dort nichts. Ausweg: den Sockel in Gedanken abnehmen, die Glieder der uebrigen Figur suchen und danach jedes Glied, das mit richtigem Halt auf
dem Sockel steht (Bein, Schwanz), dem Sockel zuschlagen. Was ihn nur antippt (Schwertspitze, Zehe), wird dort einfach abgeschnitten."""
import numpy as np
from scipy.spatial import cKDTree

from . import seams

GROUND = 0.1                  # ebene Standflaeche, mindestens dieser Anteil des Grundrisses
WHOLE = 0.6                   # davon haengt so viel in einem Stueck zusammen (zwei Fuesse sind kein Sockel)
TOP = 0.5                     # hoechstens so hoch (Anteil der Figur) ist ein Sockel
WAIST = 0.3                   # die Figur haengt an einem kleinen Querschnitt daran, gemessen an der Standflaeche
GOOD = 0.6                    # schlechteste Naht zwischen Sockel und Figur
SHARE = 0.05, 0.6             # Anteil des Sockels an der Oberflaeche


def pedestal(sk, parts):
    """Sockel der Figur -> bool je Knoten oder None"""
    flat, z = sk.bottom(), sk.P[:, 2]
    a = float(sk.na[flat].sum())
    if a < GROUND * float(np.prod(np.ptp(sk.P[:, :2], axis=0))) or sk._comps(flat)[1].max() < WHOLE * a:
        return None
    best = None
    for p in parts:
        for m in (p.m, ~p.m):
            s = float(sk.na[m].sum()) / sk.tot
            if p.q <= GOOD and SHARE[0] < s < SHARE[1] and (best is None or s < best[0]) and sk.floor(m) > 0.9 and \
                    float(np.quantile(z[m], 0.98)) < z.min() + TOP * np.ptp(z) and sk.section(m) < WAIST * a:
                best = s, m
    return None if best is None else best[1]



LEG = 1.45                    # schlechteste Naht am Bein: weich angewachsen, aber der Koerper muss herunter
LEGS = 0.3                    # groesser ist ein Bein nicht (Anteil der Figur ohne Sockel)
TOUCH = 0.1                   # Beruehrung, kleiner als dieser Teil der groessten: nur angetippt
STEEP = 0.4                   # so gerade (Kosinus) muss jede Schnittflaeche zur gemeinsamen Steckrichtung stehen
SPLIT = 0.35                  # so weit (Anteil am Beinradius) bleibt die Naht vom Schritt weg
NECK = 0.3                    # so deutlich muss eine einzelne Naht sein, an der die Figur ueber Beinen und Sockel endet (Guertel)
REST = 0.25                   # so viel muss vom Koerper uebrig bleiben


def spots(sk, m, s):
    """Stellen, an denen die Figur s = sk.only(~m) den Sockel m beruehrt -> (Nummer je Knoten von s oder -1, [Querschnitt in mm²])"""
    wide = s.ground.copy()
    for _ in range(2):                                            # dicht beieinander liegende Zehen sind eine Stelle
        e = wide[s.a] != wide[s.b]
        wide[s.a[e]] = wide[s.b[e]] = True
    cc = s._comps(wide)[0]
    nr = np.full(s.nn, -1)
    u, nr[wide] = np.unique(cc[wide], return_inverse=True)
    c = m[sk.pa] != m[sk.pb]                                      # Wuerfelpaare quer durch die Beruehrung
    ix = np.full(sk.nn, -1)
    ix[s.full] = np.arange(s.nn)
    v = ix[np.where(m[sk.pa[c]], sk.pb[c], sk.pa[c])]
    w = np.flatnonzero(s.ground)
    near = w[cKDTree(s.P[w]).query(s.P[v])[1]]
    return nr, np.bincount(nr[near], minlength=len(u)) * sk.grid.h ** 2 / 1.5


def _limb(s, p, least):
    return p.share * s.tot * 4 * np.pi > least * p.length ** 2


def legs(s, S, nr, size):
    """Welche Glieder S der Figur s stehen auf dem Sockel? -> [Part] oder None, wenn der Koerper noch woanders richtig aufsitzt"""
    n = len(size)
    tot = np.maximum(np.bincount(nr[s.ground], minlength=n), 1)
    con = np.array([np.bincount(nr[p.m & s.ground], minlength=n) / tot > 0.8 for p in S]).reshape(len(S), n)
    tip = (size < TOUCH * size.max()) & (np.sqrt(size / np.pi) < seams.WEAK * np.ptp(s.P, axis=0).max())      # nur angetippt: wird einfach abgeschnitten
    free = [p for p, c in zip(S, con) if not c.any() and p.q <= seams.CLEAR + 0.2 and p.share >= seams.SMALL and _limb(s, p, seams.LIMB)]
    wide = [2.6 * 2 * np.pi * p.r * (2 if p.held else 1) for p in S]
    good = [i for i, p in enumerate(S) if con[i].any() and p.q <= LEG and p.share <= LEGS and _limb(s, p, seams.BULGE) and p.length < wide[i]]

    def many(i):
        """Sammelstueck: beide Beine stecken einzeln und kaum schlechter darin"""
        c = [j for j in good if S[j].q <= S[i].q + 0.5 and seams._inside(s, S[j], S[i])]
        return any(S[a].share + S[b].share > 0.5 * S[i].share and seams._apart(s, S[a], S[b]) for a in c for b in c if a < b)
    good = [i for i in good if not many(i)]
    N = {i: s.across(S[i].m) for i in good}
    N = {i: v / max(float(np.linalg.norm(v)), 1e-9) for i, v in N.items()}

    def pick(d):
        """Zu jeder Stelle das beste Bein, das sich in Richtung d abziehen laesst -> [Nummer] oder None"""
        out, left = [], ~tip
        for k in np.argsort(-size):
            if not left[k]:
                continue
            c = [i for i in good if con[i][k] and N[i] @ d > STEEP and all(seams._apart(s, S[i], S[p]) for p in out)]
            c = [i for i in c if not any(seams._inside(s, f, S[i]) for f in free)] or c      # Bein ohne Schweif, wenn es das gibt
            if not c:
                return None
            i = min(c, key=lambda i: S[i].q)
            for j in sorted(c, key=lambda j: S[j].share):         # lieber das ganze Glied
                if S[j].share > S[i].share and S[j].q <= S[i].q + seams.SLACK + 0.25 * S[i].q:
                    i = j
            out.append(i)
            left &= ~con[i]
        return out if sum(S[i].share for i in out) < 1.0 - REST else None
    k = np.arange(300) + 0.5                                      # der Koerper wird nach oben abgehoben, auch schraeg
    z, w = 1 - 0.85 * k / len(k), np.pi * (1 + 5 ** 0.5) * k
    best = None
    for d in np.stack([np.cos(w) * np.sqrt(1 - z * z), np.sin(w) * np.sqrt(1 - z * z), z], 1):
        o = pick(d)
        if o:
            c = np.mean([S[i].q for i in o]) + 0.5 * max(S[i].q for i in o) + 2.0 * (1.0 - min(N[i] @ d for i in o)) + 0.1 * (1.0 - d[2])
            if best is None or c < best[0]:
                best = c, o
    return None if best is None else [S[i] for i in best[1]]


def _over(sk, parts, m, L, fav=()):
    """Eine einzige deutliche Naht oberhalb von Sockel m und Beinen L (Guertel, Rocksaum) -> (bool je Knoten, Guete) oder (None, 0)"""
    z, all_ = sk.P[:, 2], []
    for p in parts:
        for x in (p.m, ~p.m):
            s = float(sk.na[x].sum()) / sk.tot
            if p.q <= NECK and p.held == 0 and s < 1.0 - REST and p.length < (1.6 if L is None else 3.6) * 2 * np.pi * p.r and \
                    float(np.quantile(z[x], 0.98)) < z.min() + 0.62 * np.ptp(z) and float(sk.na[m & ~x].sum()) < 0.02 * float(sk.na[m].sum()) and \
                    s > 1.2 * float(sk.na[m].sum()) / sk.tot and (L is None or float(sk.na[L & ~x].sum()) < 0.1 * float(sk.na[L].sum())):
                all_.append((p.q, x, s, id(p) in fav))
    if not all_:
        return None, 0.0
    all_ = [c for c in all_ if c[0] <= min(q[0] for q in all_) + seams.SLACK]
    q, x, _s, _f = max([c for c in all_ if c[3]] or all_, key=lambda c: c[2])      # die auch sonst gewaehlte Naht (Taille statt quer durch die Brust), sonst das groesste Stueck
    return x, q


def _usual(sk, parts):
    """Was die gewoehnliche Auswahl an der ganzen Figur von sich aus trennen wuerde -> {id(Part)}"""
    out = {id(p) for p in seams.choose(sk, parts) if p.level == 1 and p.q <= seams.AUTO}
    for p in parts:                                               # wieder wie vorher
        if p.was is not None:
            p.turn(sk)
        p.was = None
    return out


def _crotch(sk, s, L):
    """Beine, die im Schritt aneinanderstossen, haetten eine gemeinsame Naht quer durch die Luft: der Schritt bleibt am Koerper. -> Knoten der ganzen Figur, davon der Kern"""
    out, core = np.zeros((2, sk.nn), bool)
    for i, p in enumerate(L):
        for q in L[:i]:
            c = p.m[s.a] & q.m[s.b] | q.m[s.a] & p.m[s.b]
            if not c.any():
                continue
            two = p.m | q.m
            k = np.flatnonzero(two)
            r = SPLIT * min(p.r, q.r)
            d = cKDTree(s.P[np.unique(np.r_[s.a[c], s.b[c]])]).query(s.P[k])[0]
            near = k[d < r]
            if all(s.na[near[w.m[near]]].sum() < 0.2 * s.na[w.m].sum() for w in (p, q)):      # Beine der Laenge nach aneinander: dann bleibt es eine Naht
                out[s.full[near]] = True
                core[s.full[k[d < 0.5 * r]]] = True
    return out, core


def stand(sk, parts, find):
    """Figur auf einem Sockel: Sockel samt Beinen als ein Teil. find(Figur ohne Sockel) -> ihre Naehte.
    -> (alle Vorschlaege, ausgewaehlte) oder None, wenn es keinen Sockel gibt oder sich der Koerper nicht davon loesen laesst"""
    m = pedestal(sk, parts)
    if m is None:
        return None
    s = sk.only(~m)
    Q = find(s)
    S = seams.choose(s, Q)
    L = legs(s, S, *spots(sk, m, s))
    x, worst, bar = None, -1.0, None
    if L:
        x = m.copy()
        for p in L:
            x[s.full[p.m]] = True
        off, bar = _crotch(sk, s, L)
        x &= ~off
        worst = max(p.q for p in L)
    y, q = _over(sk, parts, m, None if x is None else x & ~m, _usual(sk, parts)) if not L or len(L) < 3 else (None, 0.0)      # Vierbeiner: der Bauch haengt ueber dem Sockel
    if y is not None and (x is None or worst > min(seams.CLEAR, q - 0.05)):
        x, bar = y, None
    if x is None:
        return None
    x = sk.solid(x)
    t = sk.only(~x, False)                                        # der Koerper mit allem, was noch daran ist
    full = np.zeros(sk.nn, bool)
    rest = []
    for p, m in [(p, None) for p in Q] + [(p, p.m if p.share <= 0.5 else ~p.m) for p in parts]:      # auch die Naehte, die schon mit Sockel zu finden waren
        full[:] = False
        full[s.full[p.m] if m is None else m] = True
        if float(sk.na[full & x].sum()) > 0.03 * float(sk.na[full].sum()):
            continue
        q = seams.Part(t, full[t.full], p.seed, p.tip)
        q.q = p.q
        if not q.m.any() or q.m.all():
            continue
        if q.share > 0.5:
            q.m = ~q.m
            q = seams.Part(t, q.m, p.seed, p.tip)
            q.q = p.q
        rest.append(q)
    rest = seams.unique(t, rest)
    e = x[sk.a] != x[sk.b]                                        # was zwischen Sockel und Koerper liegt (Hinterleib, Rock), bleibt am Koerper
    rim = np.bincount(np.where(x[sk.a[e]], sk.b[e], sk.a[e]), weights=sk.l[e], minlength=sk.nn)[t.full] / 1.27
    near = np.array([rim[p.m].sum() for p in rest])
    shown = seams.choose(t, [p for p, n in zip(rest, near) if n < 0.08 * p.length or p.share * t.tot * 4 * np.pi > seams.LIMB * (p.length + n) ** 2])
    for q in rest:                                                # zurueck auf die ganze Figur
        full[:] = False
        full[t.full[q.m]] = True
        q.m, q.was, q.share = full.copy(), None, float(sk.na[full].sum()) / sk.tot
    base = seams.Part(sk, x)
    base.bar = None if bar is None or not (bar & ~x).any() else bar & ~x
    base.q, base.level, base.stand, base.core = min(base.q, 0.5), 1, True, False
    shown = [base] + shown
    for i, p in enumerate(shown):
        p.nr = i + 1
    more = [p for p in parts if not any(seams._same(sk, p, q) for q in shown + rest)]
    for p in more:
        p.level = p.nr = 0
        if sk.stands(p.m) and p.q <= seams.AUTO and float(sk.na[p.m & ~x].sum()) < 0.03 * float(sk.na[p.m].sum()):      # Stein allein: zum Anklicken
            p.level, p.nr = 2, len(shown) + 1
            shown.append(p)
    return [base] + rest + more, shown
