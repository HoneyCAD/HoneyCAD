# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Szenenmodell: Objekte, Gruppen (CSG), Speichern/Laden, Export."""
import itertools
import json
import math
import struct
import time

from . import csg
from .geom import (DEFAULT_PARAMS, euler_from_matrix, get_mesh, mat_mul, mat_T,
                   mat_trace, mat_vec, rot_matrix, axis_matrix, v_len)

_ids = itertools.count(1)

FAST = False          # waehrend Interaktion: grobe Naeherung statt exakter Berechnung
LOD_LIMIT = 4000      # ab dieser Flaechenzahl wird beim Bewegen ein Vorschau-Netz benutzt
_DEC = {}


def _decimate(base, G=14):
    """Vereinfachtes Netz (Vertex-Clustering) fuer schnelle Anzeige beim Bewegen/Drehen."""
    def cell(v):
        return (min(G - 1, max(0, int((v[0] + 0.5) * G))), min(G - 1, max(0, int((v[1] + 0.5) * G))),
                min(G - 1, max(0, int((v[2] + 0.5) * G))))
    acc = {}
    for verts, _ in base:
        for v in verts:
            k = cell(v)
            a = acc.get(k)
            if a is None:
                acc[k] = [v[0], v[1], v[2], 1]
            else:
                a[0] += v[0]
                a[1] += v[1]
                a[2] += v[2]
                a[3] += 1
    rep = {k: (a[0] / a[3], a[1] / a[3], a[2] / a[3]) for k, a in acc.items()}
    out, seen = [], set()
    for verts, col in base:
        ks = [cell(v) for v in verts]
        for i in range(1, len(verts) - 1):
            k0, k1, k2 = ks[0], ks[i], ks[i + 1]
            if k0 == k1 or k1 == k2 or k0 == k2:
                continue
            key = tuple(sorted((k0, k1, k2)))
            if key in seen:
                continue
            seen.add(key)
            out.append(([rep[k0], rep[k1], rep[k2]], col))
    return out
_versions = itertools.count(1)


def bump_ids(min_id, min_version):
    """Die Zaehler fuer Kennungen und Fassungen ueber diese Werte hinaus stellen - nach dem Laden eines Verlaufs aus der Datei
    duerfen neue Objekte keine Nummern bekommen, die dort schon vergeben sind."""
    global _ids, _versions
    _ids = itertools.count(max(next(_ids), int(min_id) + 1))
    _versions = itertools.count(max(next(_versions), int(min_version) + 1))


def renumber(objs):
    """Objekten (und den Teilen von Gruppen) neue, noch nie vergebene Kennungen und Fassungen geben"""
    for o in objs:
        o.id = next(_ids)
        o.version = next(_versions)
        if o.children:
            renumber(o.children)

PALETTE = ['#e8554e', '#f08c2a', '#f5c542', '#8cc84b', '#2fb36b',
           '#27b5b0', '#3b8ee0', '#4f64d6', '#8b5cd6', '#d65ca8',
           '#f0f0f0', '#9aa0ab', '#5a606c', '#2b2d33', '#8b5a2b']

# (Label, kind, Parameter, Groesse, Farbe)
LIBRARY = [
    ('Quader', 'box', {}, (20, 20, 20), '#e8554e'),
    ('Zylinder', 'cylinder', {}, (20, 20, 20), '#f08c2a'),
    ('Kugel', 'sphere', {}, (20, 20, 20), '#3b8ee0'),
    ('Kegel', 'cone', {}, (20, 20, 20), '#f5c542'),
    ('Pyramide', 'pyramid', {}, (20, 20, 20), '#2fb36b'),
    ('Keil', 'wedge', {}, (20, 20, 20), '#8b5cd6'),
    ('Dach', 'roof', {}, (20, 20, 20), '#d65ca8'),
    ('Halbkugel', 'dome', {}, (20, 20, 10), '#27b5b0'),
    ('Torus', 'torus', {}, (30, 30, 8), '#4f64d6'),
    ('Röhre', 'tube', {}, (20, 20, 20), '#8cc84b'),
    ('Sechskant', 'cylinder', {'sides': 6}, (20, 17.3205, 20), '#f08c2a'),   # regelmaessig: Eckmass 20, Schluesselweite 17.32
    ('Dreieck', 'cylinder', {'sides': 3}, (17.3205, 20, 20), '#e8554e'),    # gleichseitig: Seite 20, Hoehe 17.32
    ('Text', 'text', {}, (60, 20, 6), '#4f64d6'),
    ('Text-Schild', 'sign', {}, (41.2, 17.6, 5.4), '#d41721'),      # Gruppe aus Schichten (hc.textsign), kein eigener Typ
    ('Text-Großbuchstabe', 'mech', {'style': 'bigletter'}, (116.9, 90.0, 13.0), '#8b5a2b'),       # hc.bigletter (seit 0.153.0): Gruppe aus benannten Teilen
]

LIBRARY_SPECIAL = [
    ('Stern', 'star', {}, (30, 30, 8), '#f5c542'),
    ('Herz', 'heart', {}, (30, 30, 10), '#d65ca8'),
    ('Rund-Quader', 'rbox', {}, (24, 24, 16), '#27b5b0'),
    ('Paraboloid', 'paraboloid', {}, (20, 20, 20), '#8b5cd6'),
    ('Rundes Dach', 'roundroof', {}, (20, 20, 20), '#f08c2a'),
    ('Ikosaeder', 'icosa', {}, (20, 20, 20), '#3b8ee0'),
    ('Rohradapter', 'mech', {'style': 'pipe'}, (45.1, 45.1, 80.0), '#2fb36b'),            # hc.pipecalc (seit 0.182.0)
    # hc.reliefcalc (seit 0.184.0). Die Kachel startet als Bild zum Drucken (Nutzer, 0.186.2); das Menue Gussform (App.cmd_relief) mit den Vorgaben der Gussform
    ('Relief aus Bild', 'mech', {'style': 'relief', 'kind': 'plain', 'puff': 200.0, 'rise': 5.0}, (100.9, 90.2, 10.0), '#f2b632'),
    ('Würfel', 'mech', {'style': 'dice'}, (20.0, 20.0, 20.0), '#27b5b0'),                 # hc.dicecalc (seit 0.183.0)
    ('Blindenschrift', 'mech', {'style': 'braille'}, (49.2, 14.5, 2.7), '#2b2b2b'),      # hc.braille (seit 0.117.0)
]

def screw_sync(o, init=False):
    """Schraube: Parameter und Groesse bleiben stimmig. Aenderte der Nutzer die Groesse (Griffe, Felder B/T/H), werden die Parameter
    mitskaliert (Durchmesser in X/Y, Laengen in Z); sonst bestimmt params die Groesse (siehe geom.screw_size)."""
    from .geom import screw_size
    p = o.params
    for k, v in DEFAULT_PARAMS['screw'].items():
        p.setdefault(k, v)
    p['tol'] = max(0.0, float(p['tol']))
    last = p.get('_sz')
    cur = tuple(float(v) for v in o.size)
    if not init and last is not None and any(abs(cur[i] - last[i]) > 1e-6 for i in range(3)):
        w = cur[0] if (abs(cur[0] - last[0]) > 1e-6 or abs(cur[1] - last[1]) <= 1e-6) else cur[1]
        base = max(float(p['head_d']), float(p['d']))
        k = max(1e-3, (w - p['tol']) / base) if base > 1e-9 else 1.0
        p['head_d'] = float(p['head_d']) * k
        p['d'] = float(p['d']) * k
        kz = max(1e-3, cur[2] / max(1e-6, last[2]))
        p['head_l'] = float(p['head_l']) * kz
        p['thread_l'] = float(p['thread_l']) * kz
    size = screw_size(p)
    o.size = list(size)
    p['_sz'] = tuple(size)


BENDABLE = ('tube', 'cylinder', 'box')           # Formen, die sich biegen und verdrehen lassen (siehe tubebend.py)


class Folder:
    """Ordner in einem Palettenreiter: fasst mehrere Formen unter einer Kachel zusammen (Klick = oeffnen, Kachel 'Zurueck' = hoch)."""

    def __init__(self, label, entries):
        self.label = label
        self.entries = list(entries)


def _vase_entry(label, shape, color, **kw):
    """Kachel einer Vase: der Generator hc.mechgen mit den Massen dieser Grundform"""
    from . import vasecalc as vc
    d = vc.shape_dims(shape)
    return (label, 'mech', dict(dict(style='vase', shape=shape, color=color, **d), **kw), (vc.SHAPE_DMAX[shape],) * 2 + (d['height'],), color)


# Haken: Kacheln mit eigenen Vorgaben (alle derselbe Generator "Wandhaken", hc.hookcalc)
_HK_COAT = dict(angle=30.0, tip='ball', reach=45.0, knob_d=14.0, arm_t=6.0, plate_up=42.0, plate_dn=26.0, width=18.0, color='#f08c2a')
_HK_TOOL = dict(reach=70.0, tip_h=12.0, bend_r=5.0, brace='strut', brace_l=65.0, brace_h=40.0, arm_t=6.0, width=20.0, color='#9aa0ab')
_HK_HEAVY = dict(reach=60.0, arm_t=8.0, width=30.0, brace='truss', brace_l=70.0, brace_h=50.0, brace_t=5.0, plate_t=6.0, screw_d=5.0, head_d=10.0,
                 tip_h=24.0, bend_r=8.0, fillet=4.0, plate_up=38.0, plate_dn=16.0, color='#e8554e')
_HK_DOUBLE = dict(count=2, arm_gap=55.0, plate_up=28.0, color='#8cc84b')
_HK_TAPE = dict(mount='tape', plate_up=30.0, plate_dn=22.0, width=22.0, reach=18.0, arm_t=4.0, tip_h=12.0, bend_r=4.0, plate_t=3.0, color='#f2b632')
_HK_MAGNET = dict(mount='magnet', mags=2, plate_up=16.0, plate_dn=16.0, reach=20.0, tip_h=12.0, arm_t=4.0, bend_r=4.0, color='#3a3f4b')
# Ruehrbesen: Kacheln mit eigenen Vorgaben (alle derselbe Generator, hc.stircalc)
_SR_CUP = dict(bottom='flat', blade='solid', blades=3, form='twist', twist=60.0, head_d=35.0, blade_h=30.0, slope=55.0, corner_r=4.0, shaft_d=9.0,
               color='#f2b632')
_SR_TWIST = dict(bottom='flat', blades=4, form='twist', twist=75.0, head_d=60.0, blade_h=45.0, blade_t=3.0, blade_w=6.0, slope=50.0, corner_r=8.0, core=True,
                 color='#e8554e')
