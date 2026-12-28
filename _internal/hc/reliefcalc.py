# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Relief aus Bild (ohne Tk), seit 0.184.0: ein Bild wird zum Relief und dazu die Gussform.

  * pos   = positive Form: offener Kasten, das Bild liegt vertieft und seitenverkehrt im Boden. Gips hinein -> das fertige Relief.
  * neg   = negative Form: Kasten mit dem erhabenen Bild. Silikon hinein -> die Silikonform ist dann die positive Form.
  * plain = nur das Relief selbst.

Alles geht vom GUSS aus (das fertige Bild) in seinen eigenen Achsen: x nach rechts, y nach oben im Bild, z zum Betrachter. Die Bildebene
(tiefste Stelle des Reliefs) liegt auf z = 0, das Relief steht bis `depth` davor, die Platte liegt dahinter. Alle Seiten oeffnen sich nach
hinten (Schraege `draft`), das Relief selbst ist nirgends steiler als `steep`: so kommt der Guss aus einer starren Form heraus.

Hoehe des Reliefs (`look`): `form` = die Figur steht raeumlich heraus, alles rundherum bleibt ein niedriges Relief aus hell und dunkel;
`scene` = das ganze Bild raeumlich; `tone` = nur hell und dunkel. Was vorn und was hinten ist, sagt hc.depthai (KI auf dem Prozessor).
Trapez (`stand`): unten dicker als oben, die Rueckseite ist schraeg. Beim Giessen steht die Oberflaeche immer waagerecht, deshalb liegt
entweder der Boden der Form schraeg (`one`) oder das Bild liegt waagerecht und die Form kommt zum Giessen auf einen Keil (`flat`)."""
import hashlib
import json
import math
import os

import manifold3d as mf
import numpy as np

from . import depthai as dai
from . import gearcalc as gc
from . import vasecalc as vc
from .gearcalc import MechError
from .i18n import T

_num = gc._num
KINDS = [('pos', 'Positive Form'), ('neg', 'Negative Form'), ('plain', 'Nur das Relief')]
ABOUT = {
    'pos': 'Ein offener Kasten: Das Bild liegt vertieft und seitenverkehrt im Boden. Gips von oben hinein, aushärten lassen, stürzen - fertig ist das '
           'erhabene Relief.',
    'neg': 'Ein Kasten mit dem erhabenen Bild. Silikon hinein und aushärten lassen: Das Silikonstück ist danach die biegsame Gussform. Der Guss löst sich '
           'leicht, und die Form hält auch heißes Wachs aus.',
    'plain': 'Das fertige Bild zum Drucken, ohne Gussform.',
}
LOOKS = [('form', 'Figur räumlich'), ('scene', 'Alles räumlich'), ('tone', 'Flaches Relief')]
ABOUT_LOOK = {
    'form': 'Eine KI erkennt, was vorn und was hinten liegt: Die Figur steht plastisch heraus, alles rundherum bleibt ein normales, flaches Relief.',
    'scene': 'Das ganze Bild wird räumlich: Nahes steht weit heraus, Fernes liegt tief. Gut für Landschaften, Räume und Gesichter ganz nah.',
    'tone': 'Nur Hell und Dunkel zählen: Hell wird hoch, dunkel bleibt tief. Gut für Logos, Schrift und Zeichnungen.',
}
BG = [('flat', 'Hintergrund flach'), ('keep', 'Ganzes Bild')]
OUTLINES = [('rect', 'Rechteck'), ('oval', 'Oval'), ('motif', 'Umriss des Motivs')]
STANDS = [('plate', 'Gerade Platte'), ('stand', 'Trapez (steht)')]
LAYS = [('one', 'Boden schräg'), ('flat', 'Mit Keil')]
CELL = {0: 0.8, 1: 0.4, 2: 0.25, 3: 0.15}        # Raster des Reliefs in mm je Feinheit
MAX_CELLS = 640000                               # hoechstens so viele Rasterfelder (Dreiecke rund doppelt)
WORK = 1600                                      # Bildpunkte, mit denen hoechstens gerechnet wird
STEP = 0.8                                       # so breit springt die Wand an der Fuell-Markierung zurueck: gut zu sehen, und nichts verhakt sich
TXT_H, TXT_D, TXT_M = (10.0, 3.5), 0.4, 1.5      # Fuellmenge an der Seite: Hoehe hoechstens und mindestens, erhaben um, Abstand zu den Kanten
GIPS_G, GIPS_W = 1.0, 0.65                       # je ml Gipsbrei rund 1 g Gips und 0,65 ml Wasser (Rigips Modellgips: 130 bis 160 g auf 100 ml Wasser)
C_CAST, C_SIL = '#ece7dc', '#8fc3e0'             # Farben in der Vorschau: fertiger Guss, Silikonform
TOP_IN = 2.0                                     # Ecken aussen am Kasten (Radius)
SILICONE_MIN = 6.0                               # darunter reisst die Haut leicht (Hinweis)
_EX, _HF = {}, {}
INFO_TITLE = 'Relief gießen – so klappt es'
INFO = (
    ('Positive Form: Gips direkt hinein',
     '• Form dünn mit Spülmittel oder flüssiger Seife einpinseln, sonst klebt der Gips in den feinen Schichten fest.\n'
     '• Eine erste dünne Schicht Gips mit dem Pinsel ins Relief tupfen, dann auffüllen und leicht an den Kasten klopfen: So steigen die Blasen auf.\n'
     '• Nur bis zur Stufe innen gießen. Die Rückseite wird beim Klopfen von selbst eben. Dann eine Drahtöse hineindrücken: Sie ist Griff beim Herausziehen und Aufhänger zugleich.\n'
     '• Warten, bis der Gips fest und wieder kühl ist, dann umdrehen und vorsichtig lösen.'),
    ('Negative Form: erst Silikon, dann gießen',
     '• Silikon in dünnem Strahl in eine Ecke laufen lassen und warten, bis es von selbst über das Bild fließt. Bis zur Stufe innen auffüllen.\n'
     '• Nach dem Aushärten das Silikon am Rand lösen und herausziehen. Das ist deine Gussform für viele Abgüsse.\n'
     '• Zum Gießen flach hinlegen, das Trapez mit Keil auf den Keil. Gips, Wachs, Seife und Beton lösen sich ohne Trennmittel.'),
    ('Druck und Material',
     '• 0.08 bis 0.12 mm Schichthöhe, keine Stützen. PLA und PETG gehen beide.\n'
     '• Heißes Wachs nicht in eine Form aus PLA gießen, sie wird ab etwa 60 °C weich. Nimm dafür die Silikonform.\n'
     '• Silikon nicht auf Teile aus dem Resin-Drucker gießen, dort härtet es oft nicht aus.'),
    ('Welche Bilder gut werden',
     '• Ein klares Motiv mit gleichmäßigem Licht. Freigestellte PNG-Bilder gehen besonders gut.\n'
     '• Kleine Gesichter brauchen Platz: lieber größer drucken oder auf das Wichtige zuschneiden.\n'
     '• Nimm nur Bilder, die du verwenden darfst.'),
    ('Die KI dahinter',
     '• Das Modell „Depth Anything V2 Small“ schätzt aus einem einzigen Bild, was vorn und was hinten liegt.\n'
     '• Es rechnet nur auf diesem PC, das Bild wird nirgends hochgeladen. Eine Grafikkarte ist nicht nötig, rund 0.7 GB freier Arbeitsspeicher schon.'),
)
INFO_NOTE = 'Gießen: nach Angaben von Smooth-On und MatterHackers und Erfahrungen aus Bastler-Foren.'


def ai_text(_d=None):
    """Was die KI auf diesem PC braucht und kann (Zeile im Fenster, vor dem Rechnen)"""
    s = dai.status()
    if s['why'] == 'ram':
        return T('Achtung: Es sind nur %s MB Arbeitsspeicher frei, die KI braucht rund %s MB. Schließe andere Programme oder wähle „Flaches Relief“.') % (
            _num(s['free'], 0), dai.NEED_MB)
    if s['why']:
        return T('Achtung: Die KI lässt sich auf diesem PC nicht starten (%s). Die Figur wird dann nur aus ihrem Umriss gewölbt.') % s['err']
    how = T('Die KI rechnet auf dem Prozessor, zuletzt %s s für ein neues Bild.') % _num(s['secs'], 1) if s['secs'] else \
        T('Die KI rechnet auf dem Prozessor, je neuem Bild meist 1 bis 5 Sekunden.')
    if s['card'] is None:
        return T('Keine Grafikkarte mit CUDA gefunden. Das macht nichts, es wird keine gebraucht.') + ' ' + how
    if s['card'][1] < dai.GPU_MIN_GB - 0.5:
        return T('Die Grafikkarte hat nur %s GB Speicher. Das macht nichts, sie wird nicht gebraucht.') % _num(s['card'][1], 0) + ' ' + how
    return how + ' ' + T('Eine Grafikkarte wird nicht gebraucht.')


CLOSE_TEXT = ('Die KI schätzt die Tiefe dann zusätzlich in vergrößerten Ausschnitten. Gesicht, Haare und Falten werden echte Formen. '
              'Das dauert einmal je neuem Bild etwa 5 bis 20 Sekunden.')


def size_fit(d):
    """Feine Formen und Zeichnung, die zur Breite passen (je 1 mm bei 100 mm) -> dict(carve, ink). Die Hoehe der Figur bleibt: Mehr davon macht
    nur die Flanken breiter, und die verschlucken Haare und Schultern."""
    v = min(6.0, max(0.3, round(0.1 * float(d['width'])) / 10.0))
    return dict(carve=v, ink=v)


def size_text(d):
    """Hinweis, wenn die Einzelheiten fuer ein grosses Bild zu flach eingestellt sind: Sie sind feste Millimeter und wachsen nicht mit der Breite"""
    v = size_fit(d)['ink']
    if d.get('look') not in ('form', 'scene') or max(float(d['ink']), float(d['carve']) if d.get('close') else 0.0) >= 0.7 * v:
        return ''
    return T('Einzelheiten wachsen nicht mit der Breite mit. Zu %s mm Breite passen rund %s mm feine Formen und Details.') % (
        _num(float(d['width']), 0), _num(v, 1))


def example():
    """Beispiel, solange kein Bild gewaehlt ist: die Biene des Programms (eigenes Bild)"""
    if 'img' not in _EX:
        from . import aero
        try:
            _EX['img'] = vc.image_load(os.path.join(aero._asset_dir(), 'biene_hinweis.png'), alpha=True)[0]
        except Exception:   # noqa
            y, x = np.mgrid[-1:1:120j, -1:1:120j]                # ohne Bilddatei: eine Kuppel
            _EX['img'] = vc.image_from_array(np.sqrt(np.clip(1.0 - x * x - y * y, 0.0, 1.0)))
    return _EX['img']


def picture(d):
    """-> (Helligkeit 0..1, Deckung oder None), gedreht und zugeschnitten (Zeile 0 = oben)"""
    b64 = d.get('img') or example()
    A = vc.image_array(b64)
    if A is None:
        raise MechError(T('Das Bild ließ sich nicht lesen (%s).') % (d.get('img_name') or '?'))
    al = vc.image_alpha(b64)
    return vc.image_geom(A, d, WORK), (None if al is None else vc.image_geom(al, d, WORK))


def background(A, al, tol, inside=False):
    """Maske des Hintergrunds: durchsichtig, sonst die Flaeche in der Farbe des Randes, die am Rand haengt (inside: auch
    eingeschlossene Stellen). None, wenn der Rand nicht einfarbig genug ist."""
    from scipy import ndimage as nd
    if al is not None and float(np.mean(al < 0.5)) > 0.002:
        return al < 0.5                                          # auch Luecken im Motiv: durchsichtig ist immer Hintergrund
    else:
        rim = np.concatenate([A[0], A[-1], A[:, 0], A[:, -1]])
        hist = np.convolve(np.histogram(rim, bins=64, range=(0.0, 1.0))[0], np.ones(5), 'same')
        c = (int(np.argmax(hist)) + 0.5) / 64.0
        c = float(np.median(rim[np.abs(rim - c) < 0.06])) if np.any(np.abs(rim - c) < 0.06) else c
        if float(np.mean(np.abs(rim - c) < max(tol, 0.06))) < 0.25:
            return None
        near = np.abs(A - c) < max(tol, 0.005)
        if inside:
            return near
    lab, _n = nd.label(near)
    ids = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    return np.isin(lab, ids[ids > 0])


def _no_stripes(M):
    """Haarduenne Streifen genau am Bildrand weg (Reste vom Freistellen, stecken in vielen PNG-Bildern)"""
    from scipy import ndimage as nd
    lab, n = nd.label(M, structure=np.ones((3, 3)))
    h, w = M.shape
    for i, s in enumerate(nd.find_objects(lab)):
        y, x = s
        if (x.stop - x.start <= 3 and (x.start == 0 or x.stop == w)) or (y.stop - y.start <= 3 and (y.start == 0 or y.stop == h)):
            M = M & (lab != i + 1)
    return M


def _calm(A):
    """Wo ist das Bild glatt (Flaeche ohne Muster)? Laub oder Gras hat am Rand auch ueberall aehnliche Helligkeit, ist aber kein Hintergrund"""
    from scipy.ndimage import uniform_filter
    n = max(3, int(round(0.012 * max(A.shape))) | 1)
    m = uniform_filter(A, n, mode='nearest')
    return np.sqrt(np.maximum(uniform_filter(A * A, n, mode='nearest') - m * m, 0.0)) < 0.018


def has_background(b64):
    """Hat das Bild einen einfarbigen oder durchsichtigen Hintergrund? (Vorschlag beim Waehlen eines Bildes)"""
    A = vc.image_array(b64)
    if A is None:
        return False
    al = vc.image_alpha(b64)
    B = background(A, al, 0.12)
    if B is None or (not B.any()) or (al is None and float(_calm(A)[B].mean()) < 0.6):
        return False
    rim = np.concatenate([B[0], B[-1], B[:, 0], B[:, -1]])
    return bool(rim.mean() > 0.6 and 0.04 < B.mean() < 0.97)


def _to_grid(A, nx, ny):
    """Bild (Zeile 0 = oben) auf nx x ny Punkte bringen, Zeile 0 = unten"""
    from PIL import Image
    im = Image.fromarray(np.asarray(A, dtype=np.float32), 'F')
    small = A.shape[1] >= nx
    im = im.resize((nx, ny), Image.BOX if small else Image.BICUBIC)
    return np.clip(np.asarray(im, dtype=np.float64), 0.0, 1.0)[::-1]


def _guided(A, r, eps):
    """glaettet Rauschen, laesst Kanten stehen (Guided Filter mit dem Bild selbst als Fuehrung)"""
    from scipy.ndimage import uniform_filter
    n = 2 * max(1, int(round(r))) + 1
    m = uniform_filter(A, n, mode='nearest')
    v = uniform_filter(A * A, n, mode='nearest') - m * m
    a = v / (v + eps)
    return uniform_filter(a, n, mode='nearest') * A + uniform_filter(m - a * m, n, mode='nearest')


_NB = [(1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (1, 2), (2, -1), (1, -2), (3, 1), (1, 3), (3, -1), (1, -3), (3, 2), (2, 3), (3, -2), (2, -3),
       (4, 1), (1, 4), (4, -1), (1, -4), (4, 3), (3, 4), (4, -3), (3, -4)]         # viele Richtungen: sonst werden Mulden und Kuppen sichtbar vieleckig


def limit_slope(H, cell, deg):
    """Flanken auf hoechstens deg (gegen die Bildebene) begrenzen: Mitte aus kleinster und groesster Flaeche mit dieser Steigung"""
    lim = math.tan(math.radians(deg)) * cell
    if float(H.max() - H.min()) < 1e-6:
        return H

    def env(A):                                                  # groesste Flaeche unter A mit begrenzter Steigung
        A = A.copy()
        for _ in range(400):
            old = A.copy()
            for dy, dx in _NB:
                s = lim * math.hypot(dx, dy)
                a = (slice(dy, None), slice(dx, None) if dx >= 0 else slice(None, dx))
                b = (slice(None, -dy or None), slice(None, -dx or None) if dx >= 0 else slice(-dx, None))
                np.minimum(A[a], A[b] + s, out=A[a])
                np.minimum(A[b], A[a] + s, out=A[b])
            if float(np.max(old - A)) < 1e-4:
                break
        return A
    return (env(H) - env(-H)) / 2.0


KNEE, PULL, WIDE, BELLY = 0.5, 1.0, 8.0, 0.15     # Woelbung: ab welcher Steigung (mal die mittlere) gestaucht wird, wie stark, wie weit, wie bauchig
WALL_MM = 0.9                                     # (mm) so weit gleicht _calm_walls die Seitenflaechen aus


def _calm_walls(H, cell, mm):
    """Seitenflaechen der Figur glaetten: Jede Bildpunkt-Stufe im Umriss zoege sich sonst als senkrechte Riffel die Wand hinunter. Die Zeichnung
    auf der Figur bleibt, denn es zaehlt nur, wo es ueber mehr als einen Millimeter steil ist."""
    from scipy import ndimage as nd
    gy, gx = np.gradient(nd.gaussian_filter(H, 0.7 / cell, mode='nearest'), cell)
    w = np.clip((np.hypot(gx, gy) - 0.8) / 0.7, 0.0, 1.0)        # ab rund 40 Grad, voll ab 56 Grad
    w = nd.gaussian_filter(nd.maximum_filter(w, max(1, int(round(0.8 / cell)))), 0.5 / cell, mode='nearest')
    return H + (nd.gaussian_filter(H, mm / cell, mode='nearest') - H) * w


def trim(d):
    """Zuschnitt, der nur das Motiv mit etwas Rand uebrig laesst -> dict der vier Werte in Prozent oder None (kein leerer Rand)"""
    q = dict(d, im_crop_l=0.0, im_crop_r=0.0, im_crop_t=0.0, im_crop_b=0.0)
    A, al = picture(q)
    B = background(A, al, float(d['bg_tol']) / 100.0)
    if B is None or B.all():
        return None
    from scipy import ndimage as nd
    lab, n = nd.label(_no_stripes(~B), structure=np.ones((3, 3)))
    area = np.bincount(lab.ravel())
    area[0] = 0
    M = (area > 0.0004 * B.size)[lab]                            # einzelne Bildpunkte zaehlen nicht
    if not M.any():
        return None
    h, w = B.shape
    y, x = np.nonzero(M.any(1))[0], np.nonzero(M.any(0))[0]
    r = 0.04 * max(y[-1] - y[0], x[-1] - x[0])
    side = [100.0 * max(0.0, v) for v in ((x[0] - r) / w, (w - 1 - x[-1] - r) / w, (y[0] - r) / h, (h - 1 - y[-1] - r) / h)]
    out = dict(zip(('im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b'), (round(float(v), 1) for v in side)))
    return None if all(abs(v - float(d[k])) < 0.1 for k, v in out.items()) else out


def width_height(d):
    """Breite und Hoehe des Bildes in mm (nach Drehen und Zuschneiden)"""
    A, _al = picture(d)
    W = float(d['width'])
    return W, W * A.shape[0] / A.shape[1]


_HKEYS = ('img', 'width', 'look', 'close', 'carve', 'rise', 'puff', 'near', 'brim', 'ink', 'faint', 'back', 'depth', 'bg', 'bg_tol', 'bg_in', 'speck', 'lift', 'smooth', 'detail', 'steep', 'fine', 'outline', 'margin') + vc.EDIT_KEYS


def field(d):
    """Das Relief als Raster -> dict(H (ny, nx) in mm ab der Bildebene, cell, W, Hm, fig = Maske des Motivs oder None, notes)"""
    key = hashlib.sha1(json.dumps([d.get(k) for k in _HKEYS]).encode()).hexdigest()
    if key in _HF:
        return _HF[key]
    from scipy import ndimage as nd
    A, al = picture(d)
    W = float(d['width'])
    Hm = W * A.shape[0] / A.shape[1]
    cell = max(CELL[int(d['fine'])], math.sqrt(W * Hm / MAX_CELLS))
    nx, ny = max(8, int(round(W / cell)) + 1), max(8, int(round(Hm / cell)) + 1)
    notes = []
    fig = None
    if d['bg'] == 'flat' or d['outline'] == 'motif':
        B = background(A, al, float(d['bg_tol']) / 100.0, bool(d['bg_in']))
        if B is None or B.mean() > 0.995:
            notes.append(T('Kein einfarbiger Hintergrund gefunden: Das ganze Bild wird zum Relief.'))
        else:
            fig = _no_stripes(~B)
            if float(d['speck']) > 0.0:                          # Spritzer und Krümel: im Guss waeren das Nadeln, die abbrechen
                lab, n = nd.label(fig, structure=np.ones((3, 3)))
                if n > 1:
                    area = np.bincount(lab.ravel()) * (W / A.shape[1]) ** 2
                    area[0] = 0.0
                    ok = area >= float(d['speck'])
                    ok[int(np.argmax(area))] = True              # das groesste Stueck bleibt immer
                    fig = ok[lab]
    use = fig if d['bg'] == 'flat' else None
    raw = A
    G = vc.image_tone(A, d, use)
    if use is not None:                                          # am Rand mischt sich im Bild Motiv und Hintergrund: das gaebe Buckel rundum.
        core = nd.distance_transform_edt(np.pad(use, 1, mode='edge'))[1:-1, 1:-1] > max(1.5, 0.35 * A.shape[1] / W)      # Darum gilt dort die Helligkeit weiter innen
        lab, n = nd.label(use, structure=np.ones((3, 3)))
        thin = np.setdiff1d(np.arange(1, n + 1), np.unique(lab[core]))
        src = core | (np.isin(lab, thin) & use)                  # duenne Striche haben kein Inneres: ihre eigene Helligkeit
        dist, idx = nd.distance_transform_edt(~src, return_indices=True)
        far = use & (dist > 3.0 * max(1.5, 0.35 * A.shape[1] / W))                   # duenne Auslaeufer dicker Flaechen
        if far.any():
            idx = nd.distance_transform_edt(~(src | far), return_distances=False, return_indices=True)
        G = G[idx[0], idx[1]]
    cx = W / (nx - 1)
    look = d['look']
    F = M = None
    if look != 'tone':
        F, M, more, D = _near(raw, al, fig, d, nx, ny, cx)
        notes += more
        look = 'scene' if M is None else 'form'
    G = _to_grid(G, nx, ny)
    if float(d['smooth']) > 0.005:
        G = _guided(G, float(d['smooth']) * 1.5 / cx, 0.004)
    betont = float(d['detail']) if d['look'] == 'tone' else 30.0             # (Regler nur bei „Flaches Relief“)
    if betont > 0.5:                                             # grosse Helligkeits-Unterschiede zuruecknehmen, feine Zeichnung betonen
        k = betont / 100.0
        base = _guided(G, 0.03 * max(W, Hm) / cx, 0.05)
        G = np.clip(0.5 + (base - 0.5) * (1.0 - 0.8 * k) + (G - base) * (1.0 + k), 0.0, 1.0)
    ink = G
    if use is not None:
        lift = float(d['lift']) / 100.0 if d['look'] == 'tone' else 0.25
        soft = nd.gaussian_filter(use.astype(float), 0.45 * A.shape[1] / W, mode='nearest')       # Rand des Motivs ohne Treppen
        G = (lift + (1.0 - lift) * G) * np.clip(_to_grid(soft, nx, ny) * 2.0 - 0.5, 0.0, 1.0)
    if float(d['smooth']) > 0.005:
        G = nd.gaussian_filter(G, float(d['smooth']) * 0.35 / cx, mode='nearest')
        ink = nd.gaussian_filter(ink, float(d['smooth']) * 0.35 / cx, mode='nearest')
    top = float(d['depth'])
    if look == 'tone':
        H = G * top
    else:
        top = float(d['rise'])
        full = np.ones(ink.shape, bool) if M is None else M > 0.5
        line = _details(ink, full, 0.028 * max(W, Hm) / cx, float(d['faint']) / 100.0)
        if M is not None:                                        # zum Umriss hin laeuft die Zeichnung aus: glatte Flanken
            line = line * M * np.clip(nd.distance_transform_edt(np.pad(full, 1, mode='edge'))[1:-1, 1:-1] * cx / max(1.5, 0.4 * float(d['brim'])), 0.0, 1.0)
        if D is not None and d.get('close') and float(d['carve']) > 0.0:
            form = _shapes(D, full, max(W, Hm) / cx, float(d['faint']) / 100.0)
            if M is not None:
                form = form * M * np.clip(nd.distance_transform_edt(np.pad(full, 1, mode='edge'))[1:-1, 1:-1] * cx / max(1.5, 0.4 * float(d['brim'])), 0.0, 1.0)
            F = F + form * float(d['carve']) / top
        H = _fit(F * top + line * float(d['ink']), full, top, M is None, cx)
        if M is not None:                                        # rundherum: das normale Relief aus hell und dunkel
            H = np.maximum(H, G * min(float(d['back']), top) * (1.0 - M))
    H = limit_slope(H, cx, float(d['steep']))
    if M is not None:
        H = _calm_walls(H, cx, WALL_MM)
    # zuletzt die Rasterstufen an steilen Flanken glaetten; ein Weichzeichner macht keine Flanke steiler
    H = np.clip(nd.gaussian_filter(H, 0.9, mode='nearest'), 0.0, top)
    if look != 'tone' and H.max() > 0.8 * top:                   # das Glaetten senkt die Spitze ein wenig: die Hoehe soll trotzdem stimmen
        H = H * (1.0 + (top / float(H.max()) - 1.0) * H / float(H.max()))
    out = dict(H=H, cell=cx, W=W, Hm=Hm, fig=fig, notes=notes, body=M)
    if len(_HF) > 3:
        _HF.clear()
    _HF[key] = out
    return out


# ------------------------------------------------------------------ raeumlich: was ist vorn, was ist hinten
def _mean_in(A, M, s):
    """Weichgezeichnet, aber nur aus der Flaeche M (sonst faerbt der Hintergrund ab)"""
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(A * M, s, mode='nearest') / np.maximum(gaussian_filter(M.astype(float), s, mode='nearest'), 1e-6)


def _details(A, M, s, faint):
    """Die Zeichnung ohne grosse helle und dunkle Flaechen, rund -1..1. faint 0..1 = schwache Stellen so weit an kraeftige angleichen"""
    L = np.where(M, A - _mean_in(A, M, s), 0.0)
    if not M.any():
        return L
    rms = math.sqrt(float(np.mean(L[M] ** 2))) + 1e-6
    if faint > 0.0:
        loc = np.sqrt(np.maximum(_mean_in(L * L, M, 1.6 * s), 0.0) + (0.3 * rms) ** 2)         # Rauschen in leeren Flaechen bleibt klein
        L = L * (rms / loc) ** faint
    return np.tanh(L / (2.2 * rms))


def _shapes(D, M, ext, faint):
    """Die feinen Formen aus der Tiefe der KI (Nase, Lippen, Lider, Straehnen, Falten), rund -1..1: in die echte Hoehe gestaucht waeren sie nur
    wenige Zehntel hoch. Grosse Stufen (Arm vor Brust) zaehlen nicht mit, sonst entstuende daneben ein Graben."""
    from scipy import ndimage as nd
    lo, hi = np.percentile(D[M], [2.0, 98.0])
    E = np.where(M, np.clip((D - lo) / max(1e-6, hi - lo), -0.2, 1.2), 0.0)
    E = np.where(M, E, _mean_in(E, M, 0.02 * ext))
    out = 0.0
    for r, w in ((0.008, 0.6), (0.018, 0.5), (0.036, 0.35)):
        L = np.where(M, E - _guided(E, r * ext, 0.03), 0.0)
        rms = math.sqrt(float(np.mean(L[M] ** 2))) + 1e-6
        loc = np.sqrt(np.maximum(_mean_in(L * L, M, 2.5 * r * ext), 0.0) + (0.25 * rms) ** 2)
        out = out + w * np.tanh(L * (rms / loc) ** (0.4 + 0.5 * faint) / (2.0 * rms))
    return out


def _fit(H, M, top, low, cell):
    """Relief samt Zeichnung in die Hoehe `top` einpassen: im Ganzen stauchen statt oben abschneiden (low = auch unten)"""
    from scipy.ndimage import gaussian_filter
    q = gaussian_filter(H, 0.35 / cell, mode='nearest')[M]       # einzelne Rasterpunkte zaehlen nicht
    a, b = (float(q.min()) if low else 0.0), float(q.max())
    a, b = min(a, 0.0), max(b, top)
    return np.clip((H - a) * (top / (b - a)), 0.0, top)


def _split(D):
    """Naehe in vorn und hinten teilen -> (Schwelle, Guete 0..1). Gesucht ist die Stufe zum Hintergrund: Laengs der Grenze springt die Naehe
    deutlich. Von mehreren guten Stufen gilt die hinterste - sonst zaehlt bei einer Person mit Helm in der Hand nur der Helm als Figur."""
    from scipy import ndimage as nd
    lo, hi = np.percentile(D, [0.5, 99.5])
    if hi - lo < 1e-6:
        return float(hi), 0.0
    E = (D - lo) / (hi - lo)
    q = max(1, int(min(E.shape) // 260))
    E = E[::q, ::q]
    w = max(2, int(round(0.012 * max(E.shape))))                 # so breit darf der Sprung sein
    step = nd.maximum_filter(E, 2 * w + 1) - nd.minimum_filter(E, 2 * w + 1)
    best = []
    for th in np.linspace(0.06, 0.94, 45):
        M = E > th
        share = float(M.mean())
        rim = M & ~nd.binary_erosion(M, border_value=1)
        if 0.03 < share < 0.93 and rim.sum() > 12:
            best.append((float(th), float(np.mean(np.minimum(step[rim], 0.45)))))
    if not best:
        return float(hi), 0.0
    v = nd.gaussian_filter1d(np.array([x[1] for x in best]), 1.0, mode='nearest')
    top = float(v.max())
    i = 0                                                        # die hinterste Stufe, die wenigstens halb so deutlich ist wie die deutlichste
    while v[i] < 0.5 * top:
        i += 1
    while i + 1 < len(v) and v[i + 1] > v[i]:
        i += 1
    a = b = i                                                    # Mitte des Bereichs, in dem sich kaum etwas aendert
    while a > 0 and v[a - 1] > 0.93 * v[i]:
        a -= 1
    while b + 1 < len(v) and v[b + 1] > 0.93 * v[i]:
        b += 1
    th = best[a][0] + 0.45 * (best[b][0] - best[a][0])
    return float(lo + th * (hi - lo)), float(v[i])


def _figure(D, al, fig, mm, near=0.0, calm=None):
    """Maske der Figur im Bild (Zeile 0 = oben) oder None, wenn sich nichts klar abhebt. mm = Millimeter je Bildpunkt,
    near -1..1 = Grenze von Hand nach hinten oder nach vorn schieben"""
    from scipy import ndimage as nd
    th, good = _split(D)
    if near:
        lo, hi = np.percentile(D, [0.5, 99.5])
        th += near * ((hi - th) if near > 0 else (th - lo))
    M = D > th
    if al is not None and fig is not None:                       # freigestellt: die Durchsichtigkeit kennt den Umriss genau
        lab, n = nd.label(fig, structure=np.ones((3, 3)))
        part = nd.mean(M, lab, np.arange(n + 1)) if n else np.zeros(1)
        M = (np.asarray(part) > 0.4)[lab] & fig
    elif fig is not None:                                        # wo das Bild breit leer ist, ist keine Figur (die KI malt sie gern weiter)
        r = max(1.0, 1.0 / mm)
        clear = nd.distance_transform_edt(np.pad(~fig if calm is None else ~fig & calm, 1, mode='edge'))[1:-1, 1:-1] > r
        M &= ~(nd.distance_transform_edt(~clear) <= r)
    M = nd.gaussian_filter(M.astype(float), max(0.6, 0.45 / mm), mode='nearest') > 0.5
    lab, n = nd.label(M)
    if n:
        area = np.bincount(lab.ravel())
        area[0] = 0
        M = (area > max(0.003 * M.size, 0.03 * area.max()))[lab]
    hole, n = nd.label(~M)                                       # Loecher zu, aber nur kleine: zwischen Arm und Koerper darf es offen sein
    if n:
        area = np.bincount(hole.ravel())
        area[0] = 0
        M |= ((area > 0) & (area < 0.0015 * M.size))[hole]
    share = float(M.mean())
    return M if (good > 0.12 or near) and 0.01 < share < 0.97 else None


def _inside(m):
    """Abstand jedes Rasterpunkts der Figur vom Umriss in Rasterschritten, ohne Treppen: gemessen zur stufenlosen Linie m = 0,5"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    from skimage import measure
    B = m > 0.5
    t = nd.distance_transform_edt(np.pad(B, 1, mode='edge'))[1:-1, 1:-1]
    P = []
    for c in measure.find_contours(m, 0.5):
        P += [c, c[:-1] + (c[1:] - c[:-1]) / 3.0, c[:-1] + (c[1:] - c[:-1]) * 2.0 / 3.0]
    if P:
        q = np.argwhere(B & (t < 60.0))
        if len(q):
            t[q[:, 0], q[:, 1]] = cKDTree(np.concatenate(P)).query(q, workers=-1)[0]
    return t


