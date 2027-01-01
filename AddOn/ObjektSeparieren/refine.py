# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - zweiter Blick auf die Auswahl (seams.choose, base.stand). Manches sieht ein Mensch sofort, es steht aber in keiner einzelnen
Naht: Beide Beine gehoeren auf gleicher Hoehe getrennt, zu einem Arm gibt es meist einen zweiten, ein Glied hat genau eine Naht, eine Hose wird
nicht durch den Schritt halbiert, und ein Oberkoerper mit Kopf und Armen ist noch kein fertiges Teil. Dafuer wird die Spiegelebene des Koerpers
gesucht und die Auswahl Schritt fuer Schritt verbessert. Geaendert wird nur, was klar besser ist; alles Uebrige bleibt, wie es gewaehlt wurde."""
import numpy as np

from . import seams

WORST = 1.6                   # schlechtere Naehte werden hier nicht mehr betrachtet
RAG = 3.5, 0.5                # so zerfranst (Umfang im Verhaeltnis zum Kreis, der hineinpasst) und so undeutlich: kein Teil
OTHER = 0.65                  # zusammen mindestens so viel der Oberflaeche: j ist ungefaehr das, was ohne i uebrig bleibt
ROD = 0.3                     # an einem geraden Stab ueberall gleicher Dicke zaehlt nur eine wirklich deutliche Naht
TWO = 0.45                    # zwei Naehte hintereinander am selben Glied (Kopf und Halskrause): nur, wenn beide so deutlich sind
PLANE = 0.012, 0.026          # so genau muss der gespiegelte Koerper passen (Anteil der Groesse): sicher / ungefaehr (Figur in Bewegung)
NEAR = 0.08, 0.13             # so nah liegt das Gegenstueck an der gespiegelten Stelle, bei sicherer / ungefaehrer Ebene
MID = 0.035                   # so nah an der Ebene sitzt etwas in der Mitte: Kopf, Schweif, Oberkoerper
ALIKE = 0.22                  # so verschieden gross (log) duerfen gleiche Glieder sein
TOUCH = 0.3                   # Anteil der Naht, an dem zwei Glieder direkt aneinanderstossen: halbierte Hose
GAIN = 0.15                   # so viel besser muss ein anderes Paar sein
LOOSE = 0.12                  # das fehlende Gegenstueck darf so viel undeutlicher sein als AUTO
CLEAN = 0.35                  # so deutlich muss eine zusaetzliche Naht sein
SHARP = 0.2                   # so deutlich, dass sie auch ohne Gegenstueck oder innerhalb eines anderen Teils zaehlt
PIECE = 0.2                   # und dort mindestens dieser Anteil davon: lange Zoepfe ja (gemessen 0.33), Fuehler nicht (0.12)
BRAID = 0.4, 0.3, 0.5, 0.7    # langer Zopf: so weit reicht er von seiner Naht weg (Anteil der Figur), hoechstens so schlank (Oberflaeche durch Laenge hoch zwei), Guete der Naht, Dicke (Anteil von WEAK)
EARS = 1.1                    # so weich darf der Uebergang bei einem freien Paar (Ohren) sein, wenn sonst nichts zu trennen ist
REST = 0.03                   # kleinere Stuecke bleiben beim Trennen nie uebrig (Anteil der Oberflaeche)


def suggest(sk, main, spare, r=None):
    """main, spare = alle Naehte (seams.find), r = Ergebnis von base.stand oder None -> (Naehte, ausgewaehlte) wie seams.complete"""
    parts, shown = (r[0] + spare, r[1]) if r else seams.complete(sk, main, spare)
    k = Look(sk, parts, shown)
    k.run()
    return parts, k.done()


class Look:
    def __init__(self, sk, parts, shown):
        self.sk, self.parts, self.shown, self.say = sk, parts, list(shown), []
        for p in parts:
            p.want = None
        P = self.P = [p for p in parts if any(p is s for s in shown) or p.q <= WORST and p.share >= 0.01]
        M = np.stack([p.m for p in P]).astype(np.float32) if P else np.zeros((0, sk.nn), np.float32)
        O = (M * sk.na.astype(np.float32)) @ M.T                  # gemeinsame Flaeche
        a = np.diag(O).copy()
        self.M = M > 0
        self.ins = (a[:, None] < a[None]) & (O >= 0.92 * a[:, None])      # ins[i, j]: i liegt in j
        self.off = O <= 0.08 * np.minimum(a[:, None], a[None])    # off[i, j]: ohne Ueberschneidung
        g = lambda f, t=float: np.array([f(p) for p in P], t)  # noqa: E731
        self.q, self.sh, self.ln, self.r, self.limb = g(lambda p: p.q), a / sk.tot, g(lambda p: p.length), g(lambda p: max(p.r, 1e-9)), g(lambda p: p.limb)
        self.u = self.ln / (2 * np.pi * self.r)                   # 1 = rund, mehr = flach, zerfranst oder mehrere Stellen
        self.core, self.held, self.base = g(lambda p: p.core, bool), g(lambda p: p.held, int), g(lambda p: sk.stands(p.m), bool)
        self.size = float(np.ptp(sk.P, axis=0).max())
        self.tall = sk.tall or self.size
        self.fit = (self.r >= seams.WEAK * self.tall) & (self.held == 0) & ~self.base & (self.limb >= seams.BULGE)      # laesst sich als Glied abtrennen
        self.top = next((i for i, p in enumerate(P) if p.stand), None)      # Sockel samt Beinen: bleibt, wie er ist
        if self.top is not None:
            self.fit &= ~self.ins[:, self.top] & (self.off[:, self.top] | self.ins[self.top])
        self.S = {i for i, p in enumerate(P) if p.sure}           # was von sich aus getrennt wird
        self.C, self.R, self.X = {}, {}, {}
        self.flip, self.sym = None, 0                             # Spiegelebene (Punkt, Normale); 2 = sicher, 1 = ungefaehr, 0 = keine

    # ------------------------------------------------------------------ Masse
    def rim(self, i):
        """Mitte der Naht"""
        if i not in self.C:
            s = self.sk
            e = np.flatnonzero(self.M[i][s.a] != self.M[i][s.b])
            self.C[i] = np.average((s.P[s.a[e]] + s.P[s.b[e]]) / 2, axis=0, weights=s.l[e] + 1e-12) if len(e) else s.P[self.M[i]].mean(0)
        return self.C[i]

    def loops(self, i):
        """An wie vielen Stellen haengt das Teil?"""
        if i not in self.R:
            self.R[i] = len(self.sk.rims(self.M[i])[0])
        return self.R[i]

    def far(self, i, j):
        """Unterschied zweier Glieder: Flaeche, Umfang und Dicke der Naht"""
        return abs(np.log(self.sh[i] / self.sh[j])) + abs(np.log(self.ln[i] / self.ln[j])) + 0.5 * abs(np.log(self.r[i] / self.r[j]))

    def touch(self, i, j):
        """Anteil der kuerzeren Naht, an dem i und j direkt aneinanderstossen"""
        s, a, b = self.sk, self.M[i], self.M[j]
        e = a[s.a] & b[s.b] | b[s.a] & a[s.b]
        return float(s.l[e].sum()) / 1.27 / max(min(self.ln[i], self.ln[j]), 1e-9)

    def good(self, i, S):
        """Vertraegt sich i mit allen in S?"""
        return all(self.ins[i, k] or self.ins[k, i] or self.off[i, k] for k in S if k != i)

    def whole(self, S):
        """Bleibt nirgends nur ein Fetzen uebrig?"""
        n = np.full(self.sk.nn, 0)
        for k, i in enumerate(sorted(S, key=lambda i: -self.sh[i])):
            n[self.M[i]] = k + 1
        c = np.bincount(n, weights=self.sk.na, minlength=len(S) + 1) / self.sk.tot
        return c[0] >= REST and c.min() >= 0.5 * REST

    def smooth(self, i):
        """Weit abstehendes Glied mit rundem, engem Hals ganz ohne Falte (wie Part.sure)"""
        return self.q[i] <= seams.SMOOTH and self.limb[i] >= seams.STICK and self.u[i] < 1.25

    # ------------------------------------------------------------------ Spiegelebene
    def mirror(self):
        """Spiegelebene des Koerpers: gleiche Glieder schlagen sie vor, der Rumpf ohne Glieder entscheidet"""
        s, n = self.sk, len(self.P)
        ok = [i for i in range(n) if self.q[i] <= 1.1 and self.limb[i] >= 2.5 and not self.core[i] and not self.base[i] and not self.held[i] and self.u[i] <= 2.8 and self.sh[i] >= 0.012]
        two = [(i, j) for i in ok for j in ok if i < j and self.off[i, j] and self.far(i, j) < 0.6]
        two = sorted(two, key=lambda t: self.q[t[0]] + self.q[t[1]] + 2 * self.far(*t) - np.log(self.sh[t[0]] + self.sh[t[1]]))[:40]
        rest = np.ones(s.nn, bool)
        for i in self.S:
            if not self.core[i]:
                rest &= ~self.M[i]
        X = s.P[np.flatnonzero(rest)[::max(1, int(rest.sum()) // 1200)]]
        best = None
        for i, j in two:
            v = self.rim(i) - self.rim(j)
            w = float(np.linalg.norm(v))
            if w < 0.04 * self.size or not len(X):
                continue
            v, m = v / w, (self.rim(i) + self.rim(j)) / 2
            d = s.tree.query(X - 2 * ((X - m) @ v)[:, None] * v, distance_upper_bound=0.08 * self.size)[0]
            e = float(np.minimum(d, 0.08 * self.size).mean()) / self.size
            hit = sum(min(self.sh[a], self.sh[b]) for a, b in two if np.linalg.norm(self.over(self.rim(a), (m, v)) - self.rim(b)) < 0.06 * self.size)
            e -= 0.02 * min(hit, 0.5)
            c = e + 0.02 * self.far(i, j)
            if best is None or c < best[0]:
                best = c, e, (m, v)
        if best is not None and best[1] < PLANE[1]:
            self.flip, self.sym = best[2], 2 if best[1] < PLANE[0] else 1

    @staticmethod
    def over(x, pl):
        return x - 2 * ((x - pl[0]) @ pl[1]) * pl[1]

    def gap(self, i, j):
        """Abstand (Anteil der Groesse) der Naht j von der gespiegelten Naht i"""
        return 9.0 if self.flip is None else float(np.linalg.norm(self.over(self.rim(i), self.flip) - self.rim(j))) / self.size

    def near(self, i, j):
        return self.gap(i, j) < NEAR[self.sym < 2]

    def side(self, i):
        """Lage der Naht zur Spiegelebene (Anteil der Groesse, mit Vorzeichen): 0 = mitten am Koerper"""
        return 0.0 if self.flip is None else float((self.rim(i) - self.flip[0]) @ self.flip[1]) / self.size

    def mid(self, i):
        """Sitzt i in der Mitte (Kopf, Schweif)? Die Naht liegt an der Ebene, und die Ebene geht mitten durch das Teil"""
        if abs(self.side(i)) <= MID:
            return True
        m = self.M[i]
        h = (self.sk.P[m] - self.flip[0]) @ self.flip[1] > 0
        w = float(self.sk.na[m][h].sum()) / max(float(self.sk.na[m].sum()), 1e-12)
        return abs(self.side(i)) <= 2 * MID and 0.25 < w < 0.75

    def even(self, i, j):
        """Gleiche Glieder auf gleicher Hoehe?"""
        return abs(np.log(self.sh[i] / self.sh[j])) < ALIKE and self.near(i, j)

    def form(self, i):
        """Ausdehnung in den drei Hauptrichtungen: gleich bei gleichen Anbauten, auch gedreht"""
        if i not in self.X:
            m = self.M[i]
            w, P = self.sk.na[m] + 1e-12, self.sk.P[m]
            P = P - np.average(P, axis=0, weights=w)
            self.X[i] = 0.5 * np.log(np.maximum(np.linalg.eigvalsh((P * w[:, None]).T @ P / w.sum()), 1e-12 * self.size ** 2))
        return self.X[i]

    # ------------------------------------------------------------------ Schritte
    def run(self):
        self.ragged()
        self.across()
        self.nearby()
        self.mirror()
        self.twins()
        self.nested()
        self.hidden()
        self.torso()
        self.missing()
        self.ears()
        self.clear()
        self.braids()
        self.single()
        self.left()

    def take(self, i, why, instead=()):
        instead = [k for k in instead if k in self.S and k != i]
        self.S -= set(instead)
        if i not in self.S or instead:
            self.say.append('%s: +%.3f/%.2f%s' % (why, self.sh[i], self.q[i], ''.join(' -%.3f' % self.sh[k] for k in instead)))
        self.S.add(i)

    def drop(self, i, why):
        self.S.discard(i)
        self.say.append('%s: -%.3f/%.2f' % (why, self.sh[i], self.q[i]))

    def add(self, i, why, instead=()):
        """i dazunehmen - neben der Mitte nur zusammen mit dem Gegenstueck: Eine einzelne Pfote abzuschneiden ergibt keinen Sinn"""
        S = self.S - set(instead)
        if not self.good(i, S) or not self.whole(S | {i}):
            return False
        j = None
        if self.q[i] > SHARP and self.flip is not None and not self.mid(i) and not any(self.off[i, k] and self.even(i, k) for k in S):
            c = [j for j in range(len(self.P)) if j not in S and self.fit[j] and not self.core[j] and self.off[i, j] and self.even(i, j) and self.q[j] <= self.q[i] + 0.25 and
                 (self.q[j] <= seams.AUTO or self.smooth(j)) and self.good(j, S) and self.whole(S | {i, j})]
            if not c:
                return False
            j = min(c, key=lambda j: self.q[j] + 4 * self.gap(i, j) + self.far(i, j))
        self.take(i, why, instead)
        if j is not None:
            self.take(j, why)
        return True

    def ragged(self):
        """Zerfranste, undeutliche Naht quer durch den Koerper (Haare, flaches Kreuz); gerader Stab"""
        for i in sorted(self.S):
            if i == self.top:
                continue
            if self.u[i] > RAG[0] and self.q[i] > RAG[1]:
                self.drop(i, 'zerfranst')
            elif self.core[i] and self.u[i] > 2.0 and self.q[i] > RAG[1]:      # laengs durch den Rumpf
                self.drop(i, 'Rumpf')
        if self.S and self.rod():
            for i in sorted(self.S):
                if i != self.top and self.q[i] > ROD:
                    self.drop(i, 'Stab')

    def across(self):
        """Lange Naht quer durch etwas Flaches (halber Umhang), auf der Gegenseite laeuft eine klar bessere rundherum: dann bleibt das Flache ganz"""
        for i in sorted(self.S):
            if i == self.top or self.u[i] <= RAG[0]:
                continue
            c = [j for j in range(len(self.P)) if self.off[i, j] and self.sh[i] + self.sh[j] >= OTHER and self.fit[j] and self.q[j] <= self.q[i] - 0.1 and
                 self.u[j] <= self.u[i] - 1.0 and self.good(j, self.S - {i}) and self.whole((self.S - {i}) | {j})]
            if c:
                self.take(min(c, key=lambda j: self.q[j]), 'Gegenseite', [i])

    def rod(self):
        """Ist die ganze Figur ein gerader Stab, ueberall fast gleich dick?"""
        s = self.sk
        X = s.P - np.average(s.P, axis=0, weights=s.na)
        w, v = np.linalg.eigh((X * s.na[:, None]).T @ X)
        t = X @ v[:, 2]
        if w[2] < 9.0 * w[1]:
            return False
        k = np.minimum(((t - t.min()) / max(float(np.ptp(t)), 1e-9) * 24).astype(int), 23)
        d = np.sqrt(np.maximum((X ** 2).sum(1) - t ** 2, 0))
        a = np.array([np.quantile(d[k == j], 0.9) if (k == j).any() else 0.0 for j in range(24)])[1:-1]
        return float(a.min()) > 0.7 * float(a.max())

    def nearby(self):
        """Eine undeutliche, zerfranste Naht, kurz davor aber eine klar bessere am selben Glied"""
        for i in sorted(self.S):
            if i == self.top or self.q[i] <= 0.6 or self.u[i] <= 2.2:
                continue
            c = [j for j in range(len(self.P)) if self.ins[j, i] and self.fit[j] and self.sh[j] >= 0.6 * self.sh[i] and self.q[j] <= self.q[i] - 0.15 and
                 self.u[j] <= self.u[i] - 0.4 and self.good(j, self.S - {i})]
            if c:
                self.take(min(c, key=lambda j: self.q[j]), 'besser daneben', [i])

    def same(self, i, j):
        """Zwei Naehte am selben Glied, weiter aussen und weiter innen?"""
        return self.ins[j, i] and self.sh[j] >= 0.35 * self.sh[i] or self.ins[i, j] and self.sh[i] >= 0.35 * self.sh[j]

    def chain(self, i, S):
        """Alle Naehte am Glied i, die sich mit den uebrigen in S vertragen"""
        out = [i]
        for j in range(len(self.P)):
            if j != i and self.fit[j] and not self.core[j] and self.q[j] <= 1.0 and self.u[j] <= 2.6 and self.limb[j] >= 3.0 and self.same(i, j) and \
                    all(self.off[j, k] or self.ins[j, k] or self.ins[k, j] for k in S if not self.same(i, k)):
                out.append(j)
        return out

    def cost(self, i, j):
        """Wie gut ist dieses Paar? Deutlich, rund, gleich gross, gleich hoch, das ganze Glied - und nicht im Schritt zusammenstossend"""
        return self.q[i] + self.q[j] + 0.3 * (max(0, self.u[i] - 1.2) + max(0, self.u[j] - 1.2)) + 0.5 * self.far(i, j) + 3.0 * min(self.gap(i, j), 0.3) + \
            2.0 * self.touch(i, j) - np.log(self.sh[i] * self.sh[j])

    def twins(self):
        """Gleiche Glieder links und rechts auf gleicher Hoehe trennen"""
        if self.flip is None:
            return
        for _ in range(6):
            best = None
            L = [i for i in self.S if i != self.top and not self.core[i] and self.limb[i] >= 2.0 and not self.held[i]]
            for i in L:
                for j in L:
                    if i >= j or not self.off[i, j] or self.side(i) * self.side(j) >= 0 or self.gap(i, j) > 0.35 or self.even(i, j) and self.touch(i, j) <= TOUCH:
                        continue
                    if any(self.off[i, k] and self.even(i, k) or self.off[j, k] and self.even(j, k) for k in L if k not in (i, j) and not self.same(i, k) and not self.same(j, k)):
                        continue                                  # hat sein Gegenstueck schon
                    two = [(a, b) for a in self.chain(i, self.S - {i, j}) for b in self.chain(j, self.S - {i, j}) if self.off[a, b] and self.even(a, b) and self.far(a, b) < 0.7]
                    two = [t for t in two if self.sym > 1 or max(self.q[t[0]], self.q[t[1]]) <= 0.6]
                    if not two:
                        continue
                    now = self.cost(i, j)
                    a, b = min(two, key=lambda t: self.cost(*t))
                    c = self.cost(a, b)
                    if c < now - GAIN and (best is None or c - now < best[0]):
                        best = c - now, i, j, a, b
            if best is None:
                return
            _g, i, j, a, b = best
            gone = [k for k in self.S if k not in (a, b, self.top) and (k in (i, j) or not self.good(k, {a, b}) or any(
                self.same(x, k) and not (self.core[k] and self.ins[y, k]) for x, y in ((a, b), (b, a))))]
            self.take(a, 'Paar', gone)
            self.take(b, 'Paar')

    def nested(self):
        """Ein Glied, eine Naht: von zwei Naehten hintereinander bleibt die bessere, ausser beide sind deutlich"""
        for i in sorted(self.S, key=lambda i: self.sh[i]):
            up = [j for j in self.S if self.ins[i, j] and j != self.top and not self.core[j]]
            if i not in self.S or not up:
                continue
            j = min(up, key=lambda j: self.sh[j])
            own = [k for k in self.S if self.ins[k, j] and self.off[k, i]]
            if own or max(self.q[i], self.q[j]) <= TWO or self.q[i] <= seams.OWN:
                continue
            outer = self.q[j] <= self.q[i] + seams.SLACK + 0.25 * self.q[i] and self.u[j] <= self.u[i] + 0.5
            self.drop(i if outer else j, 'doppelt')

    def hidden(self):
        """Ein Glied, das nur unter einer undeutlichen Naht liegt, die selbst gar nicht getrennt wird (Kopf unter dem halben Umhang)"""
        for i in sorted((i for i, p in enumerate(self.P) if p.level > 1), key=lambda i: -self.sh[i]):
            if i in self.S or not self.fit[i] or self.core[i] or self.sh[i] < seams.SMALL or self.limb[i] < seams.LIMB or self.u[i] > 2.2 or self.loops(i) > 1:
                continue
            if not (self.q[i] <= (seams.AUTO if self.sym else 0.5) or self.smooth(i)):
                continue
            up = [j for j, p in enumerate(self.P) if p.level and self.ins[i, j]]
            if not up or any(j in self.S for j in up) or any(self.ins[k, i] and k != self.top for k in self.S):
                continue
            if all(self.core[j] or self.held[j] or self.limb[j] < seams.LIMB or self.sh[i] >= 0.6 * self.sh[j] for j in up):
                self.add(i, 'verdeckt')

    def torso(self):
        """Oberkoerper mit Kopf und Armen: auch die Glieder darin sind eigene Teile"""
        for j in sorted(self.S, key=lambda j: -self.sh[j]):
            if j == self.top:
                continue
            c = [k for k in self.S if self.ins[k, j]]
            new = []
            for i in sorted((i for i, p in enumerate(self.P) if p.level > 1 and self.ins[i, j]), key=lambda i: -self.sh[i]):
                if i not in self.S and self.fit[i] and (self.q[i] <= 0.75 or self.smooth(i)) and self.sh[i] >= seams.SMALL and self.limb[i] >= seams.LIMB and self.u[i] <= 1.8 and \
                        all(self.off[i, k] for k in c) and self.good(i, self.S) and self.loops(i) == 1:
                    c.append(i)
                    new.append(i)
            if new and len(c) >= 3 and sum(self.sh[i] for i in c) >= 0.4 * self.sh[j] and self.whole(self.S | set(c)):
                for i in new:
                    self.take(i, 'Oberkoerper')

    def missing(self):
        """Zu einem Glied neben der Mitte fehlt das Gegenstueck"""
        if self.flip is None:
            return
        for i in sorted(self.S, key=lambda i: self.q[i]):
            if i == self.top or self.core[i] or abs(self.side(i)) < 0.03 or any(self.near(i, j) and abs(np.log(self.sh[i] / self.sh[j])) < 0.45 for j in self.S if self.off[i, j]):
                continue
            c = [j for j in range(len(self.P)) if self.fit[j] and not self.core[j] and j not in self.S and all(self.off[j, k] for k in self.S) and self.near(i, j) and
                 self.q[j] <= seams.AUTO + LOOSE and self.u[j] <= 2.0 and self.limb[j] >= 3.5 and min(self.ln[i], self.ln[j]) > 0.55 * max(self.ln[i], self.ln[j]) and
                 self.sh[j] >= 0.5 * seams.SMALL]
            if c:
                j = min(c, key=lambda j: self.q[j] + 4.0 * self.gap(i, j) + 0.3 * self.far(i, j))
                if self.whole(self.S | {j}):
                    self.take(j, 'Gegenstueck')

    def ears(self):
        """Kaum etwas gefunden: auch zwei gleiche, runde Glieder mit weichem Uebergang, die frei nach oben oder zur Seite stehen (Ohren, Hoerner). Was auf
        dem Boden steht, bleibt dran: Solche Beine gehen ohne Kante in den Koerper ueber"""
        if self.sym < 2 or len(self.S) > 1:
            return
        L = [i for i, p in enumerate(self.P) if p.level == 1 and i not in self.S and self.fit[i] and self.q[i] <= EARS and self.u[i] <= 1.15 and self.limb[i] >= 2.9 and
             self.sk.floor(p.m) < 0.02 and self.good(i, self.S)]
        two = [(i, j) for i in L for j in L if i < j and self.off[i, j] and self.even(i, j) and self.whole(self.S | {i, j})]
        if two:
            for i in min(two, key=lambda t: self.q[t[0]] + self.q[t[1]] + self.far(*t)):
                self.take(i, 'Ohren')

    def clear(self):
        """Deutliche, runde Naht, die bisher keine Rolle spielte (Kopf mit Haaren ueber duennem Hals, Gewand am Guertel, Zoepfe am Kopf)"""
        for i in sorted(range(len(self.P)), key=lambda i: self.q[i]):
            if self.q[i] > CLEAN:
                break
            if i in self.S or self.held[i] or self.base[i] or self.u[i] > 2.2 or self.limb[i] < seams.LIMB or self.sh[i] < seams.SMALL or self.r[i] < 0.9 * seams.WEAK * self.tall:
                continue
            if self.top is not None and not self.off[i, self.top]:
                continue
            up = min((k for k in self.S if self.ins[i, k]), key=lambda k: self.sh[k], default=None)
            if up is None and self.u[i] > 1.7 or up is not None and (self.q[i] > SHARP or self.limb[i] < seams.STICK or not self.core[up] or not PIECE * self.sh[up] < self.sh[i] <= 0.6 * self.sh[up]):
                continue
            inner = [k for k in self.S if self.ins[k, i]]
            if sum(self.sh[k] for k in inner) > 0.35 * self.sh[i]:
                continue
            weak = [k for k in inner if self.q[k] > self.q[i] + 0.3]
            if any(self.touch(i, k) > TOUCH for k in self.S if self.off[i, k]) or self.loops(i) > 1:
                continue
            self.add(i, 'deutlich' if up is None else 'Anhang', weak)

    def braids(self):
        """Zwei gleich lange, duenne Anhaenge (Zoepfe) werden beide eigene Teile, auch wenn nur einer davon mit dem Kopf gefunden wurde: Am Koerper hingen
        sie sonst frei herunter und braechen beim Drucken ab"""
        L, far = [], {}
        for i, p in enumerate(self.P):
            if i in self.S or self.core[i] or self.base[i] or self.held[i] > 1 or self.q[i] > BRAID[2] or self.limb[i] < seams.STICK or self.r[i] < BRAID[3] * seams.WEAK * self.tall:
                continue
            far[i] = float(np.linalg.norm(self.sk.P[p.m] - self.rim(i), axis=1).max())
            if far[i] >= BRAID[0] * self.tall and self.sh[i] * self.sk.tot <= BRAID[1] * far[i] ** 2 and self.good(i, self.S) and not any(self.ins[k, i] for k in self.S):
                L.append(i)
        two = [(i, j) for i in L for j in L if i < j and self.off[i, j] and abs(np.log(self.sh[i] / self.sh[j])) < ALIKE and abs(np.log(far[i] / far[j])) < ALIKE and
               any(all(self.off[x, k] for k in self.S) for x in (i, j)) and self.whole(self.S | {i, j})]
        if two:
            two = min(two, key=lambda t: sum(self.q[i] - np.log(self.sh[i]) for i in t))      # lieber den ganzen Zopf
            for i in two:
                self.take(i, 'Zopf')
            for h in sorted(self.S - set(two), key=lambda h: self.sh[h]):      # der Kopf samt Haarknoten, aus dem sie kommen: sonst bleibt der am Hals stehen
                c = [k for k in range(len(self.P)) if k not in self.S and self.ins[h, k] and any(self.ins[i, k] for i in two) and not self.core[k] and not self.base[k] and
                     self.q[k] <= self.q[h] and self.sh[k] <= 1.1 * (self.sh[h] + sum(self.sh[i] for i in two if self.ins[i, k])) and self.good(k, self.S - {h})]
                if c and all(self.off[h, i] for i in two):
                    self.take(min(c, key=lambda k: self.q[k]), 'Kopf mit Zopf', [h])
                    break

    def single(self):
        """Mehrere gleiche Anbauten, aber nur an einem gibt es eine brauchbare Naht (Wasserspeier an der Lampe): dann bleibt auch der dran"""
        for i in sorted(self.S):
            if i == self.top or self.core[i] or self.q[i] <= CLEAN:
                continue
            like, bad = [], 0
            for j in range(len(self.P)):
                if self.off[i, j] and abs(np.log(self.sh[i] / self.sh[j])) < 0.15 and np.abs(self.form(i) - self.form(j)).max() < 0.12 and all(self.off[j, k] for k in like):
                    like.append(j)
                    bad += j not in self.S and self.r[j] < 0.5 * self.r[i] and self.r[j] < seams.WEAK * self.tall
            if bad >= 2 and not self.S & set(like):
                self.drop(i, 'einzeln')

    def left(self):
        """Bleibt nach dem Trennen nichts mehr uebrig, war eins davon nur die andere Seite der uebrigen Naehte: Das ist der Koerper"""
        while len(self.S) > 1:
            n = np.zeros(self.sk.nn, bool)
            for i in self.S:
                n |= self.M[i]
            if float(self.sk.na[~n].sum()) >= 0.5 * REST * self.sk.tot:
                return
            out = [i for i in self.S if not any(self.ins[i, k] for k in self.S) and i != self.top]
            if not out:
                return
            self.drop(max(out, key=lambda i: (self.core[i], self.sh[i])), 'Rest')

    # ------------------------------------------------------------------ Ergebnis
    def done(self):
        """Stufen und Nummern setzen -> ausgewaehlte Naehte, Stufe 1 zuerst"""
        S = {id(self.P[i]) for i in self.S}
        keep = [p for p in self.shown if id(p) not in S]
        for i in self.S:
            p = self.P[i]
            if p.level != 1 or not p.sure:
                p.want = True
            p.level, p.spare = 1, False
        at = {id(p): k for k, p in enumerate(self.P)}
        for p in list(keep):
            if not self.good(at[id(p)], self.S):                  # kreuzt eine neue Naht: steht nicht mehr zur Wahl
                keep.remove(p)
                p.level = p.nr = 0
            elif p.sure:                                          # getrennt wird jetzt eine andere Naht
                p.want = False
        out = sorted([self.P[i] for i in self.S] + keep, key=lambda p: (not p.stand, p.level, p.q))
        for k, p in enumerate(out):
            p.nr = k + 1
        return out
