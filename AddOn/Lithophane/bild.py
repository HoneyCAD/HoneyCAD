# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bild eines Lithophans (ohne Tk): laden, bearbeiten, auf die Form legen.

Das Bild steckt mit in den Einstellungen (WebP, base64), damit das Projekt auch ohne die Datei vollstaendig ist. Bearbeitet wird mit denselben
Werten wie bei Vase und Relief (im_rot, im_crop_l ...), nur in Farbe."""
import base64
import functools
import hashlib
import io
import math
import os

import numpy as np

from hc import vasecalc as vc
from hc.gearcalc import MechError
from hc.i18n import T

MAX = 1400                                       # Bildpunkte der laengeren Seite im Projekt
HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = {'': 'beispiel.webp', 'mond': 'mond.webp'}


def _text(im):
    buf = io.BytesIO()
    try:
        im.save(buf, 'WEBP', quality=90, method=4)
    except Exception:   # noqa - WebP fehlt in dieser Python-Umgebung
        buf = io.BytesIO()
        im.save(buf, 'PNG', optimize=True)
    return base64.b64encode(buf.getvalue()).decode('ascii')


def oeffne(path):
    """Bilddatei aufrecht, RGB oder RGBA, hoechstens MAX Punkte"""
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as im:
            im.load()
            im = ImageOps.exif_transpose(im)
        if im.mode[:1] in 'IF':                                  # 16 Bit (Tiefenkarten, Mondkarten)
            a = np.asarray(im, dtype=np.float64)
            top = 65535.0 if im.mode[0] == 'I' and a.max() > 255.0 else max(1.0, float(a.max())) if im.mode[0] == 'F' else 255.0
            im = Image.fromarray(np.clip(a / top * 255.0 + 0.5, 0, 255).astype(np.uint8))
        klar = im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info
        im = im.convert('RGBA' if klar else 'RGB')
    except Exception as ex:   # noqa
        raise MechError(T('Das Bild ließ sich nicht lesen (%s).') % (str(ex)[:80]))
    if min(im.size) < 4:
        raise MechError(T('Das Bild ist zu klein.'))
    if max(im.size) > MAX:
        im.thumbnail((MAX, MAX), Image.LANCZOS)
    return im


def lade(path):
    """-> Text fuer die Einstellungen"""
    return _text(oeffne(path))


def nebeneinander(paths, ratio, gap=0.02, ring=False):
    """Mehrere Bilder zu einem Streifen: jedes fuellt ein Feld mit dem Verhaeltnis ratio (Breite : Hoehe), was uebersteht, faellt weg; dazwischen ein
    heller Steg -> Text"""
    from PIL import Image
    n = len(paths)
    h = int(min(900, MAX * 1.6 / max(0.05, ratio * n)))
    w = max(8, int(round(h * ratio)))
    g = max(1, int(round(w * gap)))
    out = Image.new('RGB', ((w + g) * n - (0 if ring else g), h), (255, 255, 255))      # rundum: auch zwischen dem letzten und dem ersten
    for i, p in enumerate(paths):
        im = oeffne(p)
        if im.mode == 'RGBA':
            bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg.convert('RGB')
        k = max(w / im.size[0], h / im.size[1])
        im = im.resize((max(w, int(round(im.size[0] * k))), max(h, int(round(im.size[1] * k)))), Image.LANCZOS)
        x, y = (im.size[0] - w) // 2, (im.size[1] - h) // 2
        out.paste(im.crop((x, y, x + w, y + h)), ((g // 2 if ring else 0) + i * (w + g), 0))
    return _text(out)


@functools.lru_cache(maxsize=4)
def _roh(b64, sample):
    """-> (RGB (h, w, 3) 0 .. 1, Deckung (h, w) oder None)"""
    if sample == 'leer' and not b64:                             # grober Entwurf beim Einfügen: eine helle Fläche im Format des Beispielbilds
        return np.ones((18, 28, 3)), None
    from PIL import Image
    try:
        if b64:
            im = Image.open(io.BytesIO(base64.b64decode(b64)))
        else:
            from hc import aero
            im = Image.open(os.path.join(aero._asset_dir(), 'biene_hinweis.png') if sample == 'biene' else os.path.join(HERE, SAMPLES.get(sample, SAMPLES[''])))
        im.load()
    except Exception as ex:   # noqa
        raise MechError(T('Das Bild ließ sich nicht lesen (%s).') % (str(ex)[:80]))
    al = None
    if im.mode == 'RGBA':
        al = np.asarray(im.getchannel('A'), dtype=np.float32) / 255.0
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
        if al.min() > 0.99:
            al = None
    return np.asarray(im.convert('RGB'), dtype=np.float32) / 255.0, al


GEOM = ('im_rot', 'im_flip', 'im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b')
TONE = ('im_auto', 'im_bright', 'im_contrast', 'im_gamma', 'im_invert', 'im_levels')


def _dreh(A, d):
    """drehen, spiegeln, zuschneiden (wie vasecalc.image_geom, auch fuer Farbe)"""
    A = np.rot90(A, int(d['im_rot']) // 90 % 4)
    if d['im_flip']:
        A = A[:, ::-1]
    h, w = A.shape[:2]
    x0, x1 = int(round(w * d['im_crop_l'] / 100.0)), w - int(round(w * d['im_crop_r'] / 100.0))
    y0, y1 = int(round(h * d['im_crop_t'] / 100.0)), h - int(round(h * d['im_crop_b'] / 100.0))
    return A[y0:y1, x0:x1] if x1 - x0 >= 4 and y1 - y0 >= 4 else A


_FERTIG = {}


def fertig(d):
    """Das bearbeitete Bild -> dict(rgb (h, w, 3), g (h, w) Helligkeit 0 .. 1, al Deckung oder None)"""
    key = hashlib.sha1(repr([d.get('img'), d.get('sample')] + [d[k] for k in GEOM + TONE]).encode()).hexdigest()
    if key in _FERTIG:
        return _FERTIG[key]
    from . import optik
    A, al = _roh(d.get('img') or '', d.get('sample') or '')
    A = _dreh(A, d)
    al = None if al is None else _dreh(al, d)
    g0 = optik.grey(A)
    g = vc.image_tone(g0, dict(d, im_blur=0.0), None if al is None or not (al > 0.5).any() else al > 0.5)
    if d['im_invert']:                                           # Negativ: auch die Farben
        A = 1.0 - A
        g0 = optik.grey(A)
    f = (g + 0.02) / (g0 + 0.02)                                 # Helligkeit der Farben mitziehen
    rgb = np.clip(A * f[..., None], 0.0, 1.0)
    if al is not None:                                           # Durchsichtiges leuchtet hell
        g = g * al + (1.0 - al)
        rgb = rgb * al[..., None] + (1.0 - al[..., None])
    out = dict(rgb=rgb, g=g, al=al)
    if len(_FERTIG) > 3:
        _FERTIG.clear()
    _FERTIG[key] = out
    return out


def zeige(d):
    """Fuer das Fenster "Bild bearbeiten" -> PIL-Bild (so, wie gerechnet wird)"""
    from PIL import Image
    b = fertig(d)
    A = b['rgb'] if d.get('art') == 'cmyk' else np.repeat(b['g'][..., None], 3, 2)
    return Image.fromarray(np.uint8(np.clip(A, 0.0, 1.0) * 255.0 + 0.5))


# ------------------------------------------------------------------ Tiefe
_TIEF = {}


def plastik(d):
    """Wie weit jede Stelle nach vorn steht, 0 .. 1 (KI-Tiefe wie beim Relief aus Bild, auf das Bild gerechnet), der Hintergrund 0"""
    from hc import mechgen as mg
    from hc import reliefcalc as rlf
    b64 = d.get('img') or ''
    if not b64:
        A, al = _roh('', d.get('sample') or '')
        from PIL import Image
        b64 = _text(Image.fromarray(np.uint8(A * 255.0 + 0.5)))
    key = hashlib.sha1(b64.encode()).hexdigest()                 # einmal je Bild: Drehen, Spiegeln und Zuschneiden kommen danach
    if key not in _TIEF:
        r = dict(mg.DEF['relief'], style='relief', img=b64, width=100.0, kind='plain', look='form', rise=10.0, fine=1, tol=0.15, close=False,
                 bg='flat' if rlf.has_background(b64) else 'keep', steep=80.0, im_rot=0, im_flip=False, **{k: 0.0 for k in GEOM if 'crop' in k})
        F = rlf.field(r)
        H = F['H']
        if len(_TIEF) > 3:
            _TIEF.clear()
        _TIEF[key] = np.clip(H, 0.0, None), list(F['notes'])
    H = _dreh(_TIEF[key][0], d)
    return H / max(1e-6, float(H.max())), _TIEF[key][1]


# ------------------------------------------------------------------ auf die Form legen
def probe(A, x, y):
    """Feld A (h, w[, 3]) an den Stellen x, y (0 .. 1, y = 0 oben), weich; verkleinert wird vorher gemittelt (sonst flimmert es)"""
    if A.ndim == 3:
        return np.stack([vc._sample(A[..., i], x, y) for i in range(A.shape[2])], -1)
    return vc._sample(A, x, y)


def kleiner(A, punkte):
    """Auf hoechstens so viele Bildpunkte in der Breite mitteln (Raster groeber als das Bild)"""
    n = A.shape[1] / max(8.0, float(punkte))
    if n <= 1.3:
        return A
    from scipy.ndimage import uniform_filter
    k = int(round(n))
    return uniform_filter(A, (k, k) + ((0,) if A.ndim == 3 else ()), mode='nearest')


def felder(d, breite, hoehe, x, y, hell=1.0, punkte=None, ring=False):
    """Bild auf eine rechteckige (abgewickelte) Flaeche legen. x, y in mm ab ihrer Mitte, y nach oben; x darf ueber den Rand laufen (rundum).
    d['im_mode']: 'fill' fuellt (Ueberstand faellt weg), 'fit' zeigt das ganze Bild, 'once' wie fit, aber nur einmal vorn mit weichem Rand.
    d['im_n'] Bilder nebeneinander; ring: rundum, eines steht immer genau vorn. -> dict(g, rgb oder None, z (plastisch) oder None)"""
    b = fertig(d)
    h, w = b['g'].shape
    n = max(1, int(d.get('im_n', 1)))
    fw = breite / n
    mode = d.get('im_mode', 'fill')
    zoom = float(d.get('im_zoom', 100.0)) / 100.0
    k = (max if mode == 'fill' else min)(fw / w, hoehe / h) * zoom          # mm je Bildpunkt
    u = x / fw + (0.5 if n % 2 or ring else 0.0)
    nr = np.floor(u)
    fx = (u - nr - 0.5) * fw
    if d.get('im_mirror') and n > 1:
        fx = np.where(np.mod(nr, 2) == 0, fx, -fx)
    px = (fx - float(d.get('im_dx', 0.0)) / 100.0 * fw) / (k * w) + 0.5
    py = 0.5 - (y - float(d.get('im_dy', 0.0)) / 100.0 * hoehe) / (k * h)
    in_x, in_y = np.minimum(px, 1.0 - px) * k * w, np.minimum(py, 1.0 - py) * k * h          # mm bis zum Bildrand, aussen negativ
    soft = float(d.get('im_fade', 0.0)) / 100.0 * 0.5 * k * min(w, h)
    feld = max(0.05, float(punkte or 0.35))                      # Kante des Bilds über ein Feld verteilt
    M = np.clip(np.minimum(in_x, in_y) / soft, 0.0, 1.0) if soft > feld else np.clip(np.minimum(in_x, in_y) / feld + 1.0, 0.0, 1.0)
    M = M * M * (3.0 - 2.0 * M)
    px, py = np.clip(px, 0.0, 1.0), np.clip(py, 0.0, 1.0)
    pt = k * w / max(0.05, float(punkte or 0.35))
    blur = float(d.get('im_blur', 0.0))

    def leg(A, leer):
        A = kleiner(A, pt)
        if blur > 0.02:
            from scipy.ndimage import gaussian_filter
            A = gaussian_filter(A, (blur * 0.5 / k,) * 2 + ((0,) if A.ndim == 3 else ()), mode='nearest')
        q = probe(A, px, py)
        m = M[..., None] if q.ndim > M.ndim else M
        return q * m + leer * (1.0 - m)
    out = dict(g=leg(b['g'], hell), rgb=None, z=None, notes=[])
    if d.get('art') == 'cmyk':
        out['rgb'] = leg(b['rgb'], hell)
    if d.get('look') == 'plast':
        Z, out['notes'] = plastik(d)
        out['z'] = leg(Z, 0.0)
    return out


def dunkel(d, f):
    """Wie dick die Stelle werden soll: 0 = duennste, 1 = dickste"""
    s = 1.0 - f['g']
    if f['z'] is not None:
        a = float(d.get('plast', 60.0)) / 100.0
        s = (1.0 - a) * s + a * f['z']
    return np.clip(s, 0.0, 1.0)


def verhaeltnis(d):
    """Hoehe : Breite des bearbeiteten Bildes"""
    h, w = fertig(d)['g'].shape
    return h / float(w)


def ueberhang(S, dz, grad):
    """Dicke S (Zeile 0 = unten, mm) so begrenzen, dass sie nach oben hoechstens mit diesem Winkel (Grad ueber der Senkrechten) waechst: nichts haengt frei.
    dz = Hoehe einer Zeile"""
    if grad >= 89.0:
        return S
    m = math.tan(math.radians(grad)) * dz
    S = S.copy()
    for i in range(1, len(S)):
        np.minimum(S[i], S[i - 1] + m, out=S[i])
    return S