def _near(A, al, fig, d, nx, ny, cx):
    """Raeumliche Form 0..1 auf dem Raster -> (Form, Maske der Figur 0..1 oder None = ganzes Bild, Hinweise)"""
    from scipy import ndimage as nd
    notes = []
    puff = float(d['puff']) / 100.0
    h, w = A.shape
    mm = float(d['width']) / w
    try:
        # freigestellt: auf Grau statt Weiss, sonst haelt die KI helle Kleidung fuer Hintergrund
        D = dai.depth(A if al is None else A * al + 0.45 * (1.0 - al), bool(d.get('close')))
        D = np.asarray(_resize(D, w, h))
    except RuntimeError as ex:
        D = None
        notes.append(T('Zu wenig freier Arbeitsspeicher für die KI: Die Figur ist nur aus ihrem Umriss gewölbt. Andere Programme schließen und eine Einstellung ändern.')
                     if str(ex) == 'ram' else
                     T('Die KI lässt sich auf diesem PC nicht starten (%s): Die Figur ist nur aus ihrem Umriss gewölbt.') % str(ex))
        if fig is None:
            fig = np.hypot(*np.meshgrid(np.linspace(-1.05, 1.05, w), np.linspace(-1.05, 1.05, h))) < 1.0
    if D is None:
        M, F = fig, np.ones(A.shape)
    else:
        M = _figure(D, al, fig, mm, float(d['near']) / 100.0, _calm(A)) if d['look'] == 'form' else None
        if M is None and fig is not None and d['bg'] == 'flat' and d['look'] == 'form':
            M = fig                                              # die KI trennt nicht, aber das Bild selbst: alles vor dem leeren Hintergrund
        if M is None and d['look'] == 'form':
            notes.append(T('Keine einzelne Figur gefunden: Das ganze Bild ist räumlich.'))
        F = D
    if M is None:
        F = nd.gaussian_filter(_resize(F, nx, ny)[::-1], 0.3 / cx, mode='nearest')
        full, E = np.ones(F.shape, bool), None if D is None else F
        F = _spread(F, full)
        F = _bulge(F, full, puff)
        if fig is not None and d['bg'] == 'flat':                # leerer Hintergrund bleibt auch hier leer
            F = F * np.clip(nd.gaussian_filter(_resize(fig.astype(float), nx, ny)[::-1], 0.5 / cx, mode='nearest') * 2.0 - 0.5, 0.0, 1.0)
        return np.clip(F, 0.0, 1.0), None, notes, E
    core = nd.distance_transform_edt(np.pad(M, 1, mode='edge'))[1:-1, 1:-1] * mm > 0.9            # am Rand verwischt die KI vorn und hinten
    if not core.any():
        core = M
    idx = nd.distance_transform_edt(~core, return_distances=False, return_indices=True)
    F = nd.gaussian_filter(_resize(F[idx[0], idx[1]], nx, ny)[::-1], 0.35 / cx, mode='nearest')
    E = None if D is None else F
    m = nd.gaussian_filter(_resize(M.astype(float), nx, ny)[::-1], 0.5 / cx, mode='nearest')
    B = m > 0.5
    if D is None:                                                # ohne KI: wie ein Kissen, die Mitte am hoechsten
        t = _inside(m)
        F = nd.gaussian_filter(np.sqrt(np.clip(t / max(1.0, t.max()), 0.0, 1.0)), 1.5 / cx, mode='nearest')
    t = _inside(m)
    wall = t * cx * math.tan(math.radians(float(d['steep']))) / float(d['rise'])       # hoeher darf es so nah am Umriss nicht sein
    soft = np.clip(1.0 - t * cx / 3.0, 0.0, 1.0)                 # am Umriss sind die Werte nur fortgesetzt: glaetten, sonst werden die Flanken riefig
    F = F * (1.0 - soft) + _mean_in(F, B, 1.2 / cx) * soft
    F = _spread(F, B)
    F = _bulge(F, B, puff)
    if puff > 0.0:                                               # dazu bauchig: die Mitte breiter Teile steht weiter vorn als ihr Rand
        full = max(nx, ny)
        big = sum(nd.gaussian_filter(B.astype(float), k * full, mode='nearest') for k in (0.025, 0.05, 0.1)) / 3.0
        F = _spread(F + BELLY * puff * _spread(big, B), B)
    r = float(d['brim']) / cx
    if r > 1.0:                                                  # Kanten der Figur rund auslaufen lassen
        t = nd.gaussian_filter(np.clip(t / r, 0.0, 1.0), min(0.12 * r, 0.6 / cx), mode='nearest')
        F = (0.3 + 0.7 * F) * np.sqrt(np.clip(1.0 - (1.0 - t) ** 2, 0.0, 1.0))
    else:
        F = 0.3 + 0.7 * F
    if al is not None:                                           # weich ausgeblendete Stellen laufen flach aus
        gap = M & (al < 0.9)                                     # winzige Luecken mitten in der Figur aber nicht: das gaebe Trichter bis zur Platte
        lab, n = nd.label(gap, structure=np.ones((3, 3)))
        if n:
            out = np.unique(lab[nd.binary_dilation(~M, iterations=2)])
            al = np.where(gap & ~np.isin(lab, out) & (np.bincount(lab.ravel())[lab] * mm * mm < 12.0), 1.0, al)
        q = np.clip((nd.gaussian_filter(_resize(al, nx, ny)[::-1], 0.6 / cx, mode='nearest') - 0.45) / 0.5, 0.0, 1.0)
        F = F * (np.where(t * cx < 1.2, np.maximum(q, 0.6), q) if float(np.mean((al > 0.1) & (al < 0.9))) < 0.01 else q)
    return np.clip(np.minimum(F, wall), 0.0, 1.0) * B, np.clip(m * 2.0 - 0.5, 0.0, 1.0), notes, E


