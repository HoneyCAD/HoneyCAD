# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zwischenstaende der selektiven Rundung (0.174.0): was schon gerundet ist, wird nicht noch einmal gerechnet.

Gerechnet wurde bei jedem Klick die ganze Auswahl neu vom scharfen Koerper aus. Das ist noetig, wo Kanten aneinanderstossen, aber
nicht fuer Kanten weit weg davon - und brauchte EINE Stelle die langsame Rollkugel (15 s), brauchte sie danach jeder Klick am Teil.
Hier liegt zu jeder schon gerechneten Auswahl das fertige Netz. Ein neuer Klick sucht die groesste davon, deren Kanten die uebrigen
nicht beruehren; nur diese uebrigen kommen dann dazu. Findet sich keine (oder faellt das Ergebnis durch die Pruefung), wird wie bisher
alles gerechnet. Nur im Arbeitsspeicher - im Projekt stehen weiter scharfer Koerper und Auswahl (hc.roundsave)."""
import numpy as np

WEIT = 1.25                                                 # so viele Radiensummen Abstand trennen zwei Kanten (die Pruefung entscheidet)
MAX_N, MAX_T = 40, 3000000                                  # hoechstens so viele Staende bzw. Dreiecke


def _abstand(P0, P1, Q0, Q1):
    """Kleinster Abstand der Strecken P (n) von den Strecken Q (m) -> (n,m)"""
    d1, d2 = (P1 - P0)[:, None], (Q1 - Q0)[None]
    r = P0[:, None] - Q0[None]
    a, e = np.maximum((d1 * d1).sum(2), 1e-18), np.maximum((d2 * d2).sum(2), 1e-18)
    b, c, f = (d1 * d2).sum(2), (d1 * r).sum(2), (d2 * r).sum(2)
    n = a * e - b * b
    s = np.where(n > 1e-9 * a * e, np.clip((b * f - c * e) / np.where(n > 1e-9 * a * e, n, 1.0), 0.0, 1.0), 0.0)
    t = (b * s + f) / e
    s = np.where(t < 0.0, np.clip(-c / a, 0.0, 1.0), np.where(t > 1.0, np.clip((b - c) / a, 0.0, 1.0), s))
    t = np.clip(t, 0.0, 1.0)
    return np.sqrt((((r + d1 * s[..., None]) - d2 * t[..., None]) ** 2).sum(2))


def _schluessel(ch):
    return frozenset((int(j), float(v[0]), int(v[1])) for j, v in ch.items())


def merken(bs, ch, T, eff=None, bogen=None):
    """Fertiges Netz T (Welt, (n,3,3)) zur Auswahl ch behalten"""
    s = bs.get('stand')
    if s is None or s[0] is not bs['edges']:                # (andere Kantenliste: die Nummern gelten nicht mehr)
        s = bs['stand'] = (bs['edges'], {})
    D = s[1]
    k = _schluessel(ch)
    D.pop(k, None)
    D[k] = (np.asarray(T, dtype=np.float64).reshape(-1, 3, 3), dict(eff or {}), dict(bogen or {}))
    while len(D) > MAX_N or (len(D) > 1 and sum(len(x[0]) for x in D.values()) > MAX_T):
        D.pop(next(iter(D)))


def finden(bs, ch):
    """Groesster fertiger Stand, dessen Kanten alle in ch liegen und die uebrigen nicht beruehren
    -> (Netz, uebrige Auswahl, eff, bogen) oder None. Uebrige leer: genau diese Auswahl war schon einmal gerechnet."""
    s = bs.get('stand')
    if s is None or s[0] is not bs['edges'] or not ch:
        return None
    ganz = _schluessel(ch)
    if ganz in s[1]:
        T, eff, bogen = s[1][ganz]
        return T, {}, eff, bogen
    kand = sorted((k for k in s[1] if k and k < ganz), key=len, reverse=True)
    if not kand:
        return None
    js = [j for j in ch if j < len(bs['edges'])]
    P0, P1 = (np.asarray([bs['edges'][j][c] for j in js], dtype=np.float64).reshape(-1, 3) for c in ('C0', 'C1'))
    R = np.asarray([float(ch[j][0]) for j in js])
    for k in kand:
        drin = {x[0] for x in k}
        m = np.asarray([j in drin for j in js])
        if m.all() or not m.any():
            continue
        d = _abstand(P0[~m], P1[~m], P0[m], P1[m])
        if (d > WEIT * (R[~m][:, None] + R[m][None]) + 0.1).all():
            T, eff, bogen = s[1][k]
            return T, {j: v for j, v in ch.items() if j not in drin}, eff, bogen
    return None
