# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Die Generatoren des Ordners "Lithophane" (ohne Tk): Einstellungen, Felder, Texte. Gerechnet wird in bau.py.

Diese Datei laedt auch der Hilfsprozess, der im Hintergrund rechnet (AddonAPI.add_generators)."""
import os

from hc.mechgen import _ch, _ck, _f, _hd, _nt, _sl

from . import bau, bild, halter, optik
from .formen import OUTLINES

_CM = lambda d: d.get('art') == 'cmyk'           # noqa: E731
_WS = lambda d: d.get('art') != 'cmyk'           # noqa: E731
_IS = lambda k, *v: (lambda d: d.get(k) in v)    # noqa: E731
_NOT = lambda k, *v: (lambda d: d.get(k) not in v)       # noqa: E731
_FUSS = _IS('hold', 'foot', 'led')
_LED = lambda d: d.get('hold', 'led') == 'led' and d.get('lid') != 'none'        # noqa: E731
_RUND = lambda d: int(d.get('sides') or 0) < 3   # noqa: E731
_ALLE = lambda *F: (lambda d: all(f(d) for f in F))      # noqa: E731

IMG = dict(img='', img_name='', sample='', im_rot=0, im_flip=False, im_crop_l=0.0, im_crop_r=0.0, im_crop_t=0.0, im_crop_b=0.0, im_auto=True, im_bright=0.0,
           im_contrast=0.0, im_gamma=1.0, im_invert=False, im_levels=0, im_blur=0.0, im_mode='fill', im_zoom=100.0, im_dx=0.0, im_dy=0.0, im_n=1,
           im_mirror=False, im_fade=0.0, im_bg=100.0)
OPT = dict(art='white', look='foto', plast=60.0, dmin=0.8, dmax=3.0, white='pla', td=5.0, steep=70.0, face='out', fset='bambu_pla', n_col=6, lh=0.1, px=0.8,
           sat=120.0, mix=False, color=bau.WEISS, lamp='warm', room='dark', power=100.0, layout='print')
LED = dict(src='puck', src_d=59.5, src_h=8.3, col_d=24.0, col_h=80.0, strip_w=10.0, cab='side', cab_w=5.0, cab_h=4.0, cab_a=0.0, base_h=10.0, base_w=2.0, stk=6.0)
VIEW = ('lamp', 'room', 'power')


# ------------------------------------------------------------------ Felder
def _knopf(name):
    """Knöpfe gehören dem Fenster (Tk), darum erst beim Drücken laden"""
    def los(app):
        from . import fenster
        getattr(fenster, name)(app)
    los.__name__ = name
    return los


def _bild(rundum=False, art=True):
    F = [_hd('Bild'),
         _f('button', label='Bild wählen …', act=_knopf('bild_waehlen')),
         _f('button', label='Bild bearbeiten …', act=_knopf('bild_bearbeiten')),
         _nt(lambda d: d['img_name'] or 'Noch das Beispielbild. Mehrere Bilder auf einmal wählen: Sie kommen nebeneinander.')]
    if art:
        F += [_ch('art', [('white', 'Einfarbig (Weiß)'), ('cmyk', 'Farbig (CYMK)')], 2, rebuild=True)]
    return F


def _licht_rein(extra=None):
    """Bild zu Dicke: Weiß, Farben, Plastik"""
    return [
        _hd('Dicke und Licht'),
        _sl('dmin', 'Dünnste Stelle (hell)', 0.4, 2.0, 0.05, nd=2), _sl('dmax', 'Dickste Stelle (dunkel)', 1.2, 6.0, 0.1),
        _nt('Dünn lässt Licht durch, dick bleibt dunkel. 0.8 bis 3 mm passt für die meisten weißen Filamente.', when=_WS),
        _nt('Die Farbschichten stecken in der dünnsten Stelle. Ist sie zu dünn dafür, macht HoneyCAD sie von selbst dicker.', when=lambda d: _CM(d) and d['style'] == 'lt_flat'),
        _ch('white', [(k, n) for k, n, _t, _h in optik.WHITES], 2, when=_WS, rebuild=True),
        _sl('td', 'Lichtdurchlass des Filaments (TD)', 0.5, 20.0, 0.1, when=_ALLE(_WS, _IS('white', 'own'))),
        _nt('TD sagt, wie tief Licht ins Filament kommt. Mit der Kachel „Prüfstreifen“ findest du den Wert für deins.', when=_ALLE(_WS, _IS('white', 'own'))),
        _ch('look', [('foto', 'Foto'), ('plast', 'Plastisch')], 2, rebuild=True),
        _sl('plast', 'So plastisch', 5.0, 100.0, 5.0, nd=0, unit='%', when=_IS('look', 'plast')),
        _nt('Plastisch: Die Figur tritt auch ohne Licht räumlich hervor, wie bei den bekannten Motivlampen. Dafür schätzt HoneyCAD die Tiefe im Bild.', when=_IS('look', 'plast')),
        _hd('Farben', when=_CM),
        _ch('fset', optik.SETS, 1, when=_CM, rebuild=True),
        _sl('n_col', 'Farbschichten', 3, 8, 1, nd=0, unit='', when=_CM), _sl('lh', 'Schichthöhe der Farben', 0.06, 0.2, 0.01, nd=2, when=_CM),
        _sl('px', 'Größe eines Farbpunkts', 0.4, 2.0, 0.1, when=_CM), _sl('sat', 'Farbkraft', 50.0, 200.0, 5.0, nd=0, unit='%', when=_CM),
        _ck('mix', 'Farbverläufe fein mischen (druckt länger)', when=_CM),
        _nt('Vier Filamente: Cyan, Magenta, Gelb und Weiß. Stelle im Slicer genau diese Schichthöhe ein. Mehr Farbschichten geben kräftigere Farben.', when=_CM),
    ]


def _lage(n_max=12, mode=True, zoom=True):
    F = [_hd('Bild auf der Fläche')]
    if mode:
        F += [_ch('im_mode', [('fill', 'Füllen'), ('fit', 'Ganz zeigen')], 2, rebuild=True, when=lambda d: d.get('ratio') != 'img' or d.get('outline', 'rect') != 'rect' or int(d.get('im_n') or 1) > 1)]
    if n_max > 1:
        F += [_sl('im_n', 'Bilder nebeneinander', 1, n_max, 1, nd=0, unit='', rebuild=True),
              _ck('im_mirror', 'Jedes zweite spiegeln', when=lambda d: int(d.get('im_n') or 1) > 1)]
    if zoom:
        F += [_sl('im_zoom', 'Bildgröße', 20.0, 300.0, 1.0, nd=0, unit='%'), _sl('im_dx', 'Nach rechts', -50.0, 50.0, 1.0, nd=0, unit='%'),
              _sl('im_dy', 'Nach oben', -50.0, 50.0, 1.0, nd=0, unit='%')]
    return F + [_sl('im_fade', 'Bildrand weich ausblenden', 0.0, 100.0, 1.0, nd=0, unit='%'), _sl('im_bg', 'Helligkeit neben dem Bild', 0.0, 100.0, 5.0, nd=0, unit='%')]


def _lichtplatz(wann=None, streifen=True):
    w = wann or (lambda d: True)
    S = [s for s in halter.SOURCES if streifen or s[0] not in ('strip',)]
    hat = lambda *k: _ALLE(w, _IS('src', *k))    # noqa: E731
    return [
        _hd('Platz für das Licht', when=w),
        _ch('src', S, 2, when=w, rebuild=True),
        _sl('src_d', 'Durchmesser der Lichtquelle', 8.0, 120.0, 0.1, when=hat('tea', 'puck')), _sl('src_h', 'So tief liegt sie drin', 1.0, 40.0, 0.1, when=hat('tea', 'puck')),
        _sl('src_d', 'Loch für die Fassung', 10.0, 80.0, 0.5, when=hat('e14', 'e27')), _sl('src_h', 'Höhe des Sockels', 25.0, 120.0, 1.0, nd=0, when=hat('e14', 'e27')),
        _nt('Miss deine Lichtquelle nach. HoneyCAD gibt rundum die Toleranz dazu.', when=hat('tea', 'puck')),
        _nt('Nimm nur LED-Lampen, auch in Fassungen: Glühlampen werden so heiß, dass PLA weich wird. Anschließen darf Netzspannung nur, wer sich damit auskennt.',
            when=hat('e14', 'e27')),
        _nt('LED-Streifen auf die Säule wickeln, das Kabel läuft innen nach unten.', when=lambda d: w(d) and d.get('src') == 'strip' and d['style'] != 'lt_flat'),
        _sl('col_d', 'Durchmesser der Säule', 10.0, 80.0, 1.0, nd=0, when=lambda d: w(d) and d.get('src') == 'strip' and d['style'] != 'lt_flat'),
        _sl('col_h', 'Höhe der Säule', 15.0, 300.0, 1.0, nd=0, when=lambda d: w(d) and d.get('src') == 'strip' and d['style'] != 'lt_flat'),
        _sl('strip_w', 'Breite des LED-Streifens', 4.0, 20.0, 0.5, when=lambda d: w(d) and d.get('src') == 'strip' and d['style'] == 'lt_flat'),
        *_kabel(w),
    ]


def _kabel(w):
    c = _ALLE(w, _NOT('cab', 'none'))
    return [_hd('Kabel', when=w), _ch('cab', halter.CABLES, 3, when=w, rebuild=True),
            _sl('cab_w', 'Breite der Aussparung', 2.0, 20.0, 0.1, when=c), _sl('cab_h', 'Höhe der Aussparung', 1.5, 15.0, 0.1, when=c),
            _sl('cab_a', 'Richtung (0° = hinten)', -180.0, 180.0, 5.0, nd=0, unit='°', when=_ALLE(c, _NOT('hold', 'box'))),
            _sl('cab_a', 'Richtung (0° = unten)', -180.0, 180.0, 5.0, nd=0, unit='°', when=_ALLE(c, _IS('hold', 'box'), _IS('cab', 'side'))),
            _nt('Die Rinne ist nach oben offen: Kabel einlegen, Schirm darauf. Kein Stecker muss durch ein Loch.', when=lambda d: w(d) and d.get('cab') == 'side' and d['style'] != 'lt_flat')]


def _deckel(twist=True):
    an = _NOT('lid', 'none')
    return [_hd('Deckel unten'),
            _ch('lid', [('plug', 'Stecken'), ('twist', 'Eindrehen'), ('none', 'Ohne')] if twist else [('plug', 'Stecken'), ('none', 'Ohne')], 3, rebuild=True),
            _nt('Eindrehen: Schirm aufsetzen und ein kleines Stück nach rechts drehen, dann hält der Deckel auch beim Hochheben.', when=_IS('lid', 'twist')),
            _sl('base_h', 'Höhe des Deckels', 3.0, 80.0, 0.5, when=an), _sl('base_w', 'Überstand rundum', 0.0, 30.0, 0.5, when=an),
            _sl('stk', 'Höhe des Steckrands', 4.0, 20.0, 0.5, when=an),
            *_lichtplatz(an)]


def _ansicht():
    return [_hd('Licht-Vorschau'),
            _ch('lamp', optik.LAMPS, 3), _ch('room', [('dark', 'Dunkel'), ('dusk', 'Abend'), ('day', 'Tag')], 3),
            _sl('power', 'Helligkeit der Lampe', 20.0, 200.0, 5.0, nd=0, unit='%'),
            _f('button', label='Große Licht-Ansicht …', act=_knopf('gross_zeigen')),
            _nt('Eine Näherung: So etwa leuchtet das fertige Stück. Diese Werte ändern nur die Ansicht, nicht das Teil.')]


def _lage_druck(*mehr):
    return [_hd('Im Entwurf'), *mehr, _ch('layout', [('print', 'Zum Drucken'), ('mesh', 'Zusammengesetzt')], 2, rebuild=True,
                                          when=lambda d: d['style'] != 'lt_flat' or d['hold'] not in ('none', 'night') or _LIEGT(d))]


_ST = [_sl('steep', 'Überhang höchstens', 45.0, 89.0, 1.0, nd=0, unit='°', when=lambda d: not _LIEGT(d)),
       _nt('Dicke Stellen wachsen beim stehenden Drucken nur so schnell nach außen: So hängt nichts in der Luft.', when=lambda d: not _LIEGT(d))]
_LIEGT = lambda d: d['style'] == 'lt_flat' and (d.get('pose') == 'lie' or _CM(d) or d.get('outline') != 'rect' or d.get('hold') == 'box')       # wie in bau.platte  # noqa: E731
_FACE = [_ch('face', [('out', 'Relief vorn'), ('in', 'Vorn glatt')], 2, when=lambda d: d['style'] != 'lt_flat' or not _CM(d))]
_RAHMEN = [_hd('Rahmen'), _sl('frame_w', 'Breite (0 = ohne)', 0.0, 30.0, 0.5), _sl('frame_t', 'Dicke', 1.0, 10.0, 0.1, when=lambda d: d['frame_w'] > 0)]
_NICHT_RUND = lambda d: d.get('ratio') != 'img'  # noqa: E731

FLAT = dict(IMG, **OPT, **dict(LED, src='strip', cab_w=5.0), outline='rect', ratio='img', width=120.0, height=90.0, corner=0.0, frame_w=3.0, frame_t=4.0, hold='foot', lean=5.0,
            foot_h=10.0, foot_d=40.0, foot_l=70.0, slot_d=5.0, eyes=0, eye_d=4.0, box_d=25.0, hang=True, night_w=40.0, night_t=2.5, night_h=25.0, night_g=8.0, pose='stand')
F_FLAT = [
    *_bild(),
    _hd('Form'), _ch('outline', OUTLINES, 3, rebuild=True),
    _sl('width', 'Breite', 30.0, 400.0, 1.0, nd=0), _ch('ratio', [('img', 'Höhe wie das Bild'), ('own', 'Eigene Höhe')], 2, rebuild=True, when=_IS('outline', 'rect')),
    _ch('ratio', [('img', 'Höhe passend zur Form'), ('own', 'Eigene Höhe')], 2, rebuild=True, when=_NOT('outline', 'rect')),
    _sl('height', 'Höhe', 20.0, 400.0, 1.0, nd=0, when=_NICHT_RUND), _sl('corner', 'Runde Ecken', 0.0, 50.0, 0.5, when=_IS('outline', 'rect')),
    *_licht_rein(), *_FACE,
    *_RAHMEN,
    _hd('Halterung'), _ch('hold', [('none', 'Ohne'), ('foot', 'Fuß'), ('led', 'Fuß mit Licht'), ('box', 'Lichtkasten'), ('night', 'Nachtlicht')], 2, rebuild=True),
    _sl('lean', 'Nach hinten geneigt', 0.0, 25.0, 1.0, nd=0, unit='°', when=_FUSS), _sl('foot_l', 'Breite des Fußes', 20.0, 120.0, 1.0, nd=0, unit='%', when=_FUSS),
    _sl('foot_d', 'Tiefe des Fußes', 15.0, 150.0, 1.0, nd=0, when=_FUSS), _sl('foot_h', 'Höhe des Fußes', 5.0, 60.0, 0.5, when=_FUSS),
    _sl('slot_d', 'So tief steckt die Platte', 2.0, 25.0, 0.5, when=_FUSS),
    _sl('box_d', 'Tiefe des Kastens', 12.0, 100.0, 1.0, nd=0, when=_IS('hold', 'box')), _ck('hang', 'Loch zum Aufhängen in der Rückwand', when=_IS('hold', 'box')),
    _nt('Platte von hinten einlegen, LED-Streifen innen rundum kleben, Rückwand einstecken: Ihr Rand hält die Platte.', when=_IS('hold', 'box')),
    _sl('night_w', 'Breite der Scheibe am Nachtlicht', 10.0, 120.0, 0.5, when=_IS('hold', 'night')), _sl('night_t', 'Dicke der Scheibe', 0.8, 15.0, 0.1, when=_IS('hold', 'night')),
    _sl('night_h', 'So weit wird aufgesteckt', 8.0, 80.0, 1.0, nd=0, when=_IS('hold', 'night')), _sl('night_g', 'Abstand zum Licht', 1.0, 40.0, 0.5, when=_IS('hold', 'night')),
    _nt('Für LED-Nachtlichter mit abnehmbarer Scheibe: Scheibe messen, abnehmen und die Platte dafür aufstecken. Die Maße sind je nach Nachtlicht verschieden.', when=_IS('hold', 'night')),
    _sl('eyes', 'Ösen oben', 0, 2, 1, nd=0, unit='', when=lambda d: not _FUSS(d), rebuild=True), _sl('eye_d', 'Loch der Öse', 1.5, 12.0, 0.5, when=lambda d: not _FUSS(d) and d['eyes'] > 0),
    *_lichtplatz(_IS('hold', 'led')), *_kabel(_IS('hold', 'box')),
    *_lage(12), *_ansicht(),
    *_lage_druck(_ch('pose', [('stand', 'Stehend drucken'), ('lie', 'Liegend drucken')], 2, when=lambda d: _WS(d) and d['outline'] == 'rect' and d['hold'] != 'box')),
    *_ST]

BOW = dict(IMG, **OPT, **dict(LED, src='tea', src_d=39.0, src_h=5.0, base_w=1.0), ratio='img', width=150.0, height=100.0, arc=140.0, frame_w=2.0, frame_t=3.0, hold='foot', foot_h=10.0, slot_d=5.0)
F_BOW = [
    *_bild(),
    _hd('Form'), _sl('width', 'Länge des Bogens', 40.0, 600.0, 1.0, nd=0), _sl('arc', 'Wölbung', 20.0, 330.0, 5.0, nd=0, unit='°'),
    _ch('ratio', [('img', 'Höhe wie das Bild'), ('own', 'Eigene Höhe')], 2, rebuild=True), _sl('height', 'Höhe', 20.0, 400.0, 1.0, nd=0, when=_NICHT_RUND),
    _nt('180° ist genau halbrund. Ab etwa 60° steht der Bogen auch ohne Fuß.'),
    *_licht_rein(), *_FACE, *_RAHMEN,
    _hd('Halterung'), _ch('hold', [('none', 'Ohne'), ('foot', 'Fuß'), ('led', 'Fuß mit Licht')], 3, rebuild=True),
    _sl('foot_h', 'Höhe des Fußes', 5.0, 60.0, 0.5, when=_FUSS), _sl('slot_d', 'So tief steckt der Bogen', 2.0, 25.0, 0.5, when=_FUSS),
    _sl('base_w', 'Überstand rundum', 0.0, 40.0, 0.5, when=_FUSS),
    *_lichtplatz(_IS('hold', 'led')), *_lage(12), *_ansicht(), *_lage_druck(), *_ST]

LAMP = dict(IMG, **OPT, **LED, d1=90.0, d2=90.0, lamp_h=140.0, belly=0.0, sides=0, corner=4.0, top='open', rim=4.0, rim_t=2.0, lid='plug')
F_LAMP = [
    *_bild(),
    _hd('Form'), _sl('d1', 'Durchmesser unten (innen)', 30.0, 300.0, 1.0, nd=0), _sl('d2', 'Durchmesser oben (innen)', 20.0, 300.0, 1.0, nd=0), _sl('lamp_h', 'Höhe', 30.0, 400.0, 1.0, nd=0),
    _sl('belly', 'Bauchig (unter 0: tailliert)', -40.0, 60.0, 1.0, nd=0, unit='%', when=_WS),
    _sl('sides', 'Ecken (0 = rund)', 0, 12, 1, nd=0, unit='', rebuild=True), _sl('corner', 'Runde Ecken', 0.5, 40.0, 0.5, when=lambda d: not _RUND(d)),
    _ch('top', [('open', 'Oben offen'), ('flat', 'Flach zu'), ('dome', 'Kuppel')], 3, rebuild=True),
    _nt('Flach zu: Der Schirm wird auf dem Kopf gedruckt, so braucht das Dach keine Stützen.', when=_IS('top', 'flat')),
    _sl('rim', 'Glatter Rand unten', 1.0, 40.0, 0.5), _sl('rim_t', 'Glatter Rand oben', 1.0, 3.0, 0.5, when=_IS('top', 'open')),
    *_licht_rein(), *_FACE, *_deckel(), *_lage(12), *_ansicht(), *_lage_druck(), *_ST]

_FOTO = _IS('map', 'photo')
BALL = dict(IMG, **OPT, **dict(LED, src='tea', src_d=39.0, src_h=5.0), ball_d=100.0, hole=60.0, map='world', gores=12, lid='plug')
BALL.update(sample='mond', im_mode='fit')
F_BALL = [
    *_bild(),
    _hd('Form'), _sl('ball_d', 'Durchmesser (innen)', 40.0, 300.0, 1.0, nd=0), _sl('hole', 'Öffnung unten', 25.0, 90.0, 1.0, nd=0, unit='%'),
    _ch('map', [('world', 'Karte rundum'), ('photo', 'Foto')], 2, rebuild=True),
    _nt('Karte rundum: für Weltkarten, Mondkarten und Panoramen, doppelt so breit wie hoch. Foto: sitzt vorn auf der Kugel, auch mehrere rundum.'),
    _sl('gores', 'Folienstreifen', 8, 24, 1, nd=0, unit='', when=_CM),
    *_licht_rein(), *_deckel(),
    *[dict(f, when=_FOTO if f.get('when') is None else _ALLE(_FOTO, f['when'])) for f in _lage(6)], *_ansicht(), *_lage_druck(), *_ST]

STEP = dict(IMG, **OPT, steps=8, tile=14.0)
STEP.update(dmin=0.4, dmax=3.6)
F_STEP = [
    _hd('Prüfstreifen'), _ch('art', [('white', 'Weiß in Stufen'), ('cmyk', 'Farbtafel (CYMK)')], 2, rebuild=True),
    _nt('Drucke ihn mit deinem Filament und halte ihn vor die Lampe. Die letzte Stufe, die noch heller ist als die nächste, ist deine dickste Stelle.', when=_WS),
    _nt('Zeigt alle Grundfarben und Mischungen in 0 bis n Schichten. So siehst du, wie kräftig deine Filamente leuchten.', when=_CM),
    _sl('steps', 'Stufen', 3, 16, 1, nd=0, unit='', when=_WS), _sl('tile', 'Größe eines Felds', 8.0, 30.0, 1.0, nd=0),
    _sl('dmin', 'Dünnste Stufe', 0.2, 2.0, 0.1, when=_WS), _sl('dmax', 'Dickste Stufe', 1.0, 8.0, 0.1, when=_WS),
    _ch('white', [(k, n) for k, n, _t, _h in optik.WHITES], 2, when=_WS, rebuild=True),
    _sl('td', 'Lichtdurchlass des Filaments (TD)', 0.5, 20.0, 0.1, when=_ALLE(_WS, _IS('white', 'own'))),
    _hd('Farben', when=_CM), _ch('fset', optik.SETS, 1, when=_CM, rebuild=True),
    _sl('n_col', 'Farbschichten', 3, 8, 1, nd=0, unit='', when=_CM), _sl('lh', 'Schichthöhe der Farben', 0.06, 0.2, 0.01, nd=2, when=_CM),
    *_ansicht()]

# Fenster "Bild bearbeiten"
BEARBEITEN = [
    _hd('Zuschnitt'),
    _ch('im_rot', [(0, '0°'), (90, '90°'), (180, '180°'), (270, '270°')], 4), _ck('im_flip', 'Spiegeln (links und rechts tauschen)'),
    _sl('im_crop_l', 'Links abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'), _sl('im_crop_r', 'Rechts abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'),
    _sl('im_crop_t', 'Oben abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'), _sl('im_crop_b', 'Unten abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'),
    _hd('Helligkeit'),
    _ck('im_auto', 'Kontrast von selbst ausnutzen'),
    _sl('im_bright', 'Helligkeit', -100.0, 100.0, 1.0, nd=0, unit=''), _sl('im_contrast', 'Kontrast', -100.0, 100.0, 1.0, nd=0, unit=''),
    _sl('im_gamma', 'Mitteltöne', 0.3, 3.0, 0.05, nd=2, unit=''), _ck('im_invert', 'Bild umkehren (hell ↔ dunkel)'),
    _nt('Helles leuchtet, Dunkles bleibt dunkel. Gesichter wirken oft besser mit etwas mehr Mitteltönen.'),
    _hd('Glätten und Stufen'),
    _sl('im_blur', 'Glätten (mm)', 0.0, 5.0, 0.1, unit=''), _sl('im_levels', 'Stufen (0 = stufenlos)', 0, 8, 1, nd=0, unit=''),
    _nt('Glätten nimmt Rauschen und Bildpunkte aus kleinen Fotos.')]


# ------------------------------------------------------------------ Verhalten
def mit_bild(d, path):
    """Neues Bild: Zuschnitt und Drehung des alten passen nicht mehr. path = eine Datei oder mehrere"""
    paths = [path] if isinstance(path, str) else list(path)
    neu = dict(d, **{k: IMG[k] for k in bild.GEOM})
    if len(paths) > 1:
        r = {'lt_lamp': lambda: 3.1416 * (d['d1'] + d['d2']) / 2.0 / max(10.0, d['lamp_h'] - 12.0), 'lt_ball': lambda: 2.0}.get(d['style'], lambda: 1.5 * len(paths))()
        neu.update(img=bild.nebeneinander(paths, r / len(paths), ring=d['style'] in ('lt_lamp', 'lt_ball')), img_name='%d: %s' % (len(paths), ', '.join(os.path.basename(p) for p in paths))[:80], im_n=1)
    else:
        neu.update(img=bild.lade(paths[0]), img_name=os.path.basename(paths[0]))
    neu['sample'] = ''
    return neu


def geaendert(d, key, value, old):
    """Was eine Einstellung mitzieht"""
    d, neu = dict(d), False
    if key == 'src' and value in halter.SRC_SIZE:
        d['src_d'], d['src_h'] = halter.SRC_SIZE[value]
        neu = True
    elif key == 'outline' and (d['slot_d'], value == 'rect') in ((5.0, False), (10.0, True)):      # Herz und Stern brauchen mehr Halt als eine gerade Kante
        d['slot_d'], neu = 5.0 if value == 'rect' else 10.0, True
    elif key == 'map' and value == 'photo':                      # Beispiel: statt des Monds die Landschaft; Fotos laufen weich ins Weiße aus
        d['sample'] = '' if d['sample'] == 'mond' else d['sample']
        d['im_fade'], neu = d['im_fade'] or 20.0, True
    elif key == 'map' and value == 'world':
        d['sample'] = d['sample'] if d['img'] else 'mond'
        d['im_fade'], neu = 0.0 if d['im_fade'] == 20.0 else d['im_fade'], True
    return d, neu


def pruefe(d):
    if d.get('sample') not in ('', 'biene', 'leer', *bild.SAMPLES):
        d['sample'] = ''
    return d


_INFO = [
    ('Drucken', 'Einfarbige Lithophane druckst du stehend, massiv (100 % Füllung), mit 0.12 bis 0.16 mm Schichthöhe und ruhigem Tempo. Farbige liegen flach auf der Platte und brauchen '
                'genau die Schichthöhe, die du hier bei den Farben einstellst.'),
    ('Filament', 'Nimm ein deckendes, mattes oder normales Weiß. Durchsichtige oder leuchtende Filamente zeigen kaum Kontrast. Mit der Kachel „Prüfstreifen“ siehst du, wie viel Licht deins '
                 'durchlässt.'),
    ('Farbig', 'HoneyCAD legt hauchdünne Schichten aus Cyan, Magenta und Gelb unter ein weißes Relief. Dein Drucker braucht dafür einen Filamentwechsler mit vier Filamenten. Beim Export als 3MF '
               'ist jede Farbe ein eigenes Teil: Gib jedem sein Filament. Gebogene Formen bekommen einen weißen Schirm und eine bunte Folie, die du innen einlegst. So bleiben es rund 20 '
               'Filamentwechsel statt Tausender.'),
    ('Licht', 'Nimm LEDs. Glühlampen und Kerzen werden zu heiß: PLA wird schon ab etwa 55 °C weich. Warmes Licht passt zu Porträts, neutrales zeigt Farben am besten.')]
_NOTE = 'Die Licht-Vorschau ist gerechnet, nicht fotografiert. Wie viel Licht dein Filament wirklich durchlässt, zeigt erst der Druck.'
_PRINT = 'Stehend drucken, massiv, mit 0.12 bis 0.16 mm Schichthöhe. Alles zum Drucken steht unter „Info“.'


def licht(d):
    """Lampe und Raum fuer die Licht-Vorschau"""
    return dict(lamp=optik.LAMP_RGB[d['lamp']], power=float(d['power']) / 100.0, room=d['room'])


def _spec(style, label, defaults, hilfe, fields, calc, sets=('grouped', 'multicolor', 'self_layout', 'heavy'), **kw):
    if style != 'lt_step':
        sets += ('slow',)                                        # beim Einfügen erst ein grobes weißes Teil (grob), das Fenster rechnet das richtige nebenher
    return dict(style=style, label=label, defaults=defaults, help=hilfe, print=_PRINT, fields=fields, calc=calc, sets=sets, grob=dict(art='white', look='foto', sample='leer'),
                frei=lambda d: d['layout'] == 'print', extra=BEARBEITEN if 'img' in defaults and style != 'lt_step' else [], with_image=mit_bild, on_change=geaendert,
                norm=pruefe, view_keys=VIEW, light=licht, views=[('light', 'Mit Licht'), ('iso', 'Schräg'), ('top', 'Von oben'), ('side', 'Von der Seite'), ('xray', 'X-Ray')],
                info=('Lithophane drucken', _INFO, _NOTE), picture=bild.zeige, **kw)


_mit_fuss = lambda d: d['hold'] in ('foot', 'led', 'box', 'night')       # noqa: E731
_mit_deckel = lambda d: d['lid'] != 'none'       # noqa: E731
GENERATORS = [
    _spec('lt_flat', 'Lithophan: Bild', FLAT, 'Ein Bild, das erst im Gegenlicht erscheint: als Platte, Herz oder Fensterbild, mit Fuß, Licht oder Lichtkasten.', F_FLAT, bau.platte, tol_used=_mit_fuss),
    _spec('lt_bow', 'Lithophan: Halbrund', BOW, 'Ein gewölbtes Bild, das von allein steht. Dahinter ist Platz für ein Licht.', F_BOW, bau.bogen, tol_used=lambda d: d['hold'] != 'none'),
    _spec('lt_lamp', 'Lithophan: Lampe', LAMP, 'Eine Lampe mit deinem Bild rundum. Unten sitzt ein Deckel mit Platz für die Lichtquelle und das Kabel.', F_LAMP, bau.lampe, tol_used=_mit_deckel),
    _spec('lt_ball', 'Lithophan: Kugel', BALL, 'Mond, Weltkugel oder Foto als leuchtende Kugel, mit Deckel für die Lichtquelle.', F_BALL, bau.kugel, tol_used=_mit_deckel),
    _spec('lt_step', 'Lithophan: Prüfstreifen', STEP, 'Zeigt mit deinem Filament, wie viel Licht bei welcher Dicke durchkommt.', F_STEP, bau.streifen, tol_used=lambda d: False),
]

# ------------------------------------------------------------------ Kacheln: (Beschriftung, Einstellungen, ungefaehre Groesse)
KACHELN = [
    ('Bild', dict(style='lt_flat'), (120, 40, 86)),
    ('Bild farbig', dict(style='lt_flat', art='cmyk', lamp='neutral'), (120, 90, 10)),
    ('Halbrund', dict(style='lt_bow'), (118, 70, 100)),
    ('Halbrund mit Licht', dict(style='lt_bow', hold='led', arc=180.0), (100, 70, 110)),
    ('Runde Lampe', dict(style='lt_lamp'), (96, 96, 150)),
    ('Motivlampe', dict(style='lt_lamp', d1=100.0, d2=76.0, lamp_h=165.0, look='plast', plast=45.0, sample='biene', im_mode='fit', im_zoom=92.0, im_n=2, dmin=1.0, rim=12.0), (106, 106, 175)),
    ('Mondlampe', dict(style='lt_ball'), (106, 106, 100)),
    ('Herz', dict(style='lt_flat', outline='heart', width=110.0, hold='led', slot_d=10.0, foot_l=70.0, foot_h=14.0), (110, 50, 101)),
    ('Fensterbild', dict(style='lt_flat', outline='round', ratio='own', width=100.0, height=100.0, hold='none', eyes=1), (100, 108, 4)),
    ('Lichtkasten', dict(style='lt_flat', hold='box', width=150.0), (154, 30, 105)),
    ('Eckige Lampe', dict(style='lt_lamp', sides=4, d1=80.0, d2=80.0, lamp_h=130.0, im_n=4, im_mode='fill'), (90, 90, 140)),
    ('Nachtlicht', dict(style='lt_flat', hold='night', width=70.0, corner=4.0), (70, 15, 50)),
    ('Prüfstreifen', dict(style='lt_step'), (116, 25, 3)),
]


def datei(name):
    """Dateiname des Kachelbilds"""
    for a, b in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('ß', 'ss'), (' ', '_')):
        name = name.lower().replace(a, b)
    return name