def _spread(F, M):
    """auf 0..1 bringen, gemessen in der Flaeche M. Ausreisser werden gestaucht, aber nie abgeschnitten: sonst sind Nasenspitze und Kinn platt"""
    lo, hi = np.percentile(F[M], [4.0, 98.0])
    t = (F - lo) / max(1e-6, hi - lo)
    t = np.where(t > 1.0, 1.0 + 0.1 * np.log1p(np.maximum(t - 1.0, 0.0) / 0.1), np.where(t < 0.0, -0.05 * np.log1p(np.maximum(-t, 0.0) / 0.05), t))
    a, b = float(t[M].min()), float(t[M].max())
    return np.clip((t - a) / max(1e-6, b - a), 0.0, 1.0)


def _bulge(F, M, p):
    """Woelbung p (0 = genau wie von der KI): Rundungen werden kraeftiger, grosse Stufen (Kinn - Hals, Haar - Stirn) kleiner. Gerechnet wird mit
    den Steigungen: Jede behaelt ihre Richtung, deshalb bleibt eine Nasenspitze die Spitze, und an Stufen entsteht kein Wulst."""
    from scipy import fft
    from scipy import ndimage as nd
    if p <= 0.0:
        return F
    ny, nx = F.shape
    if not M.all():                                              # ausserhalb der Figur: ihre naechste Hoehe, damit der Umriss keine Stufe ist
        i = nd.distance_transform_edt(~M, return_distances=False, return_indices=True)
        F = F[i[0], i[1]]
    gx, gy = np.diff(F, axis=1), np.diff(F, axis=0)
    s = np.hypot(np.pad(gx, ((0, 0), (0, 1))), np.pad(gy, ((0, 1), (0, 0))))
    s = nd.gaussian_filter(s, 0.004 * max(nx, ny), mode='nearest')
    a = KNEE * float(np.median(s[M])) + 1e-9
    k = (1.0 + (s / a) ** 2) ** (-0.5 * (PULL * p / (0.6 + p)))
    gx = gx * 0.5 * (k[:, 1:] + k[:, :-1])
    gy = gy * 0.5 * (k[1:] + k[:-1])
    div = np.zeros(F.shape)
    div[:, :-1] += gx
    div[:, 1:] -= gx
    div[:-1] += gy
    div[1:] -= gy
    w = 2.0 * np.cos(np.pi * np.arange(nx) / nx)[None, :] + 2.0 * np.cos(np.pi * np.arange(ny) / ny)[:, None] - 4.0
    w[0, 0] = 1.0
    w = w - p * (WIDE / max(nx, ny)) ** 2                        # ganz breite Unterschiede (Haar weit vorn, Hals weit hinten) treten zurueck
    q = fft.dctn(div, type=2, norm='ortho', workers=-1) / w
    q[0, 0] = 0.0
    return _spread(fft.idctn(q, type=2, norm='ortho', workers=-1), M)


