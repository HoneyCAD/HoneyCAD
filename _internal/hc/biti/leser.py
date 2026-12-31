# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee: Leser (Text -> Baum). Beschreibung der Sprache: 00_Learning/05_Eigene_Sprache_Biti-Bee.md

Aufbau einer Kartusche wie bei den altaegyptischen Rechenaufgaben (Imhausen, "Calculation", UCLA Encyclopedia of Egyptology):
Titel (tp n ...), Angaben (jr Dd n.k), Anweisungen - je eine Rechnung und ihr Ergebnis -, Ergebnis, Probe (tp n sjtj).
Jedes Schluesselwort darf auch als Hieroglyphe stehen (Zeichentafel ZEICHEN); Umlaute und ihre Umschreibung sind gleich."""
import copy
import re


class BitiFehler(Exception):
    """Fehler im Biti-Bee-Text oder beim Aufruf - immer mit Zeile und einem Satz, was zu tun ist."""

    def __init__(self, text, zeile=None, datei=None):
        super().__init__(('%s, Zeile %d: ' % (datei or 'Biti-Bee', zeile) if zeile else '') + text)
        self.text, self.zeile, self.datei = text, zeile, datei


# Zeichentafel: Hieroglyphe -> Schluesselwort. Gardiner-Nummer und Grund; ausfuehrlich mit Quellen: 00_Learning/02_Hieroglyphen.md
ZEICHEN = {
    '\U00013379': 'kartusche',      # V11A  Namensring, Anfang
    '\U0001337A': '',               # V11B  Namensring, Ende (nur Schmuck)
    '\U00013076': 'titel',          # D1    Kopf, tp: "tp n ..." = Methode zu ...
    '\U0001309E': 'gegeben',        # D37   Arm mit Gabe, rdj: geben
    '\U00013079': 'rechne',         # D4    Auge, jr: tun, rechnen (die Anweisungen der Aufgaben)
    '\U0001339F': 'je',             # V30   Korb, nb: jeder, alle
    '\U00013297': 'fuer',           # O50   Tenne, sp: Mal ("r sp 5" = fuenfmal)
    '\U000131CB': 'wenn',           # M17   Schilfblatt, erster Laut von jr: wenn
    '\U0001309C': 'nicht',          # D35   abwehrende Arme: Verneinung
    '\U00013419': 'gilt',           # Aa11  maA: wahr, richtig
    '\U000131A3': 'liefert',        # L1    Kaefer, xpr: entstehen, werden ("es wird zu ...")
    '\U00013124': 'probe',          # F35   nfr: gut, richtig ("gmj.k nfr" = du wirst es richtig finden)
    '\U000132EC': 'summe',          # S23   dmD: zusammen, Summe
    '\U0001316A': 'kleinstes',      # G37   Spatz: Deutzeichen fuer klein
    '\U00013168': 'groesstes',      # G36   Schwalbe, wr: gross
    '\U0001328B': 'wurzel',         # O38   Mauerecke, qnb.t: "Ecke" hiess die Quadratwurzel
    '\U000131F3': 'kreis',          # N5    Sonnenscheibe: rund, Umlauf (kreis(w) = Kosinus und Sinus eines Winkels)
    '\U000130BB': '+',              # D54   Beine in Schreibrichtung: hinzu
    '\U000130BD': '-',              # D55   Beine rueckwaerts: weg davon
    '\U00013296': 'ort',            # O49   Stadt mit Kreuzung: Deutzeichen fuer Orte
    '\U00013210': 'weg',            # N31   Strasse mit Bueschen: Deutzeichen fuer Wege
    '\U00013184': 'wahr',           # H6    Feder der Maat: Wahrheit
    '\U000133DB': 'zahl',           # Y1    Buchrolle: Deutzeichen fuer Gedachtes (auch Hsb, rechnen)
    '\U000130A3': 'mm',             # D42   Unterarm: Elle, Laengenmass
}
UMLAUT = str.maketrans({'ä': 'ae', 'ö': 'oe', 'ü': 'ue', 'ß': 'ss', 'Ä': 'Ae', 'Ö': 'Oe', 'Ü': 'Ue'})
_TOK = re.compile(r'(?P<leer>[ \t\r]+)|(?P<kom>#[^\n]*)|(?P<zahl>(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)|(?P<name>[^\W\d]\w*)'
                  r'|(?P<op>:=|<=|>=|==|!=|[-+*/()\[\],:=<>.])|(?P<nl>\n)')
EINHEIT = {'mm': 1, 'mm2': 2, 'mm3': 3}
TYPEN = ('f32', 'f64', 'i32', 'i64', 'u8', 'u16')


def zerlegen(text, datei=None):
    """Text -> Liste (art, wert, zeile) mit 'ein'/'aus' fuer Einrueckungen."""
    for z, w in ZEICHEN.items():
        if z in text:                                              # Hieroglyphe -> Schluesselwort (Einrueckung bleibt)
            text = re.sub(r'(\w)?%s(?=(\w)?)' % z, lambda m: (m.group(1) + ' ' if m.group(1) else '') + w + (' ' if m.group(2) and w[-1:].isalpha() else ''), text)
    aus, tief, stapel, zeile, pos, anfang = [], 0, [0], 1, 0, True
    while pos < len(text):
        if anfang and tief == 0:
            m = re.compile(r'[ \t]*').match(text, pos)
            rest = text[m.end():m.end() + 1]
            if rest not in ('\n', '\r', '#', ''):
                e = len(m.group(0).expandtabs(4))
                if e > stapel[-1]:
                    stapel.append(e)
                    aus.append(('ein', '', zeile))
                while e < stapel[-1]:
                    stapel.pop()
                    aus.append(('aus', '', zeile))
                if e != stapel[-1]:
                    raise BitiFehler('Einrueckung passt zu keiner Zeile darueber.', zeile, datei)
            pos, anfang = m.end(), False
            continue
        m = _TOK.match(text, pos)
        if m is None:
            raise BitiFehler('Zeichen %r kenne ich nicht.' % text[pos], zeile, datei)
        art, wert, pos = m.lastgroup, m.group(0), m.end()
        if art == 'nl':
            if tief == 0 and aus and aus[-1][0] not in ('nl', 'ein', 'aus'):
                aus.append(('nl', '', zeile))
            zeile += 1
            anfang = True
        elif art == 'name':
            aus.append(('name', wert.translate(UMLAUT), zeile))
            if wert == 'titel' and (len(aus) < 2 or aus[-2][0] in ('nl', 'ein', 'aus')):      # freier Text bis zum Zeilenende
                e = text.find('\n', pos)
                e = len(text) if e < 0 else e
                aus.append(('text', text[pos:e].strip(), zeile))
                pos = e
        elif art in ('zahl', 'op'):
            tief += (wert in '([') - (wert in ')]') if art == 'op' and len(wert) == 1 else 0
            aus.append((art, wert, zeile))
    if aus and aus[-1][0] != 'nl':
        aus.append(('nl', '', zeile))
    aus += [('aus', '', zeile)] * (len(stapel) - 1) + [('ende', '', zeile)]
    return aus


class Kartusche:
    """Ein Rechenkern: name, titel, daten [(name, typ)], rechnet ('f32'|'f64'), lauf (Laufname), raum (Bereich), rumpf, liefert,
    proben. typ: dict(deut, num, raum, form) - deut ist das Deutzeichen (ort, weg, zahl, mm ..., nr, wahr, abbildung). zwilling: Name
    derselben Kartusche fuer die zweite Speicherform (f32 oder f64)."""
    zwilling = None

    def __init__(self, name, zeile):
        self.name, self.zeile, self.titel = name, zeile, ''
        self.daten, self.rumpf, self.liefert, self.proben = [], [], [], []
        self.rechnet = self.lauf = self.raum = None
        self.kachel = 16384


class Leser:
    def __init__(self, text, datei=None):
        self.datei, self.text = datei, text
        self.t, self.i = zerlegen(text, datei), 0

    # ------------------------------------------------------------ Hilfen
    def _f(self, text, zeile=None):
        return BitiFehler(text, zeile or self.t[self.i][2], self.datei)

    def ist(self, *w):
        a, v, _z = self.t[self.i]
        return a in ('name', 'op') and v in w

    def nimm(self, w=None, art=None):
        a, v, z = self.t[self.i]
        if (w is not None and not (a in ('name', 'op') and v == w)) or (art is not None and a != art):
            raise self._f('hier fehlt %s (gefunden: %s).' % (w or {'nl': 'das Zeilenende', 'ein': 'ein eingerueckter Block', 'name': 'ein Name',
                                                                  'zahl': 'eine Zahl'}.get(art, art), repr(v) if v else {'nl': 'Zeilenende'}.get(a, a)))
        self.i += 1
        return v

    def block(self, eine):
        self.nimm(art='nl')
        self.nimm(art='ein')
        while self.t[self.i][0] != 'aus':
            eine()
        self.i += 1

    # ------------------------------------------------------------ Datei
    def lesen(self):
        kart, formeln = [], {}
        while self.t[self.i][0] != 'ende':
            if self.ist('kartusche'):
                kart.append(self.kartusche())
            elif self.ist('formel'):
                f = self.formel()
                formeln[f[0]] = f
            else:
                raise self._f('hier beginnt weder eine kartusche noch eine formel.')
        for k in kart:
            k.formeln = formeln
        for k in kart[:]:                                          # "oder": Zwilling fuer die zweite Speicherform
            if any(t.get('oder') for _n, t in k.daten):
                z = copy.copy(k)
                z.daten = [(n, dict(t, num=t.get('oder') or t['num'])) for n, t in k.daten]
                z.name = k.zwilling = k.name + '_' + next(t['oder'] for _n, t in k.daten if t.get('oder'))
                kart.append(z)
        return kart

    def formel(self):
        z = self.t[self.i][2]
        self.nimm('formel')
        name = self.nimm(art='name')
        self.nimm('(')
        par = []
        while not self.ist(')'):
            par.append(self.nimm(art='name'))
            if not self.ist(')'):
                self.nimm(',')
        self.nimm(')')
        if self.ist('='):
            self.i += 1
            e = self.ausdruck()
            self.nimm(art='nl')
            return name, par, [], e, z
        rumpf, gib = [], []

        def eine():
            if self.ist('gib'):
                self.i += 1
                gib.append(self.ausdruck())
                self.nimm(art='nl')
            else:
                rumpf.append(self.anweisung())
        self.block(eine)
        if len(gib) != 1:
            raise self._f('eine formel braucht genau eine Zeile "gib ...".', z)
        return name, par, rumpf, gib[0], z

    def kartusche(self):
        z = self.t[self.i][2]
        self.nimm('kartusche')
        k = Kartusche(self.nimm(art='name'), z)
        self.nimm(art='nl')
        tief = self.t[self.i][0] == 'ein'
        self.i += tief
        if self.ist('titel'):
            self.i += 1
            k.titel = self.nimm(art='text')
            self.nimm(art='nl')
        if tief:
            self.nimm(art='aus')
        if self.ist('gegeben'):
            self.i += 1
            self.block(lambda: k.daten.append(self.angabe()))
        self.nimm('rechne')
        self.nimm('in')
        k.rechnet = self.nimm(art='name')
        if k.rechnet not in ('f32', 'f64'):
            raise self._f('gerechnet wird in f32 oder f64.')
        self.nimm(',')
        self.nimm('je')
        k.lauf = self.nimm(art='name')
        self.nimm('aus')
        k.raum = self.nimm(art='name')
        if self.ist(','):
            self.i += 1
            self.nimm('kachel')
            k.kachel = int(self.nimm(art='zahl'))
            if k.kachel < 8 or k.kachel % 8:
                raise self._f('eine Kachel hat ein Vielfaches von 8 Elementen.')
        if self.t[self.i + 1][0] == 'ein':
            self.block(lambda: k.rumpf.append(self.anweisung()))
        else:
            self.nimm(art='nl')
        self.nimm('liefert')
        self.block(lambda: k.liefert.append(self.ergebnis()))
        while self.ist('probe'):
            self.i += 1
            p = dict(ein={}, soll={}, zeile=self.t[self.i][2])

            def eine():
                n = self.nimm(art='name')
                if self.ist('ist'):
                    self.i += 1
                    p['soll'][n] = self.wert()
                else:
                    self.nimm('=')
                    p['ein'][n] = self.wert()
                self.nimm(art='nl')
            self.block(eine)
            k.proben.append(p)
        if not k.proben:
            raise BitiFehler('Kartusche "%s" hat keine probe. Ohne Probe wird nichts uebersetzt ("du wirst es richtig finden").' % k.name, k.zeile, self.datei)
        return k

    def wert(self):
        if self.ist('['):
            self.i += 1
            w = []
            while not self.ist(']'):
                w.append(self.wert())
                if not self.ist(']'):
                    self.nimm(',')
            self.nimm(']')
            return w
        v = -1 if self.ist('-') else 1
        self.i += v < 0
        s = self.nimm(art='zahl')
        return v * (float(s) if re.search(r'[.eE]', s) else int(s))

    def typ(self):
        """ort f32 [dreiecke, 3] | ort f32 oder f64 [n] | nr(punkte) i32 [dreiecke, 3] | zahl | mm2 | abbildung | wahr [n]"""
        d = self.nimm(art='name')
        t = dict(deut=d, num=None, raum=None, form=None)
        if d == 'nr':
            self.nimm('(')
            t['raum'] = self.nimm(art='name')
            self.nimm(')')
        elif d not in ('ort', 'weg', 'richtung', 'zahl', 'ganz', 'wahr', 'abbildung') and d not in EINHEIT:
            raise self._f('"%s" ist kein Deutzeichen (es gibt: ort, weg, richtung, zahl, mm, mm2, mm3, ganz, nr(...), wahr, abbildung).' % d)
        if self.t[self.i][0] == 'name' and self.t[self.i][1] in TYPEN:
            t['num'] = self.nimm()
            if self.ist('oder'):                                   # f32 oder f64: dieselbe Kartusche fuer beide Speicherformen
                self.i += 1
                t['oder'] = self.nimm()
                if t['oder'] not in TYPEN:
                    raise self._f('nach "oder" steht eine zweite Speicherform, z. B. f32 oder f64.')
        if self.ist('['):
            self.i += 1
            form = [self.nimm(art='name')]
            if self.ist('+'):                                      # [punkte + 1]: Anfaenge je Punkt (eine Stelle mehr)
                self.i += 1
                form[0] = (form[0], int(self.nimm(art='zahl')))
            else:
                form[0] = (form[0], 0)
            while self.ist(','):
                self.i += 1
                form.append(int(self.nimm(art='zahl')))
            self.nimm(']')
            t['form'] = form
        return t

    def angabe(self):
        z = self.t[self.i][2]
        n = self.nimm(art='name')
        self.nimm(':')
        t = self.typ()
        t['zeile'] = z
        self.nimm(art='nl')
        return n, t

    # ------------------------------------------------------------ Anweisungen
    def anweisung(self):
        z = self.t[self.i][2]
        if self.ist('gilt'):
            self.i += 1
            e = self.ausdruck()
            self.nimm(art='nl')
            return 'gilt', e, z
        if self.ist('fuer'):
            self.i += 1
            n = self.nimm(art='name')
            self.nimm('von')
            a = self.ausdruck()
            self.nimm('bis')
            b = self.ausdruck()
            r = []
            self.block(lambda: r.append(self.anweisung()))
            return 'fuer', n, a, b, r, z
        n = self.nimm(art='name')
        if self.ist(':='):
            self.i += 1
            e = self.ausdruck()
            self.nimm(art='nl')
            return 'var', n, e, z
        self.nimm('=')
        e = self.ausdruck()
        self.nimm(art='nl')
        return 'setze', n, e, z

    def ergebnis(self):
        z = self.t[self.i][2]
        n = self.nimm(art='name')
        if self.ist('['):                                          # je Element eine Zeile: normale[d] : f32 = n [sonst ...]
            self.i += 1
            self.nimm(art='name')
            self.nimm(']')
            self.nimm(':')
            if self.ist('gepackt'):                                # satz[d] : gepackt f32 n, f32 a, u16 0
                self.i += 1
                felder = []
                while True:
                    t = self.nimm(art='name')
                    if t not in TYPEN:
                        raise self._f('ein gepacktes Feld braucht einen Zahlentyp (f32, u16 ...).')
                    felder.append((t, self.ausdruck()))
                    if not self.ist(','):
                        break
                    self.i += 1
                self.nimm(art='nl')
                return 'satz', n, felder, z
            t = self.nimm(art='name')
            if t not in TYPEN and t != 'wahr':
                raise self._f('eine Ergebnis-Reihe braucht einen Zahlentyp (f32, f64, i32 ...) oder wahr.')
            self.nimm('=')
            e = self.ausdruck()
            s = None
            if self.ist('sonst'):
                self.i += 1
                s = self.ausdruck()
            self.nimm(art='nl')
            return 'reihe', n, t, e, s, z
        self.nimm('=')
        if self.ist('anzahl', 'alle'):
            a = self.nimm()
            if a == 'alle':
                self.nimm(art='name')
            self.nimm(art='nl')
            return a, n, z
        a = self.nimm(art='name')
        if a not in ('summe', 'kleinstes', 'groesstes'):
            raise self._f('ein Ergebnis beginnt mit summe, kleinstes, groesstes, anzahl oder alle.')
        e = [self.ausdruck()]
        while self.ist(','):
            self.i += 1
            e.append(self.ausdruck())
        bei = False
        if self.ist('bei'):
            self.i += 1
            self.nimm(art='name')
            bei = True
        self.nimm(art='nl')
        return a, n, e, bei, z

    # ------------------------------------------------------------ Ausdruecke
    def ausdruck(self):
        if self.ist('wenn'):
            z = self.t[self.i][2]
            self.i += 1
            b = self.oder()
            self.nimm('dann')
            x = self.ausdruck()
            self.nimm('sonst')
            return 'wenn', b, x, self.ausdruck(), z
        return self.oder()

    def _links(self, unter, *ops):
        a = unter()
        while self.ist(*ops):
            z = self.t[self.i][2]
            o = self.nimm()
            a = ('bin', o, a, unter(), z)
        return a

    def oder(self):
        return self._links(self.und, 'oder')

    def und(self):
        return self._links(self.nicht, 'und')

    def nicht(self):
        if self.ist('nicht'):
            z = self.t[self.i][2]
            self.i += 1
            return 'un', 'nicht', self.nicht(), z
        a = self.plus()
        if self.ist('<', '<=', '>', '>=', '==', '!='):
            z = self.t[self.i][2]
            o = self.nimm()
            a = ('bin', o, a, self.plus(), z)
        return a

    def plus(self):
        return self._links(self.mal, '+', '-')

    def mal(self):
        return self._links(self.vor, '*', '/')

    def vor(self):
        if self.ist('-'):
            z = self.t[self.i][2]
            self.i += 1
            return 'un', '-', self.vor(), z
        return self.punkt_teil()

    def punkt_teil(self):
        a = self.kern()
        while self.ist('.'):
            z = self.t[self.i][2]
            self.i += 1
            t = self.nimm(art='name')
            if t not in ('x', 'y', 'z'):
                raise self._f('nach dem Punkt steht x, y oder z.')
            a = ('teil', a, 'xyz'.index(t), z)
        return a

    def kern(self):
        a, v, z = self.t[self.i]
        if a == 'zahl':
            self.i += 1
            ganz = not re.search(r'[.eE]', v)
            e = 0
            if self.t[self.i][0] == 'name' and self.t[self.i][1] in EINHEIT:
                e = EINHEIT[self.nimm()]
                ganz = False
            return 'zahl', int(v) if ganz else float(v), e, z
        if self.ist('wenn'):                                       # a + wenn b dann x sonst y
            return self.ausdruck()
        if v == '(':
            self.i += 1
            e = self.ausdruck()
            self.nimm(')')
            return e
        n = self.nimm(art='name')
        if self.ist('('):
            self.i += 1
            arg = []
            while not self.ist(')'):
                arg.append(self.ausdruck())
                if not self.ist(')'):
                    self.nimm(',')
            self.nimm(')')
            return 'ruf', n, arg, z
        if self.ist('['):
            self.i += 1
            idx = [self.ausdruck()]
            while self.ist(','):
                self.i += 1
                idx.append(self.ausdruck())
            self.nimm(']')
            return 'feld', n, idx, z
        return 'name', n, z


def lesen(text, datei=None):
    return Leser(text, datei).lesen()