_SR_SPLIT = dict(build='split', blades=4, blade_t=3.0, blade_w=5.0, head_d=55.0, blade_h=38.0, slope=55.0, shaft_l=100.0, color='#3f8f6b')
LIBRARY_GEN = [
    Folder('Schrauben', [                                        # hc.mechgen: Schraube und Mutter mit echtem Gewinde, Loch-Schraube, Schraubdome
        ('Schraube mit Gewinde', 'mech', {'style': 'screw'}, (11.5, 10.0, 24.0), '#9aa0ab'),
        # Loch-Schraube (seit 0.118.0, hc.screwhole): ersetzt die Kacheln M1-M12 der Form 'screw' (die alte Form oeffnet weiter)
        ('Loch-Schraube', 'mech', {'style': 'holescrew'}, (5.65, 5.65, 13.0), '#9aa0ab'),
        ('Mutter', 'mech', {'style': 'nut'}, (11.5, 10.0, 5.0), '#f2b632'),
        ('Schraubdom', 'mech', {'style': 'boss'}, (10.5, 10.5, 12.0), '#3b6fd6'),                        # hc.bosscalc (seit 0.116.0)
        ('Schraubdom mit Gewinde', 'mech', {'style': 'boss', 'fix': 'thread', 'size': 'M5', 'ribs': 4}, (14.3, 14.3, 12.0), '#3b6fd6'),
        ('Schraubdom für Mutter', 'mech', {'style': 'boss', 'fix': 'nut', 'plate': True}, (24.0, 24.0, 14.0), '#3b6fd6'),
    ]),
    Folder('Zahnräder', [
        ('Zahnrad', 'gear', {}, (30, 30, 8), '#9aa0ab'),
        ('Schrägzahnrad', 'gear', {'twist': 30}, (30, 30, 10), '#8cc84b'),
        ('Planetengetriebe', 'mech', {'style': 'planet'}, (85.6, 85.6, 10.0), '#f2b632'),             # hc.mechgen (Rechnung hc.gearcalc)
        ('Schnecke mit Schneckenrad', 'mech', {'style': 'worm'}, (63.7, 49.5, 18.0), '#3b6fd6'),
        ('Kegelräder (Hypoid)', 'mech', {'style': 'hypoid'}, (67.9, 60.5, 32.3), '#9aa0ab'),
        ('Schraubenräder', 'mech', {'style': 'screwgear'}, (66.6, 34.8, 34.8), '#f2b632'),
        ('Zahnstange', 'mech', {'style': 'rack'}, (62.8, 46.3, 10.0), '#9aa0ab'),
        ('Hirth-Verzahnung', 'mech', {'style': 'hirth'}, (40.0, 40.0, 10.6), '#f2b632'),                  # hc.hirthcalc (seit 0.115.0)
    ]),
    Folder('Zahnriemen', [                                       # hc.mechgen (Rechnung hc.beltcalc)
        ('Zahnriemen', 'mech', {'style': 'belt'}, (64.4, 64.4, 6.0), '#3a3f4b'),
        ('Zahnriemenscheibe', 'mech', {'style': 'pulley'}, (15.2, 15.2, 12.0), '#9aa0ab'),
    ]),
    Folder('Federn', [                                           # hc.mechgen (Rechnung hc.springcalc); ersetzt die alte Form "Feder"
        ('Druckfeder', 'mech', {'style': 'spr_comp'}, (22.4, 22.4, 40.0), '#e8554e'),
        ('Kegelfeder', 'mech', {'style': 'spr_cone'}, (28.0, 28.0, 30.0), '#f08c2a'),
        ('Zugfeder', 'mech', {'style': 'spr_ext'}, (16.0, 16.0, 41.6), '#3b6fd6'),
        ('Schenkelfeder', 'mech', {'style': 'spr_tors'}, (28.0, 28.0, 13.9), '#8cc84b'),
        ('Spiralfeder', 'mech', {'style': 'spr_spiral'}, (43.2, 36.4, 6.0), '#f2b632'),
        ('Blattfeder', 'mech', {'style': 'spr_leaf'}, (88.0, 17.0, 10.0), '#9aa0ab'),
        ('Wellenfeder', 'mech', {'style': 'spr_wave'}, (34.0, 34.0, 22.5), '#3f8f6b'),
        ('Mäanderfeder', 'mech', {'style': 'spr_meander'}, (50.0, 20.0, 6.0), '#3b6fd6'),
        ('Planarfeder', 'mech', {'style': 'spr_planar'}, (50.0, 50.0, 1.6), '#e8554e'),
    ]),
    Folder('Scharniere', [                                       # hc.mechgen (Rechnung hc.hingecalc); liegen so, wie sie gedruckt werden
        ('Scharnier mit Kegeln', 'mech', {'style': 'hg_cone'}, (40.0, 30.0, 6.4), '#f2b632'),
        ('Scharnier mit Stift', 'mech', {'style': 'hg_pin'}, (40.0, 30.0, 7.0), '#3b6fd6'),
        ('Klavierband', 'mech', {'style': 'hg_cone', 'length': 120.0, 'knuckles': 15, 'leaf_w': 12.0, 'leaf_t': 2.0, 'knuckle_d': 5.6,
                                 'holes': 4, 'color': '#9aa0ab'}, (120.0, 24.0, 5.6), '#9aa0ab'),
        ('Reibungsscharnier', 'mech', {'style': 'hg_pin', 'pin_mode': 'screw', 'knuckle_d': 10.0, 'color': '#e8554e'}, (40.0, 30.0, 10.0),
         '#e8554e'),
        ('Aushebescharnier', 'mech', {'style': 'hg_lift'}, (41.0, 7.0, 39.4), '#9aa0ab'),
        ('Clip-Scharnier', 'mech', {'style': 'hg_snap'}, (84.0, 18.5, 7.0), '#3f8f6b'),
        ('Rastscharnier', 'mech', {'style': 'hg_detent'}, (84.0, 18.5, 7.0), '#8cc84b'),
        ('360°-Scharnier', 'mech', {'style': 'hg_cone', 'leaf_style': 'fingers', 'finger_full': True, 'knuckles': 7, 'color': '#3b6fd6'},
         (40.0, 30.0, 6.4), '#3b6fd6'),
        ('Filmscharnier', 'mech', {'style': 'hg_living'}, (40.0, 32.0, 2.0), '#e8554e'),
    ]),
    Folder('Steckverbinder', [                                   # hc.mechgen (Rechnung hc.snapcalc, seit 0.187.0); liegen so, wie sie gedruckt werden
        ('Rastbolzen', 'mech', {'style': 'cn_pin'}, (40.3, 25.0, 16.0), '#f2b632'),
        ('Rasthaken', 'mech', {'style': 'cn_hook'}, (39.6, 21.7, 14.0), '#3b6fd6'),
        ('Doppelclip', 'mech', {'style': 'cn_hook', 'base': 'double', 'color': '#8b5cd6'}, (52.1, 37.2, 14.0), '#8b5cd6'),
        ('Steckschnalle', 'mech', {'style': 'cn_buckle'}, (67.2, 53.6, 8.9), '#3f8f6b'),
        ('Tannenbaumclip', 'mech', {'style': 'cn_fir'}, (18.0, 20.5, 11.2), '#9aa0ab'),
        ('Spreizniet', 'mech', {'style': 'cn_rivet'}, (35.0, 19.5, 11.3), '#9aa0ab'),
        ('Gehäusestecker', 'mech', {'style': 'cn_plug'}, (51.3, 26.0, 19.9), '#e8554e'),
        ('Druckknopf', 'mech', {'style': 'cn_button'}, (48.0, 22.0, 5.9), '#8cc84b'),
        ('Bajonettverschluss', 'mech', {'style': 'cn_bayonet'}, (82.2, 39.1, 15.0), '#27b5b0'),
        ('Schwalbenschwanz', 'mech', {'style': 'cn_slide'}, (52.0, 32.4, 9.6), '#f08c2a'),
        ('T-Profil', 'mech', {'style': 'cn_slide', 'profile': 'tee', 'h': 8.0, 'color': '#3b6fd6'}, (52.0, 11.5, 32.4), '#3b6fd6'),
        ('Puzzle-Verbinder', 'mech', {'style': 'cn_slide', 'profile': 'round', 'w': 10.0, 'click': 0.0, 'count': 3, 'color': '#d65ca8'},
         (89.1, 12.5, 32.4), '#d65ca8'),
    ]),
    Folder('Vasen', [                                            # hc.mechgen (Rechnung hc.vasecalc): alle derselbe Generator, andere Grundform
        _vase_entry('Klassische Vase', 'classic', '#f2b632'), _vase_entry('Flaschenvase', 'bottle', '#3b6fd6'),
        _vase_entry('Amphore', 'amphora', '#e8554e'), _vase_entry('Kugelvase', 'ball', '#3f8f6b'),
        _vase_entry('Tulpenvase', 'tulip', '#f08c2a'), _vase_entry('Trompetenvase', 'trumpet', '#9aa0ab'),
        _vase_entry('Zylindervase', 'cylinder', '#8cc84b'), _vase_entry('Kegelvase', 'cone', '#3b6fd6'),
        _vase_entry('Sanduhrvase', 'hourglass', '#e8554e'), _vase_entry('Tropfenvase', 'drop', '#f2b632'),
        _vase_entry('Urne', 'urn', '#9aa0ab'), _vase_entry('Schale', 'bowl', '#3f8f6b'),
    ]),
    Folder('Haken', [                                            # hc.mechgen (Rechnung hc.hookcalc): liegen so, wie sie gedruckt werden
        ('Wandhaken', 'mech', {'style': 'hk_wall'}, (40.0, 47.0, 16.0), '#3b6fd6'),
        ('Garderobenhaken', 'mech', dict(_HK_COAT, style='hk_wall'), (57.0, 74.9, 18.0), '#f08c2a'),
        ('Werkzeughaken', 'mech', dict(_HK_TOOL, style='hk_wall'), (81.0, 88.0, 20.0), '#9aa0ab'),
        ('Schwerlasthaken', 'mech', dict(_HK_HEAVY, style='hk_wall'), (74.0, 112.0, 30.0), '#e8554e'),
        ('Doppelhaken', 'mech', dict(_HK_DOUBLE, style='hk_wall'), (40.0, 102.0, 16.0), '#8cc84b'),
        ('Klebehaken', 'mech', dict(_HK_TAPE, style='hk_wall'), (25.0, 56.0, 22.0), '#f2b632'),
        ('Magnethaken', 'mech', dict(_HK_MAGNET, style='hk_wall'), (29.0, 36.0, 16.0), '#3a3f4b'),
        ('Deckenhaken', 'mech', {'style': 'hk_ceil'}, (60.0, 45.0, 16.0), '#9aa0ab'),
        ('Türhaken', 'mech', {'style': 'hk_door'}, (79.9, 72.4, 22.0), '#f2b632'),
        ('Regalhaken', 'mech', {'style': 'hk_shelf'}, (45.0, 60.7, 20.0), '#3f8f6b'),
        ('Lochwandhaken', 'mech', {'style': 'hk_peg'}, (48.0, 53.0, 12.0), '#e8554e'),
        ('S-Haken', 'mech', {'style': 'hk_s'}, (34.9, 74.4, 10.0), '#f08c2a'),
        ('Klemmhaken', 'mech', {'style': 'hk_s', 'top': 'clip', 'color': '#3b6fd6'}, (35.0, 74.5, 10.0), '#3b6fd6'),
        ('Ösenhaken', 'mech', {'style': 'hk_s', 'top': 'ring', 'd_top': 12.0, 'color': '#8cc84b'}, (30.0, 68.0, 10.0), '#8cc84b'),
    ]),
    Folder('Rührwerkzeuge', [                                    # hc.mechgen (Rechnung hc.stircalc, seit 0.173.0): stehen bzw. liegen wie gedruckt
        ('Rührbesen', 'mech', {'style': 'stir'}, (40.1, 45.0, 147.4), '#3b6fd6'),
        ('Rührbesen, verdreht', 'mech', dict(_SR_TWIST, style='stir'), (59.1, 59.1, 160.0), '#e8554e'),
        ('Becherrührer', 'mech', dict(_SR_CUP, style='stir'), (33.9, 32.8, 145.0), '#f2b632'),
        ('Rührbesen, geteilt', 'mech', dict(_SR_SPLIT, style='stir'), (107.8, 163.0, 30.0), '#3f8f6b'),
    ]),
    Folder('Kettengeflecht', [                                   # hc.chainmail: ein Netz aus losen, verketteten Gliedern
        ('Drachenschuppen', 'chain', {'style': 'dragon', 'nx': 7, 'ny': 7}, (80.4, 80.4, 9.7), '#3f8f6b'),
        ('HoneyCAD-Gewebe', 'chain', {'style': 'hex', 'nx': 3, 'ny': 3}, (51.9, 40.0, 7.1), '#f2b632'),
        ('Dreieck-Gewebe', 'chain', {'style': 'tri', 'nx': 5, 'ny': 3}, (48.1, 48.6, 8.6), '#3b6fd6'),
        ('Bogenwaben', 'chain', {'style': 'bogen', 'nx': 3, 'ny': 3}, (56.4, 43.0, 10.6), '#e8e8ea'),
        ('Klassische Ringe', 'chain', {'style': 'rings', 'nx': 7, 'ny': 7}, (80.9, 80.9, 3.6), '#c0c4cc'),
    ]),
    Folder('QR Code', [                                          # hc.qrgen (seit 0.115.0): eigener Kodierer, Code / Platte / graviert
        ('QR-Code', 'mech', {'style': 'qr'}, (55.2, 55.2, 3.0), '#2b2b2b'),
    ]),
    Folder('Ventilkappen', [                                     # hc.valvecalc (seit 0.116.0): Kappen; Figur -> Werkzeug hc.valvemode
        ('Autoventil (AV)', 'mech', {'style': 'valve', 'valve': 'av'}, (12.0, 12.0, 10.6), '#2b2b2b'),
        ('Dunlop (DV)', 'mech', {'style': 'valve', 'valve': 'dv'}, (9.5, 9.5, 11.6), '#2b2b2b'),
        ('Presta (SV)', 'mech', {'style': 'valve', 'valve': 'sv'}, (10.5, 10.5, 20.6), '#2b2b2b'),
        ('Ventilkappe in Figur', 'valvefig', {}, (32.0, 22.0, 20.0), '#f2b632'),         # Generator fuer die gewaehlte Figur
    ]),
]

CATEGORIES = [('Basis', LIBRARY), ('Spezial', LIBRARY_SPECIAL), ('Generator', LIBRARY_GEN)]


def walk_entries(lib, folder=None):
    """Alle Formen einer Palette (auch in Ordnern): (Eintrag, Ordnername oder None)."""
    for e in lib:
        if isinstance(e, Folder):
            yield from walk_entries(e.entries, e.label)
        else:
            yield e, folder


def all_entries():
    return [e for _c, lib in CATEGORIES for e, _f in walk_entries(lib)]

NAMES = {'image': 'Bild-Ebene', 'box': 'Quader', 'cylinder': 'Zylinder', 'sphere': 'Kugel', 'cone': 'Kegel',
         'pyramid': 'Pyramide', 'wedge': 'Keil', 'roof': 'Dach', 'dome': 'Halbkugel',
         'torus': 'Torus', 'tube': 'Röhre', 'group': 'Gruppe', 'mesh': 'Import',
         'star': 'Stern', 'heart': 'Herz', 'rbox': 'Rund-Quader', 'paraboloid': 'Paraboloid',
         'roundroof': 'Rundes Dach', 'icosa': 'Ikosaeder', 'gear': 'Zahnrad', 'spring': 'Feder',
         'text': 'Text', 'screw': 'Schraube'}


ADDON_FEATURES = {}         # seit 0.139.0: Merkmale von Add-ons {Schluessel 'x_...': dict(apply, norm, label)} (addons.add_feature)


def freeze(v):
    """Wert hashbar machen (Listen/Tupel -> Tupel, dict -> sortierte Paare), z. B. Merkmale aus der Projektdatei."""
    if isinstance(v, (list, tuple)):
        return tuple(freeze(x) for x in v)
    if isinstance(v, dict):
        return tuple(sorted((str(k), freeze(x)) for k, x in v.items()))
    return v