def _resize(A, nx, ny):
    from PIL import Image
    return np.asarray(Image.fromarray(np.asarray(A, np.float32), 'F').resize((nx, ny), Image.BICUBIC), np.float64)


# ------------------------------------------------------------------ Koerper
def _man(V, F):
    M = mf.Manifold(mf.Mesh(vert_properties=np.asarray(V, dtype=np.float32), tri_verts=np.asarray(F, dtype=np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise MechError(T('Das Relief ließ sich mit diesen Maßen nicht aufbauen.'))
    return M


def _front_solid(R, low, pad):
    """Koerper unter der Relief-Flaeche, unten bei z = low, ringsum um pad breiter als das Bild (Randwerte laufen weiter)"""
    H, W, Hm = R['H'], R['W'], R['Hm']
    ny, nx = H.shape
    x = np.concatenate([[-W / 2.0 - pad], np.linspace(-W / 2.0, W / 2.0, nx), [W / 2.0 + pad]])
    y = np.concatenate([[-pad], np.linspace(0.0, Hm, ny), [Hm + pad]])
    Z = np.pad(H, 1, mode='edge')
    ny, nx = Z.shape
    X, Y = np.meshgrid(x, y)
    top = np.stack([X, Y, Z], -1).reshape(-1, 3)
    I = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, e = I[:-1, :-1].ravel(), I[:-1, 1:].ravel(), I[1:, 1:].ravel(), I[1:, :-1].ravel()
    za, zb, zc, ze = Z[:-1, :-1].ravel(), Z[:-1, 1:].ravel(), Z[1:, 1:].ravel(), Z[1:, :-1].ravel()
    d1 = (np.abs(za - zc) <= np.abs(zb - ze))[:, None]           # die kuerzere Diagonale: weniger Zacken an schraegen Kanten
    T1 = np.where(d1, np.stack([a, b, c], -1), np.stack([a, b, e], -1))
    T2 = np.where(d1, np.stack([a, c, e], -1), np.stack([b, c, e], -1))
    ring = np.concatenate([I[0, :-1], I[:-1, -1], I[-1, :0:-1], I[:0:-1, 0]])       # Rand gegen den Uhrzeigersinn
    m = len(ring)
    n0 = nx * ny
    foot = top[ring].copy()
    foot[:, 2] = low
    r0, r1 = np.arange(m), np.roll(np.arange(m), -1)
    side = np.concatenate([np.stack([ring[r0], n0 + r0, n0 + r1], -1), np.stack([ring[r0], n0 + r1, ring[r1]], -1)])
    mid = n0 + m
    bot = np.stack([np.full(m, mid), n0 + r1, n0 + r0], -1)
    V = np.concatenate([top, foot, [[0.0, Hm / 2.0, low]]])
    return _man(V, np.concatenate([T1, T2, side, bot]))


def _loft(P, layers):
    """Koerper aus einem Ring P (gegen den Uhrzeigersinn) mit gleich vielen Punkten je Schicht: layers = [(Punkte, z), ...] von unten nach oben"""
    m = len(P)
    V, F = [], []
    for q, z in layers:
        V.append(np.column_stack([q, np.full(m, z)]))
    r0 = np.arange(m)
    r1 = np.roll(r0, -1)
    for k in range(len(layers) - 1):
        o0, o1 = k * m, (k + 1) * m
        F += [np.stack([o0 + r0, o0 + r1, o1 + r1], -1), np.stack([o0 + r0, o1 + r1, o1 + r0], -1)]
    cap0 = np.asarray(mf.triangulate([layers[0][0].astype(np.float64)]), dtype=np.int64)
    cap1 = np.asarray(mf.triangulate([layers[-1][0].astype(np.float64)]), dtype=np.int64)
    F += [cap0[:, ::-1], cap1 + (len(layers) - 1) * m]
    return _man(np.concatenate(V), np.concatenate(F))


def _normals(P):
    """Verschiebung je Ecke fuer 1 mm Versatz nach aussen (Ring gegen den Uhrzeigersinn)"""
    e = np.roll(P, -1, 0) - P
    e = e / np.maximum(np.linalg.norm(e, axis=1), 1e-12)[:, None]
    n = np.stack([e[:, 1], -e[:, 0]], -1)
    b = n + np.roll(n, 1, 0)
    q = np.sum(b * n, axis=1)
    return b / np.maximum(q, 0.3)[:, None]


def _rounded(x0, y0, x1, y1, r, seg=12):
    """Rechteck mit runden Ecken als Ring"""
    r = max(0.0, min(float(r), (x1 - x0) / 2.0 - 0.01, (y1 - y0) / 2.0 - 0.01))
    if r < 0.02:
        return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)
    out = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90.0), (x1 - r, y1 - r, 0.0), (x0 + r, y1 - r, 90.0), (x0 + r, y0 + r, 180.0)):
        a = np.radians(a0 + np.linspace(0.0, 90.0, seg + 1))
        out.append(np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], -1))
    P = np.concatenate(out)
    return P[np.linalg.norm(P - np.roll(P, 1, 0), axis=1) > 1e-6]


