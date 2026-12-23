# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Blindenschrift (Braille): Text -> 6-Punkt-Braille ohne Kurzschrift (Basisschrift / "uncontracted") in sieben Sprachen,
dazu das 3D-Modell (Kuppen nach Norm, auf Wunsch auf einer hellen Platte) fuer den Generator "Blindenschrift"
(hc.mechgen, Stil 'braille').

Regeln und Quellen (Recherche 2026-11-29, Einzelheiten und Belegstellen: Claude-Context/WISSEN/Braille.md):
  de  BSKDL "Das System der deutschen Brailleschrift", 2. Aufl. 2021, Kap. 2 (Basisschrift)
  en  Unified English Braille (ICEB), BANA "ABCs of UEB"; Zeichenliste wie liblouis en-ueb (Tests aus der UEB-Zeichenliste)
  fr  Code Braille Francais Uniformise (CBFU) 2008 - in Frankreich verbindlich nach dem Erlass vom 6.2.2014
  es  Comision Braille Espanola (ONCE), Documento tecnico B 2, Version 3 (2023)
  it  Wikipedia it/en (UNESCO World Braille Usage 2013, Unione Italiana Ciechi), Unitas "L'ABC della scrittura Braille"
  nl  Braille-Autoriteit, Braillestandaard voor algemeen gebruik, versie 2019
  pt  Grafia Braille para a Lingua Portuguesa (ueber Wikipedia / UNESCO 2013) und liblouis pt-pt-g1
Gegengeprueft mit dem liblouis-Online-Uebersetzer (tests/test_braille.py nennt die Beispiele). Was in den Quellen nicht belegt
ist, wird NICHT geraten: solche Zeichen fallen weg und werden als Hinweis gemeldet.