class Obj:
    def __init__(self, kind, pos=(0, 0, 10), size=(20, 20, 20), rot=(0, 0, 0),
                 color='#e8554e', hole=False, params=None, name=None, new_id=True):
        self.id = next(_ids) if new_id else 0
        self.kind = kind
        self.name = name or NAMES.get(kind, kind)
        self.pos = [float(v) for v in pos]
        self.size = [float(v) for v in size]
        self.rot = [float(v) for v in rot]
        self.flip = [1, 1, 1]
        self.color = color
        self.hole = hole
        p = dict(DEFAULT_PARAMS.get(kind, {}))
        p.update(params or {})
        if p.get('bends') is not None:       # aus JSON: Listen -> Tupel (Parameter muessen hashbar sein)
            p['bends'] = tuple(tuple(float(v) for v in b) for b in p['bends'])
        if p.get('twists') is not None:
            p['twists'] = tuple(tuple(float(v) for v in b) for b in p['twists'])
        if p.get('tbend') is not None:
            p['tbend'] = tuple(float(v) for v in p['tbend'])
        if p.get('d0') is not None:
            p['d0'] = tuple(float(v) for v in p['d0'])
        if p.get('rnd') is not None:          # Rundungs-Merkmal: ((Kennung, r, Schritte), ...) hashbar machen
            p['rnd'] = tuple((tuple(it[0]), float(it[1]), int(it[2])) for it in p['rnd'])
        if p.get('rnda') is not None:         # Kantenabrundung (alle Kanten) als Merkmal: (r, Schritte)
            p['rnda'] = (float(p['rnda'][0]), int(p['rnda'][1]))
        if p.get('rndx') is not None:         # in der Gruppe ausgelassene (buendige) Kanten
            p['rndx'] = tuple(tuple(k) for k in p['rndx'])
        if p.get('rndg') is not None:         # Gruppe: Kantenabrundung des GANZEN zusammengefuegten Koerpers: (r, Schritte)
            p['rndg'] = (float(p['rndg'][0]), int(p['rndg'][1]))
        if p.get('taper') is not None:        # Verjuengung / Neigung (siehe formdeform): hashbar machen
            p['taper'] = tuple(float(v) for v in p['taper'])
        if p.get('shear') is not None:
            p['shear'] = tuple(float(v) for v in p['shear'])
        if p.get('ftwist') is not None:
            p['ftwist'] = float(p['ftwist'])
        if p.get('slope') is not None or p.get('sdrop') is not None or p.get('narrow') is not None:
            from . import alongdeform                # Gefaelle / Zulaufen in der Laenge: gueltige, hashbare Werte
            if p.get('slope') is not None:
                p['slope'] = alongdeform.slope_raw(p)
            if p.get('sdrop') is not None:
                p['sdrop'] = alongdeform.sdrop_raw(p)
            if p.get('narrow') is not None:
                p['narrow'] = alongdeform.narrow_raw(p)
        if p.get('surf') is not None:         # Oberflaeche (Relief, siehe surface): gueltige, hashbare Einstellungen
            from . import surface
            sf = surface.norm([tuple(it) for it in p['surf']])
            if sf is None:
                p.pop('surf')
            else:
                p['surf'] = sf
        if p.get('shell') is not None:        # Aushoehlung als Merkmal (siehe hollow): (Wand, offene Seiten, Kanten, Kragen)
            from . import hollow
            sh = hollow.norm_shell(p['shell'])
            if sh is None:
                p.pop('shell')
            else:
                p['shell'] = sh
        for k in [k for k in p if isinstance(k, str) and k.startswith('x_')]:
            # Merkmale von Add-ons (seit 0.139.0, api.add_feature): Schluessel 'x_...'; immer hashbar (Listen aus der Datei ->
            # Tupel), auch wenn das Add-on gerade aus ist - das Merkmal bleibt erhalten und wirkt wieder, wenn es an ist
            feat = ADDON_FEATURES.get(k)
            v = p[k]
            if feat is not None and feat.get('norm') is not None:
                try:
                    v = feat['norm'](v)
                except Exception:   # noqa - unlesbar: Merkmal weglassen
                    v = None
            else:
                v = freeze(v)
            if v is None:
                p.pop(k)
            else:
                p[k] = v
        if 'tolg' in p:                       # Anteil der Toleranz in den Massen (siehe offset.reset)
            from . import offset
            v = offset.clean_g(p['tolg'])
            if v is None:
                p.pop('tolg')
            else:
                p['tolg'] = v
        if 'offs' in p:                       # Toleranz als Merkmal (siehe offset): Versatz je Seite in mm, zuletzt aufs Netz
            from . import offset                 # (Zahl, oder je Achse verschieden (dx, dy, dz) seit 0.181.0)
            v = offset.clean(p['offs'])
            if v is None:
                p.pop('offs')
            else:
                p['offs'] = v
        self.params = p
        self.children = None   # nur Gruppen
        self.base = None       # nur Gruppen: [(verts, col)]
        self.c0 = None
        self.s0 = None
        self.recolor = None
        self.hidden = False
        self.locked = False
        self.fillet_src = None   # Original vor der Kantenrundung (Obj)
        self.fillet_r = 0.0
        self.fillet_t0 = None
        self.fillet_state = None
        self.fillet_steps = 8
        self.sel_base = None     # selektives Glaetten: scharfes Ausgangsnetz + gewaehlte Kanten/Ecken (siehe ui._selr_press)
        self.merge_members = None
        self.wrap = None         # Text an eine Flaeche angeschmiegt: dict(base, P, N, c0, straight) (siehe text_wrap)
        self.recon = None        # parametrischer Import: dict(gid=[Flaeche je Dreieck], info) (siehe reconstruct)
        self._cache = {}
        self._pc = None
        self.version = next(_versions)
        if kind == 'screw':
            screw_sync(self, init=True)

    # ---- Caches
    def touch(self):
        if self.kind == 'screw':
            screw_sync(self)
        if self.kind in BENDABLE and (self.params.get('bends') or self.params.get('twists')):
            tube_resync(self)
        if self.kind == 'text' and self.wrap is None and self.params.get('tbend'):
            text_resync(self)
        self._cache = {}
        self._pc = None
        self.version = next(_versions)

    @property
    def tag(self):
        return 'o%d' % self.id

    # ---- Geometrie
    def base_polys(self):
        m = self._base_unoffset()
        if self.params.get('offs') and m:
            # Toleranz (Versatz rundum, siehe offset) als allerletzter Schritt auf dem fertigen Netz - in mm, Groesse bleibt einstellbar
            from . import offset
            r = offset.base_polys(self, m)
            if r is not None:
                return r
        return m

    def _base_unoffset(self, stop=None):
        """Netz in Einheitskoordinaten mit allen Merkmalen ausser der Toleranz. stop = Schluessel eines Add-on-Merkmals:
        das Netz VOR diesem Merkmal (fuer die Vorschau im Fenster des Add-ons, seit 0.139.0)."""
        m = self._base_formed()
        if self.params.get('shell') and m:
            # Aushoehlung als Merkmal: wird aus der Form in ihrer jetzigen Groesse neu gerechnet (Wand bleibt beim Skalieren gleich)
            from . import hollow
            r = hollow.base_polys(self, m)
            if r is not None:
                m = r
        if self.params.get('surf') and m:
            # Oberflaeche (Relief) auf dem fertigen Netz; beim Ziehen an Griffen ohne (schnell)
            from . import surface, roundfeat
            if not roundfeat.PREVIEW:
                r = surface.base_polys(self, m)
                if r is not None:
                    m = r
        if ADDON_FEATURES and m:
            # Merkmale von Add-ons (seit 0.139.0, z. B. Wandloecher): wie Aushoehlung/Oberflaeche aus der Form in ihrer
            # jetzigen Groesse neu gerechnet - apply(obj, Einheits-Netz) -> neues Einheits-Netz oder None (dann ohne)
            for key, feat in list(ADDON_FEATURES.items()):
                if key == stop:
                    return m
                if self.params.get(key):
                    try:
                        r = feat['apply'](self, m)
                    except Exception:   # noqa - Fehler im Add-on: Form ohne das Merkmal zeigen
                        r = None
                    if r is not None:
                        m = r
        return m

    def _base_formed(self):
        from . import formdeform
        if formdeform.generic(self):
            # Gruppe, Netz, Text, Schraube: Verjuengung/Verdrehung/Neigung auf das fertige Netz (Farben bleiben)
            plain = self._base_plain()
            if plain and formdeform.has_any(self.params):
                m = formdeform.deform_generic(self, plain)
                if m is not None:
                    return m
            return plain
        return self._base_plain()

    def _base_plain(self):
        if self.kind in ('group', 'mesh'):
            return self.base
        if self.wrap is not None:
            return self.wrap['base']
        from . import formdeform
        if formdeform.needs(self):
            # Verjuengung/Verdrehung/Neigung bzw. Biegung + Kantenabrundung: gerade Form bauen, dann das Netz verformen
            m = formdeform.base_polys(self)
            if m is not None:
                return m
            plain = {k: v for k, v in self.params.items() if k not in formdeform.KEYS and k not in ('rnd', 'rnda', 'rndx')}
            return get_mesh(self.kind, plain)
        if self.params.get('rnd') or self.params.get('rnda'):
            # Kantenrundung als Merkmal (nicht destruktiv): aus der Grundform neu berechnet, siehe roundfeat
            from . import roundfeat
            m = roundfeat.base_polys(self)
            if m is not None:
                return m
            return get_mesh(self.kind, {k: v for k, v in self.params.items() if k not in ('rnd', 'rnda', 'rndx')})
        if any(k in self.params for k in formdeform.KEYS):          # neutrale Reste (z. B. bei Text/Schraube) nicht in den Netz-Cache
            return get_mesh(self.kind, {k: v for k, v in self.params.items() if k not in formdeform.KEYS})
        return get_mesh(self.kind, self.params)

    def rot_mat(self):
        return rot_matrix(*self.rot)

    def world_polys(self):
        c = self._cache.get('wp')
        if c is not None:
            return c
        R = self.rot_mat()
        sx = self.size[0] * self.flip[0]
        sy = self.size[1] * self.flip[1]
        sz = self.size[2] * self.flip[2]
        px, py, pz = self.pos
        r00, r01, r02 = R[0]
        r10, r11, r12 = R[1]
        r20, r21, r22 = R[2]
        mirrored = (self.flip[0] * self.flip[1] * self.flip[2]) < 0
        out = []
        for verts, col in self.base_polys():
            pts = []
            for (x, y, z) in verts:
                x *= sx
                y *= sy
                z *= sz
                pts.append((r00 * x + r01 * y + r02 * z + px,
                            r10 * x + r11 * y + r12 * z + py,
                            r20 * x + r21 * y + r22 * z + pz))
            if mirrored:
                pts.reverse()
            out.append((pts, col or self.color))
        self._cache['wp'] = out
        return out

    def feature_edges(self, min_deg=28.0):
        """Scharfe Kanten (fuer die dunkle Kantenlinie): [(p0, p1, n1, n2)]."""
        c = self._cache.get('fedges')
        if c is not None:
            return c
        out = []
        if len(self.base_polys()) <= 6000:             # erst zaehlen: grosse Netze nicht in Weltpolygone umrechnen
            from . import fillet
            cp = csg.polys_from(self.world_polys())
            for e in fillet.find_sharp_edges(cp, min_deg):
                out.append((e['C0'], e['C1'], e['n1'], e['n2']))
        self._cache['fedges'] = out
        return out

    def is_heavy(self):
        return len(self.base_polys()) > LOD_LIMIT

    def dec_polys(self):
        base = self.base_polys()
        e = _DEC.get(id(base))
        if e is None or e[0] is not base:
            e = (base, _decimate(base))
            if len(_DEC) > 24:
                _DEC.pop(next(iter(_DEC)))
            _DEC[id(base)] = e
        return e[1]

    def lod_tris(self):
        """Grobe Dreiecke (a, b, c, farbe) in Weltkoordinaten - fuer schnelles Bewegen grosser Netze."""
        c = self._cache.get('lod')
        if c is not None:
            return c
        R = self.rot_mat()
        sx, sy, sz = (self.size[i] * self.flip[i] for i in range(3))
        px, py, pz = self.pos
        mirrored = (self.flip[0] * self.flip[1] * self.flip[2]) < 0
        out = []
        for verts, col in self.dec_polys():
            pts = []
            for (x, y, z) in verts:
                x *= sx
                y *= sy
                z *= sz
                pts.append((R[0][0] * x + R[0][1] * y + R[0][2] * z + px,
                            R[1][0] * x + R[1][1] * y + R[1][2] * z + py,
                            R[2][0] * x + R[2][1] * y + R[2][2] * z + pz))
            if mirrored:
                pts.reverse()
            out.append((pts[0], pts[1], pts[2], col or self.color))
        self._cache['lod'] = out
        return out

    def translate(self, dx, dy, dz):
        """Reines Verschieben: schnelle Caches werden mitgefuehrt statt neu berechnet."""
        keep = {}
        for k in ('aabb', 'aabb_lod'):
            ab = self._cache.get(k)
            if ab:
                keep[k] = ((ab[0][0] + dx, ab[0][1] + dy, ab[0][2] + dz),
                           (ab[1][0] + dx, ab[1][1] + dy, ab[1][2] + dz))
        lod = self._cache.get('lod')
        if lod:
            keep['lod'] = [((a[0] + dx, a[1] + dy, a[2] + dz), (b[0] + dx, b[1] + dy, b[2] + dz),
                            (c[0] + dx, c[1] + dy, c[2] + dz), col) for a, b, c, col in lod]
        self.pos[0] += dx
        self.pos[1] += dy
        self.pos[2] += dz
        self._cache = keep
        self._pc = None
        self.version = next(_versions)

    def pick_tris(self, fast=False):
        if fast and self.is_heavy():
            c = self._cache.get('lodpick')
            if c is None:
                c = [(a, b, cc) for a, b, cc, _ in self.lod_tris()]
                self._cache['lodpick'] = c
            return c
        c = self._cache.get('ptris')
        if c is not None:
            return c
        out = []
        for pts, _ in self.world_polys():
            a = pts[0]
            for i in range(1, len(pts) - 1):
                out.append((a, pts[i], pts[i + 1]))
        self._cache['ptris'] = out
        return out

    def render_tris(self, maxedge=24.0, regions=None):
        if regions:
            key = ('tris', regions)
            c = self._cache.get(key)
            if c is not None:
                return c
            coarse = self.render_tris(maxedge)
            t2f = 1.3 * 1.3
            fine = []
            for tri in coarse:
                a, b, cc, col = tri
                x0, x1 = min(a[0], b[0], cc[0]), max(a[0], b[0], cc[0])
                y0, y1 = min(a[1], b[1], cc[1]), max(a[1], b[1], cc[1])
                z0, z1 = min(a[2], b[2], cc[2]), max(a[2], b[2], cc[2])
                hit = False
                for (mn, mx) in regions:
                    if x1 >= mn[0] and x0 <= mx[0] and y1 >= mn[1] and y0 <= mx[1] and z1 >= mn[2] and z0 <= mx[2]:
                        hit = True
                        break
                if hit:
                    _subdiv(a, b, cc, col, fine, t2f)
                else:
                    fine.append(tri)
            self._cache[key] = fine
            return fine
        c = self._cache.get('tris')
        if c is not None:
            return c
        out = []
        t2 = maxedge * maxedge
        for pts, col in self.world_polys():
            a = pts[0]
            for i in range(1, len(pts) - 1):
                _subdiv(a, pts[i], pts[i + 1], col, out, t2)
        self._cache['tris'] = out
        return out

    def aabb(self):
        c = self._cache.get('aabb')
        if c is not None:
            return c
        from . import npmesh
        base = self.base_polys()
        if len(base) > AABB_NP_MIN:
            # Huelle ueber die konvexe Huelle des Einheitsnetzes (numpy, je Netz einmal): Millisekunden statt alle Weltpolygone in
            # Python - auch fuer feine Grundformen (Kugel Detail 64), die beim Ziehen sonst je Bild neu umgerechnet wuerden
            r = npmesh.world_aabb(base, self.rot_mat(), [self.size[i] * self.flip[i] for i in range(3)], self.pos)
            self._cache['aabb'] = r
            return r
        if FAST and self.is_heavy():
            c = self._cache.get('aabb_lod')
            if c is None:
                mn = [1e18] * 3
                mx = [-1e18] * 3
                for tri in self.lod_tris():
                    for p in tri[:3]:
                        for i in range(3):
                            if p[i] < mn[i]:
                                mn[i] = p[i]
                            if p[i] > mx[i]:
                                mx[i] = p[i]
                c = (tuple(mn), tuple(mx))
                self._cache['aabb_lod'] = c
            return c
        mn = [1e18] * 3
        mx = [-1e18] * 3
        for pts, _ in self.world_polys():
            for p in pts:
                for i in range(3):
                    if p[i] < mn[i]:
                        mn[i] = p[i]
                    if p[i] > mx[i]:
                        mx[i] = p[i]
        r = (tuple(mn), tuple(mx))
        self._cache['aabb'] = r
        return r

    def set_color(self, col):
        self.color = col
        if self.kind in ('group', 'mesh'):
            from . import npmesh
            if npmesh.is_lazy(self.base):              # grosses Netz: Feld behalten (frueher Python-Liste je Dreieck: 1,8 s bei 400 000)
                self.base = npmesh.LazyBase(npmesh.tri_array(self.base))
            else:
                self.base = [(v, col) for v, _ in self.base]
            self.recolor = col
        self.touch()

    # ---- Kopieren
    def clone(self, new_id=False):
        o = Obj.__new__(Obj)
        o.id = next(_ids) if new_id else self.id
        o.kind = self.kind
        o.name = self.name
        o.pos = list(self.pos)
        o.size = list(self.size)
        o.rot = list(self.rot)
        o.flip = list(self.flip)
        o.color = self.color
        o.hole = self.hole
        o.params = dict(self.params)
        o.children = [c.clone(new_id) for c in self.children] if self.children else None
        o.base = self.base
        o._rg = getattr(self, '_rg', None)
        o.c0 = self.c0
        o.s0 = self.s0
        o.recolor = self.recolor
        o.hidden = self.hidden
        o.locked = self.locked
        o.fillet_src = self.fillet_src
        o.fillet_r = self.fillet_r
        o.fillet_t0 = self.fillet_t0
        o.fillet_state = self.fillet_state
        o.fillet_steps = self.fillet_steps
        o.sel_base = self.sel_base
        o.merge_members = self.merge_members
        o.wrap = dict(self.wrap, straight=dict(self.wrap['straight'])) if self.wrap else None
        o.recon = getattr(self, 'recon', None)
        o._cache = self._cache if not new_id else {}
        o._pc = None
        o.version = self.version if not new_id else next(_versions)
        if not new_id:
            o._pc = self._pc
        return o

    # ---- Serialisierung
    def to_dict(self):
        d = dict(kind=self.kind, name=self.name, pos=[float(v) for v in self.pos], size=[float(v) for v in self.size],
                 rot=[float(v) for v in self.rot], flip=[int(v) for v in self.flip], color=self.color, hole=self.hole,
                 params=self.params, hidden=self.hidden, locked=self.locked)
        if self.fillet_src is not None:
            d['fil'] = dict(r=self.fillet_r, t0=self.fillet_t0, state=self.fillet_state, steps=self.fillet_steps,
                            src=self.fillet_src.to_dict())
        if self.merge_members:
            d['merge'] = [c.to_dict() for c in self.merge_members]
        if self.sel_base is not None and self.kind == 'mesh':       # scharfer Koerper + Rundungen (hc.roundsave)
            from . import bigtext, roundsave
            with bigtext.collect(False):                            # packt selbst und merkt sich das Ergebnis
                z = roundsave.packen(self.sel_base)
            if z:
                d['round_save'] = z
        if self.wrap:
            w = self.wrap
            d['wrap'] = dict(**_mesh_field(w['base']),
                             P=[float(v) for v in w['P']], N=[float(v) for v in w['N']], c0=[float(v) for v in w['c0']],
                             straight=dict(size=[float(v) for v in w['straight']['size']], rot=[float(v) for v in w['straight']['rot']],
                                           flip=[int(v) for v in w['straight']['flip']]))
        if self.kind == 'mesh':
            d.update(_mesh_field(self.base))
            d['recolor'] = self.recolor
            if getattr(self, 'recon', None):
                d['recon'] = dict(gid=list(self.recon['gid']), info=self.recon.get('info', {}))
                if self.recon.get('N') is not None:
                    import base64
                    import numpy as np
                    d['recon']['N16'] = base64.b64encode(np.asarray(self.recon['N'], dtype='<f2').tobytes()).decode('ascii')
                if self.recon.get('T0') is not None:
                    import base64
                    import numpy as np
                    d['recon']['T0'] = base64.b64encode(np.asarray(self.recon['T0'], dtype='<f4').tobytes()).decode('ascii')
                    d['recon']['T0_size'] = list(self.recon.get('T0_size', self.size))
        if self.kind == 'group':
            d['children'] = [c.to_dict() for c in self.children]
            d['c0'] = list(self.c0)
            d['s0'] = list(self.s0)
            d['recolor'] = self.recolor
            rg = getattr(self, '_rg', None)
            if rg is not None and self.params.get('rndg'):  # gerundetes Netz mitspeichern: Laden ohne neue Rechnung
                d['rg'] = _rg_pack(rg)
        return d

    @staticmethod
    def from_dict(d):
        o = Obj(d['kind'], d['pos'], d['size'], d['rot'], d['color'], d.get('hole', False),
                d.get('params'), d.get('name'))
        o.flip = list(d.get('flip', [1, 1, 1]))
        o.hidden = d.get('hidden', False)
        o.locked = d.get('locked', False)
        if d.get('fil'):
            f = d['fil']
            o.fillet_r, o.fillet_t0, o.fillet_state = f['r'], f['t0'], f['state']
            o.fillet_steps = f.get('steps', 8)
            o.fillet_src = Obj.from_dict(f['src'])
        if d.get('round_save'):
            from . import roundsave
            o.sel_base = roundsave.auspacken(d['round_save'])
        if d.get('merge'):
            o.merge_members = [Obj.from_dict(x) for x in d['merge']]
        if d.get('wrap'):
            w = d['wrap']
            o.wrap = dict(base=_mesh_from_field(w),
                          P=tuple(w['P']), N=tuple(w['N']), c0=tuple(w['c0']),
                          straight=dict(size=list(w['straight']['size']), rot=list(w['straight']['rot']),
                                        flip=list(w['straight']['flip'])))
            o.pos, o.size, o.rot = [float(v) for v in d['pos']], [float(v) for v in d['size']], [float(v) for v in d['rot']]
            o._cache = {}
        if o.kind == 'mesh':
            o.base = _mesh_from_field(d)
            if d.get('recolor'):
                o.set_color(d['recolor'])
            if d.get('recon'):
                o.recon = dict(gid=list(d['recon'].get('gid', [])), info=d['recon'].get('info', {}))
                if d['recon'].get('N16'):
                    import base64
                    import numpy as np
                    N = np.frombuffer(base64.b64decode(d['recon']['N16']), dtype='<f2').astype('f4').reshape(-1, 3, 3)
                    o.recon['N'] = N
                if d['recon'].get('T0'):
                    import base64
                    import numpy as np
                    o.recon['T0'] = np.frombuffer(base64.b64decode(d['recon']['T0']), dtype='<f4').reshape(-1, 3, 3).copy()
                    o.recon['T0_size'] = list(d['recon'].get('T0_size', o.size))
        if o.kind == 'group':
            o.children = [Obj.from_dict(c) for c in d['children']]
            o.c0 = tuple(d['c0'])
            o.s0 = tuple(d['s0'])
            rg = _rg_unpack(d.get('rg')) if o.params.get('rndg') else None
            if rg is not None:                              # gespeichertes gerundetes Netz der Gruppe
                o._rg = rg
                o.base = base_from_arrays(rg[0], rg[1], rg[2], o.c0, o.s0)
            else:
                gk = None if o.params.get('rndg') else _gcache_key(d)
                hit = _gcache_get(gk) if gk else None
                if hit is not None:                         # Netz vom letzten Oeffnen (seit 0.112.6): nicht neu verschneiden
                    o.base = base_from_arrays(hit[0], hit[1], hit[2], o.c0, o.s0)
                else:
                    r = evaluate_arrays(o.children)
                    if r is not None:
                        A, ci = r[0], r[1]
                        if o.params.get('rndg'):
                            k = [abs(o.size[i]) / max(o.s0[i], 1e-9) for i in range(3)]
                            A, ci = _group_round(o, A, ci, r[2], k)
                        o.base = base_from_arrays(A, ci, r[2], o.c0, o.s0)
                        if gk:
                            _gcache_put(gk, A, ci, r[2])
                    else:
                        polys, _ = evaluate(o.children)
                        o.base = _normalize_base(polys, o.c0, o.s0)
            if d.get('recolor'):
                o.set_color(d['recolor'])
        return o