def outline(d, R):
    """Umriss des Bildes als Ring (gegen den Uhrzeigersinn) -> (Punkte, Hinweise)"""
    W, Hm = R['W'], R['Hm']
    kind = d['outline']
    if kind == 'oval':
        a = np.linspace(0.0, 2.0 * math.pi, 180, endpoint=False)
        return np.stack([W / 2.0 * np.cos(a), Hm / 2.0 + Hm / 2.0 * np.sin(a)], -1), []
    if kind == 'motif' and R['fig'] is not None:
        P, lost = _motif(R['fig'], W, Hm, float(d['margin']))
        if P is not None:
            return P, ([T('%d lose Teile des Motivs liegen außerhalb und fallen weg. Mehr „Rand um das Motiv“ holt sie herein.') % lost] if lost else [])
    return _rounded(-W / 2.0, 0.0, W / 2.0, Hm, float(d['corner'])), []


def _motif(fig, W, Hm, margin):
    """Umriss um das Motiv mit Rand: groesstes zusammenhaengendes Stueck, ohne Loecher, ohne enge Kerben. -> (Ring, Zahl der verlorenen Teile)"""
    import shapely
    from shapely.geometry import MultiPolygon, Polygon
    from skimage import measure
    h, w = fig.shape
    k = W / w
    M = np.pad(fig.astype(float), 1)
    polys = []
    for c in measure.find_contours(M, 0.5):
        if len(c) > 8:
            p = Polygon(np.stack([(c[:, 1] - 0.5) * k - W / 2.0, Hm - (c[:, 0] - 0.5) * k], -1)).buffer(0)
            if p.area > 0.2:
                polys.append(p)
    if not polys:
        return None, 0
    U = shapely.unary_union(polys)
    r = max(1.5, 0.02 * max(W, Hm))
    G = U.buffer(margin + r).buffer(-2.0 * r).buffer(r)          # enge Kerben zu, spitze Zipfel weg: alle Rundungen mindestens r
    if G.is_empty:
        return None, 0
    parts = list(G.geoms) if isinstance(G, MultiPolygon) else [G]
    best = max(parts, key=lambda q: q.area)
    lost = sum(1 for q in polys if q.representative_point().distance(best) > 0.0)
    L = Polygon(best.exterior).exterior
    n = int(max(60, min(1600, L.length / 0.6)))
    P = np.array([L.interpolate(t, normalized=True).coords[0] for t in np.arange(n) / n])
    if Polygon(P).exterior.is_ccw is False:
        P = P[::-1]
    return P, lost


