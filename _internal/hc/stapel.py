# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Sammelpuffer der 3D-Ansicht (seit 0.191.0): viele kleine Teile mit einem Zeichenbefehl.

Bis 0.190.1 bekam die Grafikkarte jedes Teil einzeln, je Bild zwei Befehle (Flaechen, Kanten) samt Lage und Farbe: bei 1500 Teilen
gingen 10 von 16 ms je Bild nur dafuer drauf. Spiele legen darum alles, was sich nicht bewegt, fertig hingestellt in EINEN Puffer ("static
batching"). Hier genauso, ab AB kleinen Teilen im Bild:

* Jedes Teil hat seinen Platz im Puffer der Flaechen und in dem der Kanten, die Ecken sind schon gedreht und verschoben (Welt-mm).
* Nebeneinander liegende Plaetze werden zusammen gezeichnet. Ein neuer Befehl beginnt nur, wo sich etwas unterscheidet: gewaehlt oder
  nicht, gerade verschoben, oder ein Teil, das weiter einzeln gezeichnet wird (Bild-Ebenen, Netze ab glrender.GEO_NP_MIN Flaechen).
* Beim Ziehen bleiben die Ecken stehen, nur die Verschiebung waechst mit; losgelassen werden sie an der neuen Stelle neu geschrieben.
* Hat sich seit dem letzten Bild nichts geaendert, gilt der fertige Plan weiter: es bleibt ein Vergleich je Teil.

Die Reihenfolge der Teile bleibt die alte (bei genau aufeinander liegenden Flaechen gewinnt die zuerst gezeichnete)."""
import numpy as np

from . import render as R

AB = 100                    # ab so vielen Koerpern im Bild lohnt es sich
RAUM = 30000                # kleinster Puffer (Ecken)
SPEICHER = 64e6             # so viele Byte duerfen die Felder der einzelnen Teile in einer Ruhepause behalten
EINZELN, OFFEN = -1, -2     # statt der Zahl der Ecken: Teil einzeln zeichnen; Kanten noch nicht gesucht (waehrend des Ziehens)


class _Puffer:
    """Ecken vieler Teile hintereinander: je Teil (erste, Anzahl)"""

    def __init__(self, ctx, prog, form, namen, breite):
        self.ctx, self.prog, self.form, self.namen, self.byte = ctx, prog, form, namen, 4 * breite
        self.vbo = self.vao = None
        self.raum = self.ende = 0

    def frei(self):
        for r in (self.vao, self.vbo):
            if r is not None:
                r.release()
        self.vbo = self.vao = None
        self.raum = self.ende = 0

    def neu(self, felder):
        """Alles von vorn, mit der Haelfte Luft fuer spaeter -> erste Ecke je Feld"""
        zahl = [len(f) for f in felder]
        n = sum(zahl)
        raum = max(RAUM, n * 3 // 2)
        if raum > self.raum or raum < self.raum // 4:
            self.frei()
            self.vbo = self.ctx.buffer(reserve=raum * self.byte, dynamic=True)
            self.vao = self.ctx.vertex_array(self.prog, [(self.vbo, self.form, *self.namen)])
            self.raum = raum
        self.ende = n
        if n:
            self.vbo.write(np.ascontiguousarray(np.concatenate([f for f in felder if len(f)])))
        return (np.cumsum(zahl) - zahl).tolist()

    def schreiben(self, was):
        """was: [(erste Ecke, Feld)]; aneinander Grenzendes in einem Zug"""
        was, i = sorted((w for w in was if len(w[1])), key=lambda w: w[0]), 0
        while i < len(was):
            j, ende = i + 1, was[i][0] + len(was[i][1])
            while j < len(was) and was[j][0] == ende:
                ende += len(was[j][1])
                j += 1
            f = was[i][1] if j == i + 1 else np.concatenate([w[1] for w in was[i:j]])
            self.vbo.write(np.ascontiguousarray(f), offset=was[i][0] * self.byte)
            i = j


def gleich(a, b):
    try:
        return a == b
    except ValueError:                                       # Zahlenfelder in den Einstellungen eines Teils: im Zweifel neu
        return False


class _Teil:
    """Was von einem Teil im Puffer liegt: Zustand beim letzten Blick, Form, Ort der geschriebenen Ecken, Plaetze [erste, Anzahl]"""
    __slots__ = 'zustand', 'form', 'base', 'pos', 'weg', 'flaechen', 'kanten'


class Plan:
    __slots__ = 'zustand', 'gewaehlt', 'offen', 'wer', 'flaechen', 'kanten'


def zustand(o, gewaehlt):
    """Alles, wovon das Bild eines Teils abhaengt, zum Vergleich mit dem vorigen Bild (kostet eine halbe Mikrosekunde). An gewaehlten
    Teilen aendern Werkzeuge auch ohne touch(), da zaehlt das fertige Netz"""
    return (o.version, id(o.base_polys() if gewaehlt else o.base), o.color, *o.pos, *o.rot, *o.size, *o.flip, *o.params.values())


def _welt(D, o, normalen):
    """Ecken eines Teils (nur in der Groesse fertig) drehen und an ihren Ort schieben; Spalten: Ort, dann Normale oder Farbe"""
    W = D.copy()
    if len(D):
        if any(o.rot):
            M = np.asarray(o.rot_mat(), dtype=np.float64).T
            W[:, :3] = D[:, :3] @ M + o.pos
            if normalen:
                W[:, 3:6] = D[:, 3:6] @ M
        else:
            W[:, :3] = D[:, :3].astype(np.float64) + o.pos
    return W


class Stapel:
    def __init__(self, g):
        self.g = g                                           # glrender.GPURenderer
        self.flaechen = _Puffer(g.ctx, g.p_tri, '3f 3f 3f', ('in_pos', 'in_nrm', 'in_col'), 9)
        self.kanten = _Puffer(g.ctx, g.p_flat, '3f 3f', ('in_pos', 'in_col'), 6)
        self.art = None
        self.leeren()

    def leeren(self):
        self.flaechen.frei()
        self.kanten.frei()
        self.teile = {}                                      # Nummer -> _Teil
        self.lokal = {}                                      # (Netz, Farbe, Groesse) -> [Netz, Flaechen, Kanten]: gleiche Teile teilen sie sich
        self.gleiche = {}                                    # (Netz, Groesse) -> Schluessel in lokal: umgefaerbt sind die Kanten schon da
        self.menge, self.grenze = 0, SPEICHER                # Bytes in lokal; ab dieser Grenze fallen fruehere Groessen weg
        self.plaene = []

    # ---------------------------------------------------------------- Plan fuer ein Bild
    def plan(self, teile, gewaehlt, linien, zieht):
        """Zeichenschritte fuer die Koerper eines Bilds, je Schritt ein Obj (einzeln zeichnen) oder (erste Ecke, Anzahl, gewaehlt,
        Verschiebung) -> Plan oder None: zu wenige Teile. linien: mit Kanten, zieht: gerade wird gezogen oder gedreht"""
        if len(teile) < AB:
            return None
        from . import scene
        art = self.g.smooth, R.EDGE, linien, tuple(scene.ADDON_FEATURES)       # (Add-on an- oder abgeschaltet: seine Merkmale erscheinen oder fehlen)
        if art != self.art:
            self.leeren()
            self.art = art
        sel = [o.id in gewaehlt for o in teile]
        Z = [zustand(o, s) for o, s in zip(teile, sel)]
        for p in self.plaene:
            if p.gewaehlt == sel and (zieht or not p.offen) and gleich(p.zustand, Z):
                self.plaene = [q for q in self.plaene if q is not p] + [p]
                return p
        E, neu, da = [], [], set()
        for o, z in zip(teile, Z):
            b = o.id if o.id >= 0 else (o.id, o.version)     # vereinigte Teile haben alle die Nummer -1
            if b in da:
                b = b, len(E)
            da.add(b)
            e = self.teile.get(b)
            if e is None or not zieht and (e.weg or linien and e.kanten[1] == OFFEN) or not gleich(e.zustand, z):
                e = self._ansehen(b, o, z, e, zieht, neu)
            E.append(e)
        if neu:
            self._schreiben(neu, teile, E, da)
        p = Plan()
        p.zustand, p.gewaehlt, p.wer = Z, sel, da
        p.offen = any(e.weg or linien and e.kanten[1] == OFFEN for e in E)
        p.flaechen = self._schritte(teile, [(e.flaechen, s, e.weg) for e, s in zip(E, sel)])
        p.kanten = self._schritte(teile, [(e.kanten, False, e.weg) for e in E]) if linien else []
        self.plaene = [q for q in self.plaene if q.gewaehlt != sel or not gleich(q.zustand, Z)][-1:] + [p]
        return p

    def _ansehen(self, b, o, z, e, zieht, neu):
        """Neues oder geaendertes Teil: genuegt eine Verschiebung, oder muss es neu geschrieben werden (dann kommt es auf die Liste neu)?"""
        from . import glrender
        base = o.base_polys()
        form = id(base), o.color, *o.size, *o.flip, *o.rot
        if e is not None and e.base is base and e.form == form and e.flaechen[1] != EINZELN:
            e.zustand = z
            weg = tuple(round(a - c, 6) for a, c in zip(o.pos, e.pos))      # (gemeinsam gezogene Teile: auf jede Stelle dieselbe)
            if any(weg) and zieht:
                e.weg = weg
                return e
            if tuple(o.pos) == e.pos and (zieht or not self.art[2] or e.kanten[1] != OFFEN):
                e.weg = None
                return e
        if e is None:
            e = self.teile[b] = _Teil()
            e.flaechen, e.kanten = [0, EINZELN], [0, EINZELN]
        e.zustand, e.form, e.base, e.pos, e.weg = z, form, base, tuple(o.pos), None
        if o.kind == 'image' or not 0 < len(base) <= glrender.GEO_NP_MIN:
            e.flaechen, e.kanten = [0, EINZELN], [0, EINZELN]
        else:
            neu.append((e, o, *self._felder(o, base, zieht)))
        return e

    def _felder(self, o, base, zieht):
        """Flaechen (n, 9) und Kanten (m, 6) des Teils in seiner Groesse, noch nicht gedreht; Kanten None: noch nicht gesucht"""
        sz = tuple(o.size[i] * o.flip[i] for i in range(3))
        k = id(base), o.color, sz, bool((o.params or {}).get('no_edges'))
        e = self.lokal.get(k)
        if e is None or e[0] is not base:
            D = self.g.flaechen_feld(o, base, sz)
            e = self.lokal[k] = [base, np.zeros((0, 9), dtype='f4') if D is None else D.reshape(-1, 9), None]
            self.menge += e[1].nbytes
        if e[2] is None and self.art[2]:
            a = self.lokal.get(self.gleiche.get((k[0], sz)))
            P = a[2][:, :3] if a is not None and a[0] is base and a[2] is not None and not k[3] else None
            if P is not None or not zieht:
                L = self.g.kanten_feld(o, base, sz, P)
                e[2] = np.zeros((0, 6), dtype='f4') if L is None else L
                self.menge += e[2].nbytes
                if not k[3]:
                    self.gleiche[k[0], sz] = k
        return e[1], e[2]

    def vorbereiten(self, o):
        """Felder eines Teils schon vor dem naechsten Bild rechnen (App._union_weiter)"""
        from . import glrender
        base = o.base_polys()
        if o.kind != 'image' and 0 < len(base) <= glrender.GEO_NP_MIN:
            self._felder(o, base, False)

    def _schreiben(self, neu, teile, E, da):
        """Neue und geaenderte Teile in die Puffer: gleich grosse an ihren alten Platz, andere ans Ende; voll: alles neu ordnen"""
        self.plaene = []                                     # fruehere Plaene zeigten auf den alten Inhalt
        if self.menge > self.grenze:                         # viele Teile werden gemeinsam groesser gezogen: jeder Schritt legt neue Felder an
            self._nur_gezeigte()
        puffer = (self.flaechen, 'flaechen', 2), (self.kanten, 'kanten', 3)
        for puf, art, i in puffer:
            for n in neu:
                e, D = n[0], n[i]
                p = getattr(e, art)
                if D is None:
                    setattr(e, art, [0, OFFEN])
                elif p[1] != len(D):
                    setattr(e, art, [puf.ende, len(D)])
                    puf.ende += len(D)
        if all(puf.ende <= puf.raum for puf, _art, _i in puffer):
            for puf, art, i in puffer:
                puf.schreiben([(getattr(n[0], art)[0], _welt(n[i], n[1], i == 2)) for n in neu if n[i] is not None])
            return
        self.teile = {b: e for b, e in self.teile.items() if b in da}          # nur noch, was gerade gezeigt wird
        for puf, art, i in puffer:
            wer = [(getattr(e, art), e, o) for e, o in zip(E, teile) if getattr(e, art)[1] >= 0]
            for (p, _e, _o), a in zip(wer, puf.neu([_welt(self._felder(o, e.base, i == 2)[i - 2], o, i == 2) for _p, e, o in wer])):
                p[0] = a
        for e, o in zip(E, teile):
            e.pos, e.weg = tuple(o.pos), None

    @staticmethod
    def _schritte(teile, plaetze):
        out, a, n, art = [], 0, 0, None
        for o, (p, s, weg) in zip(teile, plaetze):
            if p[1] > 0 and n and p[0] == a + n and art == (s, weg):
                n += p[1]
                continue
            if n and p[1] != 0 and p[1] != OFFEN:
                out.append((a, n, *art))
                n = 0
            if p[1] == EINZELN:
                out.append(o)
            elif p[1] > 0:
                a, n, art = p[0], p[1], (s, weg)
        if n:
            out.append((a, n, *art))
        return out

    # ---------------------------------------------------------------- Aufraeumen
    def _bytes(self):
        return sum(e[1].nbytes + (0 if e[2] is None else e[2].nbytes) for e in self.lokal.values())

    def angesammelt(self):
        """Liegen Felder frueherer Groessen herum (jeder Schritt beim Ziehen legt neue an), mehr als in einer Ruhepause bleiben duerfen?"""
        return len(self.lokal) > len(self.teile) and self.menge > SPEICHER

    def trim(self, teile=None):
        """In einer Ruhepause: hergeben, was niemand mehr zeigt. teile: so viele zeigt die Ansicht gerade (None: unbekannt)"""
        if not self.plaene or teile is not None and teile < AB:
            self.leeren()
            return
        self.plaene = self.plaene[-1:]
        self.teile = {b: e for b, e in self.teile.items() if b in self.plaene[0].wer}
        self._nur_gezeigte()
        if self.menge > SPEICHER:
            self.lokal, self.gleiche, self.menge = {}, {}, 0          # Tausende verschiedene Teile: beim naechsten Umsetzen neu gerechnet

    def _nur_gezeigte(self):
        """Felder hergeben, die zu keinem Teil mehr passen"""
        formen = {(e.form[0], e.form[1], tuple(a * f for a, f in zip(e.form[2:5], e.form[5:8]))) for e in self.teile.values()}
        self.lokal = {k: e for k, e in self.lokal.items() if k[:3] in formen}
        self.gleiche = {g: k for g, k in self.gleiche.items() if k in self.lokal}
        self.menge = self._bytes()
        self.grenze = max(SPEICHER, 2 * self.menge)