# ---------------------------------------------------------------- Netze von Gruppen zwischenspeichern (seit 0.112.6)
# Eine Gruppe steht in der Projektdatei nur mit ihren Teilen; beim Oeffnen wurde sie jedes Mal neu verschnitten (dazu gerundete Teile
# neu gerundet) - gemessen 3,6 s von 4,4 s beim Oeffnen eines Nutzerprojekts. Jetzt liegt das fertige Netz in gruppen.cache (Ordner
# neben den Einstellungen), Schluessel = Inhalt der Gruppe (Teile, Huelle, Einstellungen - nicht ihre eigene Lage/Farbe) + Stand
# der Form-Dateien (thumbcache.stand). Aendert sich eines davon, wird neu verschnitten. Auch der Verlauf profitiert (gleiche Gruppen).
GROUP_CACHE_MAX = 400 * 1024 * 1024        # Bytes; aelteste Eintraege fallen zuerst weg
_GC = {}
_GC_LIGHT = ('name', 'pos', 'size', 'rot', 'flip', 'color', 'hole', 'hidden', 'locked', 'recolor')


def _gcache_dir():
    d = _GC.get('dir')
    if d is None:
        import os
        import sys
        app = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sf = os.environ.get('HC_SETTINGS') or os.path.join(app, 'einstellungen.json')
        d = _GC['dir'] = os.path.join(os.path.dirname(sf), 'gruppen.cache')
    return d


def _gcache_key(d):
    import hashlib
    import os
    if os.environ.get('HC_NO_GROUP_CACHE') == '1':
        return None
    try:
        from . import thumbcache
        core = {k: v for k, v in d.items() if k not in _GC_LIGHT}
        h = hashlib.sha1(('gruppe1 ' + thumbcache.stand()).encode('utf-8'))
        h.update(json.dumps(core, sort_keys=True, separators=(',', ':')).encode('utf-8'))
        return h.hexdigest()
    except Exception:  # noqa
        return None


def _gcache_get(key):
    """-> (A (n,3,3) float64, Farbindex (n,), Farben) oder None"""
    import os
    import numpy as np
    p = os.path.join(_gcache_dir(), key + '.bin')
    try:
        with open(p, 'rb') as f:
            raw = f.read()
        if raw[:4] != b'HCG1':
            return None
        n_h = struct.unpack('<I', raw[4:8])[0]
        hd = json.loads(raw[8:8 + n_h].decode('utf-8'))
        n = int(hd['n'])
        o = 8 + n_h
        A = np.frombuffer(raw, dtype='<f4', count=n * 9, offset=o).astype(np.float64).reshape(n, 3, 3)
        ci = np.frombuffer(raw, dtype='<i4', count=n, offset=o + n * 36).astype(np.int64)
        try:
            os.utime(p, None)                       # zuletzt benutzt (Aufraeumen nach Alter)
        except OSError:
            pass
        return A, ci, hd['colors']
    except (OSError, ValueError, KeyError, struct.error):
        return None


def _gcache_put(key, A, ci, colors):
    import os
    import numpy as np
    try:
        d = _gcache_dir()
        os.makedirs(d, exist_ok=True)
        A = np.ascontiguousarray(np.asarray(A, dtype='<f4').reshape(-1, 9))
        ci = np.ascontiguousarray(np.asarray(ci, dtype='<i4').reshape(-1))
        hd = json.dumps({'n': int(len(A)), 'colors': list(colors)}).encode('utf-8')
        p = os.path.join(d, key + '.bin')
        tmp = p + '.neu'
        with open(tmp, 'wb') as f:
            f.write(b'HCG1' + struct.pack('<I', len(hd)) + hd)
            f.write(A.tobytes())
            f.write(ci.tobytes())
        os.replace(tmp, p)
        files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith('.bin')]
        total = sum(os.path.getsize(f) for f in files)
        if total > GROUP_CACHE_MAX:                 # aelteste zuerst weg
            for f in sorted(files, key=os.path.getmtime):
                if total <= GROUP_CACHE_MAX * 0.8 or f == p:
                    break
                total -= os.path.getsize(f)
                os.remove(f)
    except Exception:  # noqa - ohne Zwischenspeicher geht es auch
        pass