def _rot(M, R3):
    return M.transform(np.column_stack([R3, np.zeros(3)]))


def shape_params(d, Hm):
    """Trapez: Masse und Winkel -> dict(stand, t0 unten, t1 oben, a = Winkel der Rueckseite, lean = Neigung nach hinten, draft)"""
    stand = d['stand'] == 'stand' and d['outline'] == 'rect'
    t1 = float(d['thick'])
    if not stand:
        return dict(stand=False, t0=t1, t1=t1, a=0.0, lean=0.0, cut=False)
    t0 = min(max(float(d['foot']), t1 + 0.5), t1 + 0.6 * Hm)     # hoechstens rund 31 Grad, sonst wird aus dem Bild ein Klotz
    a = math.degrees(math.atan2(t0 - t1, Hm))
    lean = float(d['lean'])
    cut = False
    if d['kind'] == 'pos' and lean > max(0.0, a - float(d['draft'])) + 1e-9:       # starre Form: die Standflaeche darf nicht hinterschnitten sein
        lean, cut = max(0.0, a - float(d['draft'])), True
    return dict(stand=True, t0=t0, t1=t1, a=a, lean=lean, cut=cut)


def cast_solid(d, R, P, s, ext=0.0):
    """Der fertige Guss in seinen eigenen Achsen (siehe oben). ext = so viel dicker nach hinten: zum Ausschneiden und Verschmelzen, damit
    dort nie zwei Flaechen genau aufeinander liegen (sonst bleiben hauchduenne Reste)"""
    W, Hm = R['W'], R['Hm']
    dr = math.radians(float(d['draft']))
    td = math.tan(dr)
    depth = float(R['H'].max())
    tmax = max(s['t0'], s['t1'])
    F = _front_solid(R, -(ext * 1.3 + tmax * 1.2 + Hm * math.sin(math.radians(s['a'])) + 5.0), 2.0 * tmax * td + 8.0)
    if not s['stand']:
        N = _normals(P)
        up = depth + 0.5
        S = _loft(P, [(P + N * (s['t1'] + ext) * td, -s['t1'] - ext), (P - N * up * td, up)])
        return F ^ S
    a, le = math.radians(s['a']), math.radians(s['lean'])
    C = F
    for sx in (1.0, -1.0):                                       # links und rechts: oeffnen sich nach hinten
        n = (-sx * math.cos(dr), 0.0, -math.sin(dr))
        C = C.trim_by_plane(n, n[0] * sx * W / 2.0)
    n = (0.0, -math.cos(a + dr), -math.sin(a + dr))              # oben: Schraege gegen die Richtung, in der der Guss herausgezogen wird
    C = C.trim_by_plane(n, n[1] * Hm)
    C = C.trim_by_plane((0.0, math.cos(le), math.sin(le)), 0.0)  # Standflaeche
    return C.trim_by_plane(_back_n(s, Hm), _back_o(s, Hm) - ext)


def _back_n(s, Hm):
    """Rueckseite: Normale zum Betrachter hin"""
    a = math.radians(s['a'])
    return (0.0, -math.sin(a), math.cos(a))


def _back_o(s, Hm):
    return -s['t0'] * math.cos(math.radians(s['a']))


def _Rx(deg):
    c, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -si], [0.0, si, c]])


FLIP = np.diag([-1.0, 1.0, -1.0])                                # umgedreht: Bild nach unten, echte Drehung um y


def _prism(P, z0, z1):
    return _loft(P, [(P, z0), (P, z1)])


