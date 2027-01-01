# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Teile fuer den Druck drehen: Verbindungsstelle zur Platte, moeglichst wenig Stuetzen, NIE eine im Gesicht, und wo Stuetzen
noetig sind, dort, wo man sie nach dem Zusammenstecken nicht mehr sieht. Gerechnet wird mit Stichproben der Oberflaeche: viele Richtungen grob (Flaeche mal
Hoehe), die besten genau (in senkrechten Saeulen bis zur naechsten Flaeche darunter - Platte oder Teil selbst). Dazu als Wuerfel: Duenne Spitzen wachsen
zuletzt - haengen sie nach unten, tragen sie beim Drucken lange alles allein und brechen ab."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from hc import bigmesh

STEEP, FLAT = np.cos(np.radians(52)), np.cos(np.radians(38))      # Unterseiten: ab 38 Grad zur Platte volle Stuetze, ab 52 Grad keine (um 45 Grad)
TOUCH = 0.35                                                      # so nah an der Platte liegt es auf (mm)
SEEN, HIDDEN = 25.0, 1.0                                          # 1 mm² Stuetze an sichtbarer / verdeckter Flaeche zaehlt wie so viele mm³ Stuetze
TILT = 45.0                                                       # so weit darf die Verbindungsstelle hoechstens von der Platte weg geneigt sein (Grad): sie zeigt immer zur Platte, dort sieht man die Stuetzen spaeter nicht
LEAN = 180.0, 8.0, 0.5, 1.0, 0.5                                       # weiter geneigt darf sie nur sein (bis hierhin), wenn sonst mehr als so viele mm² Gesicht gestuetzt werden und hoechstens dieser Anteil davon bleibt, oder wenn sonst etwas Duennes so sicher abbricht (ab 1 wird gewarnt); so viel zaehlt dann die Hoehe
PRICK = 0.3, 0.6, 0.85, 0.6                                       # zeigen so viele duenne Spitzen nach unten, darf sie auch dann weiter geneigt sein: wenn es hoechstens noch dieser Anteil ist und die Lage im Ganzen so viel besser; ohne solche Spitzen nur, wenn sie im Ganzen sogar so viel besser ist
GRIM = 30.0, 2.0, 0.8                                             # etwas Duennes, das abbricht, wiegt so viel wie so viele mm² Stuetze im Gesicht; so viele stoeren noch nicht; ist die Lage auch sonst nicht schlechter, reicht es, wenn hoechstens dieser Anteil bleibt
TREE = 15.0, 0.25                                                 # Baumstuetzen: ueber dieser Hoehe (mm) kostet jeder weitere mm nur noch diesen Anteil

FACE = 4000.0                                                     # dasselbe im Gesicht: praktisch verboten (goldene Regel: nie eine Stuetze ins Gesicht)
TIP = 6.0                                                         # eine Spitze (Haar, Kralle, im Gesicht Nase oder Zahn), die nach unten zeigt und in der Luft beginnt, zaehlt wie so viele mm² Ueberhang dort
FLATTEN = 5.0, 2.0                                                # Nase auf der Platte oder knapp darueber (bis so viele mm): sie wird platt oder rau, das laesst sich nicht abschleifen
STING = 4.5, 3.0, 5.0, 12.0, 40.0, 1.0                            # was duenn absteht: duenner als so (mm), mindestens so weit, das letzte Stueck gibt die Richtung an, laenger zaehlt nicht mehr, ab so viel zusammen zaehlt es ganz: alles nach unten ist dann so schlimm wie so viele mittelmaessige Lagen
SMALL = 1.0, 4.0, 0.1                                             # Ueberhaenge bis zu dieser Flaeche (mm²) brauchen keine Stuetze, ab dieser voll; so viel zaehlen die kleinen trotzdem
GROUND = 120.0                                                    # 1 mm² sichtbare runde Flaeche direkt auf der Platte: sie wird platt und sieht anders aus als der Rest
OWN = 0.15                                                        # eigene ebene Standflaeche (Grundplatte): mindestens dieser Anteil des Grundrisses
PLATE = 0.04, 0.55                                                # Sockel: ebene eigene Flaeche ab diesem Anteil der ganzen Oberflaeche, und so dicht gefuellt (vier Pfoten sind kein Sockel)
MUG = 0.38                                                        # Schnauze: hoechstens dieser Anteil des Kopfteils ist Gesicht
THIN = 0.27                                                       # flacher als so (Dicke zur Breite): ein einzelner Fluegel, keine Figur
HORN = 3.3, 0.55, 1.7                                             # sitzt auf dem Kopf: so viel Mal kleiner als er, schmaler als so (zur Laenge), so viel Mal duenner
SKIN = 15.0, 6.0, 4.0, 2.2, 34.0                                   # Hautfarbe (Lab, L halbiert): mindestens so hell, so viel Rot, so viel Gelb, hoechstens so viel Mal mehr Gelb als Rot (Holz, Knochen, Gold), nicht bunter als so
STRAND = 0.4, 0.07, 0.1                                             # Haarstraehne vor dem Gesicht: von vorn nach hinten hoechstens so dick, dahinter mindestens so viel Luft (Anteil am Halbmesser des Gesichts); so viel zaehlt sie noch als Gesicht
LIFT = 0.15, 0.35                                                  # haengt etwas weit unter die Verbindungsstelle (Zopf am Kopf), kommt sie nicht zur Platte: ab dieser Hoehe (Anteil des Teils) bringt es nichts mehr, dass sie nach unten zeigt, und nach noch einmal so viel gar nichts
DROOP = 0.45                                                       # haengender Kopf: so viel vom Hals bis zur Nase ist Gesicht
NAPE = 3.5                                                        # so stark muss sich ein Kopf am Oberkoerper absetzen (Oberflaeche zur Naht), sonst ist es ein Haarbueschel
SLIM = 4.0                                                        # hoechstens so viel Mal hoeher als unten breit: sonst wackelt das Teil beim Drucken und bricht (Dino auf der Schwanzspitze)
SLANT = 0.7                                                       # ganz schraeg zaehlt um so viel schlechter als gerade auf der Verbindungsstelle
NEEDLE = 0.5, 6.0                                                  # steht es nur auf einer Spitze: das zaehlt, als zeigte so viel von allem Duennen nach unten; ab so viel Auflage (mm2) nicht mehr
BREAK = 8.0, 8.0, 9.0                                            # duenne Stelle, die beim Drucken allein traegt (bigmesh.Towers): bis zu dieser Gefahr haelt sie, mit so viel mehr zaehlt sie wie eine mittelmaessige Lage, hoechstens das Neunfache. Gemessen: 4 gelungen, 50 zweimal abgebrochen
WARN = 16.0                                                       # ab hier wird gewarnt; so eine Lage zaehlt doppelt (BREAK)
CURL = 250.0, 0.1                                                 # haengt an so einer Stelle nur wenig (Haarlocke), fehlt nachher nur das: ab so viel (mm³) zaehlt sie ganz, sonst weniger, mindestens so viel
CUBES = 60000, 400000, 0.35                                       # Wuerfel je Teil: grob fuer die Spitzen, fein fuer duenne Stellen, die allein tragen; kleinster Wuerfel (mm)


def sphere(n):
    """n gleichmaessig verteilte Richtungen"""
    i = np.arange(n) + 0.5
    z, a = 1 - 2 * i / n, np.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], 1)


