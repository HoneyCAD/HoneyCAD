# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee: Deutung - geht den Baum einer Kartusche durch, prueft die Deutzeichen (Typen) und laesst ein "Ziel" rechnen.

Es gibt genau EINE Deutung und mehrere Ziele: numpy (ziel_numpy, laeuft ueberall), LLVM (tools/biti, beim Bauen -> hc_biti.dll) und
das leere Ziel (nur pruefen, Ergebnisse beschreiben). Weil alle dieselbe Rechenfolge bekommen, sind die Ergebnisse bitgleich.

Deutzeichen kosten zur Laufzeit nichts (wie die stummen Zeichen am Wortende): sie pruefen beim Uebersetzen, dass Orte nicht addiert,
Millimeter nicht mit Quadratmillimetern verglichen und Punktnummern nicht als Dreiecksnummern benutzt werden."""
from fractions import Fraction

from .leser import BitiFehler, EINHEIT

VEK = ('ort', 'weg')
DTYP = {'f32': 'float32', 'f64': 'float64', 'i32': 'int32', 'i64': 'int64', 'u8': 'uint8', 'u16': 'uint16', 'wahr': 'uint8'}
BYTES = {'f32': 4, 'f64': 8, 'i32': 4, 'i64': 8, 'u8': 1, 'u16': 2, 'wahr': 1}
VOR = {'zahl': 'f64', 'ort': 'f64', 'weg': 'f64', 'richtung': 'f64', 'mm': 'f64', 'mm2': 'f64', 'mm3': 'f64', 'ganz': 'i64', 'nr': 'i64', 'wahr': 'u8',
       'abbildung': 'f64'}


def _viertelkreis():
    """Feste Zahlen fuer kreis(): 2/pi, pi/2 in drei Stuecken (die ersten beiden haben nur 33 Stellen: Vielfache bleiben genau), 1/2!, 1/3! ..."""
    p, stuecke = Fraction(31415926535897932384626433832795028841971693993751, 2 * 10 ** 49), []
    rest = p
    for stellen in (32, 65):
        x = Fraction(int(rest * 2 ** stellen), 2 ** stellen)
        stuecke.append(float(x))
        rest -= x
    f, kehr = 1, []
    for n in range(2, 18):
        f *= n
        kehr.append(float(Fraction(-1 if n // 2 % 2 else 1, f)))
    return float(1 / p), stuecke + [float(rest)], kehr[0::2], kehr[1::2]                  # ..., Kosinus (2, 4, 6 ...), Sinus (3, 5, 7 ...)


VIERTEL, HALB_PI, KOS, SIN = _viertelkreis()


class Wert:
    """deut: zahl | ort | weg | wahr | ganz | nr; h: Liste der Teile (1 oder 3); dim: Hochzahl der Millimeter (None: die Null passt
    ueberall); raum: welche Tabelle eine nr zaehlt; lauf: True nur fuer die Laufnummer selbst (Zeile statt Zugriff)."""
    __slots__ = ('deut', 'h', 'dim', 'raum', 'lauf')

    def __init__(self, deut, h, dim=Fraction(0), raum=None, lauf=False):
        self.deut, self.h, self.dim, self.raum, self.lauf = deut, h, dim, raum, lauf


def _name(w):
    d = '' if w.dim in (None, 0) else ' in mm' + ('' if w.dim == 1 else '^%s' % w.dim)
    if w.deut == 'nr':
        return 'eine Nummer aus "%s"' % w.raum
    return {'zahl': 'eine Zahl' + d, 'ort': 'ein Ort', 'weg': 'ein Weg' + d, 'wahr': 'ein Wahrheitswert', 'ganz': 'eine ganze Zahl'}[w.deut]


def reihen(k):
    """Form der Eingaben: name -> dict(deut, dim, num, n (Raum), plus, sp (Zahlen je Zeile), teile) - nur fuer Felder."""
    r = {}
    for n, t in k.daten:
        if t['form'] is None:
            continue
        teile = 3 if t['deut'] in ('ort', 'weg', 'richtung') else 1
        sp = teile
        for x in t['form'][1:]:
            sp *= x
        r[n] = dict(deut=t['deut'], num=t['num'] or VOR[t['deut']], n=t['form'][0][0], plus=t['form'][0][1], form=t['form'][1:], sp=sp,
                    teile=teile, raum=t['raum'], zeile=t['zeile'])
    return r


def dim_von(deut):
    return Fraction(EINHEIT[deut]) if deut in EINHEIT else Fraction(1) if deut in VEK else Fraction(0)


class Deutung:
    def __init__(self, k, ziel, datei=None):
        self.k, self.z, self.datei = k, ziel, datei
        self.reihen = reihen(k)
        self.um, self.maske, self.plan, self.akku = {}, None, [], 0
        self.tief = 0

    def f(self, text, zeile):
        return BitiFehler(text, zeile, self.datei)

    # ------------------------------------------------------------ Durchgang fuer eine Kachel bzw. einen 8er-Block
    def lauf(self, maske=None):
        k, z = self.k, self.z
        self.maske, self.akku, self.plan = maske, 0, []
        self.um = {'ursprung': Wert('ort', [z.konst_r(0.0)] * 3, Fraction(1))}
        for n, t in k.daten:
            if t['form'] is not None:
                continue
            d = t['deut']
            if d == 'abbildung':
                self.um[n] = Wert('abbildung', [z.fest_r(n, i) for i in range(12)])
            elif d in ('ort', 'weg', 'richtung'):
                self.um[n] = Wert('weg' if d == 'richtung' else d, [z.fest_r(n, i) for i in range(3)], dim_von(d))
            elif d in ('ganz', 'nr'):
                self.um[n] = Wert(d, [z.fest_i(n)], raum=t['raum'])
            elif d == 'wahr':
                self.um[n] = Wert('wahr', [z.cmp_i('!=', z.fest_i(n), z.konst_i(0))])
            else:
                self.um[n] = Wert('zahl', [z.fest_r(n, 0)], dim_von(d))
        self.um[k.lauf] = Wert('nr', [z.lauf()], raum=k.raum, lauf=True)
        self.je_zeile = any(e[0] in ('reihe', 'satz') for e in k.liefert)
        self.gilt_da = any(a[0] == 'gilt' for a in k.rumpf)
        for a in k.rumpf:
            self.anweisung(a)
        for e in k.liefert:
            self.ergebnis(e)
        return self.plan

    # ------------------------------------------------------------ Anweisungen
    def anweisung(self, a):
        art, z = a[0], a[-1]
        if art == 'setze':
            if a[1] in self.um or a[1] in self.reihen:
                raise self.f('"%s" gibt es schon. Jede Rechnung bekommt ihren eigenen Namen (veraenderlich: :=).' % a[1], z)
            self.um[a[1]] = self.e(a[2])
        elif art == 'var':
            w = self.e(a[2])
            alt = self.um.get(a[1])
            if alt is None:
                if w.deut == 'ganz' and w.dim is None or w.deut == 'ganz':
                    w = self.r(w, z)                                # Vorgabe: gerechnet wird mit Zahlen
                self.um[a[1]] = Wert('var:' + w.deut, self.z.var_neu(w.h), w.dim, w.raum)
            else:
                if not alt.deut.startswith('var:'):
                    raise self.f('"%s" ist fest (mit = gesetzt) und kann nicht geaendert werden.' % a[1], z)
                d = alt.deut[4:]
                w = self.r(w, z) if d == 'zahl' else w
                if w.deut != d:
                    raise self.f('"%s" ist %s, der neue Wert aber %s.' % (a[1], d, _name(w)), z)
                alt.dim = self.gleich(Wert(d, [], alt.dim), w, 'gesetzt', z)
                self.z.var_setz(alt.h, w.h, self.maske)
        elif art == 'gilt':
            w = self.e(a[1])
            if w.deut != 'wahr':
                raise self.f('nach gilt steht eine Bedingung, hier ist es %s.' % _name(w), z)
            self.maske = w.h[0] if self.maske is None else self.z.log('und', self.maske, w.h[0])
            if self.tief or not self.je_zeile:
                self.z.raus(self.maske)
        elif art == 'fuer':
            _x, n, von, bis, rumpf, z = a
            v, b = self.e(von), self.e(bis)
            if v.deut not in ('ganz', 'nr') or b.deut not in ('ganz', 'nr') or (v.deut == b.deut == 'nr' and v.raum != b.raum):
                raise self.f('fuer laeuft von einer Nummer bis zu einer Nummer derselben Tabelle.', z)
            raum = v.raum or b.raum
            um, maske = self.um, self.maske

            def koerper(h, m):
                self.um, self.maske = dict(um), m
                self.um[n] = Wert('nr' if raum else 'ganz', [h], raum=raum)
                self.tief += 1
                for x in rumpf:
                    self.anweisung(x)
                self.tief -= 1
            self.z.schleife(v.h[0], b.h[0], maske, koerper)
            self.um, self.maske = um, maske

    # ------------------------------------------------------------ Ergebnisse
    def ergebnis(self, e):
        art, n, z = e[0], e[1], e[-1]
        p = dict(art=art, name=n, slot=self.akku)
        if art in ('anzahl', 'alle'):
            p['breite'] = 1
            (self.z.anzahl if art == 'anzahl' else self.z.liste)(*((self.akku, self.maske) if art == 'anzahl' else (n, self.akku, self.maske)))
        elif art == 'summe':
            w = self.r(self.e(e[2][0]), z)
            if w.deut not in ('zahl', 'weg'):
                raise self.f('Summen gibt es fuer Zahlen und Wege; hier ist es %s (Ort: erst "- ursprung").' % _name(w), z)
            p.update(breite=8 * len(w.h), teile=len(w.h))
            for i, h in enumerate(w.h):
                self.z.summe(self.akku + 8 * i, h, self.maske)
        elif art in ('kleinstes', 'groesstes'):
            _a, _n, ausdr, bei, _z = e
            ws = [self.r(self.e(x), z) for x in ausdr]
            if any(w.deut != ws[0].deut or w.deut not in ('zahl', 'ort', 'weg') for w in ws):
                raise self.f('hier passen die Werte nicht zusammen: ' + ', '.join(_name(w) for w in ws), z)
            if bei and (len(ws) > 1 or len(ws[0].h) > 1):
                raise self.f('"bei" geht nur mit genau einer Zahl.', z)
            p.update(breite=2 if bei else len(ws[0].h), teile=len(ws[0].h), bei=bei)
            if bei:
                self.z.stelle(self.akku, ws[0].h[0], self.maske, art == 'kleinstes')
            else:
                for w in ws:
                    for i, h in enumerate(w.h):
                        self.z.extrem(self.akku + i, h, self.maske, art == 'kleinstes', w is ws[0])
        elif art == 'reihe':
            _a, _n, num, x, sonst, _z = e
            w = self.e(x)
            if num[0] == 'f':
                w = self.r(w, z)
            if self.gilt_da:
                if sonst is None:
                    raise self.f('mit gilt braucht eine Ergebnis-Reihe ein "sonst ..." fuer die uebrigen Zeilen.', z)
                m, self.maske = self.maske, None
                w = self.wahl(Wert('wahr', [m]), w, self.r(self.e(sonst), z) if num[0] == 'f' else self.e(sonst), z)
                self.maske = m
            if (w.deut in ('zahl', 'ort', 'weg')) != (num[0] == 'f') or (w.deut == 'wahr') != (num == 'wahr'):
                raise self.f('%s passt nicht in eine Reihe aus %s.' % (_name(w), num), z)
            p.update(breite=0, num=num, teile=len(w.h))
            self.z.reihe(n, w.h, num)
        elif art == 'satz':
            felder, ab = [], 0
            for num, x in e[2]:
                w = self.e(x)
                w = self.r(w, z) if num[0] == 'f' else w
                if (w.deut in ('zahl', 'ort', 'weg')) != (num[0] == 'f'):
                    raise self.f('%s passt nicht in ein Feld %s.' % (_name(w), num), z)
                for h in w.h:
                    felder.append((ab, num, h))
                    ab += BYTES[num]
            p.update(breite=0, bytes=ab)
            self.z.satz(n, felder, ab)
        self.akku += p['breite']
        self.plan.append(p)

    # ------------------------------------------------------------ Regeln
    def r(self, w, z):
        """ganze Zahl -> Zahl (alles andere bleibt)"""
        if w.deut == 'ganz':
            return Wert('zahl', [self.z.i_zu_r(w.h[0])], w.dim)
        if w.deut == 'nr':
            raise self.f('mit einer Nummer (Tabelle "%s") kann man nicht rechnen, nur zaehlen und nachschlagen.' % w.raum, z)
        return w

    def gleich(self, a, b, tun, z):
        if a.dim is None:
            return b.dim
        if b.dim is None or a.dim == b.dim:
            return a.dim
        raise self.f('%s und %s koennen nicht %s werden - die Einheiten passen nicht.' % (_name(a), _name(b), tun), z)

    def wahl(self, m, a, b, z):
        if a.deut in ('ganz', 'zahl') and b.deut in ('ganz', 'zahl') and a.deut != b.deut:
            a, b = self.r(a, z), self.r(b, z)
        if a.deut != b.deut and b.dim is None and b.deut in ('ganz', 'zahl') and a.deut in VEK:      # sonst 0
            b = Wert(a.deut, [self.r(b, z).h[0]] * 3, None)
        if a.deut != b.deut or a.raum != b.raum:
            raise self.f('dann und sonst passen nicht zusammen: %s / %s.' % (_name(a), _name(b)), z)
        return Wert(a.deut, [self.z.wahl(m.h[0], x, y) for x, y in zip(a.h, b.h)], self.gleich(a, b, 'gewaehlt', z), a.raum)

    def bin(self, o, a, b, z):
        Z = self.z
        if o in ('und', 'oder'):
            if a.deut != 'wahr' or b.deut != 'wahr':
                raise self.f('"%s" verbindet zwei Bedingungen, hier: %s / %s.' % (o, _name(a), _name(b)), z)
            return Wert('wahr', [Z.log(o, a.h[0], b.h[0])])
        if a.deut in ('ganz', 'nr') and b.deut in ('ganz', 'nr') and o != '/':
            if o in ('<', '<=', '>', '>=', '==', '!='):
                if a.deut == b.deut == 'nr' and a.raum != b.raum:
                    raise self.f('Nummern aus "%s" und "%s" lassen sich nicht vergleichen.' % (a.raum, b.raum), z)
                return Wert('wahr', [Z.cmp_i(o, a.h[0], b.h[0])])
            if a.deut == b.deut == 'nr':
                if o != '-' or a.raum != b.raum:
                    raise self.f('zwei Nummern kann man nur abziehen, und nur aus derselben Tabelle.', z)
                return Wert('ganz', [Z.bin_i('-', a.h[0], b.h[0])])
            if 'nr' in (a.deut, b.deut) and o == '*':
                raise self.f('eine Nummer laesst sich nicht vervielfachen.', z)
            return Wert('nr' if 'nr' in (a.deut, b.deut) else 'ganz', [Z.bin_i(o, a.h[0], b.h[0])], raum=a.raum or b.raum)
        a, b = self.r(a, z), self.r(b, z)
        if 'wahr' in (a.deut, b.deut):
            raise self.f('mit einem Wahrheitswert kann man nicht rechnen (wenn ... dann ... sonst ...).', z)
        if o in ('<', '<=', '>', '>=', '==', '!='):
            if a.deut != 'zahl' or b.deut != 'zahl':
                raise self.f('vergleichen kann man nur Zahlen, hier: %s / %s.' % (_name(a), _name(b)), z)
            self.gleich(a, b, 'verglichen', z)
            return Wert('wahr', [Z.cmp_r(o, a.h[0], b.h[0])])
        if o in ('+', '-'):
            paar = (a.deut, b.deut)
            if paar == ('ort', 'ort'):
                if o == '+':
                    raise self.f('zwei Orte kann man nicht addieren (nur Ort + Weg). Mittelpunkt: mitte(a, b).', z)
                d = 'weg'
            elif paar in (('ort', 'weg'), ('weg', 'ort')):
                if paar[0] == 'weg' and o == '-':
                    raise self.f('Weg minus Ort hat keine Bedeutung.', z)
                d = 'ort'
            elif paar[0] == paar[1]:
                d = paar[0]
            else:
                raise self.f('%s und %s lassen sich nicht %s.' % (_name(a), _name(b), 'addieren' if o == '+' else 'abziehen'), z)
            dim = self.gleich(a, b, 'addiert' if o == '+' else 'abgezogen', z)
            return Wert(d, [Z.bin_r(o, x, y) for x, y in zip(a.h, b.h)], dim)
        if 'ort' in (a.deut, b.deut):
            raise self.f('ein Ort laesst sich nicht vervielfachen - erst mit "- ursprung" zum Weg machen.', z)
        if o == '/' and b.deut == 'weg' or a.deut == b.deut == 'weg':
            raise self.f('zwei Wege: punkt(a, b) oder kreuz(a, b) statt "%s".' % o, z)
        da, db = a.dim or Fraction(0), b.dim or Fraction(0)
        dim = None if a.dim is None or (b.dim is None and o == '*') else da + db if o == '*' else da - db
        if a.deut == 'weg' or b.deut == 'weg':
            v, s = (a, b) if a.deut == 'weg' else (b, a)
            return Wert('weg', [Z.bin_r(o, x, s.h[0]) if v is a else Z.bin_r(o, s.h[0], x) for x in v.h], dim)
        return Wert('zahl', [Z.bin_r(o, a.h[0], b.h[0])], dim)

    # ------------------------------------------------------------ Funktionen
    def _wege(self, name, ws, z, n=2):
        if len(ws) != n or any(w.deut != 'weg' for w in ws):
            raise self.f('%s braucht %s, hier: %s.' % (name, 'einen Weg' if n == 1 else 'zwei Wege', ', '.join(_name(w) for w in ws) or 'nichts'), z)

    def _punkt(self, a, b):
        Z = self.z
        s = [Z.bin_r('*', x, y) for x, y in zip(a, b)]
        return Z.bin_r('+', Z.bin_r('+', s[0], s[1]), s[2])

    def _kreis(self, x):
        """(Kosinus, Sinus) von x im Bogenmass - nur aus Plus, Minus und Mal gebaut, damit alle Ziele und Prozessoren dieselben Bits liefern (die
        Winkelfunktionen der Mathe-Bibliotheken tun das nicht). Auf den naechsten Viertelkreis zurueckfuehren, dann Potenzreihe bis x^17: genau
        bis auf etwa 1.5e-16. Fuer Winkel bis 100 000 Umdrehungen"""
        Z = self.z

        def k(v):
            return Z.konst_r(v)

        def rund(a):                                               # naechste ganze Zahl: bei 1.5 * 2^52 haben die Stellen hinter dem Komma keinen Platz
            return Z.bin_r('-', Z.bin_r('+', a, k(6755399441055744.0)), k(6755399441055744.0))

        def reihe(a, zahlen):
            s = k(zahlen[-1])
            for v in zahlen[-2::-1]:
                s = Z.bin_r('+', Z.bin_r('*', s, a), k(v))
            return s
        q = rund(Z.bin_r('*', x, k(VIERTEL)))                       # wie viele Viertelkreise
        r = x
        for v in HALB_PI:
            r = Z.bin_r('-', r, Z.bin_r('*', q, k(v)))
        r2 = Z.bin_r('*', r, r)
        s = Z.bin_r('+', r, Z.bin_r('*', Z.bin_r('*', r, r2), reihe(r2, SIN)))
        c = Z.bin_r('+', k(1.0), Z.bin_r('*', r2, reihe(r2, KOS)))
        v = Z.bin_r('-', q, Z.bin_r('*', k(4.0), rund(Z.bin_r('*', q, k(0.25)))))                 # -2 ... 2
        quer, halb = Z.cmp_r('==', Z.betrag(v), k(1.0)), Z.cmp_r('==', Z.betrag(v), k(2.0))
        a, b = Z.wahl(quer, s, c), Z.wahl(quer, c, s)
        return (Z.wahl(Z.log('oder', halb, Z.cmp_r('==', v, k(1.0))), Z.neg(a), a), Z.wahl(Z.log('oder', halb, Z.cmp_r('==', v, k(-1.0))), Z.neg(b), b))

    def ruf(self, n, arg, z):
        Z = self.z
        um = self.um.get(n)
        if um is not None and um.deut == 'abbildung':
            w = self.e(arg[0])
            if len(arg) != 1 or w.deut not in VEK:
                raise self.f('eine Abbildung verschiebt Orte und dreht Wege; hier: %s.' % _name(w), z)
            m, (x, y, q) = um.h, w.h
            t = [Z.bin_r('+', Z.bin_r('+', Z.bin_r('*', m[4 * i], x), Z.bin_r('*', m[4 * i + 1], y)), Z.bin_r('*', m[4 * i + 2], q)) for i in range(3)]
            if w.deut == 'ort':                                    # Orte wandern mit, Wege drehen sich nur
                t = [Z.bin_r('+', t[i], m[4 * i + 3]) for i in range(3)]
            return Wert(w.deut, t, w.dim)
        fm = self.k.formeln.get(n)
        ws = [self.e(a) for a in arg]
        if fm is not None:
            _n, par, rumpf, gib, _z = fm
            if len(par) != len(ws):
                raise self.f('die formel %s braucht %d Werte.' % (n, len(par)), z)
            um, self.um = self.um, {'ursprung': self.um['ursprung'], **dict(zip(par, ws))}
            for a in rumpf:
                self.anweisung(a)
            w, self.um = self.e(gib), um
            return w
        if n == 'punkt':
            self._wege(n, ws, z)
            return Wert('zahl', [self._punkt(ws[0].h, ws[1].h)], (ws[0].dim or 0) + (ws[1].dim or 0))
        if n == 'kreuz':
            self._wege(n, ws, z)
            u, v = ws[0].h, ws[1].h
            return Wert('weg', [Z.bin_r('-', Z.bin_r('*', u[i], v[j]), Z.bin_r('*', u[j], v[i])) for i, j in ((1, 2), (2, 0), (0, 1))],
                        (ws[0].dim or 0) + (ws[1].dim or 0))
        if n in ('laenge', 'einheit'):
            self._wege(n, ws, z, 1)
            l = Z.wurzel(self._punkt(ws[0].h, ws[0].h))
            if n == 'laenge':
                return Wert('zahl', [l], ws[0].dim)
            l = Z.wahl(Z.cmp_r('==', l, Z.konst_r(0.0)), Z.konst_r(1.0), l)
            return Wert('weg', [Z.bin_r('/', x, l) for x in ws[0].h], Fraction(0))
        if n == 'mitte':
            if len(ws) < 2 or any(w.deut != 'ort' for w in ws):
                raise self.f('mitte braucht mehrere Orte.', z)
            t = []
            for i in range(3):
                s = ws[0].h[i]
                for w in ws[1:]:
                    s = Z.bin_r('+', s, w.h[i])
                t.append(Z.bin_r('/', s, Z.konst_r(float(len(ws)))))
            return Wert('ort', t, Fraction(1))
        if n in ('ort', 'weg'):
            ws = [self.r(w, z) for w in ws]
            if len(ws) != 3 or any(w.deut != 'zahl' for w in ws):
                raise self.f('%s(x, y, z) braucht drei Zahlen.' % n, z)
            dim = self.gleich(Wert('zahl', [], self.gleich(ws[0], ws[1], 'verbunden', z)), ws[2], 'verbunden', z)
            if n == 'ort' and dim not in (None, 1):
                raise self.f('die Koordinaten eines Ortes sind Millimeter.', z)
            return Wert(n, [w.h[0] for w in ws], Fraction(1) if n == 'ort' else dim)
        if n == 'kreis':
            w = self.r(ws[0], z) if len(ws) == 1 else None
            if w is None or w.deut != 'zahl' or w.dim not in (None, 0):
                raise self.f('kreis braucht einen Winkel im Bogenmass, hier: %s.' % (', '.join(_name(w) for w in ws) or 'nichts'), z)
            if self.k.rechnet != 'f64':
                raise self.f('kreis gibt es nur mit "rechne in f64".', z)
            return Wert('weg', [*self._kreis(w.h[0]), Z.konst_r(0.0)])
        if n in ('wurzel', 'betrag', 'kleiner', 'groesser'):
            ws = [self.r(w, z) for w in ws]
            if not ws or any(w.deut != 'zahl' for w in ws) or (n in ('wurzel', 'betrag') and len(ws) != 1):
                raise self.f('%s rechnet mit Zahlen, hier: %s.' % (n, ', '.join(_name(w) for w in ws) or 'nichts'), z)
            if n == 'wurzel':
                return Wert('zahl', [Z.wurzel(ws[0].h[0])], None if ws[0].dim is None else ws[0].dim / 2)
            if n == 'betrag':
                return Wert('zahl', [Z.betrag(ws[0].h[0])], ws[0].dim)
            a = ws[0]
            for b in ws[1:]:
                a = Wert('zahl', [Z.wahl(Z.cmp_r('<' if n == 'kleiner' else '>', a.h[0], b.h[0]), a.h[0], b.h[0])], self.gleich(a, b, 'verglichen', z))
            return a
        raise self.f('die Rechnung "%s" kenne ich nicht.' % n, z)

    # ------------------------------------------------------------ Ausdruecke
    def e(self, a):
        art, z = a[0], a[-1]
        Z = self.z
        if art == 'zahl':
            v = a[1]
            if isinstance(v, int):
                return Wert('ganz', [Z.konst_i(v)], None if v == 0 else Fraction(0))
            return Wert('zahl', [Z.konst_r(v)], None if v == 0 else Fraction(a[2]))
        if art == 'name':
            w = self.um.get(a[1])
            if w is None:
                raise self.f('"%s" ist %s.' % (a[1], 'ein Feld - es fehlt [%s]' % self.k.lauf if a[1] in self.reihen else 'hier nicht bekannt'), z)
            if w.deut.startswith('var:'):
                return Wert(w.deut[4:], Z.var_hol(w.h), w.dim, w.raum)
            return w
        if art == 'bin':
            return self.bin(a[1], self.e(a[2]), self.e(a[3]), z)
        if art == 'un':
            w = self.e(a[2])
            if a[1] == 'nicht':
                if w.deut != 'wahr':
                    raise self.f('nicht steht vor einer Bedingung.', z)
                return Wert('wahr', [Z.nicht(w.h[0])])
            if w.deut == 'ganz':
                return Wert('ganz', [Z.bin_i('-', Z.konst_i(0), w.h[0])], w.dim)
            if w.deut not in ('zahl', 'weg'):
                raise self.f('minus passt nicht vor %s.' % _name(w), z)
            return Wert(w.deut, [Z.neg(h) for h in w.h], w.dim)
        if art == 'wenn':
            m = self.e(a[1])
            if m.deut != 'wahr':
                raise self.f('nach wenn steht eine Bedingung.', z)
            return self.wahl(m, self.e(a[2]), self.e(a[3]), z)
        if art == 'teil':
            w = self.e(a[1])
            if w.deut not in VEK:
                raise self.f('.x/.y/.z gibt es nur bei Ort und Weg.', z)
            return Wert('zahl', [w.h[a[2]]], w.dim)
        if art == 'ruf':
            return self.ruf(a[1], a[2], z)
        if art == 'feld':
            return self.feld(a[1], a[2], z)
        raise self.f('das verstehe ich nicht.', z)

    def feld(self, n, idx, z):
        r = self.reihen.get(n)
        if r is None:
            raise self.f('"%s" ist kein Feld aus "gegeben".' % n, z)
        i = self.e(idx[0])
        if i.deut != 'nr' or i.raum != r['n']:
            raise self.f('"%s" hat je Eintrag aus "%s" eine Zeile, nachgeschlagen wird aber mit: %s.' % (n, r['n'], _name(i)), z)
        if len(idx) - 1 != len(r['form']):
            raise self.f('"%s" braucht %d Angaben in den eckigen Klammern.' % (n, 1 + len(r['form'])), z)
        ab = 0
        for x, m in zip(idx[1:], r['form']):
            if x[0] != 'zahl' or not isinstance(x[1], int) or not 0 <= x[1] < m:
                raise self.f('die Spalte von "%s" ist eine feste Zahl von 0 bis %d.' % (n, m - 1), z)
            ab = ab * m + x[1]
        ab *= r['teile']
        h = self.z.zeile(n, ab, r['teile']) if i.lauf and not r['plus'] else self.z.greif(n, i.h[0], ab, r['teile'], self.maske)
        d = r['deut']
        if d in ('ganz', 'nr'):
            return Wert(d, h, raum=r['raum'])
        if d == 'wahr':
            return Wert('wahr', [self.z.cmp_i('!=', h[0], self.z.konst_i(0))])
        return Wert(d if d in VEK else 'weg' if d == 'richtung' else 'zahl', h, dim_von(d))


class ZielLeer:
    """rechnet nichts: nur zum Pruefen und um die Ergebnisse zu beschreiben"""

    def __getattr__(self, n):
        if n in ('zeile', 'greif'):
            return lambda *a: [None] * a[3 if n == 'greif' else 2]
        if n == 'var_neu':
            return lambda h: list(h)
        if n == 'var_hol':
            return lambda h: h
        if n == 'schleife':
            return lambda v, b, m, k: k(None, True)
        return lambda *a: None


def pruefen(k, datei=None):
    """Deutzeichen pruefen -> Plan der Ergebnisse [dict(art, name, slot, breite, ...)] und Zahl der Akku-Plaetze je Kachel"""
    d = Deutung(k, ZielLeer(), datei)
    d.lauf(maske=None)
    return d.plan, d.akku