def _xy_ring(M):
    """groesster Umriss des Koerpers von oben gesehen (huellendes Rechteck)"""
    b = M.bounding_box()
    return b[0], b[1], b[3], b[4]


def _grow(P, d, soft=0.0):
    """Umriss um d nach aussen, ohne Ueberschneidungen, gegen den Uhrzeigersinn. soft = Buchten mit diesem Radius ausrunden: Danach laesst sich
    der Umriss noch um bis zu soft nach aussen schieben, ohne dass sich eine Bucht faltet"""
    from shapely.geometry import Polygon
    q = Polygon(P).buffer(d, quad_segs=16)
    if soft > 0.0:
        q = Polygon(q.exterior).buffer(soft, quad_segs=24).buffer(-soft, quad_segs=24)
    A = np.asarray(Polygon(q.exterior).simplify(0.01).exterior.coords)[:-1]
    return A if Polygon(A).exterior.is_ccw else A[::-1]


def reserve(v):
    """Zuschlag auf die Fuellmenge, die auf der Form steht: Reste bleiben im Becher (wie bei den anderen Gussformen 4 bis 10, winzige weniger)"""
    return int(min(10, max(min(4, math.ceil(0.5 * v)), math.ceil(0.05 * v))))


def _amount(v):
    n = int(math.ceil(v - 1e-9))
    return n + reserve(n)


def _solid(M, least=0.05):
    """Ohne lose Splitter (unter `least` mm3), wie sie an engen Buchten eines Motiv-Umrisses entstehen koennen"""
    q = M.decompose()
    if len(q) < 2:
        return M
    q = [x for x in q if x.volume() > least]
    return mf.Manifold.compose(q) if q else M


def _rim(CX, s, Hm, w, up):
    """Was ueber der Fuellhoehe liegt, in den Achsen des Gusses: der Umriss seiner Rueckseite, um w breiter, `up` hoch"""
    o = _back_o(s, Hm)
    q = _rot(CX, _Rx(-s['a'])).slice(o).offset(w, mf.JoinType.Round, 2.0, 32)
    return _rot(mf.Manifold.extrude(q, up).translate((0.0, 0.0, o - up)), _Rx(s['a']))


def _side_text(P, txt, z_of, tilt=0.0, inside=False):
    """Schrift aussen auf der Seite: P = Umriss (gegen den Uhrzeigersinn) bei z = 0, z_of(y) = (unten, oben) der freien Hoehe, tilt = Zunahme des
    Umrisses je mm Hoehe. Gesucht ist eine flache Stelle, am liebsten vorn; lieber etwas kleiner als ueber einen Knick. inside = fuer die Innenwand eines Kastens: Der Abdruck im Silikon
    liest sich richtig, wenn die Silikonform umgedreht liegt. -> Koerper oder None"""
    from . import negmold as nm
    ref = nm._text_cs(txt, 10.0)
    if ref is None:
        return None
    L = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
    c = np.concatenate([[0.0], np.cumsum(L)])
    n = int(max(80, min(1500, c[-1] / 0.5)))
    t = np.arange(n) * c[-1] / n
    Q = np.concatenate([P, P[:1]])
    Q = np.stack([np.interp(t, c, Q[:, 0]), np.interp(t, c, Q[:, 1])], -1)
    e = np.roll(Q, -1, 0) - np.roll(Q, 1, 0)
    e /= np.maximum(np.linalg.norm(e, axis=1), 1e-9)[:, None]
    xm = (P[:, 0].min() + P[:, 0].max()) / 2.0
    best = None
    for h in np.arange(TXT_H[0], TXT_H[1] - 1e-9, -0.5):
        half = ref[1] / 10.0 * h / 2.0 + TXT_M
        k = int(math.ceil(half * n / c[-1]))
        if 2 * k + 1 > n // 2:
            continue
        ix = (np.arange(n)[:, None] + np.arange(-k, k + 1)[None, :]) % n
        cosm = np.einsum('ijk,ik->ij', e[ix], e).min(1)          # wie weit dreht sich die Wand unter der Schrift weg
        lo, hi = z_of(Q[ix, 1])
        lo, hi = np.max(lo, axis=1), np.min(hi, axis=1)
        ok = (cosm > math.cos(math.radians(35.0))) & (hi - lo > h + 2.0 * TXT_M)
        if not ok.any():
            continue
        cost = 5.0 * (1.0 - cosm) + 0.7 * (1.0 - e[:, 0]) + 0.004 * np.abs(Q[:, 0] - xm) + 0.06 * (TXT_H[0] - h)       # (e zeigt vorn nach +x)
        i = int(np.argmin(np.where(ok, cost, 1e9)))
        if best is None or cost[i] < best[0] - 1e-9:
            best = (float(cost[i]), h, i, ix[i], lo[i], hi[i])
    if best is None:
        return None
    _c, h, i, ii, lo, hi = best
    cs = nm._text_cs(txt, h)[0]
    u, v = e[i], np.array([e[i][1], -e[i][0]])               # Laufrichtung der Schrift, nach aussen
    d = (Q[ii] - Q[i]) @ v
    zm = (lo + hi) / 2.0
    reach = abs(tilt) * (abs(zm) + h) + 2.0
    a, b = float(d.min()) - reach, float(d.max()) + reach
    f = -1.0 if inside else 1.0
    R = np.column_stack([f * np.array([u[0], u[1], 0.0]), f * np.array([0.0, 0.0, 1.0]), np.array([v[0], v[1], 0.0]),
                         np.array([Q[i][0] + a * v[0], Q[i][1] + a * v[1], zm])])
    N = _normals(P)
    z0, z1 = zm - h, zm + h

    def ring(off):
        return _loft(P, [(P + N * (off + z0 * tilt), z0), (P + N * (off + z1 * tilt), z1)])
    band = ring(0.1) - ring(-TXT_D - 0.1) if inside else ring(TXT_D) - ring(-0.1)
    T3 = mf.Manifold.extrude(cs, b - a).transform(R) ^ band
    T3 = _solid(T3)
    return None if T3.is_empty() else T3


def _wedge(x0, x1, L, a, solid):
    """Keil unter der Form: hebt die Oberkante des Bildes an, damit die Oeffnung waagerecht steht. Anschlag an der tiefen Seite.
    solid = volle Auflage (Silikon biegt sich durch), sonst reicht ein Rahmen."""
    c, si = math.cos(math.radians(a)), math.sin(math.radians(a))
    h0 = 2.0
    prof = np.array([[0.0, 0.0], [L * c, 0.0], [L * c, h0 + L * si], [0.0, h0]])
    w = x1 - x0

    def bar(pts, xa, xb):
        V = np.concatenate([np.column_stack([np.full(len(pts), x), pts]) for x in (xa, xb)])
        return mf.Manifold.hull_points(V)
    K = bar(prof, x0, x1)
    if not solid and w > 50.0 and L * c > 50.0:
        K = K - mf.Manifold.cube((w - 24.0, L * c - 24.0, h0 + L + 10.0)).translate((x0 + 12.0, 12.0, -1.0))
    return K + bar(np.array([[-4.0, 0.0], [0.05, 0.0], [0.05, h0 + 4.0], [-4.0, h0 + 4.0]]), x0, x1)


def _inertia(M):
    """Schwerpunkt eines geschlossenen Koerpers"""
    from . import hollow as hw
    A = hw.arrays_of(M)
    v = np.einsum('ij,ij->i', A[:, 0], np.cross(A[:, 1], A[:, 2]))
    return (A.sum(1) * v[:, None]).sum(0) / 4.0 / v.sum()


def upright(C, s):
    """Der fertige Guss, wie er steht (Bild nach vorn = -y)"""
    return _rot(C, _Rx(90.0 - (s['lean'] if s['stand'] else 0.0)) @ np.eye(3))


def tip_angles(C, s):
    """Um wie viel Grad laesst sich das stehende Bild kippen, bevor es faellt -> (nach vorn, nach hinten)"""
    U = upright(C, s)
    b = U.bounding_box()
    c = _inertia(U)
    from . import hollow as hw
    A = hw.arrays_of(U).reshape(-1, 3)
    f = A[A[:, 2] < b[2] + 0.05][:, 1]                           # Punkte, die aufliegen (y = Tiefe, vorn = -y)
    h = c[2] - b[2]
    return math.degrees(math.atan2(c[1] - f.min(), h)), math.degrees(math.atan2(f.max() - c[1], h))