def turn(d):
    """Kleinste Drehung, nach der die Richtung d zur Platte (nach unten) zeigt -> 3x3"""
    d = np.asarray(d, float) / np.linalg.norm(d)
    if d[2] > 1 - 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(d, [0.0, 0.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 - d[2])


class Cloud:
    """Stichprobe der Oberflaeche eines Teils in echter Groesse. hid: Dreieck liegt nach dem Zusammenstecken innen"""
    def __init__(self, T, hid, faces=(), n=60000):
        T = np.asarray(T, float)
        c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        a = np.linalg.norm(c, axis=1)
        s = np.cumsum(a)
        rng = np.random.default_rng(7)
        k = np.minimum(np.searchsorted(s, (np.arange(n) + rng.random(n)) / n * s[-1]), len(T) - 1)
        u, v = np.sqrt(rng.random(n)), rng.random(n)
        Q = T[k]
        self.P = Q[:, 0] * (1 - u)[:, None] + Q[:, 1] * (u * (1 - v))[:, None] + Q[:, 2] * (u * v)[:, None]
        self.N = c[k] / np.maximum(a[k], 1e-30)[:, None]
        self.hid = np.asarray(hid, bool)[k]
        self.a = 0.5 * s[-1] / n                                  # Flaeche je Stichprobe
        self.X, self.faces = hull(T.reshape(-1, 3))
        self.way, self.long = np.zeros((0, 3)), np.zeros(0)
        self.face = np.where(self.hid, 0.0, worth(self.P, self.N, faces))
        self.zone = in_face(self.P, self.N, faces) & ~self.hid
        self.pay = np.where(self.hid, HIDDEN, SEEN * self._detail() + FACE * self.face)      # so viel zaehlt 1 mm² Stuetze an dieser Stelle
        d, q = cKDTree(self.P).query(self.P, k=min(26, len(self.P)))
        self.pair = np.repeat(np.arange(len(q)), 6), q[:, 1:7].ravel()      # Nachbarn: so haengen Ueberhaenge zusammen
        t = ~self.hid & (np.linalg.norm(self.P - self.P[q].mean(1), axis=1) > 0.3 * d[:, -1])
        self.tip, self.ring = np.flatnonzero(t), q[t, 1:]         # Spitzen und ihre Nachbarn: liegt eine tiefer als alle, faengt sie in der Luft an
        n = self.N[self.hid]                                      # so viel Verbindungsflaeche zeigt hoechstens in eine Richtung
        self.open = max(1e-9, float(max((np.maximum(n @ d, 0).sum() for d in sphere(200)), default=0))) if len(n) else 1.0
        self.cell = max(0.25, float(np.sqrt(6.0 * self.a)))       # Saeulen: etwa sechs Stichproben je Flaeche
        self._props = None

    def _detail(self, n=12000, k=14):
        """Feine Formen (Gesicht, Finger, Schuppen) sind schwer zu saeubern, glatte Flaechen leicht: 0,7 (glatt) bis 2,2"""
        i = np.arange(0, len(self.P), max(1, len(self.P) // n))
        t = cKDTree(self.P[i])
        _d, q = t.query(self.P[i], k=k)
        v = 1 - np.linalg.norm(self.N[i][q].mean(1), axis=1)      # 0: alle Nachbarn schauen gleich
        v = v[q].mean(1)
        return 0.7 + 1.5 * np.clip(v / 0.25, 0, 1)[t.query(self.P, k=1)[1]]

    def rough(self, D, n=9000):
        """Grobe Kosten je Richtung nach unten D (k, 3)"""
        out, i = np.empty(len(D)), np.arange(0, len(self.P), max(1, len(self.P) // n))
        face = self.face[i].astype('f4')[:, None] if self.face.any() else None
        show = ~self.hid[i][:, None]
        P, N, pay, X, D = self.P[i].astype('f4'), self.N[i].astype('f4'), self.pay[i].astype('f4')[:, None], self.X.astype('f4'), D.astype('f4')
        for i in range(0, len(D), 100):
            d = D[i:i + 100].T
            down = N @ d
            z = (X @ d).max(0) - P @ d
            w = np.clip((down - STEEP) / (FLAT - STEEP), 0, 1) * down * (z > TOUCH)
            k = w * (0.7 * tree(z) + pay)
            k += show * (z <= TOUCH) * (down > 0.5) * GROUND
            if face is not None:                                  # auch nicht mit dem Gesicht auf der Platte liegen
                k += face * (z <= TOUCH) * np.maximum(down, 0) * FACE * FLATTEN[0]
            out[i:i + 100] = k.sum(0) * self.a * len(self.P) / len(P)
        return out

    def props(self):
        """Rechenkern fuer die Stuetzen; nach einer Aenderung am Gesicht neu"""
        if self._props is None:
            self._props = bigmesh.Supports(self.P, self.N, self.hid, self.pay, self.face, self.zone, self.pair, self.tip, self.ring, self.X, self.a, self.cell,
                                           [STEEP, FLAT, TOUCH, *TREE, *FLATTEN, *SMALL, TIP])
        return self._props

    def rate(self, D):
        """Stuetzen fuer die Richtungen nach unten D (k, 3) -> dict von Feldern (k): volume mm³, seen mm² (sichtbar), hidden mm², touch mm² (Auflage), height
        mm, area mm² (Grundriss), own (Anteil eigene ebene Standflaeche), flat mm² (wird auf der Platte platt), hang mm² (Stuetze im Gesicht), face
        (dasselbe gewichtet), tips (Spitzen, die in der Luft beginnen), stand mm (bis es kippt), sting (Duennes, das nach unten zeigt), slim, cost"""
        D = np.atleast_2d(np.asarray(D, float))
        D = D / np.linalg.norm(D, axis=1, keepdims=True)
        r = dict(zip(bigmesh.Supports.KEYS, self.props().of(D).T))
        rest, joint = r['touch'] - r['flat'], r.pop('joint') > 0      # liegt auf der Verbindungsstelle oder der eigenen Standflaeche auf
        r['sting'] = self.sting(D) + np.where(joint, 0.0, NEEDLE[0] * np.maximum(1.0 - r['touch'] / NEEDLE[1], 0.0))      # steht es selbst nur auf einer Spitze, bricht sie gleich am Anfang ab
        c = r.pop('tree') + r.pop('pay') + 0.5 * FACE * r['face'] + TIP * SEEN * r['tips'] + GROUND * r['flat']
        c = c + 4.0 * r['height'] + 2.0 * np.maximum(400.0 - rest, 0.0)      # sonst gleich gut: lieber flach und mit breitem Fuss
        c = c * (1.0 + np.clip(0.12 - r['stand'] / np.maximum(r['height'], 1e-6), 0, 0.12) / 0.12)
        r['cost'] = c * (1.25 - 0.25 * np.minimum(rest / (0.12 * r['area']), 1.0))      # steht es selbst auf der Platte, haelt es besser
        r['own'] = r['own'] / r['area']
        return r

    def exact(self, d):
        """Dasselbe fuer eine Richtung, dazu plate mm² (eigener Sockel)"""
        r = {k: float(v[0]) for k, v in self.rate(d).items()}
        r['plate'] = self.plate(np.asarray(d, float) / np.linalg.norm(d))
        return r

    def spikes(self, s, faces=()):
        """Spitzen merken, die nachher noch zu sehen sind (Zapfen nicht), und lange Straehnen vor dem Gesicht: die sind kein Gesicht. s: der Stack des Teils"""
        P, v, g = s.ends()
        for c, f, r, *_x in faces if self.zone.any() else ():
            i = np.flatnonzero((self.face > 0) & (((self.P - c) ** 2).sum(1) < r * r))
            i = i[s.strand(self.P[i], self.N[i], f, r)]
            self.pay[i] -= FACE * (1 - STRAND[2]) * self.face[i]
            self.face[i] *= STRAND[2]
            self.zone[i] = False
            self._props = None
        if len(P):
            k = ~self.hid[cKDTree(self.P).query(P)[1]]
            self.way, self.long = v[k], np.minimum(g[k], STING[3])

    def sting(self, D):
        """Wie viel von allem, was duenn absteht, zeigt in den Richtungen D nach unten? 0 = nichts, 1 = alles. Nach oben gerichtet wachsen Spitzen zuletzt und brechen nicht ab"""
        D = np.asarray(D, float)
        if not len(self.long):
            return np.zeros(D.shape[:-1])
        return self.long @ np.maximum(self.way @ D.T, 0) / max(self.long.sum(), STING[4])

    def plate(self, d):
        """Eigene ebene Standflaeche (Sockel) in Richtung d, auf der das Teil von selbst steht -> mm², sonst 0"""
        from scipy.spatial import ConvexHull, QhullError
        m = ((self.X @ d).max() - self.P @ d < TOUCH) & (self.N @ d > 0.998) & ~self.hid
        A = self.a * float(m.sum())
        if m.sum() < 8 or A < PLATE[0] * self.a * len(self.P):
            return 0.0
        Q = (self.P @ turn(d).T)[:, :2]
        try:
            h = ConvexHull(Q[m])
        except QhullError:
            return 0.0
        return A if A > PLATE[1] * h.volume and (h.equations @ np.r_[Q.mean(0), 1.0]).max() < 0 else 0.0


class Stack:
    """Das Teil als Wuerfel: Welche duennen Stellen tragen beim Drucken alles darueber allein?"""
    def __init__(self, T, cells):
        from . import voxel
        V = np.asarray(T, float).reshape(-1, 3)
        F = np.arange(len(V)).reshape(-1, 3)
        h = max((abs(voxel.volume(V, F)) / cells) ** (1 / 3.0), CUBES[2], float(np.prod(np.ptp(V, axis=0) + 1.0) / 3e7) ** (1 / 3.0))
        W, self.o = voxel.fill(V, F, h)
        self.h, self.G = h, W > 0
        self.t = bigmesh.Towers(self.G, h)

    def ends(self):
        """Spitzen von allem, was duenn absteht (Hoerner, Krallen, Ohren, Federn, Haare) -> (Orte (n, 3) in mm, Richtungen nach aussen (n, 3), Laengen mm)"""
        from scipy import ndimage as ndi
        G = np.pad(self.G, 1)
        e = ndi.distance_transform_edt(G)
        r = min(0.5 * STING[0] / self.h, 0.6 * float(e.max()))    # alles Dickere ist Koerper
        far = ndi.distance_transform_edt(ndi.distance_transform_edt(e <= r) > r) * G * self.h      # so weit steht es ueber den Koerper hinaus
        n = 2 * int(np.ceil(0.5 * STING[1] / self.h)) + 1
        I = np.argwhere((far >= STING[1]) & (far == ndi.maximum_filter(far, n)))
        if not len(I):
            return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
        g = far[tuple(I.T)]
        k = np.argsort(-g)[:3000]
        I, g, k, S = I[k], g[k], int(np.ceil(STING[2] / self.h)), np.argwhere(far > 0)
        t = cKDTree(S)
        v = np.array([p - S[q].mean(0) for p, q in zip(I, t.query_ball_point(I, k))])      # so waechst das letzte Stueck
        return (I - 0.5) * self.h + self.o, v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9), g

    def strand(self, P, N, f, r):
        """Liegen die Oberflaechenpunkte P (Normalen N) auf etwas Duennem, das frei vor dem Gesicht haengt? f: Blickrichtung, r: Halbmesser. Gemessen
        nach hinten und quer hindurch: eine Wange ist nur nach hinten duenn"""
        n = int(np.ceil((STRAND[0] + STRAND[1]) * r / (0.5 * self.h)))
        t, k, P = np.arange(n + 1) * 0.5 * self.h, np.arange(n + 1), P - 0.6 * self.h * N
        out = np.ones(len(P), bool)
        for v in (np.broadcast_to(np.asarray(f, float), P.shape), N):
            I = np.rint((P[:, None] - t[:, None] * v[:, None] - self.o) / self.h).astype(np.int32)
            G = self.G[tuple(np.clip(I, 0, np.array(self.G.shape) - 1).transpose(2, 0, 1))]
            a = np.where(G.any(1), G.argmax(1), n + 1)            # der Punkt selbst kann gerade noch in der Luft liegen
            air = ~G & (k > a[:, None])
            b = np.where(air.any(1), air.argmax(1), n + 1)        # hier hoert das Duenne auf
            gap = np.where(G & (k > b[:, None]), k, n + 1).min(1) - b
            out &= (t[np.minimum(b, n)] <= STRAND[0] * r) & (b <= n) & (gap * 0.5 * self.h >= STRAND[1] * r)
        return out

    def load(self, D):
        """Richtungen nach unten D (k, 3) -> (Aufschlag je Richtung, 1 = so schlimm wie eine mittelmaessige Lage; duenne Stellen je Richtung)"""
        q = self.t.of(D, above=BREAK[0])
        i, f = q[:, 0].astype(int), np.minimum(((q[:, 1] - BREAK[0]) / BREAK[1]) ** 2, BREAK[2])
        f *= np.clip(q[:, 11] / CURL[0], CURL[1], 1.0)
        top = np.zeros(len(D))
        np.maximum.at(top, i, f)
        return top + 0.25 * np.minimum(np.bincount(i, f, len(D)) - top, top), [[dict(danger=float(r[1]), height=float(r[3]), thick=float(r[4]), up=float(r[5]), at=r[6:9] * self.h + self.o, free=bool(r[9])) for r in q[i == k][:4]] for k in range(len(D))]


def shown(c, D):
    """Koerper: Aufschlag je Richtung, wenn die Verbindungsstellen (Loecher) nicht zur Platte zeigen - dort duerfen die Stuetzen hin"""
    n = c.N[c.hid]
    n = n[::max(1, len(n) // 4000)]
    return 1.0 + SLANT * (1.0 - np.minimum(np.maximum(n @ D.T, 0).sum(0) * (float(c.hid.sum()) / len(n)) / c.open, 1.0)) if len(n) else np.ones(len(D))


def weak(s):
    """Aufschlag fuer eine zu schlanke Lage"""
    return 1.0 + 2.0 * np.clip(s / SLIM - 1.0, 0.0, 6.0)


def tree(h):
    """So viel zaehlt eine Stuetze der Hoehe h"""
    return np.minimum(h, TREE[0]) + TREE[1] * np.maximum(h - TREE[0], 0)


def hull(X):
    """Konvexe Huelle -> (Ecken, Normalen der groessten ebenen Flaechen) - darauf kann das Teil liegen"""
    from scipy.spatial import ConvexHull, QhullError
    X = X.astype('f4')
    for n in (60, 400):                                           # erst grob: was tief im Inneren liegt, faellt weg
        if len(X) > 3000:
            D = sphere(n).astype('f4').T
            k = np.unique((X[::max(1, len(X) // 40000)] @ D).argmax(0)) * max(1, len(X) // 40000)
            try:
                e = ConvexHull(X[k]).equations.astype('f4')
            except QhullError:
                break
            m = np.zeros(len(X), bool)
            m[k] = True
            for i in range(0, len(X), 100000):
                m[i:i + 100000] |= (X[i:i + 100000] @ e[:, :3].T + e[:, 3]).max(1) > -1e-4 * float(np.ptp(X[k], axis=0).max())
            X = X[m]
    X = np.unique(X, axis=0).astype(float)
    try:
        h = ConvexHull(X)
    except QhullError:
        return X, np.zeros((0, 3))
    n, a = h.equations[:, :3], h.points[h.simplices]
    a = 0.5 * np.linalg.norm(np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]), axis=1)
    out, left = [], np.ones(len(n), bool)
    for i in np.argsort(-a)[:400]:
        if left[i]:
            m = left & (n @ n[i] > np.cos(np.radians(1.5)))
            left &= ~m
            v = (n[m] * a[m, None]).sum(0)
            out.append((float(a[m].sum()), v / np.linalg.norm(v)))
    out.sort(key=lambda t: -t[0])
    return h.points[h.vertices], np.array([v for _a, v in out[:60]]).reshape(-1, 3)


def around(d, deg):
    """Acht Richtungen, um deg Grad gegen d geneigt"""
    u = np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.8 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    w = np.arange(8) * np.pi / 4
    return np.cos(np.radians(deg)) * d + np.sin(np.radians(deg)) * (np.cos(w)[:, None] * u + np.sin(w)[:, None] * v)


def angle(a, b):
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b), -1, 1))))


def best(T, hid, axis=None, faces=(), most=5, stop=None, keep=False):
    """Gute Lagen eines Teils -> ([dict(down, tilt, volume, seen, hidden, touch, height, stand, cost, risk, thin)], dasselbe fuer die Lage an der Figur).
    dazu die Ecken der konvexen Huelle. axis: Richtung, in die die Verbindungsstelle zeigt (aus dem Teil heraus) - sie kommt zur Platte, hoechstens um TILT geneigt.
    keep: ganze Figur, der hoechstens Details fehlen - sie bleibt auf ihren Fuessen, wenn sie so steht"""
    c = Cloud(T, hid, faces)
    w = Stack(T, CUBES[hasattr(bigmesh.R, 'Towers')])             # ohne den Rust-Kern grob, sonst dauert es Minuten
    c.spikes(Stack(T, CUBES[0]), faces)
    ax = None if axis is None or not np.any(axis) else np.asarray(axis, float) / np.linalg.norm(axis)
    D = np.concatenate([sphere(1000), c.faces, [[0.0, 0.0, -1.0]]] + ([] if ax is None else [[ax]]))
    J = c.P[c.hid & (c.N @ ax > 0.5)] if ax is not None else ()
    J = J[::max(1, len(J) // 1500)]

    def rate(D):
        """Die Lagen D (k, 3) genau rechnen -> dict von Feldern"""
        D = np.atleast_2d(D)
        r = c.rate(D)
        r['down'], r['tilt'], up = D, np.zeros(len(D)), 0.0
        if ax is None:                                            # Koerper: frei waehlbar, also standfest (abgetrennte Teile muessen auf ihre Verbindung)
            r['cost'] = r['cost'] * weak(r['slim']) * shown(c, D)
        else:
            r['tilt'] = np.degrees(np.arccos(np.clip(D @ ax, -1, 1)))
            if len(J):                                            # so hoch ueber der Platte sitzt die Verbindungsstelle
                up = ((D @ c.X.T).max(1) - np.quantile(D @ J.T, 0.8, axis=1)) / r['height']
        r['score'] = r['cost'] * (1.0 + SLANT * np.maximum(np.minimum(r['tilt'] / TILT, 1.0) ** 2, np.clip((up - LIFT[0]) / LIFT[1], 0.0, 1.0)))      # gerade auf der Verbindungsstelle ist besser als schraeg
        r['risk'], r['thin'] = w.load(D)
        return r

    def pick(R, i):
        return {k: v[i] if k in ('down', 'thin') else float(v[i]) for k, v in R.items()}

    def total(r):
        t = r['score'] + unit * (r['risk'] + STING[5] * r['sting'])
        return t if ax is not None else t + unit * np.maximum(r['face'] - GRIM[1], 0.0) / GRIM[0]      # ein Koerper ist frei waehlbar: da bleibt das Gesicht frei

    def fine(L, most=TILT):
        """Jede dieser Lagen noch etwas drehen, solange es besser wird"""
        for deg in (3.0, 1.5):
            E = rate(np.concatenate([around(r['down'], deg) for r in L]))
            t = np.where(E['tilt'] <= most + 1e-9, total(E), np.inf).reshape(len(L), -1)
            L = [pick(E, i * t.shape[1] + j) if t[i, j] < 0.985 * total(L[i]) else L[i] for i, j in enumerate(t.argmin(1))]
        return L
    if c.props().fast:
        R = rate(D)
        unit = float(np.median(R['score'][R['tilt'] <= TILT]))    # so viel kostet eine mittelmaessige Lage
    else:                                                         # ohne den Rust-Kern: nur die 150 Lagen genau, die grob am besten aussehen
        t = np.zeros(len(D)) if ax is None else np.degrees(np.arccos(np.clip(D @ ax, -1, 1))) / TILT
        g = c.rough(D) * (1.0 + SLANT * np.minimum(t, 1.0) ** 2)
        unit = float(np.median(g[t <= 1]))
        g = np.argsort(g + unit * STING[5] * c.sting(D))          # die Tuerme brauchen ohne ihn 0.3 s je Richtung: nur fuer diese
        R = rate(D[np.unique(np.r_[g[:80], g[t[g] <= 1][:70], len(D) - 1])])
    t, out = total(R), []
    for i in np.argsort(t):
        if R['tilt'][i] <= TILT + 1e-9 and all(angle(R['down'][i], q['down']) > 25 for q in out):
            out.append(pick(R, i))
            if len(out) == most:
                break
    if stop is None or not stop():
        L, out = sorted(fine(out), key=total), []
        for r in L:
            if all(angle(r['down'], q['down']) > 20 for q in out):
                out.append(r)
    if ax is not None:                                            # goldene Regel: lieber weiter geneigt als eine Stuetze im Gesicht oder ein Turm, der abbricht
        o = out[0]
        bad = o['face'] > LEAN[1] or o['risk'] > LEAN[3]

        def better(r):
            t = total(r)
            k = (r['risk'] <= LEAN[3]) & (LEAN[3] < o['risk']) | ((r['risk'] <= max(o['risk'], 0.5)) & (      # bricht nicht mehr ab; oder es brach auch vorher nicht und
                (r['sting'] < PRICK[1] * o['sting']) & (o['sting'] > PRICK[0]) & (t < PRICK[2] * total(o))      # die duennen Spitzen hingen nach unten (Fluegel), so zeigen sie nach oben
                | (r['sting'] <= max(o['sting'], PRICK[0])) & (t < PRICK[3] * total(o))))      # oder es ist ueberhaupt viel besser
            return (k & (r['face'] <= o['face'] + 0.5)) | (
                bad & (r['face'] + GRIM[0] * (r['risk'] + np.maximum(r['sting'] - o['sting'], 0)) < np.where(t < total(o), GRIM[2], LEAN[2]) * (o['face'] + GRIM[0] * o['risk'])))      # Gesicht und Duennes sind damit fast ganz geschont
        k = np.flatnonzero(better(R))
        if len(k):
            flat = LEAN[4] * unit / float(np.linalg.norm(np.ptp(c.X, axis=0)))      # fast gleich gut: lieber flach, das steht fester und druckt schneller
            k = k[np.lexsort((t[k] + flat * R['height'][k], R['risk'][k] > LEAN[3]))[0]]
            r = pick(R, k)
            q = fine([r], LEAN[0])[0]
            r = q if better(q) else r
            out = [r] + [q for q in out if angle(q['down'], r['down']) > 20][:most - 1]
    down = np.array([0.0, 0.0, -1.0])                             # Teil mit eigener Grundplatte: es bleibt darauf stehen
    A = np.array([c.plate(d) for d in c.faces])
    k = np.array([angle(d, down) < 4.0 for d in c.faces], bool)   # der Boden ist selten ganz eben: so liegt er wirklich auf
    if ax is None and not (A * k).any():             # Figur liegend gespeichert: der Sockel zeigt woandershin
        k[:] = True
    own = c.plate(down)
    if (A * k).any() and not own >= (A * k).max():
        down = np.asarray(c.faces[int(np.argmax(A * k))], float)
        own = c.plate(down)
    r = pick(rate(down), 0)
    if keep and r['stand'] > 0 or own or r['own'] >= OWN and r['stand'] > 0.12 * r['height'] and r['hang'] < max(1.0, 0.15 * c.a * c.zone.sum()):
        out = [r] + [q for q in out if angle(q['down'], r['down']) > 20][:most - 1]
    if ax is not None and all(r['tilt'] > 12 for r in out):       # ganz gerade auf die Verbindungsstelle: immer zur Wahl
        out = out[:most - 1] + [pick(rate(ax), 0)]
    for r in out:
        r['plate'] = c.plate(r['down'])
    return out, c.exact(np.array([0.0, 0.0, -1.0])), c.X


def one(T, hid, faces, d, axis=None):
    """Diese eine Lage (Richtung d zur Platte), vom Nutzer gewaehlt -> dict wie bei best"""
    d = np.asarray(d, float) / np.linalg.norm(d)
    c, s = Cloud(T, hid, faces), Stack(T, CUBES[hasattr(bigmesh.R, 'Towers')])
    c.spikes(Stack(T, CUBES[0]), faces)
    r, (f, t) = c.exact(d), s.load(d[None])
    r.update(down=d, tilt=0.0 if axis is None or not np.any(axis) else angle(d, np.asarray(axis, float) / np.linalg.norm(axis)), risk=float(f[0]), thin=t[0])
    return r


def spin(X):
    """Drehung um die Hochachse, mit der das Teil am wenigsten Platz auf der Platte braucht -> 3x3 (bleibt stehen, wenn es kaum etwas bringt)"""
    w = np.radians(np.arange(0, 90, 5))
    a = [np.ptp(X[:, 0] * np.cos(q) - X[:, 1] * np.sin(q)) * np.ptp(X[:, 0] * np.sin(q) + X[:, 1] * np.cos(q)) for q in w]
    q = w[int(np.argmin(a))] if min(a) < 0.88 * a[0] else 0.0
    q = q if q <= np.pi / 4 else q - np.pi / 2
    return np.array([[np.cos(q), -np.sin(q), 0], [np.sin(q), np.cos(q), 0], [0, 0, 1.0]])


# ---------------------------------------------------------------------------- Gesicht: dort nie eine Stuetze
def in_face(P, N, faces):
    """Welche Punkte P (mit Normalen N) liegen in einem Gesicht? faces: [(Mitte, Blickrichtung, Radius, Grenze, oben)] - Grenze: so weit duerfen
    die Flaechen von der Blickrichtung weg zeigen (Kosinus; bei einer Schnauze gehoeren auch die Seiten dazu). Was unter dem Kinn nach unten zeigt,
    zaehlt nicht dazu (ebenso im 3MF: threemf._shield, und in der Ansicht: gl.py)"""
    m = np.zeros(len(P), bool)
    for c, f, r, lim, *up in faces:
        k = (((P - c) ** 2).sum(1) < r * r) & (N @ f > lim)
        for u in up:
            k &= ((P - c) @ u >= -0.22 * r) | (N @ u >= -0.45)
        m |= k
    return m


def worth(P, N, faces):
    """Wie sehr ist ein Punkt Gesicht? 1 an Augen und Nase, am Rand und an Flaechen, die nicht nach vorn zeigen, weniger, kaum etwas unter dem
    Kinn und an der Kehle (dort sieht man eine Stuetze spaeter nicht), 0 ausserhalb"""
    w = np.zeros(len(P))
    for c, f, r, lim, *up in faces:
        Q = (P - c) / r
        e, n, t = np.linalg.norm(Q, axis=1), N @ f, np.maximum(Q @ f, 0)      # t: so weit vorn (Nasenspitze)
        k = np.where((e < 1) & (n > lim), np.clip(1.0 - 2.0 * (np.linalg.norm(Q - np.outer(t, f), axis=1) - 0.45), 0.1, 1.0) * np.clip(0.35 + 1.1 * n, 0.15, 1.0), 0.0)
        for u in up:
            k *= 1.0 + 2.5 * np.minimum(t, 0.8) * np.clip((N @ u + 0.5) / 0.4, 0, 1)
            k *= 1.0 - 0.95 * np.clip((-(Q @ u) - 0.1) / 0.25, 0, 1) * np.clip((-(N @ u) - 0.2) / 0.5, 0, 1)
        w = np.maximum(w, k)
    return w


def toes(P, A):
    """Wohin zeigen die Zehen? Zwei gleich grosse Fuesse: von den Knoecheln zur Sohle -> Richtung (waagerecht), sonst nach -y (vorn im Raum)"""
    front = np.array([0.0, -1.0, 0.0])
    z, H, size = P[:, 2] - P[:, 2].min(), float(np.ptp(P[:, 2])), float(np.ptp(P, axis=0).max())
    i = np.flatnonzero(z < 0.13 * H)
    if len(i) < 40:
        return front
    i = i[::len(i) // 3000 + 1]
    t = cKDTree(P[i, :2])
    r = 3.0 * float(np.median(t.query(P[i, :2], k=2)[0][:, 1])) + 0.008 * size
    e = t.query_pairs(r, output_type='ndarray')
    n, c = connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(len(i), len(i))), directed=False)
    W = np.bincount(c, weights=A[i], minlength=n)
    two = np.argsort(-W)[:2]
    if n < 2 or W[two[1]] < 0.6 * W[two[0]] or n > 2 and np.sort(W)[-3] > 0.3 * W[two[1]]:
        return front
    v = np.zeros(2)
    for k in two:
        q = i[c == k]
        a, b = q[z[q] < 0.035 * H], q[z[q] > 0.07 * H]
        if not len(a) or not len(b) or np.ptp(P[a][:, :2], axis=0).max() > 0.3 * size:
            return front
        v += 0.5 * (np.average(P[a][:, :2], axis=0, weights=A[a]) - np.average(P[b][:, :2], axis=0, weights=A[b]))
    v /= max(np.linalg.norm(v), 0.012 * size)
    return np.r_[v, 0.0] / np.linalg.norm(v) if v[1] > 0.3 else front      # nur, wenn die Figur deutlich nach hinten schaut


def gaze(P, A, d, front, neck=None):
    """Blickrichtung eines Kopfes (waagerecht): er ist links und rechts gleich, sie liegt also in der Spiegelebene. d: vom Koerper zum Kopf;
    neck: Mitte der Stelle, an der er sitzt - bei Tieren ragt der Kopf von dort nach vorn"""
    size, c = np.ptp(P, axis=0).max(), np.median(P, 0)
    for _i in range(4):                                           # nur der runde Kopf: Ohren und Zoepfe stehen oft verschieden
        e = np.linalg.norm(P - c, axis=1)
        m = e < 1.3 * np.median(e)
        c = (P[m] * A[m, None]).sum(0) / A[m].sum()
    P, A = P[m], A[m]
    u = np.zeros(3) if neck is None else (c - neck) * (1.0, 1.0, 0.0) / (1.3 * np.median(e))
    u = u / max(1.0, np.linalg.norm(u))
    k = np.random.default_rng(3).choice(len(P), min(1500, int((A > 0).sum())), p=A / A.sum())
    Q, t = P[k] - c, cKDTree(P - c)
    w = np.radians(np.arange(0, 180, 5))
    n = np.stack([-np.sin(w), np.cos(w), 0 * w], 1)
    r = np.array([np.median(t.query(Q - 2 * (Q @ v)[:, None] * v)[0]) for v in n]) + 0.004 * size
    best = None
    for i in np.flatnonzero(r < 1.35 * r.min()):
        for s in (1, -1):
            f = s * np.array([np.cos(w[i]), np.sin(w[i]), 0])
            v = 1.5 * f @ d + 1.5 * f @ u + f @ front - 1.5 * (r[i] / r.min() - 1)      # gleich gut: vom Koerper und vom Hals weg, sonst nach vorn
            if best is None or v > best[0]:
                best = v, f
    return best[1]


def disc(P, A, s, size):
    """Umriss von vorn (s: nach rechts) als Bild -> (Abstand zum Rand in mm je Bildpunkt, Ecke, Bildpunkt in mm): der groesste Wert ist der
    groesste Kreis darin. Ohren, Fuehler und Hutspitzen zaehlen so nicht mit, Rillen und Riemen (Brille, Helm) werden geschlossen"""
    from scipy import ndimage
    h = 1.6 * float(np.sqrt(np.median(A)))
    g = np.stack([P @ s, P[:, 2]], 1)
    n = max(2, round(0.04 * size / h))
    g0 = g.min(0) - (n + 2) * h
    I = np.zeros(((g.max(0) - g0) / h).astype(int) + n + 4, bool)
    I[tuple(((g - g0) / h).astype(int).T)] = True
    return h * ndimage.distance_transform_edt(ndimage.binary_fill_holes(ndimage.binary_closing(I, iterations=n))), g0, h


def socket(P, m):
    """Wo sitzt das Teil m am Rest? -> (Mitte der Naht, ihr Radius)"""
    d = cKDTree(P[~m]).query(P[m])[0]
    Q = P[m][d <= max(float(np.quantile(d, 0.02)), 1.5 * float(d.min()))]
    x = np.median(Q, 0)
    return x, float(np.sqrt(np.sort(np.linalg.eigvalsh(np.cov((Q - x).T)))[1:].sum())) if len(Q) > 9 else 0.0


def bare(P, N, A, col, c, f, r):
    """Bunte Figuren: sitzt die Hautfarbe nicht dort, wo das Gesicht vermutet wird (Mitte c, Radius r), sondern gleich daneben? Dann war es der Hut, die
    Feder oder das Haar, und das Gesicht ist der obere Teil der Haut. f: vermutete Blickrichtung, col: Farbe je Punkt (L/2, a, b) -> (Mitte,
    Blickrichtung, Radius) oder None"""
    L, a, b = col.T
    tot, size = A.sum(), float(np.ptp(P, axis=0).max())
    s = (L > SKIN[0]) & (a > SKIN[1]) & (b > SKIN[2]) & (b < SKIN[3] * a) & (np.hypot(a, b) < SKIN[4])
    d = np.linalg.norm(P - c, axis=1)
    m = (d < 0.9 * r) & (N @ f > 0.2)
    i = np.flatnonzero(s & (d < max(3.0 * r, 0.16 * size)))
    if len(i) < 40 or A[m & s].sum() > 0.2 * A[m].sum() or A[s].sum() > 0.5 * tot:      # passt schon, oder alles hat diese Farbe: das sagt nichts
        return None
    t = cKDTree(P[i])
    e = t.query_pairs(3.0 * float(np.median(t.query(P[i[::5]], k=2)[0][:, 1])) + 0.002 * size, output_type='ndarray')
    _n, k = connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(len(i), len(i))), directed=False)
    i = i[k == np.argmax(np.bincount(k, weights=A[i]))]
    top = float(np.quantile(P[i][:, 2], 0.985))
    for h in np.linspace(0.05, 0.35, 31) * size:                  # von oben herunter, bis es so hoch ist wie ein Gesicht breit: darunter kommen Hals und Brust
        q = i[P[i][:, 2] > top - h]
        f = (N[q] * A[q, None]).sum(0) * (1.0, 1.0, 0.0)
        g = float(np.linalg.norm(f)) / A[q].sum()
        f = f / max(float(np.linalg.norm(f)), 1e-12)
        w = float(np.ptp(np.quantile(P[q] @ np.cross(f, [0, 0, 1.0]), (0.04, 0.96)))) if len(q) > 20 else 1e9
        if h > 1.3 * w or h > top - P[i][:, 2].min():
            break
    if len(q) < 40 or g < 0.17 or not 0.0025 * tot < A[q].sum() < 0.09 * tot or not 0.5 < h / w < 2.2:      # kein Gesicht, eher eine Hand oder ein Stueck Arm
        return None
    if np.median([s[j].mean() for j in cKDTree(P).query_ball_point(P[q[::len(q) // 200 + 1]], 0.012 * size)]) < 0.7:      # gesprenkelt (Schuppen, Fell): das ist keine Haut
        return None
    q = q[N[q] @ f > 0.1]
    x = (P[q] * A[q, None]).sum(0) / A[q].sum()
    return x + f * float(np.quantile((P[q] - x) @ f, 0.85)), f, 0.6 * max(w, min(h, 1.3 * w))


def guess_face(P, N, A, parts, lab=None, spot=None):
    """Vorschlag, wo das Gesicht ist: Vorderseite des Kopfes. P, N, A: Punkte, Normalen, Flaechen; parts: [(bool je Punkt, Guete, Nahtlaenge)].
    Kopf = hoch sitzendes Teil ohne Gegenstueck auf der anderen Seite. Vorn = weg vom Koerper (Tiere im Profil), sonst vorn im Raum (-y).
    -> ((Mitte, Blickrichtung, Radius, Grenze), sicher?) oder None"""
    from scipy import ndimage
    tot, lo, hi = A.sum(), P.min(0), P.max(0)
    size = float((hi - lo).max())
    mean = (P * A[:, None]).sum(0) / tot
    e = np.sqrt(np.maximum(np.linalg.eigvalsh(np.cov((P - mean).T, aweights=A)), 0))
    if e[0] < THIN * e[1]:                                        # flach wie ein Fluegel oder ein Schild: da ist kein Gesicht
        return None
    L, limb, neck = [], [], 9.0
    for m, q, length in parts:
        s = A[m].sum()
        if q <= 1.3 and 0.012 < s / tot < 0.62 and s * 4 * np.pi / max(length, 1e-9) ** 2 > 1.9:
            c = (P[m] * A[m, None]).sum(0) / s
            L.append((m, q, s / tot, c, float(np.quantile(P[m][:, 2], 0.9))))
            limb.append(s * 4 * np.pi / max(length, 1e-9) ** 2)
    name = lab                                                    # Teil je Punkt
    form = []                                                     # Ausdehnung in den drei Hauptrichtungen: ein Fluegel ist flach, ein Kopf nicht
    for m, _q, s, c, _t in L:
        X = (P[m] - c) * np.sqrt(A[m] / (s * tot))[:, None]
        form.append(np.sqrt(np.maximum(np.linalg.eigvalsh(X.T @ X), 1e-9 * size * size)))
    def beside(a, b):
        """Liegen zwei Teile links und rechts vom Koerper (und nicht hintereinander wie das Feuer vor dem Maul)?"""
        v = (b - a)[:2]
        return abs(((a + b) / 2 - mean)[:2] @ v) < 0.5 * v @ v

    twin = [any(j != i and not (m & t[0]).any() and 0.6 < t[2] / s < 1.66 and abs(t[3][2] - c[2]) < 0.12 * size and
                np.linalg.norm(t[3][:2] - c[:2]) > 0.12 * size and abs(t[1] - q) < 0.6 and beside(c, t[3]) and
                (np.abs(np.log(form[i] / form[j])) < 0.25).all() for j, t in enumerate(L)) for i, (m, q, s, c, top) in enumerate(L)]
    good = []

    def arm(m):
        """Lang und duenn wie ein Arm mit Schwert? Ein Kopf mit langem Zopf hat seine dickste Stelle ueber der Mitte des Koerpers"""
        r, off = [], []
        for s in np.eye(3)[:2]:
            e, g0, h = disc(P[m], A, s, size)
            r.append(e.max())
            off.append(g0[0] + h * (np.unravel_index(int(e.argmax()), e.shape)[0] + 0.5) - mean @ s)
        return min(r) < 0.045 * size or np.hypot(*off) > 0.13 * size

    def girth(m):
        """Groesster Kreis, der in den Umriss passt (von vorn oder von der Seite)"""
        return max(disc(P[m], A, s, size)[0].max() for s in np.eye(3)[:2])

    slim = [f[0] < 0.3 * f[2] and arm(t[0]) for f, t in zip(form, L)]
    for i, (m, q, s, c, top) in enumerate(L):
        if twin[i] or slim[i]:
            continue
        w = [(L[j][0] & m).sum() / m.sum() if L[j][2] > 2.8 * s else 0.0 for j in range(len(L)) if twin[j]]       # Teil eines Fluegels
        pair = np.zeros(len(P), bool)
        for j in range(len(L)):
            if twin[j] and 0.2 * s < L[j][2] < s and (L[j][0] & ~m).sum() < 0.05 * L[j][0].sum():
                pair |= L[j][0]
        if max(w, default=0) < 0.9 and A[pair].sum() < 0.5 * s * tot:      # beide Fluegel samt Hals sind kein Kopf
            good.append((c[2] + 0.35 * (top - c[2]) + 0.05 * size * np.sqrt(s) - 0.45 * np.hypot(*(c - mean)[:2]), i))
    m = None
    if good:
        k = max(good)[1]
        under = [i for _z, i in good if L[i][2] > HORN[0] * L[k][2] and limb[i] > NAPE and (L[k][0] & ~L[i][0]).sum() < 0.02 * L[k][0].sum()]
        if under and form[k][0] < HORN[1] * form[k][2]:           # ein Horn, ein Ohr oder ein Dutt sitzt hoeher als der Kopf
            i = min(under, key=lambda i: L[i][2])
            k = i if girth(L[i][0]) > HORN[2] * girth(L[k][0]) else k
        m = L[k][0]
        inner = [i for _z, i in good if L[i][2] >= 0.3 * L[k][2] and (L[i][0] & ~m).sum() < 0.02 * L[i][0].sum() and L[i][3][2] > L[k][3][2]]
        if inner:                                                 # Kopf statt Kopf mit Hals und Brust
            k = min(inner, key=lambda i: L[i][2])
            m = L[k][0]
        neck = limb[k]
    m = m if spot is None else spot
    sure = hi[2] - lo[2] > 0.5 * size                              # liegt die Figur, ist oben nicht am Kopf
    if m is None or P[m][:, 2].max() < lo[2] + 0.6 * (hi[2] - lo[2]):
        sure, neck = False, 9.0
        cap = 0.14 * size
        near = np.hypot(*(P - mean)[:, :2].T) < 0.24 * size       # kein Kopf gefunden: das obere Ende ueber der Mitte, ohne Fluegel und Arme
        for j in range(len(L)):
            near &= ~L[j][0] if L[j][2] < (0.4 if twin[j] else 0.13 if slim[j] else 0) else True
        if near.sum() < 30:                                       # die Mitte liegt woanders (neun Schweife hinter dem Fuchs): das Teil, das auf dem Boden steht
            W = np.zeros(1) if lab is None else np.bincount(lab[P[:, 2] < lo[2] + 0.03 * (hi[2] - lo[2])], weights=A[P[:, 2] < lo[2] + 0.03 * (hi[2] - lo[2])])
            if not W.any():
                return None
            near, cap = lab == W.argmax(), 0.24 * size            # grosse Ohren: der Kopf reicht weiter hinunter
        m = near & (P[:, 2] > P[near][:, 2].max() - cap)
        good = []
    head, loose = False, not good                                 # loose: nur das obere Ende, kein Teil mit einer Naht
    if lab is not None:                                           # ist der Kopf schon abgetrennt, dann zaehlt das ganze Teil
        W, top = np.bincount(lab, weights=A), []
        low = mean[2] - (0.1 * size if max(hi[:2] - lo[:2]) > 1.25 * (hi[2] - lo[2]) else 0.0)      # Vierbeiner mit gesenktem Kopf
        for k in np.flatnonzero(W > 0.012 * tot):
            if k:
                q = lab == k
                x = (P[q] * A[q, None]).sum(0) / W[k]
                e = np.sqrt(np.maximum(np.linalg.eigvalsh(np.cov((P[q] - x).T, aweights=A[q])), 1e-12))
                top.append((k, x, W[k], e))
        good = [(x[2] - 0.45 * np.hypot(*(x - mean)[:2]), k) for k, x, a, e in top if x[2] > low and e[0] > 0.3 * e[2] and
                not any(j != k and 0.6 < b / a < 1.66 and abs(y[2] - x[2]) < 0.12 * size and np.abs(np.log(e / g)).max() < 0.3 and beside(x, y) for j, y, b, g in top)]
        k = max(good)[1] if good else 0
        if not k:                                                 # kein klarer Kopf unter den Teilen: das Teil, zu dem der Vorschlag gehoert
            k = int(np.argmax(np.bincount(lab[m], weights=A[m])))
            k = k if A[m & (lab == k)].sum() > 0.5 * A[m].sum() else 0
        carry = 0
        if k:                                                     # haengt es an einem anderen Teil (Feuer im Maul, Hut)? Dann ist jenes der Kopf
            o = np.flatnonzero(lab != k)
            w = cKDTree(P[lab == k]).query(P[o])[0]
            carry = int(np.argmax(np.bincount(lab[o[np.argsort(w)[:25]]])))
            carry = carry if any(carry == t[1] for t in good) else 0      # Fluegel und Arme sind nie der Kopf
        if carry:                                                 # ... und die Brust auch nicht: an ihr sitzen weiter unten zwei gleiche Teile (Arme)
            x, w = next(t[1] for t in top if t[0] == carry), cKDTree(P[lab == carry])
            by = [t for t in top if t[0] not in (k, carry) and w.query(P[lab == t[0]])[0].min() < 0.02 * size]
            carry = 0 if any(i < j and 0.6 < a[2] / b[2] < 1.66 and a[1][2] + b[1][2] < 2 * x[2] for i, a in enumerate(by) for j, b in enumerate(by)) else carry
        if carry:
            k, m = carry, lab == carry
        if k and not (A[m & (lab == k)].sum() > 0.5 * A[m].sum() and 0.16 * tot < W[k] and A[m].sum() < 0.35 * W[k] and neck > NAPE):      # Oberkoerper samt Kopf: da bleibt es beim Kopf
            m = lab == k
            head = True
            sure = hi[2] - lo[2] > 0.5 * size and P[m][:, 2].max() > lo[2] + 0.6 * (hi[2] - lo[2])
            a, b = P[m][:, 2].min(), P[m][:, 2].max()
            if b - a > 0.42 * (hi[2] - lo[2]):                    # Haare oder Kragen reichen weit hinunter: der Kopf ist nur das obere Ende
                x, tip = (P[m] * A[m, None]).sum(0) / A[m].sum(), []
                for t, _q, length in parts:
                    u = t & m
                    s = A[u].sum()
                    if s > 0.9 * A[t].sum() and 0.12 * A[m].sum() < s < 0.4 * A[m].sum() and 1.9 < s * 4 * np.pi / max(length, 1e-9) ** 2 < 8 and \
                            P[u][:, 2].max() > b - 0.04 * (b - a) and 0.25 < np.ptp(P[u][:, 2]) / (b - a) < 0.65:
                        y = (P[u] * A[u, None]).sum(0) / s
                        if np.hypot(*(y - x)[:2]) < 0.22 * (b - a):
                            tip.append((s, len(tip), u))
                if tip:
                    m, sure = max(tip)[2], False                  # nur vermutet: nachfragen
    c = (P[m] * A[m, None]).sum(0) / A[m].sum()
    rest = (P[~m] * A[~m, None]).sum(0) / max(A[~m].sum(), 1e-12)
    d = c - rest
    f = front = toes(P, A)
    if np.hypot(d[0], d[1]) > 0.75 * abs(d[2]):
        f = np.array([d[0], d[1], 0.0]) / np.hypot(d[0], d[1])
    elif max(hi[:2] - lo[:2]) > 1.25 * (hi[2] - lo[2]):           # breites Wesen, Kopf mitten darueber (mehrere Koepfe?): wohin es blickt, ist geraten
        sure = False
    whole = m if head else None
    if head or A[m].sum() < 0.35 * tot:
        f = gaze(P[m], A[m], d / np.linalg.norm(d), front, socket(P, m)[0] if head or not loose else None)
    s = np.cross(f, [0, 0, 1.0])
    long, wide = (np.ptp(np.quantile(P[m] @ e, (0.08, 0.92))) for e in (f, s))
    snout = long > 1.35 * wide                                    # Schnauze: laenger als breit, die Augen sitzen an der Seite
    e, g0, h = disc(P[m], A, s, size)
    w = e + 0.35 * h * np.arange(e.shape[1]) * (e > 0.7 * e.max())      # Kopf ueber der Brust: lieber oben
    root = socket(P, m) if head else None
    if root:                                                      # Kopf auf einem Hals: das Gesicht sitzt ueber ihm, nicht in der Feder am Hut
        w -= 0.5 * np.abs(g0[0] + h * (np.arange(e.shape[0]) + 0.5) - root[0] @ s)[:, None]
    at = np.unravel_index(int(np.argmax(w)), e.shape)
    lab, _k = ndimage.label(e > 0.94 * e[at])
    big, sure = e[at], sure and np.pi * e[at] ** 2 > 0.3 * h * h * (e > 0).sum()      # ein Kopf ist rund: sonst lieber nachfragen
    sure = sure and not (root and not snout and root[1] > 1.25 * big)      # kein Hals: eher ein Rohr oder ein Griff als ein Kopf
    q = np.argwhere(lab == lab[at])
    q = g0 + h * (q[np.hypot(*(q - at).T) <= 0.5 * e[at] / h].mean(0) + 0.5)      # nah am Kreis: lange Haare sind ueberall gleich breit
    b = P[m & (name == 0)][:, 2] if name is not None and (m & (name == 0)).sum() > 30 else P[m][:, 2]      # ohne schon abgetrennte Ohren
    b = b.min(), np.ptp(b)
    if not (head or name is None) and b[1] > 0.6 * size and q[1] < b[0] + 0.7 * b[1]:
        t = (name == 0) & (np.hypot(*(P - mean)[:, :2].T) < 0.24 * size)      # weites Kleid: das ist nicht der Kopf, der sitzt ganz oben
        z = P[t][:, 2].max(initial=lo[2]) - P[:, 2]
        x = t & (z < 0.14 * size)
        x &= np.hypot(*(P - (P[t & (z < 0.03 * size)] if x.any() else P).mean(0))[:, :2].T) < 0.1 * size
        if x.sum() > 60:
            q = guess_face(P, N, A, (), None, x)
            return None if q is None else (q[0], False)
    z = P[m][:, 2]
    if not head and spot is None and q[1] < z.min() + 0.33 * np.ptp(z) and z.max() - q[1] > 2.2 * big:      # ein Umhang verbindet Kopf und Brust: das Breiteste ist die Brust, der Kopf sitzt weiter oben
        x = [(t[1], i) for i, t in enumerate(parts) if t[1] < 2.3 and A[t[0]].sum() > 0.02 * tot and A[t[0] & m].sum() > 0.95 * A[t[0]].sum() and P[t[0]][:, 2].max() > z.max() - 0.03 * size and
             (P[t[0]][:, 2] * A[t[0]]).sum() / A[t[0]].sum() > q[1] + big and 0.35 < girth(t[0]) / big < 0.8]
        if x:
            q = guess_face(P, N, A, (), None, parts[min(x)[1]][0])
            return None if q is None else (q[0], False)
    c = c + (q[0] - c @ s) * s + np.array([0, 0, q[1] - c[2]])
    k = m & (np.hypot((P - c) @ s, P[:, 2] - c[2]) < 1.15 * big)
    if k.sum() > 30:
        m = k
        sure = sure and np.ptp(np.quantile(P[m] @ f, (0.1, 0.9))) > 0.9 * big      # ein Fluegel ist flach
        c = c + f * float(((P[m] - c) @ f * A[m]).sum() / A[m].sum())
        long, wide = (np.ptp(np.quantile(P[m] @ e, (0.08, 0.92))) for e in (f, s))      # ohne Ohren und Zoepfe
        snout = snout and long > 1.35 * wide
    Q, w = P[m] - c, A[m]
    see = N[m] @ f > 0.1
    if see.sum() < 10:
        return None
    u, v = Q[see] @ s, Q[see][:, 2]
    r = float(np.sqrt((w[see] * (N[m][see] @ f)).sum() / np.pi))  # so gross wie der Kopf von vorn
    side = float(np.sqrt((w * np.abs(N[m] @ s)).sum() / 2 / np.pi))
    mid = (np.abs(u) < 0.45 * r) & (np.abs(v) < 0.45 * r)
    if mid.sum() < 3:
        mid = np.hypot(u, v) <= np.quantile(np.hypot(u, v), 0.1)
    x = P[m][see][mid]
    sure = sure and r < 0.37 * size
    c, r = c + f * float(np.quantile((x - c) @ f, 0.85)), max(1.3 * side, 0.8 * long) if snout else 0.95 * min(r, 1.1 * big)
    if snout and head and root:                                   # haengt der Kopf (Drache, der nach unten schaut)? Dann sind Hoerner und Maehne oben das Breiteste, nicht das Gesicht
        q, f = P[whole], f / np.linalg.norm(f)
        u = f
        for _i in range(3):                                       # Nasenspitze: am weitesten vorn, dann am weitesten vom Hals weg
            u = u / np.linalg.norm(u)
            x = q[q @ u >= np.quantile(q @ u, 0.985)].mean(0)
            x = x + (np.quantile(q @ u, 0.998) - x @ u) * u
            u = x - root[0]
        if x[2] < min(root[0][2], c[2] - 0.8 * big) and u @ f > 0.4 * np.linalg.norm(u):
            r = DROOP * float(np.linalg.norm(u))
            q = whole & (((P - x) ** 2).sum(1) < r * r)
            f = (P[q] * A[q, None]).sum(0) / A[q].sum() - x       # von der Nase zurueck in den Kopf
            c, f, r = x + 0.6 * r * f / np.linalg.norm(f), u / np.linalg.norm(u), 0.75 * r
    while snout and whole is not None and A[whole & in_face(P, N, [(c, f, r, -0.5)])].sum() > MUG * A[whole].sum():      # langer Hals am Kopf: der gehoert nicht zum Gesicht
        r *= 0.95
    return (c, f, r, -0.5 if snout else 0.05), bool(sure)


UPS = (((1, 0, 0), (0, 0, -1), (0, 1, 0)), ((1, 0, 0), (0, 0, 1), (0, -1, 0)), ((0, 1, 0), (0, 0, -1), (-1, 0, 0)), ((0, -1, 0), (0, 0, -1), (1, 0, 0)))


LIES = -0.07                                                       # steht eine Figur unsicherer als so, liegt sie vielleicht


def stands(P, A):
    """Wie sicher steht die Figur so (z oben)? Abstand des Schwerpunkts vom Rand der Standflaeche, geteilt durch die Groesse; negativ: sie kippt um"""
    from scipy.spatial import ConvexHull, QhullError
    size = float(np.ptp(P, axis=0).max())
    try:
        h = ConvexHull(P[P[:, 2] < P[:, 2].min() + 0.04 * size][:, :2])
    except (QhullError, ValueError):
        return -1.0
    return float(-(h.equations[:, :2] @ ((P * A[:, None]).sum(0)[:2] / A.sum()) + h.equations[:, 2]).max() / size)


def find_face(P, N, A, parts, lab=None, col=None):
    """Wie guess_face, auch fuer liegend gespeicherte Figuren (viele Programme nehmen y als oben): dann jede aufrechte Haltung versuchen.
    -> ((Mitte, Blickrichtung, Radius, Grenze, oben), sicher?) oder None"""
    def held(R):
        q = guess_face(P @ R.T, N @ R.T, A, parts, lab)
        h = None if q is None or col is None else bare(P @ R.T, N @ R.T, A, col, *q[0][:3])
        q = q if h is None else ((*h, 0.05), q[1])
        return None if q is None else ((R.T @ q[0][0], R.T @ q[0][1], *q[0][2:], R[2].copy()), q[1])

    if stands(P, A) > LIES:                                       # steht so, wie sie ist (gemessen: liegend gespeicherte unter -0.1)
        return held(np.eye(3))
    R = np.array(UPS[0], float)
    if stands(P @ R.T, A) > 0:                                    # kippt so um, steht mit y oben aber sicher: liegend gespeichert
        q = held(R)
        if q is not None:
            return q
    r = held(np.eye(3))
    e = np.ptp(P, axis=0)
    if r is not None and r[1] or e[2] > 0.8 * e.max():
        return r
    for R in np.array(UPS, float):
        if np.abs(R[2]) @ e > 0.8 * e.max():
            q = held(R)
            if q is not None:
                if q[1] or R[2][1] > 0:                           # y als oben ist ueblich: gilt auch ohne Gewissheit
                    return q
                r = r or q
    return r