def _subdiv(a, b, c, col, out, t2):
    ab = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
    bc = (b[0] - c[0]) ** 2 + (b[1] - c[1]) ** 2 + (b[2] - c[2]) ** 2
    ca = (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2 + (c[2] - a[2]) ** 2
    m = max(ab, bc, ca)
    if m <= t2:
        out.append((a, b, c, col))
        return
    if ab == m:
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
        _subdiv(a, mid, c, col, out, t2)
        _subdiv(mid, b, c, col, out, t2)
    elif bc == m:
        mid = ((b[0] + c[0]) / 2, (b[1] + c[1]) / 2, (b[2] + c[2]) / 2)
        _subdiv(a, b, mid, col, out, t2)
        _subdiv(a, mid, c, col, out, t2)
    else:
        mid = ((c[0] + a[0]) / 2, (c[1] + a[1]) / 2, (c[2] + a[2]) / 2)
        _subdiv(a, b, mid, col, out, t2)
        _subdiv(mid, b, c, col, out, t2)


def new_from_lib(entry):
    label, kind, params, size, color = entry
    if kind == 'sign':                                           # Text-Schild: eine Gruppe aus farbigen Schichten
        from . import textsign
        return textsign.make_obj(dict(params) or None, label)[0]
    if kind == 'chain':                                          # Kettengeflecht: ein Netz, Einstellungen in params['chain']
        from . import chainmail
        return chainmail.make_obj(dict(params) or None, label)[0]
    if kind == 'valvefig':                                       # Kachel "Figur als Ventilkappe": nur ihr Bild (das Werkzeug oeffnet ui)
        import numpy as np
        from . import hollow, valvecalc
        parts = valvecalc.demo()
        arrs = [hollow.arrays_of(m) for m, _c in parts]
        return mesh_from_array(np.concatenate(arrs), color, label, [c for a, (_m, c) in zip(arrs, parts) for _i in range(len(a))])
    if kind == 'mech':                                           # Mechanik-Generator: ein Netz, Einstellungen in params['mech']
        from . import mechgen
        return mechgen.make_obj(dict(params) or None, label)[0]
    o = Obj(kind, (0, 0, size[2] / 2), size, (0, 0, 0), color, kind == 'screw', params, label)      # Schrauben sind Ausschnitt-Werkzeuge (Loch)
    return o


# ---------------------------------------------------------------- Gruppen / CSG


CSG_LIMIT = 60000
CSG_ROUND_STEPS = 12


def csg_world_polys(o):
    """Weltpolygone fuer CSG. Fein gerundete Objekte werden fuer die Rechnung mit CSG_ROUND_STEPS Schritten
    neu gerundet (sonst viel zu langsam); die Originalform bleibt unveraendert erhalten."""
    if (o.kind == 'mesh' and o.fillet_src is not None and o.fillet_state is not None
            and o.fillet_steps > CSG_ROUND_STEPS and not o.params.get('offs')):     # (mit Toleranz: das echte Netz nehmen)
        same = (all(abs(a - b) < 1e-2 for a, b in zip(o.size, o.fillet_state[0])) and
                all(abs(a - b) < 1e-6 for a, b in zip(o.rot, o.fillet_state[1])))
        if same:
            c = o._cache.get('csgpolys')
            if c is not None:
                return c
            from . import fillet
            src = o.fillet_src.clone()
            for i in range(3):
                src.pos[i] += o.pos[i] - o.fillet_t0[i]
            src.touch()
            res, _ = fillet.round_obj(src, o.fillet_r, steps=CSG_ROUND_STEPS)
            c = [(p.v, p.col) for p in res]
            o._cache['csgpolys'] = c
            return c
    return o.world_polys()


AABB_NP_MIN = 200          # ab so vielen Flaechen: Huelle (aabb) ueber das numpy-Feld
NP_CSG_MIN = 3000          # ab dieser Flaechenzahl je Objekt: Dreiecke direkt als numpy-Feld (ohne Python-Polygone)


def world_tri_array(o):
    """Dreiecke eines Objekts in Weltkoordinaten (mm) fuer CSG: (A (T,3,3) float64, Farben je Dreieck (Liste) oder eine Farbe).
    Grosse Netze/Gruppen ueber das numpy-Feld (npmesh), kleine Formen ueber die Polygonliste."""
    import numpy as np
    base = o.base_polys()
    special = (o.kind == 'mesh' and o.fillet_src is not None and o.fillet_state is not None
               and o.fillet_steps > CSG_ROUND_STEPS and not o.params.get('offs'))
    if o.kind in ('mesh', 'group') and len(base) >= NP_CSG_MIN and not special:
        from . import npmesh
        U = npmesh.tri_array(base).astype(np.float64)
        s = np.asarray([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
        R = np.asarray(o.rot_mat(), dtype=np.float64)
        A = (U * s) @ R.T + np.asarray(o.pos, dtype=np.float64)
        if o.flip[0] * o.flip[1] * o.flip[2] < 0:
            A = A[:, ::-1]                                  # gespiegelt: Umlaufsinn umkehren (wie world_polys)
        cols = npmesh.tri_colors(base)
        if cols is not None:
            cols = [c or o.color for c in cols]
            if len(cols) != len(A) or all(c == o.color for c in cols):
                cols = None
        return A, (cols if cols is not None else o.color)
    tris, cols = [], []
    for pts, col in csg_world_polys(o):
        a = pts[0]
        for i in range(1, len(pts) - 1):
            tris.append((a, pts[i], pts[i + 1]))
            cols.append(col or o.color)
    A = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    one = cols[0] if cols and all(c == cols[0] for c in cols) else None
    return A, (one if one is not None else cols)


def evaluate_arrays(members):
    """Vereinigung/Differenz komplett mit numpy-Feldern -> (A (M,3,3), Farbindex je Dreieck, Farben, nur_loecher) oder None."""
    import numpy as np
    if not csg.HAVE_MANIFOLD:
        return None
    solids, holes, colidx = [], [], {}
    first = next((o.color for o in members if not o.hole), None)
    for o in members:
        A, cols = world_tri_array(o)
        if not len(A):
            continue
        if o.hole and first is not None:
            cols = first                                    # Schnittflaechen erhalten die Farbe des ersten Koerpers
        if isinstance(cols, str):
            ci = np.full(len(A), colidx.setdefault(cols, len(colidx)), dtype=np.int64)
        else:
            ci = np.asarray([colidx.setdefault(c, len(colidx)) for c in cols], dtype=np.int64)
        (holes if o.hole else solids).append((A, ci))
    if not solids and not holes:
        return None
    only_holes = not solids
    if only_holes:                                          # nur Loecher: vereinigen (Lochgruppe)
        solids, holes = holes, []
    res = csg.array_evaluate(solids, holes)
    if res is None:
        return None
    A, ci = res
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    ci = np.clip(ci, 0, len(colors) - 1)
    return A, ci, colors, only_holes


def base_from_arrays(A, ci, colors, c0, s0):
    """Dreiecksfeld (Welt, mm) -> base-Liste in Einheitskoordinaten (+ numpy-Feld fuer grosse Netze vormerken)."""
    import numpy as np
    from . import npmesh
    U = (A - np.asarray(c0, dtype=np.float64)) / np.asarray(s0, dtype=np.float64)
    cl = [colors[i] for i in ci.tolist()]
    if len(U) > npmesh.NP_LIMIT:
        return npmesh.LazyBase(U, cl)
    P = list(map(tuple, U.reshape(-1, 3).tolist()))
    it = iter(P)
    base = [([a, b, c], col) for a, b, c, col in zip(it, it, it, cl)]
    if len(base) > npmesh.NP_LIMIT:
        npmesh.seed(base, U)
    return base


def evaluate(members):
    """Vereinigt Volumenkoerper und zieht Loecher ab -> (CPoly-Liste, nur_loecher)."""
    solids, holes = [], []
    total = 0
    for o in members:
        polys = csg.polys_from(csg_world_polys(o))
        total += len(polys)
        (holes if o.hole else solids).append(polys)
    fast = csg.solid_evaluate(solids, holes)
    if fast is not None:
        return fast, not solids
    if total > CSG_LIMIT:                                   # nur der langsame BSP-Notweg ist begrenzt
        # hierher kommt es nur noch, wenn ein Netz so kaputt ist, dass auch csg.repair_mesh es nicht flicken kann
        raise ValueError('Ein Netz ist beschädigt (nicht geschlossen) und ließ sich nicht reparieren. '
                         'Für den langsamen Notweg sind %d Flächen zu viele.' % total)
    acc = []
    if not solids:
        for h in holes:
            acc = csg.union(acc, h)
        return acc, True
    for s in solids:
        acc = csg.union(acc, s)
    for h in holes:
        acc = csg.subtract(acc, h)
    return acc, False


MESH_BIN_MIN = 500         # ab so vielen Flaechen speichern wir ein Netz binaer (float32, base64) statt als Zahlenliste


def _mesh_field(base):
    """Netz (base, Einheitskoordinaten) fuer die Datei: grosse reine Dreiecksnetze kompakt als 'mesh_f32' (base64 von float32, je
    Dreieck 9 Werte) - ca. 20-mal schneller als die Zahlenliste und kleiner; sonst wie bisher 'mesh' (Liste je Polygon)."""
    import base64
    import numpy as np
    from . import npmesh as _npm
    if len(base) >= MESH_BIN_MIN and _npm.all_tris(base):
        from . import npmesh
        A = npmesh.tri_array(base)
        if len(A) == len(base):
            from . import bigtext
            A = np.ascontiguousarray(A, dtype='<f4')
            d = {'mesh_f32': bigtext.Big(A) if bigtext.wanted() else base64.b64encode(A).decode('ascii'), 'mesh_n': int(len(A))}
            d.update(_color_field(_npm.tri_colors(base), len(A)))
            return d
    d = {'mesh': [[round(c, 5) for v in verts for c in v] for verts, _ in base]}
    cols = [c for _v, c in base]
    if any(c is not None for c in cols):
        d.update(_color_field(cols, len(cols)))
    return d


def _color_field(cols, n):
    """Farben je Flaeche fuer die Datei (seit 0.151.0 - mehrfarbige Netze verloren sie beim Speichern): 'mesh_pal' = Farben (None =
    Objektfarbe), 'mesh_ci' = Nummer je Flaeche (uint8/uint16, base64). Aeltere Versionen lesen beides nicht: dann einfarbig."""
    import base64
    import numpy as np
    if cols is None or len(cols) != n or n == 0:
        return {}
    names = {}
    ci = np.fromiter((names.setdefault(c, len(names)) for c in cols), dtype=np.int64, count=n)
    if len(names) > 65535 or (len(names) == 1 and next(iter(names)) is None):
        return {}
    dt = '<u1' if len(names) <= 256 else '<u2'
    return {'mesh_pal': list(names), 'mesh_ci': base64.b64encode(ci.astype(dt).tobytes()).decode('ascii')}


def _colors_from_field(d, n):
    """Gegenstueck zu _color_field -> Liste je Flaeche oder None"""
    if not d.get('mesh_pal') or not d.get('mesh_ci'):
        return None
    import base64
    import numpy as np
    ci = np.frombuffer(base64.b64decode(d['mesh_ci']), dtype='<u1' if len(d['mesh_pal']) <= 256 else '<u2')
    if len(ci) != n or (n and int(ci.max()) >= len(d['mesh_pal'])):
        return None
    return np.array(list(d['mesh_pal']), dtype=object)[ci].tolist()


def _mesh_from_field(d):
    """Gegenstueck zu _mesh_field: liest 'mesh_f32' (neu) oder 'mesh' (alt) -> base-Liste."""
    if 'mesh_f32' in d:
        import base64
        import numpy as np
        from . import npmesh
        U = np.frombuffer(base64.b64decode(d['mesh_f32']), dtype='<f4').reshape(-1, 3, 3)
        cols = _colors_from_field(d, len(U))
        if len(U) > npmesh.NP_LIMIT:
            return npmesh.LazyBase(U, cols)
        P = list(map(tuple, U.astype(np.float64).reshape(-1, 3).tolist()))
        it = iter(P)
        base = [([a, b, c], q) for a, b, c, q in zip(it, it, it, cols or [None] * len(U))]
        if len(base) > npmesh.NP_LIMIT:
            npmesh.seed(base, U)
        return base
    cols = _colors_from_field(d, len(d['mesh'])) or [None] * len(d['mesh'])
    return [([tuple(m[i:i + 3]) for i in range(0, len(m), 3)], c) for m, c in zip(d['mesh'], cols)]


def _normalize_base(polys, c0, s0):
    base = []
    for p in polys:
        verts = [((x - c0[0]) / s0[0], (y - c0[1]) / s0[1], (z - c0[2]) / s0[2])
                 for (x, y, z) in p.v]
        base.append((verts, p.col))
    return base


def make_group(objs):
    r = evaluate_arrays(objs)
    if r is not None:                                       # schneller Weg: numpy-Felder direkt nach/aus manifold
        A, ci, colors, only_holes = r
        if not len(A):
            return None
        V = A.reshape(-1, 3)
        mn, mx = V.min(0), V.max(0)
        c0 = tuple(float(mn[i] + mx[i]) / 2 for i in range(3))
        s0 = tuple(max(float(mx[i] - mn[i]), 1e-3) for i in range(3))
        first = next((o for o in objs if o.hole == only_holes), objs[0])
        g = Obj('group', c0, s0, (0, 0, 0), first.color, only_holes, None, 'Gruppe')
        g.children = [o.clone() for o in objs]
        g.c0, g.s0 = c0, s0
        g.base = base_from_arrays(A, ci, colors, c0, s0)
        return g
    polys, only_holes = evaluate(objs)
    polys = [p for p in polys if p]
    if not polys:
        return None
    mn, mx = csg.bbox(polys)
    c0 = tuple((mn[i] + mx[i]) / 2 for i in range(3))
    s0 = tuple(max(mx[i] - mn[i], 1e-3) for i in range(3))
    first = next((o for o in objs if o.hole == only_holes), objs[0])
    g = Obj('group', c0, s0, (0, 0, 0), first.color, only_holes, None, 'Gruppe')
    g.children = [o.clone() for o in objs]
    g.c0, g.s0 = c0, s0
    g.base = _normalize_base(polys, c0, s0)
    return g


def regroup(g):
    """Netz einer Gruppe aus ihren (geaenderten) Kindern neu berechnen; Lage, Drehung und Massstab der Gruppe bleiben.
    Aendert sich dabei die Huelle (z. B. gerundete Spitze), werden Mitte/Groesse der Gruppe passend nachgefuehrt."""
    r = evaluate_arrays(g.children)
    g._rg = None
    if r is not None:
        A = r[0]
        if not len(A):
            return False
        if g.params.get('rndg'):                            # Kantenabrundung des ganzen zusammengefuegten Koerpers
            k0 = [abs(g.size[i]) / max(g.s0[i], 1e-9) for i in range(3)]
            A, ci_ = _group_round(g, A, r[1], r[2], k0)
            r = (A, ci_, r[2], r[3])
        V = A.reshape(-1, 3)
        mn, mx = V.min(0), V.max(0)
    else:
        polys, _oh = evaluate(g.children)
        polys = [p for p in polys if p]
        if not polys:
            return False
        mn, mx = csg.bbox(polys)
    c1 = tuple(float(mn[i] + mx[i]) / 2 for i in range(3))
    s1 = tuple(max(float(mx[i] - mn[i]), 1e-3) for i in range(3))
    k = [g.size[i] / g.s0[i] for i in range(3)]
    d = mat_vec(g.rot_mat(), tuple(g.flip[i] * k[i] * (c1[i] - g.c0[i]) for i in range(3)))
    g.pos = [g.pos[i] + d[i] for i in range(3)]
    g.size = [k[i] * s1[i] for i in range(3)]
    g.c0, g.s0 = c1, s1
    if r is not None:
        if g.recolor:                                       # umgefaerbte Gruppe: gleich einfarbig ablegen (grosse Netze bleiben Feld)
            import numpy as np
            g.base = base_from_arrays(r[0], np.zeros(len(r[0]), dtype=np.int64), [g.recolor], c1, s1)
        else:
            g.base = base_from_arrays(r[0], r[1], r[2], c1, s1)
    else:
        g.base = _normalize_base(polys, c1, s1)
        if g.recolor:
            g.base = [(v, g.recolor) for v, _ in g.base]
    g.touch()
    return True


GROUP_ROUND = dict(ok=True, msg='', thin=False, info=None, wall=None, brep=None)    # Ergebnis der letzten Gruppen-Rundung (fuer die Oberflaeche)


def _group_round(g, A, ci, colors, k):
    """Kantenabrundung der GANZEN Gruppe (params['rndg'] = (r mm, Schritte)): rundet das zusammengefuegte Netz A (Dreiecke im
    System der Gruppe) mit der exakten Rollkugel (hc.ballround) - auch die Kanten, die erst durch das Zusammenfuegen und
    Ausschneiden entstanden sind. k = Massstab der Gruppe je Achse (der Radius gilt in mm am fertigen Objekt).
    -> (A, ci) gerundet; scheitert die Rundung, das scharfe Netz (GROUP_ROUND sagt warum)."""
    import numpy as np
    GROUP_ROUND.update(ok=False, msg='', thin=False, info=None, wall=None, brep=None)
    rg = g.params.get('rndg')
    if not rg:
        return A, ci
    km = abs(k[0] * k[1] * k[2]) ** (1.0 / 3.0) or 1.0
    T = None
    binfo = None
    try:                                                    # zuerst exakt (hc.brep): echte Flaechen, Rundung = Rollkugel-Flaeche
        from . import brep
        if brep.available() and all(brep.can_shape(c) for c in g.children if not c.hidden):
            T, binfo = brep.round_job(g.children, float(rg[0]) / km, int(rg[1]))
            if T is None:                                   # warum nicht (z. B. Kanten zu kurz - mit Stellen): fuer den Hinweis
                GROUP_ROUND['brep'] = dict(binfo or {})
            if T is not None:
                if g.recolor or len(colors) <= 1:           # einfarbig: keine Farbsuche noetig
                    c1 = np.zeros(len(T), dtype=np.int64)
                else:
                    from . import ballround
                    c1 = ballround.colors_for(T, A, ci)
                info = dict(binfo)
                info['brep'] = True
                info['msg'] = ''
                info['km'] = km
    except Exception:  # noqa
        T = None
    if T is not None:
        GROUP_ROUND['info'] = info
        GROUP_ROUND.update(ok=True, thin=False)
        c1 = np.clip(np.asarray(c1, dtype=np.int64), 0, max(0, len(colors) - 1))
        g._rg = (np.asarray(T, dtype=np.float32), c1.astype(np.int32), list(colors))
        return np.asarray(T, dtype=np.float64), c1
    if int(rg[1]) <= 0:                                     # Fase (Schritte 0) gibt es nur ueber den exakten Weg
        GROUP_ROUND['msg'] = 'Fase am ganzen Koerper nicht moeglich'
        return A, ci
    try:
        from . import ballround
        T, c1, info = ballround.round_colored(A, float(rg[0]) / km, int(rg[1]), ci)
    except Exception as ex:  # noqa
        GROUP_ROUND['msg'] = 'Rechnung: %r' % (ex,)
        return A, ci
    GROUP_ROUND['info'] = info
    if T is None:
        GROUP_ROUND['msg'] = str(info.get('msg') or 'Rundung nicht moeglich')
        if info.get('thin_wall'):                           # duennste Wand in mm am fertigen Objekt (fuer den Hinweis)
            GROUP_ROUND['wall'] = float(info['thin_wall']) * km
        return A, ci
    GROUP_ROUND.update(ok=True, thin=bool(info.get('thin')))
    c1 = np.clip(np.asarray(c1, dtype=np.int64), 0, max(0, len(colors) - 1))
    g._rg = (np.asarray(T, dtype=np.float32), c1.astype(np.int32), list(colors))
    return np.asarray(T, dtype=np.float64), c1


def _rg_pack(rg):
    """Gerundetes Netz einer Gruppe fuer die Datei: Dreiecke (float32), Farbindex, Farben."""
    import base64
    import numpy as np
    A, ci, colors = rg
    return dict(n=int(len(A)), tris=base64.b64encode(np.ascontiguousarray(A, dtype='<f4').tobytes()).decode('ascii'),
                ci=base64.b64encode(np.ascontiguousarray(ci, dtype='<u2').tobytes()).decode('ascii'), colors=list(colors))


def _rg_unpack(d):
    """Gegenstueck zu _rg_pack -> (A (n,3,3) float32, ci, Farben) oder None."""
    if not d:
        return None
    try:
        import base64
        import numpy as np
        A = np.frombuffer(base64.b64decode(d['tris']), dtype='<f4').reshape(-1, 3, 3).copy()
        ci = np.frombuffer(base64.b64decode(d['ci']), dtype='<u2').astype(np.int32)
        if len(A) != int(d['n']) or len(ci) != len(A) or not len(A) or not d.get('colors'):
            return None
        return A, np.clip(ci, 0, len(d['colors']) - 1), list(d['colors'])
    except Exception:  # noqa
        return None


def round_state(o):
    """Kantenabrundung (Eigenschaften) eines Objekts: (Radius mm, Schritte) oder None."""
    if o.fillet_src is not None:
        return (float(o.fillet_r), int(o.fillet_steps))
    ra = o.params.get('rnda')
    if ra:
        return (float(ra[0]), int(ra[1]))
    return None


def has_round(o):
    """Ist das Objekt (oder ein Teil einer Gruppe) ueber die Kantenabrundung gerundet?"""
    if round_state(o) is not None:
        return True
    return bool(o.kind == 'group' and o.children and any(has_round(c) for c in o.children))


def reflect_obj(o, n, c):
    """Spiegelt Objekt an der Ebene (Normale n, durch Punkt c) - exakt."""
    Mw = tuple(tuple((1.0 if i == j else 0.0) - 2 * n[i] * n[j] for j in range(3))
               for i in range(3))
    rel = (o.pos[0] - c[0], o.pos[1] - c[1], o.pos[2] - c[2])
    m = mat_vec(Mw, rel)
    o.pos = [c[0] + m[0], c[1] + m[1], c[2] + m[2]]
    R = rot_matrix(*o.rot)
    MR = mat_mul(Mw, R)
    best, bk = None, 0
    for k in range(3):
        F = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
        F[k][k] = -1.0
        Rn = mat_mul(MR, tuple(tuple(r) for r in F))
        t = mat_trace(Rn)
        if best is None or t > best[0]:
            best, bk = (t, Rn), k
    o.rot = list(euler_from_matrix(best[1]))
    o.flip[bk] *= -1
    o.touch()


def rotate_obj(o, Rw, c):
    rel = (o.pos[0] - c[0], o.pos[1] - c[1], o.pos[2] - c[2])
    m = mat_vec(Rw, rel)
    o.pos = [c[0] + m[0], c[1] + m[1], c[2] + m[2]]
    o.rot = list(euler_from_matrix(mat_mul(Rw, o.rot_mat())))
    o.touch()


def ungroup(g):
    """Gibt die Kinder (mit eingerechneter Gruppen-Transformation) zurueck."""
    R = g.rot_mat()
    S = [abs(g.size[i]) / g.s0[i] for i in range(3)]
    out = []
    for ch in g.children:
        c = ch.clone(new_id=True)
        rel = (ch.pos[0] - g.c0[0], ch.pos[1] - g.c0[1], ch.pos[2] - g.c0[2])
        m = mat_vec(R, (rel[0] * S[0], rel[1] * S[1], rel[2] * S[2]))
        c.pos = [g.pos[0] + m[0], g.pos[1] + m[1], g.pos[2] + m[2]]
        Rc = ch.rot_mat()
        k = [v_len((Rc[0][i] * S[0], Rc[1][i] * S[1], Rc[2][i] * S[2])) for i in range(3)]
        c.size = [ch.size[i] * k[i] for i in range(3)]
        if c.params.get('tolg'):                  # der Anteil der Toleranz in den Massen waechst mit (sonst stimmte "Zuruecksetzen" nicht)
            q = c.params['tolg']
            c.params['tolg'] = tuple(q[i] * (1.0 if abs(k[i] - 1.0) < 1e-9 else k[i]) for i in range(3)) + tuple(q[3:])
        c.rot = list(euler_from_matrix(mat_mul(R, Rc)))
        c.touch()
        out.append(c)
    for i in range(3):
        if g.flip[i] < 0:
            n = mat_vec(R, tuple(1.0 if j == i else 0.0 for j in range(3)))
            for c in out:
                reflect_obj(c, n, g.pos)
    return out


# ---------------------------------------------------------------- Datei / Export


SESSION = '%x' % (time.time_ns() // 1000)            # Objekt-Nummern gelten nur in dieser Sitzung (gespeichert werden sie nicht)


def source_ref(o):
    """Verweis auf ein Objekt, der auch nach Speichern und Laden noch stimmt (Gussformen merken sich so ihre Figur)"""
    return dict(src=o.id, ses=SESSION, fig=[o.name] + [round(float(v), 2) for v in o.size])


def find_source(objs, info, key, part):
    """Das Objekt zu einem Verweis: in derselben Sitzung die Nummer, sonst Name und Groesse. Verweise von vor 0.154.0 kennen nur die
    Nummer (nach dem Laden wertlos, sie kann sogar ein fremdes Teil treffen): dann das Objekt, dessen Name vorn im Namen des Teils steht,
    oder das einzige, das kein Teil einer Form ist. key = Merker der Teile ('negmold', 'mold') -> Obj oder None"""
    if info.get('ses') == SESSION:
        return next((x for x in objs if x.id == info.get('src')), None)
    free = [x for x in objs if x is not part and not x.hole and not (isinstance(x.params, dict) and x.params.get(key))
            and not any(isinstance(c.params, dict) and c.params.get(key) for c in (getattr(x, 'children', None) or ()))]
    fig = info.get('fig')
    if isinstance(fig, (list, tuple)) and len(fig) == 4:
        hit = [x for x in free if x.name == fig[0]]
        return min(hit or free, key=lambda x: sum(abs(float(a) - float(b)) for a, b in zip(x.size, fig[1:])), default=None) \
            if hit or len(free) == 1 else None
    hit = [x for x in free if x.name and part.name.startswith(x.name + ' ')]
    if hit:
        n = max(len(x.name) for x in hit)
        hit = [x for x in hit if len(x.name) == n]
        return hit[0] if len(hit) == 1 else None                # gleichnamige: nicht raten
    return free[0] if len(free) == 1 else None


def save_scene(path, objs, plane):
    from . import bigtext
    with bigtext.collect():                                      # grosse Netze werden erst beim Schreiben zu Text, Stueck fuer Stueck
        data = {'app': 'HoneyCAD', 'version': 1, 'plane': list(plane) if isinstance(plane, (tuple, list)) else [plane, plane],
                'objects': [o.to_dict() for o in objs]}
    with open(path, 'wb') as f:
        for b in bigtext.pieces(data):
            f.write(b)


def load_scene(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return [Obj.from_dict(d) for d in data['objects']], data.get('plane', 200)


def _export_polys(objs, apply_holes):
    """Liste (verts, name) aller zu exportierenden Dreiecke."""
    objs = [o for o in objs if not o.hidden]
    solids = [o for o in objs if not o.hole]
    holes = [o for o in objs if o.hole]
    result = []
    if apply_holes and holes:
        hp = []
        for h in holes:
            hp.append(csg.polys_from(h.world_polys()))
        for s in solids:
            polys = csg.polys_from(s.world_polys())
            for h in hp:
                polys = csg.subtract(polys, h)
            result.append((s.name, [(p.v, None) for p in polys]))
    else:
        for s in solids:
            result.append((s.name, s.world_polys()))
    return result


def _tris(polys):
    for verts, _ in polys:
        for i in range(1, len(verts) - 1):
            yield verts[0], verts[i], verts[i + 1]


def export_stl(path, objs, apply_holes=True):
    tris = []
    for _, polys in _export_polys(objs, apply_holes):
        tris.extend(_tris(polys))
    with open(path, 'wb') as f:
        f.write(b'HoneyCAD binary STL'.ljust(80, b' '))
        f.write(struct.pack('<I', len(tris)))
        for a, b, c in tris:
            u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            l = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
            f.write(struct.pack('<12fH', n[0] / l, n[1] / l, n[2] / l, *a, *b, *c, 0))
    return len(tris)


def export_obj(path, objs, apply_holes=True):
    count = 0
    off = 1
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# HoneyCAD\n')
        for name, polys in _export_polys(objs, apply_holes):
            f.write('o %s\n' % name.replace(' ', '_'))
            for a, b, c in _tris(polys):
                for p in (a, b, c):
                    f.write('v %.5f %.5f %.5f\n' % (p[0], p[2], -p[1]))
                f.write('f %d %d %d\n' % (off, off + 1, off + 2))
                off += 3
                count += 1
    return count


# ---------------------------------------------------------------- Import


def _read_stl(path):
    import re
    data = open(path, 'rb').read()
    if len(data) >= 84:
        n = struct.unpack('<I', data[80:84])[0]
        if 84 + n * 50 == len(data):
            tris = []
            for i in range(n):
                f = struct.unpack('<12f', data[84 + i * 50:84 + i * 50 + 48])
                tris.append([f[3:6], f[6:9], f[9:12]])
            return tris
    txt = data.decode('utf-8', 'ignore')
    vs = re.findall(r'vertex\s+(\S+)\s+(\S+)\s+(\S+)', txt)
    pts = [tuple(float(c) for c in v) for v in vs]
    return [list(pts[i:i + 3]) for i in range(0, len(pts) - 2, 3)]


def _read_obj(path):
    vs, tris = [], []
    for line in open(path, 'r', encoding='utf-8', errors='ignore'):
        if line.startswith('v '):
            p = line.split()
            vs.append((float(p[1]), float(p[2]), float(p[3])))
        elif line.startswith('f '):
            idx = []
            for t in line.split()[1:]:
                i = int(t.split('/')[0])
                idx.append(i - 1 if i > 0 else len(vs) + i)
            for k in range(1, len(idx) - 1):
                tris.append([vs[idx[0]], vs[idx[k]], vs[idx[k + 1]]])
    return tris


def import_mesh(path, texture=False, scale=1.0):
    """STL/OBJ/GLB/glTF -> Obj (kind 'mesh'), auf der Plane, in Originalgroesse (STL/OBJ: 1 Einheit = 1 mm;
    GLB/glTF: Meter -> mm, y oben -> z oben, siehe hc/glbio.py). texture (GLB/glTF, seit 0.151.0): Farben der Textur je Dreieck;
    scale = spaetere Vergroesserung (Feinheit der Farbgrenzen)."""
    import numpy as np
    from . import npmesh
    ext = path.lower().rsplit('.', 1)[-1]
    A = cols = None
    if ext in ('glb', 'gltf'):
        from . import glbio
        if texture:
            A, _note, lb, pal = glbio.read_textured(path, scale=scale)
            cols = np.array(pal, dtype=object)[lb].tolist()
            main = pal[int(np.argmax(np.bincount(lb)))]
        else:
            A, _note = glbio.read(path)
    elif ext != 'obj':
        try:
            A = npmesh.read_stl(path)                       # schnell (numpy), auch bei Millionen Dreiecken
        except Exception:  # noqa
            A = None
    if A is None:
        tris = _read_obj(path) if ext == 'obj' else _read_stl(path)
        if not tris:
            raise ValueError('Keine Dreiecke gefunden')
        A = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if len(A) == 0:
        raise ValueError('Keine Dreiecke gefunden')
    V = A.reshape(-1, 3)
    mn, mx = V.min(0), V.max(0)
    size = [max(float(mx[i] - mn[i]), 1e-3) for i in range(3)]
    c = [float(mn[i] + mx[i]) / 2 for i in range(3)]
    f = 1.0
    U = (A - np.asarray(c)) / np.asarray(size)
    if len(U) > npmesh.NP_LIMIT:
        # grosses Netz: nur das kompakte Feld (wie nach dem Oeffnen eines Projekts) - seit 0.130.2; vorher eine Python-Liste mit rund
        # 550 Byte je Dreieck statt 36 (vier Wichtel, 373 000 Dreiecke: ueber 200 MB, jede Fassung im Verlauf noch einmal)
        base = npmesh.LazyBase(U, cols)
        npmesh.hull(base)                                   # konvexe Huelle gleich berechnen (ca. 0.5 s), dann ist jede Huelle sofort da
    else:
        base = [([tuple(v) for v in tri], c_) for tri, c_ in zip(U.tolist(), cols or [None] * len(U))]
    o = Obj('mesh', (0, 0, size[2] * f / 2), [s * f for s in size], (0, 0, 0), main if cols else '#9aa0ab', False, None,
            name=ext.upper() + '-Import')
    if cols:                                                    # Figur mit Textur: heisst wie die Datei
        import os
        o.name = os.path.splitext(os.path.basename(path))[0][:60] or o.name
    o.base = base
    return o


def _cavities_to_hosts(W, lab, n):
    """Geschlossene Hohlraeume (Flaechen zeigen nach innen, Rauminhalt negativ) dem Teil zuschlagen, in dem sie liegen - sonst wuerde
    aus dem Hohlraum ein eigenes, volles Teil (seit 0.183.0, gezinkter Wuerfel). W (N,3,3), lab je Dreieck -> neue lab, Anzahl"""
    import numpy as np
    det = np.einsum('ij,ij->i', W[:, 0], np.cross(W[:, 1], W[:, 2])) / 6.0
    vol = np.bincount(lab, weights=det, minlength=n)
    if not (vol < 0).any() or not (vol > 0).any():
        return lab, n
    lo = np.full((n, 3), np.inf)
    hi = np.full((n, 3), -np.inf)
    np.minimum.at(lo, lab, W.min(1))
    np.maximum.at(hi, lab, W.max(1))
    to = np.arange(n)
    for c in np.nonzero(vol < 0)[0]:
        host = [h for h in np.nonzero(vol > -vol[c])[0] if (lo[h] < lo[c]).all() and (hi[h] > hi[c]).all()]
        for h in sorted(host, key=lambda q: vol[q]):             # das kleinste Teil, das den Hohlraum wirklich umschliesst
            Q = W[lab == h] - W[lab == c][0, 0]
            a, b, d = Q[:, 0], Q[:, 1], Q[:, 2]
            la, lb, ld = (np.linalg.norm(v, axis=1) for v in (a, b, d))
            w = np.arctan2(np.einsum('ij,ij->i', a, np.cross(b, d)), la * lb * ld + np.einsum('ij,ij->i', a, b) * ld
                           + np.einsum('ij,ij->i', b, d) * la + np.einsum('ij,ij->i', d, a) * lb).sum() / (2.0 * np.pi)
            if w > 0.5:
                to[c] = h
                break
    _u, new = np.unique(to[lab], return_inverse=True)
    return new.reshape(-1), len(_u)


def split_mesh_components(o):
    """Teilt ein Netz-Objekt in seine zusammenhaengenden Teile (z.B. zwei getrennte Figuren in einer STL-Datei).
    -> Liste neuer Objekte (Weltkoordinaten, groesstes Teil zuerst); leer/1 Teil = nichts zu trennen."""
    import numpy as np
    from . import npmesh
    base = o.base_polys()
    if o.kind != 'mesh' or not base:
        return []
    lab, n = npmesh.components(base)
    if n < 2:
        return []
    A = npmesh.tri_array(base).astype(np.float64)
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    s = np.asarray([o.size[i] * o.flip[i] for i in range(3)], dtype=np.float64)
    W = (A.reshape(-1, 3) * s) @ R.T + np.asarray(o.pos, dtype=np.float64)
    W = W.reshape(-1, 3, 3)
    if (o.flip[0] * o.flip[1] * o.flip[2]) < 0:
        W = W[:, [0, 2, 1], :]
    lab, n = _cavities_to_hosts(W, np.asarray(lab), n)
    if n < 2:
        return []
    counts = np.bincount(lab, minlength=n)
    order = np.argsort(-counts, kind='stable')
    out = []
    for rank, ci in enumerate(order):
        P = W[lab == ci]
        V = P.reshape(-1, 3)
        mn, mx = V.min(0), V.max(0)
        size = [max(float(mx[i] - mn[i]), 1e-3) for i in range(3)]
        c = [float(mn[i] + mx[i]) / 2 for i in range(3)]
        U = (P - np.asarray(c)) / np.asarray(size)
        nb = [([tuple(v) for v in tri], None) for tri in U.tolist()]
        if len(nb) > npmesh.NP_LIMIT:
            npmesh.seed(nb, U)
        n_o = Obj('mesh', c, size, (0, 0, 0), o.color, o.hole, None, name='%s %d' % (o.name, rank + 1))
        n_o.base = nb
        if o.recolor:
            n_o.set_color(o.recolor)
        n_o.hidden, n_o.locked = o.hidden, o.locked
        out.append(n_o)
    return out


def mesh_from_array(A, color, name, cols=None):
    """Dreiecksfeld A (n,3,3) in Weltkoordinaten (mm) -> Netz-Objekt 'mesh' an seiner Stelle im Raum.
    cols: Farbe je Dreieck (Liste) fuer mehrfarbige Netze."""
    import numpy as np
    from . import npmesh
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
    V = A.reshape(-1, 3)
    mn, mx = V.min(0), V.max(0)
    size = [max(float(mx[i] - mn[i]), 1e-3) for i in range(3)]
    c = [float(mn[i] + mx[i]) / 2 for i in range(3)]
    U = (A - np.asarray(c)) / np.asarray(size)
    if len(U) > npmesh.NP_LIMIT:
        base = npmesh.LazyBase(U, list(cols)) if cols is not None else npmesh.LazyBase(U)       # grosses Netz: nur das Feld
    elif cols is not None:
        base = [([tuple(v) for v in tri], col) for tri, col in zip(U.tolist(), cols)]
    else:
        base = [([tuple(v) for v in tri], None) for tri in U.tolist()]
    o = Obj('mesh', c, size, (0, 0, 0), color, False, None, name=name)
    o.base = base
    return o


BAKE_KEEP = ('offs', 'ams', 'ams_hex', 'no_support')   # bleiben beim festen Einrechnen: Toleranz, fester AMS-Steckplatz, Stützensperre (3MF) - keine Form


def bake_mesh(o, U, color=None, cols=None):
    """Objekt an Ort und Stelle zum festen Netz machen (seit 0.139.1, z. B. Wandloecher beim Uebernehmen): U = Dreiecke (n, 3, 3)
    in seinen Einheitskoordinaten (wie base_polys). Lage, Drehung, Groesse, Spiegelung, Name, Loch, versteckt und gesperrt
    bleiben, die Farbe auch (color: neue Farbe). Alles, was schon im Netz steckt (Grundform, Verformung, Aushoehlung,
    Oberflaeche, Rundung, Merkmale von Add-ons), faellt weg - es bleiben nur BAKE_KEEP: die Toleranz (offs, wirkt weiter und
    wird wie bei jedem Netz fuer eine neue Groesse neu gerechnet) und der feste AMS-Steckplatz. Beim Strecken wird das Netz
    danach nur noch mitgestreckt. cols (seit 0.152.0) = Farbe je Dreieck (hex oder None = Objektfarbe)."""
    import numpy as np
    from . import npmesh
    U = np.ascontiguousarray(np.asarray(U, dtype=np.float32).reshape(-1, 3, 3))
    if cols is not None and len(cols) != len(U):
        raise ValueError('Zahl der Farben und Dreiecke passt nicht zusammen.')
    if not len(U) or not np.isfinite(U).all():
        raise ValueError('Das Netz ist leer oder ungültig.')
    if len(U) > npmesh.NP_LIMIT:
        base = npmesh.LazyBase(U, None if cols is None else list(cols))   # grosses Netz: nur das Feld (wie beim Laden)
    else:
        P = list(map(tuple, U.astype(np.float64).reshape(-1, 3).tolist()))
        it = iter(P)
        base = [([a, b, c], col) for a, b, c, col in zip(it, it, it, cols if cols is not None else [None] * len(U))]
    o.kind = 'mesh'
    o.params = {k: v for k, v in o.params.items() if k in BAKE_KEEP}
    o.base = base
    if color:
        o.color = color
    o.children = None
    o.c0 = o.s0 = None
    o._rg = None
    o.recolor = None
    o.fillet_src, o.fillet_r, o.fillet_t0, o.fillet_state = None, 0.0, None, None
    o.sel_base = None
    o.merge_members = None
    o.wrap = None
    o.recon = None
    o.touch()
    return o


def mesh_from_polys(polys, color, name):
    """CPoly-Liste (Weltkoordinaten) -> Obj 'mesh' (Quelle fuer Rundung u.a.)."""
    polys = [p for p in polys if p]
    mn, mx = csg.bbox(polys)
    c0 = tuple((mn[i] + mx[i]) / 2 for i in range(3))
    s0 = tuple(max(mx[i] - mn[i], 1e-3) for i in range(3))
    o = Obj('mesh', c0, s0, (0, 0, 0), color, False, None, name)
    o.base = _normalize_base(polys, c0, s0)
    return o


def world_cpolys(o):
    return csg.polys_from(o.world_polys())


def sharp_equiv(o):
    """Scharfe Quelle eines gerundeten Objekts an seiner aktuellen Position (sonst das Objekt selbst).
    None, wenn Groesse/Drehung nach dem Runden veraendert wurden."""
    if o.fillet_src is None or o.fillet_state is None:
        return o.clone()
    same = (all(abs(a - b) < 1e-2 for a, b in zip(o.size, o.fillet_state[0])) and
            all(abs(a - b) < 1e-6 for a, b in zip(o.rot, o.fillet_state[1])))
    if not same:
        return None
    s = o.fillet_src.clone(new_id=True)
    for i in range(3):
        s.pos[i] += o.pos[i] - o.fillet_t0[i]
    s.hole, s.hidden, s.name = o.hole, o.hidden, o.name
    s.fillet_src, s.fillet_r, s.fillet_t0, s.fillet_state = None, 0.0, None, None
    if o.params.get('offs'):                              # Toleranz (hc.offset) gehoert zum Objekt, nicht zur Rundung
        s.params['offs'] = o.params['offs']
    if o.recolor:
        s.set_color(o.recolor)
    s.touch()
    return s


# ---------------------------------------------------------------- gebogene Roehre
def tube_dims(o):
    """(dx, dy, H) der geraden Roehre - bei gebogener Roehre aus d0, sonst die Objektgroesse."""
    from . import tubebend
    return tuple(o.params['d0']) if tubebend.is_bent(o.params) else tuple(o.size)


def _tube_center(o):
    """Mitte der Huelle im lokalen mm-System (Ursprung = Mitte der Grundflaeche)."""
    from . import tubebend
    if tubebend.is_bent(o.params):
        mn, mx = tubebend.bbox(o.params)
        return tuple((mn[i] + mx[i]) / 2.0 for i in range(3))
    return (0.0, 0.0, o.size[2] / 2.0)


def tube_snapshot(o):
    """Vor einer Parameteraenderung aufrufen: merkt sich die Lage der Grundflaeche (damit sie ortsfest bleibt)."""
    R = o.rot_mat()
    c = _tube_center(o)
    v = (c[0] * o.flip[0], c[1] * o.flip[1], c[2] * o.flip[2])
    return tuple(o.pos[i] - (R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2]) for i in range(3))


def tube_rebase(o, base):
    """Nach der Aenderung: Groesse = neue Huelle, Position so, dass die Grundflaeche bei `base` bleibt."""
    from . import tubebend
    if tubebend.is_bent(o.params):
        mn, mx = tubebend.bbox(o.params)
        o.size = [mx[i] - mn[i] for i in range(3)]
    c = _tube_center(o)
    R = o.rot_mat()
    v = (c[0] * o.flip[0], c[1] * o.flip[1], c[2] * o.flip[2])
    o.pos = [base[i] + R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2] for i in range(3)]
    o.touch()


def tube_set_mods(o, bends=None, twists=None):
    """Biegungen ((h, bx, by), ...) und/oder Verdrehungen ((h, grad, laenge), ...) setzen (None = unveraendert); beide leer =
    gerade Roehre. Grundflaeche bleibt ortsfest."""
    base = tube_snapshot(o)
    cur_b = o.params.get('bends') or ()
    cur_t = o.params.get('twists') or ()
    if bends is not None:
        cur_b = tuple(tuple(float(v) for v in b) for b in bends if abs(b[1]) > 1e-6 or abs(b[2]) > 1e-6)
    if twists is not None:
        cur_t = tuple(tuple(float(v) for v in t) for t in twists if abs(t[1]) > 1e-6)
    if cur_b or cur_t:
        o.params['_k'] = o.kind
        if not o.params.get('d0'):
            o.params['d0'] = tuple(float(v) for v in o.size)
        if cur_b:
            o.params['bends'] = cur_b
        else:
            o.params.pop('bends', None)
        if cur_t:
            o.params['twists'] = cur_t
        else:
            o.params.pop('twists', None)
    else:
        d0 = o.params.pop('d0', None)
        o.params.pop('bends', None)
        o.params.pop('twists', None)
        o.params.pop('_k', None)
        if d0:
            o.size = list(d0)
    tube_rebase(o, base)


def tube_set_bends(o, bends):
    """Biegungen setzen ((h, bx, by), ...); leer = keine Biegung (Verdrehungen bleiben). Grundflaeche bleibt ortsfest."""
    tube_set_mods(o, bends=bends)


def tube_set_twists(o, twists):
    """Verdrehungen setzen ((h, grad, laenge), ...); Biegungen bleiben."""
    tube_set_mods(o, twists=twists)


def tube_set_length(o, H):
    """Roehre am oberen Ende verlaengern/kuerzen (Laenge H der geraden Roehre); Grundflaeche bleibt ortsfest.
    Gebogene Roehre: der letzte gerade Abschnitt wird laenger/kuerzer (mindestens knapp ueber der letzten Biegung)."""
    from . import tubebend
    base = tube_snapshot(o)
    if tubebend.is_bent(o.params):
        hmax = max([b[0] for b in (o.params.get('bends') or ())] + [t[0] for t in (o.params.get('twists') or ())])
        H = max(H, hmax + 1.0)
        d0 = list(o.params['d0'])
        d0[2] = H
        o.params['d0'] = tuple(d0)
    else:
        o.size[2] = max(0.1, H)
    tube_rebase(o, base)


def tube_resync(o):
    """Wurde die Groesse einer gebogenen Form geaendert (Griffe/Felder), werden ihre Biegeparameter passend gesetzt: nur die
    geaenderten Masse wachsen (Mittellinie gestreckt, Querschnitt/Rundung bleiben sauber), gleiches Verhaeltnis auf allen Achsen
    skaliert alles (tubebend.fit). Bis 0.116.5 wurde immer gleichmaessig mit der am staerksten geaenderten Achse skaliert - beim
    Ziehen an einer Seite sprang die Form (Nutzer 0.116.6)."""
    from . import tubebend
    p = o.params
    if not tubebend.is_bent(p):
        return
    mn, mx = tubebend.bbox(p)
    bb = [mx[i] - mn[i] for i in range(3)]
    tgt = list(o.size)
    if all(abs(tgt[i] - bb[i]) <= 1e-6 * max(1.0, bb[i]) for i in range(3)):
        return
    q = tubebend.fit(p, tgt)
    for k in ('d0', 'bends', 'twists', 'bend_r'):
        if k in q:
            p[k] = q[k]
    mn, mx = tubebend.bbox(p)
    o.size = [mx[i] - mn[i] for i in range(3)]


def bent_resync(o):
    """Biegeparameter einer gebogenen Grundform oder eines gebogenen Textes an o.size anpassen (siehe tube_resync/text_resync)
    -> True, wenn das Objekt so eine Form ist."""
    if o.kind in BENDABLE and (o.params.get('bends') or o.params.get('twists')):
        tube_resync(o)
        return True
    if o.kind == 'text' and o.wrap is None and o.params.get('tbend'):
        text_resync(o)
        return True
    return False


def is_bent_obj(o):
    """Gebogene/verdrehte Grundform oder gebogener Text (Groesse haengt an Parametern, siehe bent_resync)?"""
    from . import tubebend, textbend
    if o.kind in BENDABLE:
        return tubebend.is_bent(o.params)
    return o.kind == 'text' and o.wrap is None and textbend.is_bent(o.params)


# ---------------------------------------------------------------- Text: biegen und an Flaechen anschmiegen
def text_dims(o):
    """(Breite, Hoehe, Dicke) des GERADEN Textes in mm."""
    if o.wrap is not None:
        return tuple(o.wrap['straight']['size'])
    from . import textbend
    return tuple(o.params['d0']) if textbend.is_bent(o.params) else tuple(o.size)


def _text_c(o):
    """Mitte der Huelle im lokalen mm-System (Ursprung = Mitte des geraden Textes)."""
    from . import textbend
    if o.wrap is None and textbend.is_bent(o.params):
        mn, mx = textbend.bbox(o.params)
        return tuple((mn[i] + mx[i]) / 2.0 for i in range(3))
    return (0.0, 0.0, 0.0)


def text_mid(o):
    """Weltpunkt der Textmitte (Mitte des geraden Textes) - der feste Punkt beim Biegen."""
    R = o.rot_mat()
    c = _text_c(o)
    v = (c[0] * o.flip[0], c[1] * o.flip[1], c[2] * o.flip[2])
    return tuple(o.pos[i] - (R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2]) for i in range(3))


def _text_rebase(o, M):
    from . import textbend
    if textbend.is_bent(o.params):
        mn, mx = textbend.bbox(o.params)
        o.size = [max(1e-3, mx[i] - mn[i]) for i in range(3)]
    c = _text_c(o)
    R = o.rot_mat()
    v = (c[0] * o.flip[0], c[1] * o.flip[1], c[2] * o.flip[2])
    o.pos = [M[i] + R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2] for i in range(3)]
    o.touch()


def text_set_bend(o, tb):
    """Text biegen: tb = (bx, by, bz) in Grad (alle 0 = gerade). Die Textmitte bleibt an ihrem Ort."""
    from . import textbend
    if o.wrap is not None:
        return False
    M = text_mid(o)
    tb = tuple(max(-textbend.BEND_MAX, min(textbend.BEND_MAX, float(v))) for v in tb)
    if any(abs(v) > 1e-6 for v in tb):
        if not textbend.is_bent(o.params):
            o.params['d0'] = tuple(float(v) for v in o.size)
        o.params['tbend'] = tb
    else:
        d0 = o.params.pop('d0', None) if o.params.get('tbend') else None
        o.params.pop('tbend', None)
        if d0:
            o.size = list(d0)
    _text_rebase(o, M)
    return True


def text_resync(o):
    """Groesse eines gebogenen Textes geaendert (Griffe/Felder): die geraden Masse (d0) der GEAENDERTEN Achsen wachsen im selben
    Verhaeltnis mit, die anderen bleiben (die Biegung kann sie etwas mitwachsen lassen); gleiches Verhaeltnis auf allen Achsen =
    alles skaliert. Bis 0.116.5 galt immer die am staerksten geaenderte Achse fuer alle - beim Ziehen an einer Seite sprang der Text."""
    from . import textbend
    p = o.params
    if not textbend.is_bent(p):
        return
    mn, mx = textbend.bbox(p)
    bb = [mx[i] - mn[i] for i in range(3)]
    tgt = list(o.size)
    if all(abs(tgt[i] - bb[i]) <= 1e-6 * max(1.0, bb[i]) for i in range(3)):
        return
    r = [max(0.01, tgt[i] / bb[i]) if bb[i] > 1e-9 else 1.0 for i in range(3)]
    p['d0'] = tuple(max(0.05, v * r[i]) for i, v in enumerate(p['d0']))
    mn, mx = textbend.bbox(p)
    o.size = [max(1e-3, mx[i] - mn[i]) for i in range(3)]


def text_fit_width(o):
    """Nach Aenderung von Text/Schrift: Breite passend zur Buchstabenhoehe setzen (auch gebogen/angeschmiegt)."""
    from .textgen import text_aspect
    from . import textbend
    a = text_aspect(o.params.get('text', ''), o.params.get('font', 'arial'), o.params.get('detail', 6))
    if o.wrap is not None:
        s = o.wrap['straight']['size']
        s[0] = max(0.5, s[1] * a)
    elif textbend.is_bent(o.params):
        M = text_mid(o)
        d0 = o.params['d0']
        o.params['d0'] = (max(0.5, d0[1] * a), d0[1], d0[2])
        _text_rebase(o, M)
    else:
        o.size[0] = max(0.5, o.size[1] * a)


def text_wrap(o, surf, P, N):
    """Text am Weltpunkt P (Flaechennormale N) an die Flaeche `surf` (textfit.Surface) schmiegen. Das Ergebnis ist ein festes Netz
    in o.wrap (Weltlage in pos/size, Drehung 0); die geraden Masse bleiben in o.wrap['straight'] fuer spaeteres Neu-Anpassen/Loesen."""
    from . import textbend, textfit
    st = o.wrap['straight'] if o.wrap else dict(size=list(text_dims(o)), rot=list(o.rot), flip=list(o.flip))
    d0 = tuple(st['size'])
    unit = textbend._straight(o.params)
    Nn, U, _V = textfit.frame(N, float(o.params.get('fit_rot', 0.0)))
    radius = math.hypot(d0[0], d0[1]) / 2.0 * 1.6 + d0[2] + 4.0
    near = surf.near(P, radius)
    if near.count == 0:
        return False
    Vw, counts = textfit.wrap(unit, d0, near, P, Nn, U, float(o.params.get('fit_depth', 0.3)))
    Un, mn, mx = textbend.normalize(Vw)
    o.wrap = dict(base=textbend.to_polys(Un, counts), P=tuple(float(v) for v in P), N=tuple(float(v) for v in Nn),
                  c0=tuple((mn[i] + mx[i]) / 2.0 for i in range(3)), straight=st)
    o.pos = [(mn[i] + mx[i]) / 2.0 for i in range(3)]
    o.size = [max(1e-3, mx[i] - mn[i]) for i in range(3)]
    o.rot = [0.0, 0.0, 0.0]
    o.flip = [1, 1, 1]
    o.touch()
    return True


def text_unwrap(o):
    """Anpassung loesen: wieder der gerade (bzw. gebogene) Text an derselben Stelle."""
    from . import textbend
    if o.wrap is None:
        return False
    st = o.wrap['straight']
    o.wrap = None
    o.rot = list(st['rot'])
    o.flip = list(st['flip'])
    if textbend.is_bent(o.params):
        o.params['d0'] = tuple(st['size'])
        mn, mx = textbend.bbox(o.params)
        o.size = [max(1e-3, mx[i] - mn[i]) for i in range(3)]
    else:
        o.size = list(st['size'])
    o.touch()
    return True


def unmerge(m):
    """Stellt die Teile eines zusammengefuegten (gerundeten) Objekts wieder her."""
    shift = [0.0, 0.0, 0.0]
    if m.fillet_t0 is not None and m.fillet_state is not None:
        same = (all(abs(a - b) < 1e-2 for a, b in zip(m.size, m.fillet_state[0])) and
                all(abs(a - b) < 1e-6 for a, b in zip(m.rot, m.fillet_state[1])))
        if same:
            shift = [m.pos[i] - m.fillet_t0[i] for i in range(3)]
    out = []
    for c in m.merge_members:
        n = c.clone(new_id=True)
        for i in range(3):
            n.pos[i] += shift[i]
        n.merge_members = c.merge_members
        n.touch()
        out.append(n)
    return out


def can_split(o):
    """Besteht das Objekt aus getrennt wiederherstellbaren Teilen (Gruppe / Zusammenfuegung, auch gerundet)?"""
    if o.kind == 'group':
        return True
    if o.kind == 'mesh':
        if o.merge_members:
            return True
        s = o.fillet_src
        return s is not None and (s.kind == 'group' or bool(s.merge_members))
    return False


def split_parts(o, raw=False):
    """Teile von `o` als neue Objekte in Weltkoordinaten (oder None). Auch ein spaeter gerundetes
    Zusammengefuegt-Objekt liefert seine Ursprungsteile zurueck.
    Gruppe mit Toleranz (hc.offset): beim Anwenden rueckte die Gruppe um d nach oben (Unterseite blieb liegen) - die Teile kommen
    ohne Toleranz zurueck und darum wieder an ihre alte Hoehe (Trennen, Herausloesen ...). raw=True: ohne diese Korrektur (der
    3MF-Export versetzt die Teile selbst und braucht ihre Lage in der Gruppe)."""
    if o.kind == 'group':
        parts = ungroup(o)
        from . import offset
        d = offset.vec(o)[2]
        if d and not raw and abs(o.rot[0]) < 1e-9 and abs(o.rot[1]) < 1e-9:
            for c in parts:
                c.pos[2] -= d
                c.touch()
        return parts
    if o.kind != 'mesh':
        return None
    if o.merge_members:
        return unmerge(o)
    s = o.fillet_src
    if s is not None and (s.kind == 'group' or s.merge_members):
        src = sharp_equiv(o)
        if src is None:                       # Groesse/Drehung danach geaendert: Lage der Quelle nachfuehren
            src = s.clone(new_id=True)
            if o.fillet_t0 is not None:
                for i in range(3):
                    src.pos[i] += o.pos[i] - o.fillet_t0[i]
            src.touch()
        if src.kind == 'group':
            return ungroup(src)
        if src.merge_members:
            return unmerge(src)
    return None