def relief(d):
    """-> dict(parts, facts, notes, asm) wie die anderen Generatoren; asm = weitere Koerper fuer die Vorschau"""
    R = field(d)
    notes = list(R['notes'])
    W, Hm = R['W'], R['Hm']
    P, more = outline(d, R)
    notes += more
    s = shape_params(d, Hm)
    C = cast_solid(d, R, P, s)
    if C.is_empty():
        raise MechError(T('Das Relief ließ sich mit diesen Maßen nicht aufbauen.'))
    C, CX = C.simplify(0.004), cast_solid(d, R, P, s, 1.0)
    kind = d['kind']
    lay = d['lay_p'] if kind == 'pos' else d['lay_n']
    tilt = s['a'] if s['stand'] and (kind == 'plain' or lay == 'one') else 0.0      # so weit wird der Guss in der Form gekippt
    parts, sil = [], None
    vol = C.volume() / 1000.0
    dr = math.tan(math.radians(float(d['draft'])))
    cb = C.bounding_box()
    mark = float(d['mark']) if kind != 'plain' else 0.0          # so weit steht der Rand ueber der Fuellhoehe
    st = STEP if mark > 0.0 else 0.0
    rim = _rim(CX, s, Hm, st, mark + 1.0) if mark > 0.0 else mf.Manifold()
    said, label = [], True
    facts = [(T('Bild'), T('%s × %s mm, Relief %s mm tief') % (_num(W, 1), _num(Hm, 1), _num(float(R['H'].max() - R['H'].min()), 2)))]
    if kind == 'plain':
        M = _rot(C, _Rx(-tilt))
        parts.append(dict(mesh=M, color=d['color'], name=T('Relief')))
    elif kind == 'pos':
        Q = _Rx(tilt) @ FLIP                                     # Bild nach unten; Oeffnung oben
        gb = _rot(C, Q).bounding_box()
        base = gb[2] - float(d['floor'])
        wl = float(d['wall']) + st                               # die Breite des Rahmens gilt oben am Rand
        if d['outline'] == 'rect' or s['stand']:
            O = _rounded(gb[0] - wl, gb[1] - wl, gb[3] + wl, gb[4] + wl, TOP_IN)
        else:                                                    # Umriss folgt dem Bild (seitenverkehrt)
            q = P + _normals(P) * s['t1'] * dr
            O = _grow(np.column_stack([-q[:, 0], q[:, 1]])[::-1], wl, 4.0)
        slant = s['stand'] and tilt == 0.0
        if slant:                                                # Bild waagerecht: der Rand ist schraeg wie die Rueckseite des Gusses
            nb, off = _rot_vec(FLIP, _back_n(s, Hm)), _back_o(s, Hm) - mark
            B = _prism(O, base, gb[5] + mark + (wl + 2.0)).trim_by_plane(nb, off)
        else:
            nb, off = (0.0, 0.0, -1.0), -gb[5] - mark
            B = _prism(O, base, gb[5] + mark)
        bb = B.bounding_box()
        if d['fill_text']:                                       # beim Keil stoesst die Seite unten an seinen Anschlag: Schrift darueber
            label = _side_text(O, '%d ml' % _amount(vol), lambda y: (np.full(np.shape(y), base + (5.0 if slant else 0.0)), (off - nb[1] * y) / nb[2]))
            if label is not None:
                B = B + label
        M = B - (_rot(CX, Q) + _rot(rim, Q))
        parts.append(dict(mesh=M, color=d['color'], name=T('Gussform')))
        if slant:
            parts.append(dict(mesh=_wedge(bb[0], bb[3], bb[4] - bb[1], s['a'], False), color=d['color'], name=T('Keil')))
        said.append('%d ml' % _amount(vol))
    else:
        Q = _Rx(-tilt)                                           # Bild nach oben, wie es spaeter aussieht
        gb = _rot(C, Q).bounding_box()
        sw, sf, wl, fl = float(d['sil_wall']), float(d['sil_floor']), float(d['wall_n']), float(d['floor'])
        zt = gb[5] + sf                                          # so hoch steht das Silikon
        if d['outline'] == 'rect' or s['stand']:
            I = _rounded(gb[0] - sw, gb[1] - sw, gb[3] + sw, gb[4] + sw, max(1.0, sw * 0.6))
        else:
            I = _grow(P + _normals(P) * s['t1'] * dr, sw, (zt + 1.0 - gb[2] + mark) * dr + wl + st + 2.0)
        N = _normals(I)
        z0 = gb[2] - mark
        slant = s['stand'] and tilt == 0.0
        nb, off = _back_n(s, Hm), _back_o(s, Hm) - mark
        if slant:                                                # Boden der Rinne schraeg wie die Rueckseite des Gusses, auch unter dem Rand
            z0 = -s['t0'] - mark * 1.2 - (sw + 1.0) * math.tan(math.radians(s['a'])) - 0.5
        K = _loft(I, [(I, z0), (I + N * (zt - z0) * dr, zt)])
        up = _loft(I, [(I, z0), (I + N * (zt + 1.0 - z0) * dr, zt + 1.0)])         # zum Ausschneiden etwas hoeher
        if slant:
            K, up = K.trim_by_plane(nb, off), up.trim_by_plane(nb, off)
        kb = K.bounding_box()
        top = I + N * (zt - z0) * dr
        O = _grow(top, wl + st)
        zb = kb[2] - max(fl, 1.0)
        B = _prism(O, zb, zt + mark) - up
        if mark > 0.0:
            B = B - _prism(_grow(top, st), zt, zt + mark + 1.0)
        G = _rot(CX, Q) + _rot(rim, Q)
        sil = K - G
        if d['fill_text']:
            # innen: wie viel spaeter in die Silikonform kommt - die Zahl drueckt sich in ihre Seite ein
            inner = _side_text(I - N * z0 * dr, '%d ml' % _amount(vol), lambda y: (np.maximum((off - nb[1] * y) / nb[2], z0) if slant else np.full(np.shape(y), z0),
                                                                                      np.full(np.shape(y), zt)), dr, True)
            if inner is not None:
                B, sil = B + inner, sil - inner
        sv = sil.volume() / 1000.0
        rho = float(d['density'])
        if d['fill_text']:
            label = _side_text(O, '%d g' % _amount(sv * rho), lambda y: (np.full(np.shape(y), zb), np.full(np.shape(y), zt + mark)))
            if label is not None:
                B = B + label
        M, sil = B + G, _solid(sil)
        parts.append(dict(mesh=M, color=d['color'], name=T('Gießkasten')))
        if slant:
            parts.append(dict(mesh=_wedge(-kb[3], -kb[0], kb[4] - kb[1], s['a'], True), color=d['color'], name=T('Keil')))
        facts.append((T('Silikon'), T('%s ml, etwa %s g') % (_num(sv, 0), _num(sv * rho, 0))))
        said += [T('%d g Silikon') % _amount(sv * rho), T('%d ml in der Silikonform') % _amount(vol)]
        if min(sw, sf) < SILICONE_MIN:
            notes.append(T('Silikon unter %s mm ist lappig und reißt leicht.') % _num(SILICONE_MIN, 0))
    for p in parts[:1]:
        p['mesh'] = _solid(p['mesh'].simplify(0.004))
        if p['mesh'].is_empty() or p['mesh'].status() != mf.Error.NoError:
            raise MechError(T('Das Relief ließ sich mit diesen Maßen nicht aufbauen.'))
    facts.append((T('Gips oder Wachs') if kind != 'plain' else T('Volumen'), '%s ml' % _num(vol, 0 if vol >= 10.0 else 1)))
    if kind != 'plain':
        v = _amount(vol)
        facts.append((T('Gips anmischen'), T('etwa %d g Gips und %d ml Wasser (Packung beachten)') % (5 * math.ceil(v * GIPS_G / 5.0), 5 * math.ceil(v * GIPS_W / 5.0))))
        if d['fill_text'] and label is not None:
            facts.append((T('Auf der Form steht'), T('%s (mit etwas Reserve)') % ', '.join(said)))
        elif d['fill_text']:
            notes.append(T('Für die Füllmenge ist an der Seite kein Platz.'))
    if s['stand']:
        fw, bw = tip_angles(C, s)
        facts.append((T('Kippt erst ab'), T('%s° nach vorn, %s° nach hinten') % (_num(fw, 1), _num(bw, 1))))
        if min(fw, bw) < 5.0:
            notes.append(T('Das Bild steht wackelig: „Dicke unten“ vergrößern oder die Neigung ändern.'))
        if s['cut'] and float(d['lean']) - s['lean'] > 0.05:
            notes.append(T('Neigung auf %s° begrenzt, sonst klemmt der Guss in der starren Form. Mehr geht mit größerer „Dicke unten“.') % _num(s['lean'], 1))
    # nebeneinander auf die Platte legen
    x = 0.0
    for p in parts:
        b = p['mesh'].bounding_box()
        p['mesh'] = p['mesh'].translate((x - b[0], -(b[1] + b[4]) / 2.0, -b[2]))
        x += b[3] - b[0] + 5.0
    asm = dict(cast=upright(C, s), sil=None if sil is None else _rot(sil, _Rx(90.0) @ np.eye(3)), raw=C, rawsil=sil, s=s, tilt=tilt, box=cb)
    return dict(parts=parts, facts=facts, notes=notes, asm=asm)


def _rot_vec(R3, v):
    return tuple(float(q) for q in np.asarray(R3) @ np.asarray(v))
