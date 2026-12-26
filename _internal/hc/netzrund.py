# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung eines ganzen Netzes (seit 0.185.1): alle Kanten auf einmal, geprueft, ohne Haenger.

Anlass (Nutzer, im Kreis erweiterter L-Winkel): „der versuch hing erstmal und hat dann nur einen kleinen teil geschafft, zu runden.
Mit selektivem glaetten hat es sehr schnell funktioniert und war sauber.“ Der Ebenen-Weg des Selektiven Glaettens (hc.planefillet) wurde
fuer ganze Netze nie gefragt; statt dessen lief die Minkowski-Rollkugel 40 s bis zu ihrer Zeitgrenze (das Fenster stand still), und der
Notweg danach liess vier Fuenftel der Kanten scharf, ohne dass es jemand merkte.

Ablauf: 1. Ebenen-Weg (Bruchteile einer Sekunde, gleich im Programm). Alles andere rechnet ein Hilfsprozess ('netzrund'), das Fenster bleibt
bedienbar: 2. Kantenzug-Rollkugel (hc.chainfillet), 3. gleichzeitig in weiteren Hilfsprozessen: OpenCascade am Netz, Rollkugel des ganzen
Koerpers, Minkowski, die frueheren Kantenwerkzeuge. Das erste makellose Ergebnis gilt, die uebrigen Rechnungen werden beendet; gibt es nach
FRIST Sekunden keins, gilt das beste. Gemessen wird jedes mit hc.selrcheck, dazu die Laenge der Kanten, die noch scharf dastehen. Ist
nichts davon sauber, wird das halbe und das viertel Mass versucht; der Aufrufer sagt es dem Nutzer (Biene). Nie wird etwas Zerstoertes
uebernommen: dann bleibt das Teil, wie es war."""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

FRIST = 26.0               # Sekunden fuer die ganze Suche (die Rollkugel des ganzen Koerpers braucht an gewoelbten Formen 12 bis 25)
HART = 5.0                 # ... so viele danach gilt das beste Ergebnis bis dahin, auch wenn der Hilfsprozess noch rechnet
FRIST_GUT = 3.0            # ... wenn schon ein fast makelloses Ergebnis (Note unter FAST_GUT) da ist
FAST_GUT = 4.5
FRIST_SAUBER = 12.0        # ... wenn ein sauberes da ist (Note bis SAUBER)
SAUBER = 8.0               # bis zu dieser Note wird ein Ergebnis mit dem gewuenschten Mass genommen, sonst das naechstkleinere versucht
GEHT = 22.0                # schlechter als das wird nichts uebernommen (das Teil bleibt, wie es war)
R_MIN = 0.1                # kleiner wird nichts versucht (sieht und fuehlt niemand mehr)
KLEINER = (0.5, 0.25)      # Anteile des gewuenschten Masses fuer die weiteren Versuche
KANTEN_MAX = 4000          # mehr Kanten: nur die Verfahren fuer grosse Netze (Aufrufer)
KETTE_HIER = 500           # bis zu so vielen Kanten rechnet die Kantenzug-Rollkugel gleich hier (ohne Start eines Hilfsprozesses)
VIELE = 900                # mehr Kanten (importierte Netze, Federn): grobe Pruefung, und das gewuenschte Mass gilt schon bis zur Note GEHT
EBENEN_MAX = 60            # so viele ebene Flaechen schafft hc.planefillet
KURZ = 0.15                # Anteil eines Kantenzugs, der enger sein darf, ohne das Mass des ganzen Zugs zu begrenzen
HIER_KANTEN, HIER_EBENEN = 700, 12          # leichte Teile: der Ebenen-Weg rechnet gleich im Programm
PROZESSE = True            # False: alles hier, ohne Hilfsprozesse (Tests)
LAST = {}


def _feld(E, k):
    return np.asarray([e[k] for e in E], dtype=np.float64).reshape(-1, 3)


def ebenen(E, grenze=EBENEN_MAX):
    """Wie viele ebene Flaechen braucht man, damit an jeder Kante eine liegt? (Vorpruefung in Millisekunden, zaehlt nur bis grenze + 1)"""
    M = (_feld(E, 'C0') + _feld(E, 'C1')) / 2.0
    K = []
    for k in ('n1', 'n2'):
        n = _feld(E, k)
        K.append(np.column_stack([np.round(n, 2) + 0.0, np.round((n * M).sum(1), 1) + 0.0]))
    _u, inv = np.unique(np.concatenate(K), axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(2, -1)
    offen = np.ones(len(M), dtype=bool)
    n = 0
    while offen.any() and n <= grenze:
        c = np.bincount(inv[:, offen].ravel(), minlength=int(inv.max()) + 1)
        k = int(c.argmax())
        offen &= ~((inv[0] == k) | (inv[1] == k))
        n += 1
    return n


def _zuege(E, js):
    """Kanten js in Zuege zerlegen, die glatt weiterlaufen (Knick unter 45 Grad) -> Liste von Listen"""
    an = {}
    for j in js:
        for s, P in ((1.0, E[j]['C0']), (-1.0, E[j]['C1'])):
            an.setdefault(tuple(round(float(x), 2) for x in P), []).append((j, s))
    D = {j: np.subtract(E[j]['C1'], E[j]['C0']) / max(1e-12, math.dist(E[j]['C0'], E[j]['C1'])) for j in js}
    nach = {j: j for j in js}

    def wurzel(j):
        while nach[j] != j:
            nach[j] = nach[nach[j]]
            j = nach[j]
        return j
    for lst in an.values():
        for a in range(len(lst)):
            for b in range(a):
                (i, s), (k, t) = lst[a], lst[b]
                if i != k and float(D[i] @ D[k]) * s * t < -0.7:
                    nach[wurzel(i)] = wurzel(k)
    z = {}
    for j in js:
        z.setdefault(wurzel(j), []).append(j)
    return list(z.values())


def platz(E, r, fase=False):
    """Groesster Radius je Kante (hoechstens r), bei dem sich die Rundungen zweier gegenueber liegender Kanten derselben Flaeche nicht in
    die Quere kommen: jede bekommt ihren Anteil. Glatt weiterlaufende Kanten behalten EIN Mass. -> Feld (n,)"""
    A, B = _feld(E, 'C0'), _feld(E, 'C1')
    n = len(A)
    R = np.full(n, float(r))
    phi = np.asarray([e['phi'] for e in E], dtype=np.float64)
    t = np.ones(n) if fase else np.tan(np.minimum(phi, math.radians(170.0)) / 2.0)
    d = (B - A) / np.maximum(np.sqrt(((B - A) ** 2).sum(1)), 1e-12)[:, None]
    weit = 2.0 * float(r) * float(t.max())
    for q in ((0.5,) if n > 1500 else (0.08, 0.5, 0.92)):
        M = A + q * (B - A)
        for un, nn in (('u1', 'n1'), ('u2', 'n2')):
            U, N = _feld(E, un), _feld(E, nn)
            for lo in range(0, n, 256):
                m, u, nv, dv = (X[lo:lo + 256, None, :] for X in (M, U, N, d))
                a, b = A[None] - m, B[None] - m
                eben = (np.abs((a * nv).sum(2)) < 0.01) & (np.abs((b * nv).sum(2)) < 0.01)
                ad, bd = (a * dv).sum(2), (b * dv).sum(2)
                au, bu = (a * u).sum(2), (b * u).sum(2)
                # nur, was gegenueber liegt (nicht der Nachbar in einer spitzen Ecke) und was zusammen fast wendet wie eine Wand - um zwei
                # flachere Kanten dicht nebeneinander rollt die Kugel in einem Zug
                eben &= (np.abs((d[None] * dv).sum(2)) > 0.95) & (phi[lo:lo + 256, None] + phi[None] > 2.5)
                y = np.divide(ad, ad - bd, out=np.full(ad.shape, -1.0), where=np.abs(ad - bd) > 1e-9)
                x = np.where(eben & (y >= -1e-6) & (y <= 1.0 + 1e-6), au + y * (bu - au), np.inf)
                x[x < 0.05 * r] = np.inf                        # (haarduenne Streifen: Splitter neben derselben Kante)
                k = x.argmin(1)
                i = np.arange(len(k))
                w = x[i, k]
                g = w < weit
                if not g.any():
                    continue
                i, k, w = i[g] + lo, k[g], w[g]
                f = w / (r * (t[i] + t[k]))
                g = f < 0.9995
                np.minimum.at(R, i[g], f[g] * r)
                np.minimum.at(R, k[g], f[g] * r)
    if (R < r).any():                                       # (kurze Engstellen begrenzen einen Zug nicht: dort laeuft er in einem Grat aus)
        L = np.sqrt(((B - A) ** 2).sum(1))
        for z in _zuege(E, range(n)):
            z = np.asarray(z)
            o = z[np.argsort(R[z], kind='stable')]
            c = np.cumsum(L[o])
            R[z] = R[o[min(len(o) - 1, int(np.searchsorted(c, KURZ * c[-1])))]]
    return R


def messer(polys, E=None):
    """Messerscharfe Raender (fast 180 Grad gewendet, z. B. der Auslauf eines Schraubdom-Fusses): dort hat keine Rundung Platz,
    fillet.find_sharp_edges laesst sie darum weg. Verfahren, die den ganzen Koerper rollen, fressen sie auf. -> Anzahl der Kantenzuege"""
    from . import fillet
    if not polys:
        return 0
    M = [e for e in fillet.find_sharp_edges(polys, fillet.MAX_DEG, 179.7) if math.dist(e['C0'], e['C1']) > 0.02]
    return len(_zuege(M, range(len(M)))) if M else 0


def note(T0, T1, E, ch, info=None):
    """Guete eines Ergebnisses -> (Note: 0 = makellos, unendlich = unbrauchbar, dict). ch = {Kante: (Radius, Schritte)}"""
    from . import selrcheck
    info = info or {}
    eff = info.get('eff') or {}
    c2 = {j: (float(eff.get(j, v[0])), v[1]) for j, v in ch.items()}
    ka = selrcheck.edge_list(E, c2, info.get('bogen'))
    rm = min(v[0] for v in c2.values())
    q = selrcheck.measure(T0, T1, ka)
    u = selrcheck.verdict(q, rm)
    L = np.sqrt(((_feld(E, 'C1') - _feld(E, 'C0')) ** 2).sum(1))
    st = np.zeros(len(E), dtype=bool)
    js = list(c2)
    st[js] = selrcheck.steht(T1, ka[:len(js)])
    ges = max(1e-9, float(L[js].sum()))
    rest = selrcheck.reste(T1, E, c2) if not u else 0.0
    z = dict(urteil=u, scharf=float(L[st].sum()), laenge=ges, steht=np.flatnonzero(st).tolist(), rest=rest, ch=c2, rmin=rm)
    if 'offen' in u or 'teile' in u or not len(T1):
        return math.inf, z
    v0, v1 = q['vol']
    if v0 > 0 and not 0.5 * v0 < v1 < 1.3 * v0:
        return math.inf, z
    s = 100.0 * z['scharf'] / ges
    # (geeicht an Bildern: Facettenknicke auf gewoelbten Waenden stoeren kaum, Hoernchen an Ecken, Zacken und Verformtes sehr)
    if u or rest > 0.2 * float(sum(L[j] * v[0] for j, v in c2.items())) / ges:
        s += 1.0 + 3.0 * min(1.0, q['neu'] / ges) + 300.0 * q['falten'] / ges + 200.0 * max(q.get('ecke', 0.0), rest) / ges
        s += 20.0 * max(0.0, 1.0 - q['soll']) if q['soll'] >= 0 else 0.0
        s += 50.0 * max(0.0, q['fern'] - 0.02 - 0.03 * rm) / rm + 10.0 * max(0.0, q.get('ueber', 0.0) - 0.02 - 0.05 * rm) / rm
        s += 10.0 * min(1.0, q.get('stelle', 0.0) / ges)
    return s, z


def note_schnell(T0, T1, E, ch):
    """Wie note(), nur grob, fuer Netze mit sehr vielen Kanten (note braucht dort viele Sekunden): geschlossen, gleich viele Teile, Rauminhalt,
    kein Punkt zu weit weg, keine neuen Falten - und wie viel scharf blieb"""
    from . import ballround, meshcheck, selrcheck
    js = list(ch)
    rm = min(v[0] for v in ch.values())
    L = np.sqrt(((_feld(E, 'C1') - _feld(E, 'C0')) ** 2).sum(1))
    st = np.zeros(len(E), dtype=bool)
    st[js] = selrcheck.steht(T1, selrcheck.edge_list(E, ch)[:len(js)])
    z = dict(urteil=[], scharf=float(L[st].sum()), laenge=max(1e-9, float(L[js].sum())), steht=np.flatnonzero(st).tolist(), rest=0.0, ch=ch, rmin=rm)
    a, b = ballround.from_tris(T0), ballround.from_tris(T1)
    if b is None or a is not None and (len(b.decompose()) != len(a.decompose()) or not 0.5 * a.volume() < b.volume() < 1.3 * a.volume()):
        z['urteil'] = ['offen' if b is None else 'teile']
        return math.inf, z
    X = np.unique(np.asarray(T1).reshape(-1, 3).round(7), axis=0)
    fern = len(meshcheck.far_points(T0, X, 1.05 * max(v[0] for v in ch.values()) + 0.02))
    falten = len(meshcheck.new_folds(np.asarray(T1).reshape(-1, 3), np.arange(3 * len(T1)).reshape(-1, 3),
                                     np.asarray(T0).reshape(-1, 3), np.arange(3 * len(T0)).reshape(-1, 3)))
    z['urteil'] = ['grob'] + ['fern'] * bool(fern) + ['falten'] * bool(falten)
    return 100.0 * z['scharf'] / z['laenge'] + 0.5 + fern + 2.0 * falten, z


class _Prozess:
    """Eine Rechnung in einem eigenen Hilfsprozess (hc.worker): fertig() fragt nach, ergebnis() liest, stop() beendet"""

    def __init__(self, name, job, eingabe, lesen):
        self.name, self.lesen, self.proc = name, lesen, None
        self.tmp = tempfile.mkdtemp(prefix='hc_netz_')
        self.fin, self.fout = os.path.join(self.tmp, 'in.npz' if isinstance(eingabe, dict) else 'in.json'), os.path.join(self.tmp, 'out.npz')
        try:
            if isinstance(eingabe, dict):
                np.savez(self.fin, **eingabe)
            else:
                with open(self.fin, 'w', encoding='utf-8') as f:
                    f.write(eingabe)
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(root, 'honeycad.py')])
            kw = {'creationflags': 0x08000000} if os.name == 'nt' else {}                # (kein Konsolenfenster)
            self.proc = subprocess.Popen(cmd + ['--hc-worker', job, self.fin, self.fout], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, **kw)
            from . import worker
            worker.binde(self.proc)
        except Exception:  # noqa
            pass

    def fertig(self):
        return self.proc is None or self.proc.poll() is not None

    def ergebnis(self):
        """-> (Dreiecke, verwendeter Radius oder None) oder None"""
        try:
            if not os.path.exists(self.fout):
                return None
            with np.load(self.fout, allow_pickle=True) as z:
                d = {k: z[k] for k in z.files}
            return self.lesen(d) if bool(d['ok']) else None
        except Exception:  # noqa
            return None

    def stop(self, weg=True):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.kill()
                self.proc.wait(5)
            except Exception:  # noqa
                pass
        for _ in range(40 if weg else 0):                   # (Windows gibt Dateien beendeter Prozesse erst einen Moment spaeter frei)
            shutil.rmtree(self.tmp, ignore_errors=True)
            if not os.path.exists(self.tmp):
                break
            time.sleep(0.05)


def _cli(fin, fout):
    """Hilfsprozess 'netzkette': Kantenzug-Rollkugel (hc.chainfillet) - meist ein Bruchteil einer Sekunde, an Federn und Schneckenraedern
    aber Minuten"""
    from . import ballround, chainfillet
    with np.load(fin) as z:
        T, r, steps, nur = z['tris'], float(z['r']), int(z['steps']), z['nur']
    M = chainfillet.round_mesh(T, r, steps, 22.0, None, true_edges=(nur[:, 0], nur[:, 1]) if len(nur) else None)
    g = chainfillet.LAST.get('genus', (0, 1))
    if M is None or g[0] != g[1]:
        np.savez(fout, ok=False)
    else:
        np.savez(fout, ok=True, tris=ballround.to_tris(M))


def _cli_alt(fin, fout):
    """Hilfsprozess 'netzalt': die Kantenwerkzeuge aus der Zeit vor 0.185.1 (hc.fillet ohne Kantenzug und Minkowski)"""
    from . import csg, fillet, meshcheck
    with np.load(fin) as z:
        V, n, r, steps = z['ecken'], z['zahl'], float(z['r']), int(z['steps'])
    P = csg.polys_from([(q.tolist(), None) for q in np.split(V, np.cumsum(n)[:-1])])
    fillet.DBG = 'nonetz nochain noroll'
    res, k = fillet.round_edges(P, r, 22.0, None, steps)
    if k and res:
        np.savez(fout, ok=True, tris=meshcheck.tris_of(res))
    else:
        np.savez(fout, ok=False)


def _strecken(E):
    return np.stack([_feld(E, 'C0'), _feld(E, 'C1')], 1)


def _auftraege(T0, E, r, steps, fase, kette, polys=None, voll=None, nur=False):
    """Die Rechnungen fuer Hilfsprozesse, die aussichtsreichste zuerst -> Liste von Funktionen, die einen _Prozess starten"""
    # voll = das gewuenschte Mass, wenn r kleiner ist (Platz an engen Stellen, vorsichtig geschaetzt): zwei Verfahren versuchen es trotzdem damit
    # nur = es gibt Raender, die scharf bleiben muessen (messer): nichts, was den ganzen Koerper rollt
    from . import brep, rollball
    n = len(T0)
    aus = []

    def tris(mass):
        return lambda d: (np.asarray(d['tris'], dtype=np.float64), mass)

    def occ(x):
        want = [[float(q) for q in e['C0']] + [float(q) for q in e['C1']] + [float(x), 1.0 if fase else 0.0] for e in E]
        spec = json.dumps(dict(mode='select', netz=np.asarray(T0, dtype=np.float64).tolist(), want=want, steps=int(steps)))
        aus.append(lambda: _Prozess('OpenCascade', 'brep', spec, tris(x)))
    if kette:
        aus.append(lambda: _Prozess('Kantenzug', 'netzkette', dict(tris=T0, r=float(r), steps=0 if fase else int(steps), nur=_strecken(E) if nur else np.zeros((0, 2, 3))),
                                    tris(r)))
    if not (fase or nur):                                            # (eine rollende Kugel kennt keine ebene Fase)
        aus.append(lambda: _Prozess('Rollkugel', 'ballround', dict(tris=np.asarray(T0, dtype=np.float64), r=float(r), steps=int(steps), nur=-1,
                                                                   want=np.zeros((0, 2, 3))), tris(r)))
    if n <= brep.NETZ_MAX and len(E) <= 900 and brep.available():
        if voll:
            occ(voll)
        occ(r)
    if fase:
        return aus
    if n <= rollball.MAX_TRIS and not nur:
        from . import ballround
        m = ballround.from_tris(T0)
        if m is not None:
            m = m.to_mesh()
            ein = dict(vp=np.array(m.vert_properties, dtype=np.float32)[:, :3], tv=np.array(m.tri_verts, dtype=np.uint32), r=float(r),
                       seg=int(rollball._seg_for(n, steps)), has_concave=any(not e['convex'] for e in E),
                       exp_coef=rollball._expected_loss(E, 1.0), has_tube=False, tube_k=1.0, tube=np.asarray([0.0]))
            aus.append(lambda: _Prozess('Minkowski', 'rollball', ein,
                                        lambda d: (np.asarray(d['verts'], dtype=np.float64)[np.asarray(d['tris'], dtype=np.int64)], float(d['r']))))
    if polys:
        ein2 = dict(ecken=np.asarray([a for p in polys for a in p.v], dtype=np.float64), zahl=np.asarray([len(p.v) for p in polys]),
                    r=float(voll or r), steps=int(steps))
        aus.append(lambda: _Prozess('Kantenwerkzeuge', 'netzalt', ein2, tris(voll or r)))
    return aus


class _Suche:
    """Alle Versuche mit EINEM gewuenschten Mass r; merkt sich das beste Ergebnis"""

    def __init__(self, T0, E, r, st, fase, polys=None, merke=None, viele=False, nur=False):
        self.nur = nur
        self.T0, self.E, self.r, self.st, self.fase, self.polys = T0, E, float(r), st, fase, polys
        self.R = platz(E, r, fase)
        self.L = np.sqrt(((_feld(E, 'C1') - _feld(E, 'C0')) ** 2).sum(1))
        self.ges = max(1e-9, float(self.L.sum()))
        self.eng = float(self.L[self.R < 0.999 * r].sum()) / self.ges           # Anteil der Kanten, an denen r keinen Platz hat
        # fuer Verfahren, die nur EIN Mass kennen (ein Zehntel der Kantenlaenge darf enger sein: haarfeine Rundungen ueberall nuetzen niemandem)
        o = np.argsort(self.R, kind='stable')
        q = float(self.R[o[min(len(o) - 1, int(np.searchsorted(np.cumsum(self.L[o]), 0.1 * self.ges)))]])
        self.r1 = max(q, 0.2 * r, min(r, R_MIN)) if self.eng > 0.3 else float(r)
        self.s, self.T, self.z, self.weg = math.inf, None, None, ''
        self.laufen, self.warten, self.merke = [], None, merke
        # Kantenzug-Rollkugel: hier, wenn sonst nichts Schnelles in Frage kommt; sonst rechnet sie nebenher mit
        self.kette_aussen = len(E) > KETTE_HIER or viele and ebenen(E) <= EBENEN_MAX

    def eins(self, x):
        return {j: (float(x), self.st) for j in range(len(self.E))}

    def pruefe(self, T1, name, ch, info=None):
        """-> True, wenn dieses Ergebnis makellos ist"""
        if T1 is None or not len(T1):
            return False
        try:
            s, z = note(self.T0, T1, self.E, ch, info) if len(self.E) <= VIELE or name == 'Ebenen' else note_schnell(self.T0, T1, self.E, ch)
        except Exception:  # noqa
            return False
        LAST.setdefault('zeiten', []).append((name, round(time.perf_counter() - LAST['t0'], 2), round(s, 2), ','.join(z['urteil']), self.r))
        ist = np.asarray([z['ch'][j][0] for j in range(len(self.E))])           # (kleiner gerundet, als Platz waere: nur, wenn sonst nichts geht)
        s += 8.0 * float((self.L * np.clip(1.0 - ist / self.R, 0.0, 1.0)).sum()) / self.ges
        if s < self.s:
            self.s, self.T, self.z, self.weg = s, np.asarray(T1, dtype=np.float64).reshape(-1, 3, 3), z, name
            if self.merke:
                self.merke(self)
        return s <= 0.001

    def ebene(self, tick, nebenher=None, nur_erster=False):
        """Ebenen-Weg: genau, sofort. Erst mit dem Mass, das ueberall Platz hat, dann mit dem kleinsten fuer alle. Fehlt der Platz nur an
        ein paar kurzen Stuecken, zuerst mit dem vollen Mass (der Ebenen-Weg nimmt sich dort selbst zurueck). -> True: makellos"""
        from . import planefillet
        if ebenen(self.E) > EBENEN_MAX:
            return False
        rm = float(self.R.min())
        versuche = [{j: (float(self.R[j]), self.st) for j in range(len(self.E))}]
        if self.eng > 0:
            versuche += [self.eins(rm)] if rm >= 0.25 * self.r or self.eng > 0.9 and rm > 0.02 else []
            versuche.insert(0 if self.eng < 0.1 else len(versuche), self.eins(self.r))
        for c in versuche:
            for lagen in (False, True):
                tick()
                T1, info = planefillet.round_edges(self.T0, self.E, c, lagen)
                if self.pruefe(T1, 'Ebenen', c, info):
                    return True
                if nur_erster:
                    return False
                if nebenher:                                # (nicht auf Anhieb: die Hilfsprozesse rechnen schon mit)
                    nebenher()
                    nebenher = None
                if info.get('umriss') and not info.get('nochmal'):
                    break
            if not self.fase and self.T is None and planefillet.staffel_zuerst(self.E, c):
                T1, info = planefillet.gestaffelt(self.T0, self.E, c)
                if self.pruefe(T1, 'gestaffelt', c, info):
                    return True
        return False

    def kette(self, tick):
        """Kantenzug-Rollkugel: kennt nur EIN Mass. An vielen Kanten kann sie Minuten rechnen - dann im Hilfsprozess. -> True: makellos"""
        if self.kette_aussen:
            return False
        tick()
        try:
            from . import ballround, chainfillet
            nur = (_feld(self.E, 'C0'), _feld(self.E, 'C1')) if self.nur else None
            M = chainfillet.round_mesh(self.T0, self.r1, 0 if self.fase else max(1, self.st), 22.0, None, true_edges=nur)
            g = chainfillet.LAST.get('genus', (0, 1))
            return M is not None and g[0] == g[1] and self.pruefe(ballround.to_tris(M), 'Kantenzug', self.eins(self.r1))
        except Exception:  # noqa
            return False

    def starten(self, zugleich):
        if self.warten is None:
            self.warten = _auftraege(self.T0, self.E, self.r1, max(1, self.st), self.fase, self.kette_aussen, self.polys,
                                     self.r if self.r1 < 0.999 * self.r else None, self.nur)
        while self.warten and len(self.laufen) < zugleich:
            self.laufen.append(self.warten.pop(0)())

    def abholen(self):
        """Fertige Hilfsprozesse auswerten -> True: makellos"""
        for p in [p for p in self.laufen if p.fertig()]:
            self.laufen.remove(p)
            z = p.ergebnis()
            p.stop()
            if z is not None and self.pruefe(z[0], p.name, self.eins(min(self.r, z[1]))):
                return True
        return False

    def offen(self):
        return bool(self.laufen or self.warten or self.warten is None)

    def ende(self):
        for p in self.laufen:
            p.stop()
        self.laufen, self.warten = [], []


class _Zeit(Exception):
    """Die Zeit ist um: das beste Ergebnis bis hierher gilt"""


def _suchen(T0, E, r, st, fase, polys, lang, t0, merke=None):
    """Alle Wege mit dem gewuenschten Mass und kleineren (Ablauf siehe oben). lang: Sekunden, merke(_Suche): ruft den Aufrufer bei jedem
    besseren Ergebnis. -> die _Suche mit dem Ergebnis oder None"""
    from . import busy

    def tick():
        el = time.perf_counter() - t0
        if busy.tick(0.05 + 0.9 * el / (el + 10.0), 'Kanten werden \u00fcber das Netz gerundet'):
            raise busy.Cancelled()
        if el > lang:
            raise _Zeit()
    masse = [float(r)] + [float(r) * f for f in KLEINER if float(r) * f >= R_MIN]
    kerne = os.cpu_count() or 1
    zugleich = 5 if kerne >= 16 else 4 if kerne >= 8 else 2
    viele = PROZESSE and kerne >= 8
    nur = messer(polys) > 0
    s, k = _Suche(T0, E, masse[0], st, fase, polys, merke, viele, nur), None
    suchen = [s]
    sauber = SAUBER if len(E) <= VIELE else GEHT

    def kleiner():
        """Die schnellen Wege mit dem halben, wenn noetig auch mit dem viertel Mass -> _Suche des halben"""
        for m in masse[1:]:
            q = _Suche(T0, E, m, st, fase, polys, merke, False, nur)
            suchen.append(q)
            if q.ebene(tick) or q.kette(tick) or q.s <= SAUBER or len(E) > KETTE_HIER:
                break
        return suchen[1]
    try:
        if viele and len(E) > VIELE:
            s.starten(zugleich)
        # gewuenschtes Mass: erst die schnellen Wege, dann die Hilfsprozesse. Waehrend die rechnen, wird schon das halbe Mass versucht
        if s.ebene(tick, (lambda: s.starten(zugleich)) if viele else None) or s.kette(tick):
            return s
        start = time.perf_counter()
        while PROZESSE and s.offen():
            s.starten(zugleich)
            if s.abholen() or sauber > SAUBER and s.s <= sauber:
                return s
            if k is None and s.s > SAUBER and len(masse) > 1:
                k = kleiner()
            if k is not None and k.s > SAUBER and kerne >= 16:
                k.starten(zugleich)
                k.abholen()
            tick()
            el = time.perf_counter() - start
            if el > min(lang, FRIST_GUT if s.s <= FAST_GUT else FRIST_SAUBER if s.s <= SAUBER else
                        (0.3 if fase else 0.5) * lang if k is not None and k.s <= SAUBER else 0.9 * lang):
                break
            time.sleep(0.02)
        if s.s <= sauber:
            return s
        s.ende()
        # was mit dem halben Mass sauber wird, ist besser als Zacken oder scharfe Stellen mit dem vollen
        if len(masse) > 1 and k is None:
            k = kleiner()
        while PROZESSE and k is not None and k.s > SAUBER and k.offen():
            k.starten(zugleich)
            k.abholen()
            tick()
            time.sleep(0.02)
    except _Zeit:
        pass
    finally:
        for q in suchen:
            q.ende()
    for q in suchen:
        if q.s <= sauber:
            return q
    q = min(suchen, key=lambda x: x.s)
    return q if q.T is not None and q.s <= GEHT else None


def _angaben(s, r, polys=None):
    # (Stellen zaehlen ab einem Kantenzug von einem Radius Laenge: winzige Stuecke sieht niemand)
    zuege = [z for z in _zuege(s.E, s.z['steht']) if float(s.L[z].sum()) > s.r]
    ist = np.asarray([s.z['ch'][j][0] for j in range(len(s.E))])
    return dict(weg=s.weg, note=float(s.s), urteil=list(s.z['urteil']), r=float(ist.max()), rmin=float(ist.min()),
                klein=float(s.L[ist < 0.995 * float(r)].sum()) / s.ges, scharf=s.z['scharf'] / s.ges, zuege=len(zuege), messer=messer(polys))


def _cli_suche(fin, fout):
    """Hilfsprozess 'netzrund': die ganze Suche. Jedes bessere Ergebnis steht sofort in <Ausgabe>.bestes - dauert es zu lange, nimmt der
    Aufrufer das."""
    from . import csg
    tempfile.tempdir = os.path.dirname(fin)                 # (die weiteren Hilfsprozesse raeumt der Aufrufer mit weg)
    with np.load(fin, allow_pickle=True) as z:
        T0, E, r, st, fase, lang = z['tris'], list(z['kanten']), float(z['r']), int(z['steps']), bool(z['fase']), float(z['lang'])
        ecken, zahl = z['ecken'], z['zahl']
    polys = csg.polys_from([(q.tolist(), None) for q in np.split(ecken, np.cumsum(zahl)[:-1])]) if len(zahl) else None
    LAST.clear()
    LAST['t0'] = time.perf_counter()

    def schreibe(s, name):
        info = _angaben(s, r, polys) if s is not None else dict(fail='nicht sauber')
        info['zeiten'] = LAST.get('zeiten', [])
        with open(name + '.neu', 'wb') as f:
            np.savez(f, ok=s is not None, tris=s.T if s is not None else np.zeros((0, 3, 3)), info=json.dumps(info))
        os.replace(name + '.neu', name)
    schreibe(_suchen(T0, E, r, st, fase, polys, lang, LAST['t0'], lambda s: schreibe(s, fout + '.bestes') if s.s <= GEHT else None), fout)


def runden(T0, E, r, steps=8, fase=False, frist=None, polys=None):
    """Alle Kanten E (fillet.find_sharp_edges) des Netzes T0 (n,3,3) runden oder fasen; polys = dasselbe als Vielecke.
    -> (Dreiecke (k,3,3), info) oder (None, info). info: weg, note, urteil, r = groesstes gerechnetes Mass (kleiner als gewuenscht, wenn es mit
    dem gewuenschten nicht sauber ging), rmin, klein = Anteil der Kantenlaenge mit kleinerem Radius, scharf = Anteil, der scharf geblieben ist,
    zuege = so viele Kantenzuege sind das. Leichte Teile rechnet das Programm selbst (Bruchteile einer Sekunde), alles andere ein
    Hilfsprozess - das Fenster bleibt bedienbar, spaetestens nach HART Sekunden ist Schluss."""
    from . import busy
    T0 = np.asarray(T0, dtype=np.float64).reshape(-1, 3, 3)
    LAST.clear()
    LAST['t0'] = t0 = time.perf_counter()
    if not len(E) or len(E) > KANTEN_MAX:
        return None, dict(fail='keine Kante' if not len(E) else 'zu viele Kanten')
    st = 0 if fase else int(max(1, steps))
    lang = float(frist or FRIST * (0.75 if len(E) > VIELE else 1.0))              # (Federn, Scharniere: da hilft auch laenger warten nicht)

    def fertig(s):
        LAST.update(weg=s.weg if s is not None else '', t=round(time.perf_counter() - t0, 2))
        return (None, dict(fail='nicht sauber')) if s is None else (s.T, _angaben(s, r, polys))

    def tick():
        el = time.perf_counter() - t0
        if busy.tick(0.05 + 0.9 * el / (el + 10.0), 'Kanten werden \u00fcber das Netz gerundet'):
            raise busy.Cancelled()
    if not PROZESSE:
        return fertig(_suchen(T0, E, r, st, fase, polys, lang, t0))
    tick()
    if len(E) <= HIER_KANTEN and ebenen(E) <= HIER_EBENEN:
        s = _Suche(T0, E, r, st, fase)
        if s.ebene(tick, nur_erster=True):
            return fertig(s)
    p = _Prozess('Suche', 'netzrund', dict(
        tris=T0, kanten=np.asarray(list(E) + [None], dtype=object)[:-1], r=float(r), steps=st, fase=bool(fase), lang=lang,
        ecken=np.asarray([a for q in polys or () for a in q.v], dtype=np.float64).reshape(-1, 3), zahl=np.asarray([len(q.v) for q in polys or ()], dtype=np.int64)),
        lambda d: (np.asarray(d['tris'], dtype=np.float64), json.loads(str(d['info']))))
    try:
        while not p.fertig() and time.perf_counter() - t0 < lang + HART:
            tick()
            time.sleep(0.02)
        if p.fertig() and os.path.exists(p.fout):
            z = p.ergebnis()
        else:                                               # zu langsam oder abgestuerzt: das beste bis dahin
            p.stop(False)
            p.fout += '.bestes'
            z = p.ergebnis()
    finally:
        p.stop()
    LAST['t'] = round(time.perf_counter() - t0, 2)
    if z is None:
        return None, dict(fail='nicht sauber')
    LAST.update(weg=z[1]['weg'], zeiten=z[1].pop('zeiten', []))
    return z
