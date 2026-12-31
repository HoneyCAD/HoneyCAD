# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee: Ziel numpy - rechnet eine Kachel mit numpy, Schritt fuer Schritt in derselben Rechenfolge wie der uebersetzte Kern.

Zwei Aufgaben: (1) Rueckfall, wenn hc_biti.dll fehlt oder nicht passt - das Programm laeuft weiter, nur langsamer; (2) Gegenprobe im
Test: beide Wege muessen bitgleich sein. Summen laufen deshalb auch hier in 8 Spuren."""
import numpy as np

from .deutung import BYTES, DTYP

_CMP = {'<': np.less, '<=': np.less_equal, '>': np.greater, '>=': np.greater_equal, '==': np.equal, '!=': np.not_equal}
_BIN = {'+': np.add, '-': np.subtract, '*': np.multiply, '/': np.divide}


class ZielNumpy:
    def __init__(self, k, reihen, daten, aus, a, b, akku):
        self.k, self.reihen, self.daten, self.aus, self.a, self.b, self.akku = k, reihen, daten, aus, a, b, akku
        self.n = b - a
        self.R = np.float32 if k.rechnet == 'f32' else np.float64
        self.fehler = False

    # Festes und Einzelnes
    def konst_r(self, v):
        return self.R(v)

    def konst_i(self, v):
        return np.int64(v)

    def fest_r(self, n, i):
        return self.R(self.daten[n].reshape(-1)[i])

    def fest_i(self, n):
        return np.int64(self.daten[n].reshape(-1)[0])

    def lauf(self):
        return np.arange(self.a, self.b, dtype=np.int64)

    # Rechnen
    def bin_r(self, o, a, b):
        return _BIN[o](a, b)

    bin_i = bin_r

    def cmp_r(self, o, a, b):
        return _CMP[o](a, b)

    cmp_i = cmp_r

    def log(self, o, a, b):
        return np.logical_and(a, b) if o == 'und' else np.logical_or(a, b)

    def nicht(self, a):
        return np.logical_not(a)

    def neg(self, a):
        return np.negative(a)

    def wurzel(self, a):
        return np.sqrt(a)

    def betrag(self, a):
        return np.abs(a)

    def wahl(self, m, a, b):
        return np.where(m, a, b)

    def i_zu_r(self, a):
        return self.R(a) if np.ndim(a) == 0 else a.astype(self.R)

    # Lesen
    def _teil(self, n, zeilen, j):
        r = self.reihen[n]
        A = self.daten[n].reshape(-1, r['sp'])
        x = A[zeilen, j]
        return x.astype(self.R) if r['num'][0] == 'f' else x.astype(np.int64)

    def zeile(self, n, ab, teile):
        return [self._teil(n, slice(self.a, self.b), ab + j) for j in range(teile)]

    def greif(self, n, i, ab, teile, maske):
        lang = self.daten[n].reshape(-1, self.reihen[n]['sp']).shape[0]
        gut = np.logical_and(i >= 0, i < lang)
        if np.any(np.logical_and(np.logical_not(gut), True if maske is None else maske)):
            self.fehler = True
        if lang == 0:
            return [np.zeros(np.shape(i), self.R if self.reihen[n]['num'][0] == 'f' else np.int64)] * teile
        i = np.where(gut, i, 0)
        return [self._teil(n, i, ab + j) for j in range(teile)]

    # Veraenderliche, Schleifen
    def var_neu(self, h):
        return [list(h)]

    def var_hol(self, v):
        return v[0]

    def var_setz(self, v, h, maske):
        v[0] = list(h) if maske is None else [np.where(maske, x, y) for x, y in zip(h, v[0])]

    def schleife(self, v, b, maske, koerper):
        i = np.broadcast_to(v, (self.n,)).copy()
        while True:
            an = i < b
            if maske is not None:
                an = np.logical_and(an, maske)
            if not np.any(an):
                return
            koerper(i, np.broadcast_to(an, (self.n,)))
            i = i + 1

    def raus(self, maske):
        pass

    # Ergebnisse
    def _voll(self, h, maske, leer):
        x = np.broadcast_to(h, (self.n,))
        return x if maske is None else np.where(maske, x, x.dtype.type(leer))

    def summe(self, slot, h, maske):
        x = np.zeros((self.n + 7) // 8 * 8)
        x[:self.n] = self._voll(h, maske, 0)
        self.akku[slot:slot + 8] = np.add.reduce(x.reshape(-1, 8), axis=0) + 0.0

    def extrem(self, slot, h, maske, klein, erstes):
        leer = np.inf if klein else -np.inf
        x = self._voll(h, maske, leer)
        x = np.where(np.isnan(x), x.dtype.type(leer), x)
        v = float(x.min() if klein else x.max()) + 0.0
        alt = float(self.akku[slot])
        self.akku[slot] = v if erstes or (v < alt if klein else v > alt) else alt

    def stelle(self, slot, h, maske, klein):
        leer = np.inf if klein else -np.inf
        x = self._voll(h, maske, leer)
        x = np.where(np.isnan(x), x.dtype.type(leer), x)
        i = int(np.argmin(x) if klein else np.argmax(x))
        self.akku[slot] = float(x[i]) + 0.0
        self.akku[slot + 1] = self.a + i if x[i] != leer else -1

    def anzahl(self, slot, maske):
        self.akku[slot] = self.n if maske is None else np.count_nonzero(np.broadcast_to(maske, (self.n,)))

    def liste(self, n, slot, maske):
        i = self.lauf() if maske is None else self.lauf()[np.broadcast_to(maske, (self.n,))]
        self.aus[n][self.a:self.a + len(i)] = i
        self.akku[slot] = len(i)

    def reihe(self, n, h, num):
        A = self.aus[n]
        for j, x in enumerate(h):
            A[(slice(self.a, self.b), j) if len(h) > 1 else slice(self.a, self.b)] = np.broadcast_to(x, (self.n,)).astype(DTYP[num])

    def satz(self, n, felder, breite):
        A = self.aus[n]
        for ab, num, h in felder:
            v = np.ndarray((len(A),), DTYP[num], A.data, ab, (breite,))
            v[self.a:self.b] = np.broadcast_to(h, (self.n,)).astype(DTYP[num])


assert BYTES['f32'] == 4