Zelle = Bitmaske wie Unicode-Braille: Punkt 1 -> 1, 2 -> 2, 3 -> 4, 4 -> 8, 5 -> 16, 6 -> 32 (Zeichen U+2800 + Maske)."""
import math
import re
import unicodedata

import manifold3d as mf
import numpy as np

from .gearcalc import MechError, _num
from .i18n import T


def _m(dots):
    m = 0
    for ch in str(dots):
        m |= 1 << (int(ch) - 1)
    return m


def P(s):
    """'46-1' -> (Maske 46, Maske 1)"""
    return tuple(_m(x) for x in s.split('-')) if s else ()


def uni(cells):
    return ''.join(chr(0x2800 + c) for c in cells)


def dots(cells):
    """(Maske, ...) -> '46-1' (zum Pruefen und fuer Meldungen)"""
    return '-'.join(''.join(str(k + 1) for k in range(6) if c >> k & 1) or '0' for c in cells)


AZ = dict(a='1', b='12', c='14', d='145', e='15', f='124', g='1245', h='125', i='24', j='245', k='13', l='123', m='134',
          n='1345', o='135', p='1234', q='12345', r='1235', s='234', t='2345', u='136', v='1236', w='2456', x='1346', y='13456',
          z='1356')
DIGITS = '1234567890'
UPPER_DIGIT = {d: AZ['jabcdefghi'[int(d)]] for d in DIGITS}                     # 1 = a ... 0 = j
LOWERED = dict(zip(DIGITS, ['2', '23', '25', '256', '26', '235', '2356', '236', '35', '356']))     # gesenkte Ziffern
ANTOINE = dict(zip(DIGITS, ['16', '126', '146', '1456', '156', '1246', '12456', '1256', '246', '3456']))
AJ = set('abcdefghij')
GROUP = ''                 # Leerzeichen zwischen Zifferngruppen (wird je Sprache zum Gliederungszeichen)
OPEN_BEFORE = set(' ([{–—-/' + '„‚«‹“‘"\'')      # davor steht ein Anfuehrungszeichen "auf"

LANGS = [('de', 'Deutsch'), ('en', 'Englisch (UEB)'), ('fr', 'Französisch'), ('es', 'Spanisch'), ('it', 'Italienisch'),
         ('nl', 'Niederländisch'), ('pt', 'Portugiesisch')]
LANG_NAME = dict(LANGS)
SYSTEM = {'de': 'Basisschrift (BSKDL 2018/2021)', 'en': 'Unified English Braille, ohne Kürzungen (Grade 1)',
          'fr': 'Braille intégral (CBFU 2008)', 'es': 'Signografía básica (CBE B 2, 2023)',
          'it': 'Braille integrale', 'nl': 'Braillestandaard 2019', 'pt': 'Grafia Braille, ohne Kürzungen'}

# ------------------------------------------------------------------ Buchstaben je Sprache (Kleinbuchstaben)
L_DE = dict(AZ, **{'ä': '345', 'ö': '246', 'ü': '1256', 'ß': '2346'})
# Akzentbuchstaben im Deutschen (2.8.1): Punkt 4 + Zeichen des fremden Systems (Liste der Regel), sonst Punkt 4 + Grundbuchstabe
DE_ACC = {'à': '12356', 'â': '16', 'ç': '12346', 'è': '2346', 'é': '123456', 'ê': '126', 'ë': '1246', 'î': '146', 'ï': '12456',
          'ô': '1456', 'œ': '246', 'ù': '23456', 'û': '156', 'ì': '34', 'ò': '346', 'ñ': '12456', 'å': '16'}
L_FR = dict(AZ, **{'à': '12356', 'â': '16', 'ç': '12346', 'è': '2346', 'é': '123456', 'ê': '126', 'ë': '1246', 'î': '146',
                   'ï': '12456', 'ô': '1456', 'ù': '23456', 'û': '156', 'ü': '1256', 'œ': '246'})
L_ES = dict(AZ, **{'ñ': '12456', 'á': '12356', 'é': '2346', 'í': '34', 'ó': '346', 'ú': '23456', 'ü': '1256'})
L_IT = dict(AZ, **{'à': '12356', 'è': '2346', 'é': '123456', 'ì': '34', 'ò': '346', 'ó': '346', 'ù': '23456', 'ç': '12346',
                   'â': '16', 'ê': '126', 'î': '146', 'ô': '1456', 'û': '156', 'ë': '1246', 'ï': '12456', 'ü': '1256', 'ä': '345',
                   'ö': '246'})
L_NL = dict(AZ, **{'ç': '12346', 'é': '123456', 'à': '12356', 'á': '12356', 'è': '2346', 'ù': '23456', 'ú': '23456', 'â': '16',
                   'ê': '126', 'î': '146', 'ô': '1456', 'û': '156', 'ë': '1246', 'ï': '12456', 'ü': '1256', 'ö': '246', 'ä': '345',
                   'ó': '346', 'í': '34'})
L_PT = dict(AZ, **{'á': '12356', 'à': '1246', 'â': '16', 'ã': '345', 'ç': '12346', 'é': '123456', 'ê': '126', 'í': '34',
                   'ó': '346', 'ô': '1456', 'õ': '246', 'ú': '23456', 'ü': '1256'})
# UEB: Akzente als vorangestellte Zeichen (Punkte 4-5 + Art des Akzents) vor dem Grundbuchstaben
UEB_MARK = {'́': '45-34', '̀': '45-16', '̂': '45-146', '̈': '45-25', '̃': '45-12456', '̧': '45-12346',
            '̊': '45-1246', '̌': '45-346'}
UEB_SPECIAL = {'ø': '4-16-135', 'æ': '1-45-235-15', 'œ': '135-45-235-15'}

# ------------------------------------------------------------------ Satz- und Sonderzeichen je Sprache
# Anfuehrungszeichen: ('dq', 'sq') = (auf, zu); Apostroph extra. Fehlt ein Zeichen, ist es fuer die Sprache nicht belegt.
PUNCT = {
    'de': {',': '2', ';': '23', ':': '25', '?': '26', '!': '235', '(': '2356', ')': '2356', '.': '3', '-': '36', '§': '346',
           '[': '6-2356', ']': '6-2356', '{': '5-12356', '}': '5-12356', '<': '5-2356', '>': '5-2356', '/': '5-2', '&': '5-136',
           '*': '6-35', '%': '3456-245-356', '‰': '3456-245-356-356', '°': '4-356', '\\': '4-34', '@': '4-345', '_': '4-456',
           '#': '4-3456', '€': '4-15', '$': '4-234', '¢': '4-14', '£': '4-123', '|': '5-36', '·': '5-36', '•': '6-36',
           '…': '3-3-3', '–': '6-36', '—': '6-36', '′': '4-35', '″': '4-35-35', '©': '2356-45-14-2356', '®': '2356-45-1235-2356',
           '+': '4-235', '=': '4-2356', '×': '4-236', '÷': '4-25', '−': '4-36',
           'dq': ('236', '356'), 'sq': ('6-236', '6-356'), "'": '6'},
    'en': {',': '2', ';': '23', ':': '25', '.': '256', '?': '236', '!': '235', '-': '36', '–': '6-36', '—': '6-36',
           '(': '5-126', ')': '5-345', '[': '46-126', ']': '46-345', '{': '456-126', '}': '456-345', '/': '456-34',
           '&': '4-12346', '@': '4-1', '%': '46-356', '€': '4-15', '$': '4-234', '£': '4-123', '¢': '4-14', '#': '456-1456',
           '*': '5-35', '+': '5-235', '=': '5-2356', '×': '5-236', '÷': '5-34', '−': '5-36', '°': '45-245', '…': '256-256-256',
           '_': '46-36', '~': '4-35', '\\': '456-16', '|': '456-1256', '<': '4-126', '>': '4-345', '§': '45-234',
           '•': '456-256', 'dq': ('236', '356'), 'sq': ('6-236', '6-356'), "'": '3'},
    'fr': {',': '2', ';': '23', ':': '25', '.': '256', '?': '26', '!': '235', '(': '236', ')': '356', '-': '36', '–': '36-36',
           '—': '36-36', '/': '34', '@': '345', '…': '256-256-256', '€': '45-15', '$': '45-234', '£': '45-123', '¥': '45-13456',
           '¢': '45-14', '[': '45-236', ']': '356-12', '©': '5-14', '°': '5-135', '§': '5-1234', '®': '5-1235', '™': '5-2345',
           '&': '5-123456', '<': '5-126', '>': '5-345', '~': '5-26', '*': '5-35', '\\': '5-34', '#': '5-3456', '%': '5-346',
           '‰': '5-346-346', '_': '5-36', '+': '6-235', '=': '6-2356', '×': '6-35', '÷': '6-25', '−': '6-36',
           'dq': ('2356', '2356'), 'sq': ('2356', '2356'), "'": '3'},
    'es': {'.': '3', ',': '2', ';': '23', ':': '25', '…': '3-3-3', '¿': '26', '?': '26', '¡': '235', '!': '235', '(': '126',
           ')': '345', '[': '12356', ']': '23456', '{': '5-123', '}': '456-2', '-': '36', '—': '36-36', '–': '36-36', '*': '35',
           '/': '6-2', '\\': '5-3', '&': '6-12346', '@': '5', '%': '456-356', '‰': '456-356-356', '€': '456-15', '$': '456-234',
           '§': '346', '+': '235', '=': '2356', '×': '236', '÷': '256', '°': '356',
           'dq': ('236', '236'), 'sq': ('6-236', '6-236'), "'": '3'},
    'it': {',': '2', ';': '23', ':': '25', '.': '256', '?': '26', '!': '235', '(': '2356', ')': '2356', '*': '35', '-': '36',
           'dq': ('236', '356'), "'": '3'},
    'nl': {',': '2', ';': '23', ':': '25', '.': '256', '?': '26', '!': '235', '(': '236', ')': '356', '[': '12356', ']': '23456',
           '{': '5-12356', '}': '5-23456', '-': '36', '–': '36', '—': '36', '/': '34', '*': '35', '@': '345', '_': '456',
           '&': '12346', '%': '123456', '‰': '123456-123456', '§': '346', '+': '235', '=': '2356', '…': '256-256-256',
           '°': '4-356', '′': '4-35', '″': '4-35-35', 'dq': ('2356', '2356'), 'sq': ('3', '3'), "'": '3'},
    'pt': {',': '2', '.': '3', '?': '26', '!': '235', ';': '23', ':': '25', '-': '36', '–': '5-25', '—': '36-36', '*': '35',
           '/': '6-2', '|': '456', '(': '126-3', ')': '6-345', '[': '12356-3', ']': '6-23456', '€': '4-15', '$': '56', '%': '456-356',
           '‰': '456-356-356', '§': '234-234', '°': '356', '&': '12346', '+': '235', '=': '2356', '×': '236',
           'dq': ('236', '236'), 'sq': ('56-236', '56-236'), 'gq': ('6-236', '6-236'), "'": '3'},
}
DQ = set('"“”„«»')          # doppelte Anfuehrungszeichen (auch Guillemets)
SQ = set('‘‚‹›')                 # einfache (das gerade ' und ’ gelten als Apostroph)
PT_GQ = set('«»')                          # Portugiesisch: Guillemets = innere Anfuehrungszeichen

# Deutsch: Einheiten - nach einer Zahl kleingeschrieben mit Punkt 6 gekennzeichnet (2.6.3), gemischte nach Sinngruppen (2.6.4)
DE_UNITS = {'mm', 'cm', 'dm', 'm', 'km', 'qm', 'mg', 'g', 'kg', 't', 'ml', 'cl', 'dl', 'l', 'h', 'min', 's', 'ms', 'ha', 'kcal',
            'cal', 'bar', 'mbar', 'ct'}
DE_UNIT_PARTS = {'kWh': 'k|W|h', 'MWh': 'M|W|h', 'GWh': 'G|W|h', 'Wh': 'W|h', 'MHz': 'M|Hz', 'GHz': 'G|Hz', 'kHz': 'k|Hz',
                 'Hz': 'Hz', 'mAh': 'm|A|h', 'kVA': 'k|VA', 'hPa': 'h|Pa', 'kPa': 'k|Pa', 'MPa': 'M|Pa', 'Pa': 'Pa', 'kW': 'k|W',
                 'kN': 'k|N', 'Nm': 'N|m', 'kV': 'k|V', 'mV': 'm|V', 'mA': 'm|A', 'kB': 'k|B', 'dB': 'd|B', 'kJ': 'k|J'}

NO_CAPS = {'de': 'Großbuchstaben werden im Deutschen in der Regel nicht gekennzeichnet - nur Abkürzungen, Einheiten und '
                 'gemischte Schreibweisen (z. B. „GmbH“, „kW“). „Alle kennzeichnen“ markiert jeden Großbuchstaben.'}


def lang_hint(d):
    """Kurzer Hinweis unter der Sprachwahl"""
    lg = d.get('lang', 'de')
    s = T('Schrift: %s.') % T(SYSTEM[lg])
    if lg == 'en':
        s += ' ' + T('Für Schilder in den USA (ADA) ist Kurzschrift (Grade 2) vorgeschrieben - die erzeugt dieser Generator nicht.')
    if lg == 'it':
        s += ' ' + T('Nach einer Zahl folgt im Italienischen ein Leerfeld, bevor ein Buchstabe kommt.')
    if lg == 'fr' and d.get('fr_digits') == 'louis':
        s += ' ' + T('Louis-Braille-Ziffern sind nach CBFU für Schilder an öffentlichen Orten, Visitenkarten und Speisekarten zugelassen.')
    return s


def _runs(tok):
    """Buchstabenfolgen im Wort: [(Anfang, Ende)]"""
    out, i, n = [], 0, len(tok)
    while i < n:
        if tok[i].isalpha():
            j = i
            while j < n and tok[j].isalpha():
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _case_runs(seg):
    """'GmbH' -> [(0, 1, True), (1, 3, False), (3, 4, True)]"""
    out, i = [], 0
    while i < len(seg):
        up = seg[i].isupper()
        j = i
        while j < len(seg) and seg[j].isupper() == up:
            j += 1
        out.append((i, j, up))
        i = j
    return out


def _has_letters(tok):
    return any(c.isalpha() for c in tok)


def _all_caps(tok):
    return _has_letters(tok) and not any(c.islower() for c in tok)


class Translator:
    """Ein Text in einer Sprache -> Zeilen aus Atomen (Tupel von Zellen, die nicht getrennt werden duerfen)."""

    def __init__(self, lang='de', de_caps='normal', fr_digits='antoine'):
        self.lang = lang if lang in LANG_NAME else 'de'
        self.de_caps = de_caps
        self.fr_digits = fr_digits
        self.letters = {'de': L_DE, 'en': AZ, 'fr': L_FR, 'es': L_ES, 'it': L_IT, 'nl': L_NL, 'pt': L_PT}[self.lang]
        self.p = PUNCT[self.lang]
        self.unsupported = []

    # -------------------------------------------------------------- Bausteine
    def _bad(self, ch):
        if ch not in self.unsupported:
            self.unsupported.append(ch)

    def letter(self, lo):
        """Kleinbuchstabe -> Zellen oder None (nicht belegt)"""
        lg = self.lang
        if lo in self.letters:
            return P(self.letters[lo]) if isinstance(self.letters[lo], str) else self.letters[lo]
        if lg == 'de':
            if lo in DE_ACC:
                return P('4-' + DE_ACC[lo])
            base = unicodedata.normalize('NFD', lo)
            if len(base) > 1 and base[0] in AZ and all(unicodedata.combining(c) for c in base[1:]):
                return P('4-' + AZ[base[0]])                 # Punkt 4 + Grundbuchstabe (2.8.1, Moeglichkeit 1)
            return None
        if lg == 'en':
            if lo in UEB_SPECIAL:
                return P(UEB_SPECIAL[lo])
            base = unicodedata.normalize('NFD', lo)
            if len(base) > 1 and base[0] in AZ and all(c in UEB_MARK for c in base[1:]):
                return tuple(c for m in base[1:] for c in P(UEB_MARK[m])) + P(AZ[base[0]])
            return None
        return None

    def numsign(self):
        if self.lang == 'fr' and self.fr_digits == 'antoine':
            return P('6')
        return P('3456')

    def digit(self, ch):
        if self.lang == 'fr' and self.fr_digits == 'antoine':
            return P(ANTOINE[ch])
        return P(UPPER_DIGIT[ch])

    def inner(self, ch, tok, i):
        """Zeichen, das eine laufende Zahl NICHT beendet (vor einer Ziffer) -> Zellen oder None"""
        lg = self.lang
        if ch == ',':
            return P('2')
        if ch == '.':
            m = re.match(r'\.(\d+)', tok[i:])
            thousands = bool(m) and len(m.group(1)) == 3
            if lg == 'es':                                       # Tausenderpunkt 3, Dezimalzeichen 2 (8.1)
                return P('3') if thousands else P('2')
            if lg == 'pt':                                       # 123.456 laeuft weiter, 1.2.3 bekommt neue Zahlzeichen
                return P('3') if thousands else None
            return P({'de': '3', 'en': '256', 'fr': '256', 'it': '3', 'nl': '256'}[lg])
        if lg == 'es' and ch in "'’":                         # 73'81 -> Dezimalzeichen
            return P('2')
        if lg == 'fr':                                           # CBFU 1.3 b: Wirkung bis zum naechsten Leerzeichen
            return {'-': P('36'), '/': P('34'), ':': P('25'), '+': P('235'), '=': P('2356'), '×': P('35'), '*': P('35'),
                    '÷': P('25'), '−': P('36')}.get(ch)
        return None

    def group(self):
        """Leerzeichen zwischen Zifferngruppen"""
        return {'de': P('3'), 'fr': P('3'), 'es': P('3'), 'nl': P('256')}.get(self.lang)

    # -------------------------------------------------------------- Grossschreibung
    def caps_line(self, toks):
        """Zeilenweise Vorarbeit: Passagen in Grossbuchstaben (en ab 3, fr ab 4, nl ab 4 Woertern) -> {Wortnummer: Rolle}"""
        lg = self.lang
        need = {'en': 3, 'fr': 4, 'nl': 4, 'de': 4}.get(lg)
        role = {}
        if need is None:
            return role
        i = 0
        while i < len(toks):
            if not _all_caps(toks[i]):
                i += 1
                continue
            j, words = i, []
            while j < len(toks) and (_all_caps(toks[j]) or not _has_letters(toks[j])):
                if _has_letters(toks[j]):
                    words.append(j)
                j += 1
            if len(words) >= need:
                role[words[0]] = 'first'
                for w in words[1:-1]:
                    role[w] = 'mid'
                role[words[-1]] = 'last'
            i = j
        return role

    def caps_plan(self, tok, ctx):
        """{Index: Zellen davor} fuer die Buchstaben eines Wortes; dazu {Index: Zellen danach} (UEB-Abschluss)"""
        lg = self.lang
        plan, after = {}, {}
        runs = _runs(tok)
        if not runs:
            return plan, after
        role = ctx.get('role')
        if lg == 'de' and role:                                  # Versalien ab 4 Woertern: 45-45 davor, 6-3 danach (2.7.3)
            if role == 'first':
                plan[runs[0][0]] = P('45-45')
            if role == 'last':
                after[runs[-1][1] - 1] = P('6-3')
        elif lg == 'de':
            self._caps_de(tok, runs, ctx, plan)
        elif lg == 'en':
            if role in ('first', 'mid', 'last'):
                if role == 'first':
                    plan[runs[0][0]] = P('6-6-6')
                if role == 'last':
                    after[runs[-1][1] - 1] = P('6-3')
            else:
                for a, b in runs:
                    for s, e, up in _case_runs(tok[a:b]):
                        if not up:
                            continue
                        if e - s == 1:
                            plan[a + s] = P('6')
                        else:
                            plan[a + s] = P('6-6')
                            if a + e < b:                        # Kleinbuchstaben folgen im selben Wort: Abschluss 6-3
                                after[a + e - 1] = P('6-3')
        elif lg == 'fr':
            if role == 'first':
                plan[runs[0][0]] = P('25-46')
            elif role == 'last':
                plan[runs[0][0]] = P('46')
            elif role == 'mid':
                pass
            elif any(c in DIGITS for c in tok) and not any(c.islower() for c in tok):
                for a, b in runs:                                # CBFU 1.3 e: mit Ziffern 46 je Buchstabe bis 2, ab 3 einmal 46-46
                    if b - a >= 3:
                        plan[a] = P('46-46')
                    else:
                        for k in range(a, b):
                            plan[k] = P('46')
            elif _all_caps(tok):
                n = sum(1 for c in tok if c.isalpha())
                plan[runs[0][0]] = P('46-46') if n >= 2 else P('46')
            else:                                                # gemischt (1.1 d): 46 vor jedem Grossbuchstaben, Endgruppe 46-46
                a, b = runs[-1]
                cr = _case_runs(tok[a:b])
                term = (a + cr[-1][0], b) if cr[-1][2] and cr[-1][1] - cr[-1][0] >= 2 else None
                for a, b in runs:
                    for k in range(a, b):
                        if tok[k].isupper() and not (term and term[0] <= k < term[1]):
                            plan[k] = P('46')
                if term:
                    plan[term[0]] = P('46-46')
        elif lg == 'es':
            if _all_caps(tok) and sum(1 for c in tok if c.isalpha()) >= 2:
                plan[runs[0][0]] = P('46-46')                    # Akronym: zweimal 46 vor dem ersten Buchstaben (7.1)
            else:
                for a, b in runs:
                    for k in range(a, b):
                        if tok[k].isupper():
                            plan[k] = P('46')
        elif lg == 'pt':
            if _all_caps(tok) and sum(1 for c in tok if c.isalpha()) >= 2:
                plan[runs[0][0]] = P('46-46')
            else:
                for a, b in runs:
                    for k in range(a, b):
                        if tok[k].isupper():
                            plan[k] = P('46')
        elif lg == 'it':
            for a, b in runs:
                for k in range(a, b):
                    if tok[k].isupper():
                        plan[k] = P('46')
        elif lg == 'nl':
            self._caps_nl(tok, runs, role, plan)
        return plan, after

    def _caps_de(self, tok, runs, ctx, plan):
        allm = self.de_caps == 'all'
        for a, b in runs:
            seg = tok[a:b]
            unit = ctx.get('prev_num') or any(c in DIGITS for c in tok[:a])
            parts = DE_UNIT_PARTS.get(seg)
            if parts:                                            # Einheit nach Sinngruppen (2.6.4: kWh, MHz)
                k, prev45 = a, False
                for comp in parts.split('|'):
                    if comp.islower():
                        if not allm or prev45 or k > a:
                            plan[k] = P('6')
                        prev45 = False
                    elif len(comp) == 1 or comp.isupper():
                        plan[k], prev45 = P('45'), True
                    else:
                        plan[k], prev45 = P('46'), False
                    k += len(comp)
                continue
            if not any(c.isupper() for c in seg):                # klein
                if unit and seg in DE_UNITS and not allm:
                    plan[a] = P('6')
                continue
            if not allm and len(seg) >= 2 and seg[0].isupper() and not any(c.isupper() for c in seg[1:]):
                continue                                         # gewoehnliches Wort mit grossem Anfangsbuchstaben
            cr = _case_runs(seg)
            for idx, (s, e, up) in enumerate(cr):
                nxt = cr[idx + 1] if idx + 1 < len(cr) else None
                if up:
                    if e - s == 1 and nxt is not None:
                        plan[a + s] = P('46')                    # Grossbuchstabe, dem Kleinbuchstaben folgen
                    else:
                        plan[a + s] = P('45')                    # einzelne Grossbuchstaben und Folgen
                        if nxt is not None:
                            plan[a + nxt[0]] = P('6')            # danach wieder klein
                elif idx == 0 and not allm:
                    plan[a + s] = P('6')                         # gemischtes Wort beginnt klein (iPhone, kW)

    def _caps_nl(self, tok, runs, role, plan):
        if role == 'first':
            plan[runs[0][0]] = P('45-45')
            return
        if role == 'last':
            plan[runs[0][0]] = P('45')
            return
        if role == 'mid':
            return
        if _all_caps(tok) and sum(1 for c in tok if c.isalpha()) >= 2:
            plan[runs[0][0]] = P('45')                           # permanentes Hoofdletterteken: gilt bis zur Leerstelle (2.11)
            for a, b in runs[1:]:
                if tok[a - 1] in DIGITS and tok[a].lower() in AJ:          # nach Ziffern erneut ankuendigen (D-NB007B, D-NB007BDK)
                    plan[a] = P('46') if b - a == 1 else P('45')
            return
        scope = False
        for a, b in runs:
            seg = tok[a:b]
            for s, e, up in _case_runs(seg):
                if up:
                    if e - s == 1:
                        plan[a + s] = P('46')                    # einzelner Grossbuchstabe, auch im Wort (MacLean)
                    else:
                        plan[a + s] = P('45')
                        scope = True
                elif scope:
                    plan[a + s] = P('6')                         # Herstelteken: wieder klein (BTW-tarieven, BCBS'er)
                    scope = False

    # -------------------------------------------------------------- eine Zeile
    def pre(self, s):
        """Sprachregeln fuer Leerzeichen, bevor die Zeichen uebertragen werden"""
        lg = self.lang
        s = unicodedata.normalize('NFC', s)
        s = re.sub(r'[   \t]', ' ', s)
        s = re.sub(r' {2,}', ' ', s).strip()
        if lg == 'de':
            s = re.sub(r'(\d) ?([%‰°])', r'\1\2', s)                         # 2.3.1.6: Leerfeld vor %, ‰, ° entfaellt
            s = re.sub(r'(§+) (?=[\dIVXLCDM])', r'\1', s)                    # 2.3.1.7
            s = re.sub(r'(\d) ?[-–—] ?(?=\d)', r'\1-', s)          # 2.5.1.5: Strich zwischen Zahlen ohne Leerfeld
            s = re.sub(r'(?<=\S) +[–—](?= |$)', '–', s)        # 2.5.1.3: Gedankenstrich ans Wort davor
            s = re.sub(r'(?<=\S) +-(?= )', '–', s)                      # "Wort - Wort": Bindestrich als Gedankenstrich
        elif lg == 'fr':
            s = re.sub(r' +([,;:.?!…»])', r'\1', s)                # CBFU 1.5: Satzzeichen ans Wort davor
            s = re.sub(r'(«) +', r'\1', s)
        elif lg == 'nl':
            s = re.sub(r'(\d)(%|‰)', r'\1 \2', s)                            # 3.4: Leerstelle zwischen Zahl und %
            s = re.sub(r'([€$£¥]) ?(?=\d)', lambda m: {'€': 'e', '$': 'd', '£': 'p', '¥': 'y'}[m.group(1)], s)   # 2.16: e10
            s = re.sub(r'(\d) ?([€$£¥])', lambda m: m.group(1) + ' ' + {'€': 'euro', '$': 'dollar', '£': 'pond',
                                                                          '¥': 'yen'}[m.group(2)], s)
        # Zifferngruppen mit Leerzeichen
        if lg in ('de', 'fr', 'pt'):
            s = re.sub(r'(?<=\d) (?=\d)', GROUP, s)
        elif lg in ('es', 'nl'):                                # nur Tausendergruppen (nicht 91 123 45 67)
            s = re.sub(r'(?<![\d.,])(?<!\d )\d{1,3}(?: \d{3})+(?! ?\d)', lambda m: m.group(0).replace(' ', GROUP), s)
        return s

    def line(self, s):
        """Eine Textzeile -> Liste von Atomen; None-Atom = Leerfeld"""
        s = self.pre(s)
        if not s:
            return []
        toks = s.split(' ')
        roles = self.caps_line(toks)
        out = []
        prev_num = False
        for w, tok in enumerate(toks):
            if w:
                out.append(None)
            atoms = self.word(tok, dict(role=roles.get(w), prev_num=prev_num))
            out.extend(atoms)
            prev_num = bool(tok) and tok[-1] in DIGITS
        return out

    # -------------------------------------------------------------- ein Wort (zwischen Leerzeichen)
    def word(self, tok, ctx):
        lg = self.lang
        p = self.p
        plan, after = self.caps_plan(tok, ctx)
        out = []
        num = False                                              # Ziffern gelten (Zahlzeichen wirkt noch)
        n = len(tok)
        star = False
        i = 0
        while i < n:
            ch = tok[i]
            nxt = tok[i + 1] if i + 1 < n else ''
            prv = tok[i - 1] if i else ''
            # ---------------- Ziffern
            if ch in DIGITS:
                if lg == 'es' and not num:
                    m = re.match(r'(\d+)\.?([ºª])', tok[i:])          # Ordnungszahl 1.º / 2.ª (8.3)
                    if m:
                        out.append(P('3456') + tuple(c for d in m.group(1) for c in P(LOWERED[d])) +
                                   P(AZ['o' if m.group(2) == 'º' else 'a']))
                        i += len(m.group(0))
                        continue
                if num:
                    out[-1] = out[-1] + self.digit(ch)
                else:
                    out.append(self.numsign() + self.digit(ch))
                    num = True
                i += 1
                continue
            if ch == GROUP:
                if num and lg == 'pt':
                    num = False                                  # Zahlzeichen ersetzt das Leerfeld
                elif num and self.group():
                    out[-1] = out[-1] + self.group()
                else:
                    out.append(None)
                    num = False
                i += 1
                continue
            if num and nxt in DIGITS and nxt:
                cells = self.inner(ch, tok, i)
                if cells is not None:
                    out[-1] = out[-1] + cells
                    i += 1
                    continue
            if not num and nxt and nxt in DIGITS and ch in '.,' and lg in ('de', 'en'):
                out.append(self.numsign() + P('3' if (lg == 'de' and ch == '.') else '2' if ch == ',' else '256'))
                num = True                                       # Zahl beginnt mit Dezimalzeichen (.303)
                i += 1
                continue
            if not num and nxt and nxt in DIGITS and ch in "'’" and lg == 'de':
                out.append(P('3456-6'))                          # '55: Apostroph hinter das Zahlzeichen (2.3.1.1)
                num = True
                i += 1
                continue
            if lg == 'fr' and not num and ch in '-+−' and nxt and nxt in DIGITS and (i == 0 or not prv.isalnum()):
                out.append(self.numsign() + P('235' if ch == '+' else '36'))   # Vorzeichen: Modifikator davor (-2)
                num = True
                i += 1
                continue
            # ---------------- Buchstaben
            if ch.isalpha():
                lo = ch.lower()
                if len(lo) != 1:
                    lo = unicodedata.normalize('NFC', lo)
                cells = self.letter(lo) if len(lo) == 1 else None
                if cells is None:
                    self._bad(ch)
                    i += 1
                    continue
                pre = plan.get(i, ())
                sep = ()
                if num:
                    sep = self.after_number(lo, pre)
                    if sep is None:                              # Italienisch: Leerfeld nach der Zahl
                        out.append(None)
                        sep = ()
                atom = sep + pre + cells + after.get(i, ())
                out.append(atom)
                if not (lg == 'es' and num):
                    num = False
                i += 1
                continue
            # ---------------- Satz- und Sonderzeichen
            cells = self.symbol(tok, i, num, p)
            if ch == '*' and lg == 'de':
                cells = P('35') if star else cells               # nur das erste Sternchen mit Punkt 6
            star = ch == '*'
            if cells is None:
                self._bad(ch)
                i += 1
                num = False
                continue
            if num:
                cells = self.after_number_symbol(ch, cells, i, tok) + cells
                num = False
            out.append(cells)
            i += 1
        return out

    def after_number(self, lo, pre):
        """Zellen zwischen Zahl und Buchstabe; None = Leerfeld einsetzen (it)"""
        lg = self.lang
        if pre:                                                  # Grossbuchstabenzeichen trennt schon
            if lg == 'it':
                return None
            return ()
        if lg == 'de' or lg == 'nl':
            return P('6') if lo in AJ else ()
        if lg == 'en':
            return P('56') if lo in AJ else ()
        if lg in ('es', 'pt'):
            return P('5') if lo in AJ else ()
        if lg == 'it':
            return None
        if lg == 'fr':
            if self.fr_digits == 'louis':
                return P('56') if lo in AJ else ()
            cell = self.letter(lo)
            return P('56') if cell and len(cell) == 1 and cell[0] in {_m(v) for v in ANTOINE.values()} else ()
        return ()

    def after_number_symbol(self, ch, cells, i, tok):
        """Zeichen direkt nach einer Zahl, das mit Ziffern verwechselt werden kann -> Ankuendigung"""
        lg = self.lang
        if lg == 'de':
            opening = ch in '([{<' or (ch in DQ | SQ and self._is_open(tok, i))
            if ch in ';:?!' or opening:
                return P('6')                                    # Aufhebungspunkt (2.3.1.8)
            return ()
        if lg == 'fr' and self.fr_digits == 'antoine':
            table2 = {_m(v) for v in ANTOINE.values()} | {_m(x) for x in ('235', '36', '35', '25', '2356', '26')}
            if cells and cells[0] in table2:
                return P('56')                                   # Indicateur de valeur de base beendet die Wirkung
        return ()

    @staticmethod
    def _is_open(tok, i):
        """Anfuehrungszeichen auf oder zu? Tiefe („ ‚) oeffnen immer, sonst entscheidet das Zeichen davor (auch »Zitat« / «citation»)"""
        if tok[i] in '„‚':
            return True
        return i == 0 or tok[i - 1] in OPEN_BEFORE

    def symbol(self, tok, i, num, p):
        lg = self.lang
        ch = tok[i]
        prv = tok[i - 1] if i else ''
        nxt = tok[i + 1] if i + 1 < len(tok) else ''
        inside = prv.isalpha() and nxt.isalpha()                 # Satzzeichen mitten im Wort
        if ch in DQ:
            if lg == 'pt' and ch in PT_GQ:
                return P(p['gq'][0])
            cells = P(p['dq'][0] if self._is_open(tok, i) else p['dq'][1])
            if lg == 'de' and inside:
                cells = P('6') + cells                           # 2.13: im Wort mit Aufhebungspunkt
            return cells
        if ch in SQ:
            if 'sq' not in p:
                return None
            cells = P(p['sq'][0] if self._is_open(tok, i) else p['sq'][1])
            if lg == 'de' and inside:
                cells = P('6') + cells
            return cells
        if ch in "'’":
            return P(p["'"])
        if lg == 'de':
            if ch == '-' and not prv and nxt.isalpha():
                return P('6-36')                                 # Ergaenzungsstrich vor einem Wort (-untergang)
            cells = p.get(ch)
            if cells is None:
                return None
            cells = P(cells)
            if inside and ch in ',;:?!()[]{}':
                cells = P('6') + cells                           # 2.13: Satzzeichen im Wort
            return cells
        if lg == 'nl' and ch == '&' and inside:
            return P('5-12346')                                  # 2.3: in Initialwoerten (C&A) mit Punkt 5 davor
        cells = p.get(ch)
        return P(cells) if cells is not None else None

    # -------------------------------------------------------------- ganzer Text
    def text(self, text):
        self.unsupported = []
        return [self.line(ln) for ln in str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n')]


def wrap(lines, width=0):
    """Atome -> Zeilen aus Zellen; width > 0: an Leerfeldern umbrechen, zu lange Woerter mit Trennstrich teilen"""
    out = []
    hyphen = P('36')[0]
    for ln in lines:
        words, cur = [], []
        for a in ln:
            if a is None:
                words.append(cur)
                cur = []
            else:
                cur.append(a)
        words.append(cur)
        if width <= 0:
            out.append([c for k, w in enumerate(words) for c in ((0,) if k else ()) + tuple(c for a in w for c in a)])
            continue
        row = []
        for w in words:
            wl = sum(len(a) for a in w)
            if row and len(row) + 1 + wl <= width:
                row = row + [0] + [c for a in w for c in a]
                continue
            if row:
                out.append(row)
                row = []
            if wl <= width:
                row = [c for a in w for c in a]
                continue
            part = []
            for a in w:                                          # zu langes Wort: mit Trennstrich am Zeilenende teilen
                if part and len(part) + len(a) + 1 > width:
                    out.append(part + [hyphen])
                    part = []
                if len(a) + 1 > width and not part:              # ein einzelnes Atom passt nicht: so lassen
                    out.append(list(a))
                    continue
                part.extend(a)
            row = part
        out.append(row)
    return out


def translate(d):
    """Einstellungen -> dict(rows=[[Zellen]], unsupported=[Zeichen])"""
    tr = Translator(d.get('lang', 'de'), d.get('de_caps', 'normal'), d.get('fr_digits', 'antoine'))
    lines = tr.text(d.get('text', ''))
    rows = wrap(lines, int(d.get('max_cells', 0) or 0))
    return dict(rows=rows, unsupported=list(tr.unsupported))


def readout(d):
    """Die Blindenschrift als Unicode-Braille (eine Zeile je Zeile des Modells) - fuer das Lesefeld im Fenster"""
    r = translate(d)
    return '\n'.join(uni(row) for row in r['rows'])


# ------------------------------------------------------------------ Masse (Normen)
SIZES = {
    # Schild: in den Bereichen von ADA 2010 Tab. 703.3.1 (USA) und Australian Braille Authority (Beschilderung)
    'sign': dict(dot_d=1.5, dot_h=0.7, dot_a=2.5, cell_b=6.2, line_c=10.0),
    # Papier: Braille-Autoriteit / UKAAF (Punkt 1,5 mm, 0,5 mm hoch, 2,5 / 6 / 10 mm)
    'paper': dict(dot_d=1.5, dot_h=0.5, dot_a=2.5, cell_b=6.0, line_c=10.0),
}
SIZE_KEYS = ('dot_d', 'dot_h', 'dot_a', 'cell_b', 'line_c')
PLATE_COLOR = '#f2f2ee'
THUMB = dict(lang='fr', text='ééé\nééé', margin=2.0)            # Kachelbild: zwei Zeilen voller Zellen (é = alle 6 Punkte, fr)
SEGS = {0: 16, 1: 32, 2: 48, 3: 72}                              # Kuppe: Teilung rundum je Feinheit


def dome(d, h, segs=32, sink=0.05):
    """Kugelkappe mit Grunddurchmesser d und Hoehe h (Spitze bei z = h), unten um 'sink' in die Platte verlaengert (verschmilzt
    sauber, in der Ebene z = 0 bleibt der Durchmesser genau d). Eigenes Netz statt Kugel-Schnitt: gleichmaessige Ringe."""
    rb = d / 2.0
    R = (rb * rb + h * h) / (2.0 * h)                            # Kugelradius
    zc = h - R                                                    # Kugelmitte
    a0 = math.asin(max(-1.0, min(1.0, (-sink - zc) / R)))        # Winkel unten (z = -sink) ... oben pi/2
    rings = max(6, segs // 2)                                     # genug Ringe: aus der Naehe keine Stufen auf der Woelbung
    verts = [(0.0, 0.0, h)]
    for k in range(1, rings + 1):
        a = math.pi / 2.0 - (math.pi / 2.0 - a0) * k / rings
        r, z = R * math.cos(a), zc + R * math.sin(a)
        for j in range(segs):
            t = 2.0 * math.pi * j / segs
            verts.append((r * math.cos(t), r * math.sin(t), z))
    verts.append((0.0, 0.0, -sink))
    tris = []
    for j in range(segs):                                        # Spitze
        tris.append((0, 1 + j, 1 + (j + 1) % segs))
    for k in range(1, rings):
        o0, o1 = 1 + (k - 1) * segs, 1 + k * segs
        for j in range(segs):
            j1 = (j + 1) % segs
            tris.append((o0 + j, o1 + j, o1 + j1))
            tris.append((o0 + j, o1 + j1, o0 + j1))
    last, bot = 1 + (rings - 1) * segs, len(verts) - 1
    for j in range(segs):                                        # Boden
        tris.append((bot, last + (j + 1) % segs, last + j))
    mesh = mf.Mesh(vert_properties=np.asarray(verts, np.float32), tri_verts=np.asarray(tris, np.uint32))
    return mf.Manifold(mesh)


def layout(rows, d):
    """Punktmitten [(x, y)] und Masse des Schriftfelds; Zeile 0 oben, Zelle 0 links, Mitte des Felds bei 0"""
    a, b, c = d['dot_a'], d['cell_b'], d['line_c']
    ncell = max([len(r) for r in rows] + [1])
    w = (ncell - 1) * b + a
    hgt = (max(len(rows), 1) - 1) * c + 2.0 * a
    pts = []
    for li, row in enumerate(rows):
        off = (ncell - len(row)) / 2.0 * b if d.get('align') == 'center' else 0.0
        for ci, m in enumerate(row):
            for k in range(6):
                if m >> k & 1:
                    col, rr = (0, k) if k < 3 else (1, k - 3)
                    pts.append((off + ci * b + col * a - w / 2.0, hgt / 2.0 - li * c - rr * a))
    return pts, w, hgt, ncell


def braille(d):
    """-> dict(parts, facts, notes) wie die anderen Generatoren; Mitte bei x = y = 0, Unterseite z = 0"""
    r = translate(d)
    rows = r['rows']
    notes = []
    if r['unsupported']:
        notes.append(T('Nicht übertragbar (in den Regeln dieser Sprache nicht belegt) und weggelassen: %s') %
                     ' '.join('„%s“' % ch for ch in r['unsupported']))
    cells = sum(len(row) for row in rows)
    if not any(m for row in rows for m in row):
        raise MechError(T('Es gibt nichts zu schreiben - bitte einen Text eingeben.'))
    pts, w, hgt, ncell = layout(rows, d)
    dd, h = d['dot_d'], d['dot_h']
    if dd > d['dot_a'] - 0.3:
        raise MechError(T('Die Punkte sind zu groß für den Punktabstand - sie würden sich berühren.'))
    dot = dome(dd, h, SEGS.get(int(d.get('fine', 1)), 32))
    dots_m = mf.Manifold.compose([dot.translate((x, y, 0.0)) for x, y in pts])
    facts = [(T('Sprache'), '%s - %s' % (T(LANG_NAME[d['lang']]), T(SYSTEM[d['lang']]))),
             (T('Zeichen'), T('%d Zellen in einer Zeile, %d Punkte') % (cells, len(pts)) if len(rows) == 1 else
              T('%d Zellen in %d Zeilen, %d Punkte') % (cells, len(rows), len(pts))),
             (T('Punkte'), T('Ø %s mm, %s mm hoch; Abstand %s / Zelle %s / Zeile %s mm') %
              (_num(dd, 2), _num(h, 2), _num(d['dot_a'], 2), _num(d['cell_b'], 2), _num(d['line_c'], 1)))]
    fw, fh = w + dd, hgt + dd                                    # Schriftfeld bis zum Rand der Punkte
    if not d.get('plate', True):
        notes.append(T('Ohne Platte liegen die Punkte lose - setze sie auf ein eigenes Teil (z. B. mit Andocken) und gruppiere.'))
        return dict(parts=[dict(mesh=dots_m, color=d['color'], name=T('Braille-Punkte'))], facts=facts, notes=notes, rows=rows)
    m = d['margin']
    pw, ph = fw + 2.0 * m, fh + 2.0 * m
    rad = min(d.get('corner_r', 0.0), min(pw, ph) / 2.0 - 0.01)
    plate = mf.CrossSection.square((pw, ph)).translate((-pw / 2.0, -ph / 2.0))
    if rad > 0.05:
        plate = plate.offset(-rad, mf.JoinType.Round, 2.0, 48).offset(rad, mf.JoinType.Round, 2.0, 48)
    t = d['plate_t']
    P_ = mf.Manifold.extrude(plate, t)
    D_ = dots_m.translate((0.0, 0.0, t))
    facts.append((T('Platte'), T('%s × %s × %s mm, Rand %s mm') % (_num(pw, 1), _num(ph, 1), _num(t, 1), _num(m, 1))))
    return dict(parts=[dict(mesh=P_, color=PLATE_COLOR, name=T('Braille-Platte')),
                       dict(mesh=D_, color=d['color'], name=T('Braille-Punkte'))], facts=facts, notes=notes, rows=rows)
