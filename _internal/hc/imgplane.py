# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bild-Ebene (seit 0.128.0): ein duennes Rechteck, das ein Bild zeigt - als Vorlage zum Nachbauen (Add-on "PictureImport",
Datei > Bild importieren). Vorbild: Blenders "Images as Planes".

Ein Objekt der Art 'image': Netz = Quader (Einheitswuerfel, geom.get_mesh), Groesse x = Bildbreite, y = Bildhoehe (mm),
z = THICK. Das Bild steht in params als Text (Base64, JPEG ohne Durchsichtigkeit, sonst PNG; hoechstens MAX_PX Bildpunkte je
Seite) - so bleibt das Projekt in sich geschlossen, und der Verlauf speichert es nur einmal (histstore: gleiche Form, eine
Pruefsumme). Die Grafikkarte zeichnet das Bild auf Vorder- und Rueckseite (glrender._draw_images), ohne Grafikkarte erscheint
der Quader einfarbig. Bild-Ebenen sind Vorlagen: sie werden nicht exportiert und nicht gruppiert."""
import base64
import io

THICK = 0.4             # mm: so duenn ist die Ebene
MAX_PX = 2048           # laengste Seite des gespeicherten Bilds (groessere werden verkleinert)
COLOR = '#d8d8d8'       # Farbe des Quaders (Kanten; ohne Grafikkarte die ganze Ebene)
# Ausrichtung -> Drehung (Grad, R = Rz*Ry*Rx): Bildoberkante zeigt nach +y (liegend) bzw. +z (stehend)
ORIENT = {'top': (0.0, 0.0, 0.0),        # liegend, von oben lesbar
          'front': (90.0, 0.0, 0.0),     # stehend, von vorne lesbar (Bildseite zeigt nach -y)
          'side': (90.0, 0.0, 90.0)}     # stehend, von rechts lesbar (Bildseite zeigt nach +x)


def encode(img, max_px=MAX_PX):
    """PIL-Bild -> (Base64-Text, 'jpeg'|'png', Breite, Hoehe) - verkleinert auf max_px, Durchsichtigkeit bleibt (PNG)."""
    from PIL import Image
    im = img
    if im.mode not in ('RGB', 'RGBA'):
        im = im.convert('RGBA' if ('A' in im.getbands() or 'transparency' in im.info) else 'RGB')
    w, h = im.size
    f = min(1.0, float(max_px) / max(w, h))
    if f < 1.0:
        im = im.resize((max(1, round(w * f)), max(1, round(h * f))), Image.LANCZOS)
    if im.mode == 'RGBA' and im.getchannel('A').getextrema()[0] >= 255:
        im = im.convert('RGB')                       # ganz deckend: als JPEG viel kleiner
    buf = io.BytesIO()
    if im.mode == 'RGB':
        im.save(buf, 'JPEG', quality=92)
        fmt = 'jpeg'
    else:
        im.save(buf, 'PNG', optimize=True)
        fmt = 'png'
    return base64.b64encode(buf.getvalue()).decode('ascii'), fmt, im.size[0], im.size[1]


def make(img, width_mm=100.0, orient='top', opacity=1.0, name=None):
    """Neue Bild-Ebene (scene.Obj, Art 'image') in der Mitte der Platte, unten auf der Platte (stehend: Unterkante)."""
    from . import scene as sc
    b64, fmt, w, h = encode(img)
    width_mm = max(1.0, float(width_mm))
    height_mm = width_mm * h / float(w)
    rot = ORIENT.get(orient, ORIENT['top'])
    z = THICK / 2.0 if orient == 'top' else height_mm / 2.0
    params = {'img': b64, 'fmt': fmt, 'pw': int(w), 'ph': int(h), 'opacity': float(min(1.0, max(0.05, opacity)))}
    return sc.Obj('image', (0.0, 0.0, z), (width_mm, height_mm, THICK), rot, COLOR, False, params, name or 'Bild-Ebene')


def pil_of(o):
    """Bild einer Bild-Ebene als PIL-Bild RGBA (am Objekt zwischengespeichert)."""
    key = (len(o.params.get('img', '')), o.params.get('img', '')[:64])
    c = o._cache.get('imgpil')
    if c is not None and c[0] == key:
        return c[1]
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(o.params['img']))).convert('RGBA')
    o._cache['imgpil'] = (key, im)
    return im


def is_image(o):
    return getattr(o, 'kind', None) == 'image'
