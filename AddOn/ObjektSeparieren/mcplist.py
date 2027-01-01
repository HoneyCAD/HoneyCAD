# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Liste der Werkzeuge fuer eine KI. Beim Programmstart wird nur diese Datei gelesen; mcp.py mit den Werkzeugen selbst (und
allem, was sie brauchen) kommt beim ersten Aufruf dazu."""
SHAPES = ('square', 'round', 'hex')
VIEWS = {'front': (-90.0, 0.0), 'back': (90.0, 0.0), 'left': (180.0, 0.0), 'right': (0.0, 0.0), 'top': (-90.0, 89.0), 'bottom': (-90.0, -89.0),
         'iso': (-50.0, 25.0), 'front_left': (-135.0, 10.0), 'front_right': (-45.0, 10.0), 'back_left': (135.0, 10.0), 'back_right': (45.0, 10.0)}
KINDS = {'peg_on_part': 'part', 'peg_on_body': 'body', 'loose_pin': 'pin', 'filament': 'fil', 'none': 'none'}


def register(api):
    def S(props=None, req=()):
        return {'type': 'object', 'properties': props or {}, 'required': list(req)}

    def add(name, desc, schema, fn, write=True, title=None):
        def ruf(**a):
            from . import mcp                                     # erst jetzt: laedt das ganze Add-on (0.3 s)
            return getattr(mcp, fn)(api, **a)
        api.add_mcp_tool(name, 'Objekt separieren: ' + desc, schema, ruf, write, title)
    num, yes, whole = {'type': 'number'}, {'type': 'boolean'}, {'type': 'integer'}
    px = {'type': 'array', 'items': num, 'minItems': 2, 'maxItems': 2}
    v3 = {'type': 'array', 'items': num, 'minItems': 3, 'maxItems': 3}
    part = {'type': ['integer', 'string'], 'description': 'Nummer oder Name des Teils (split_status)'}
    ret = {'type': 'boolean', 'description': 'Bild mitschicken'}
    vid = {'type': 'string', 'description': 'Ansicht, zu der die Bildpunkte gehören (Standard: die letzte)'}
    conn = {'type': {'type': 'string', 'enum': list(KINDS), 'description': 'peg_on_part = Zapfen am Teil, Loch im Körper (Standard); peg_on_body = umgekehrt; loose_pin = loser Stift; '
                     'filament = Loch für 1.75-mm-Filament; none = nur kleben'},
            'shape': {'type': 'string', 'enum': list(SHAPES)},
            'tolerance': {'type': 'number', 'description': 'Spiel rundum in mm (Standard 0.2; beliebig genau)'},
            'thickness_percent': {'type': 'number', 'description': 'Dicke des Zapfens, 100 = passend gewählt'},
            'length_percent': {'type': 'number', 'description': 'Länge des Zapfens, 100 = passend gewählt'},
            'inner_gap': {'type': 'number', 'description': 'Spiel zwischen den Schnittflächen in mm (Standard 0.15; gilt ab 0.4 mm hinter der Naht, außen liegt der schmale Rand an)'}}
    add('split_start', 'beginnen: Figur in Körperteile zerlegen, die sich drucken und zusammenstecken lassen. Öffnet das Fenster (der Nutzer sieht zu), sucht natürliche Übergänge '
        '(5–30 s) und gibt Teile, Empfehlungen und eine Kurzanleitung zurück.',
        S({'id': dict(whole, description='ID des Objekts (list_objects)'), 'show_window': dict(yes, description='Fenster zeigen (Standard true)'),
           'use_colors': dict(yes, description='Farben des Modells beim Suchen als Hilfe nutzen (Standard true; false bei fehlerhafter Textur: nur die Form)')}, ['id']), 't_start', title='Separieren beginnen')
    add('split_status', 'Stand: alle Teile mit Größe, Farbe, Verbinder und Warnungen, offene Empfehlungen, Auswahl, Größe der Figur mit Vorschlägen.', S(), 't_status', False, 'Stand')
    add('split_view', 'Bild ansehen. mode "candidates" = nummerierte Vorschläge auf der Figur, "colors" = Figur in ihren eigenen Farben, "parts" = Teile auseinandergezogen mit Nummern, "selection" = jetzige Auswahl mit Nahtlinie, '
        '"print" = für den Druck ausgerichtet auf der Platte (schraffiert = braucht Stützen, rosa = Gesicht), "marks" = markierte Details mit Nummern (split_mark), "plain" = nur Form. Bildpunkte (x nach rechts, y nach unten) gelten danach für split_select und split_line.',
        S({'mode': {'type': 'string', 'enum': ['candidates', 'parts', 'selection', 'print', 'plain', 'colors', 'marks']}, 'view': {'type': 'string', 'enum': sorted(VIEWS)}, 'yaw': num, 'pitch': num,
           'explode': {'type': 'number', 'description': 'Auseinanderziehen, 0 = zusammengesteckt, 1 = normal'}, 'part': dict(part, description='nur dieses Teil zeigen'),
           'candidates': {'type': 'array', 'items': whole, 'description': 'nur diese Vorschläge zeigen (Standard: die empfohlenen)'},
           'center': dict(v3, description='Bildmitte in mm'), 'extent': {'type': 'number', 'description': 'sichtbare Höhe in mm'}, 'labels': yes,
           'width': {'type': 'integer', 'minimum': 200, 'maximum': 1600}, 'height': {'type': 'integer', 'minimum': 200, 'maximum': 1600}}), 't_view', False, 'Ansehen')
    add('split_candidates', 'alle gefundenen natürlichen Körperteile auflisten (Arm, Hand, Kopf …): Anteil, Güte der Naht, Dicke an der Naht, was darin liegt.',
        S({'part': part, 'only_recommended': yes, 'min_share': {'type': 'number', 'description': 'nur ab so viel Prozent der Oberfläche'},
           'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200}}), 't_candidates', False, 'Vorschläge')
    add('split_select', 'einen Bereich auswählen (noch ohne Schnitt). Genau eins von: candidate; pixel oder point (findet das natürliche Körperteil dort); polygon (Umriss in Bildpunkten); '
        'brush_points + brush_radius (mm); box. combine "add"/"subtract"/"intersect" verrechnet mit der vorhandenen Auswahl. snap legt die Naht in die nächste Falte.',
        S({'candidate': whole, 'pixel': px, 'point': dict(v3, description='Punkt in mm (Projekt)'), 'polygon': {'type': 'array', 'items': px, 'minItems': 3},
           'brush_points': {'type': 'array', 'items': v3, 'minItems': 1, 'maxItems': 500}, 'brush_radius': num,
           'box': {'type': 'object', 'properties': {'min': v3, 'max': v3}, 'required': ['min', 'max']}, 'part': part,
           'through': dict(yes, description='polygon: ganz hindurch statt nur Sichtbares'), 'combine': {'type': 'string', 'enum': ['new', 'add', 'subtract', 'intersect']},
           'snap': dict(yes, description='Naht in die nächste Falte legen (Standard true)'), 'view_id': vid, 'return_view': ret}), 't_select', title='Auswählen')
    add('split_grow', 'Auswahl auf den nächstgrößeren (steps > 0) oder kleineren (steps < 0) natürlichen Teil an derselben Stelle ändern, z. B. Hand → Unterarm → ganzer Arm.',
        S({'steps': whole, 'return_view': ret}), 't_grow', title='Auswahl größer/kleiner')
    add('split_deselect', 'Auswahl aufheben.', S(), 't_deselect', title='Auswahl aufheben')
    add('split_line', 'gerader Schnitt entlang einer Linie im letzten Bild (quer über das Teil ziehen, beide Enden im Leeren). Wählt die kleinere Seite aus.',
        S({'start': px, 'end': px, 'snap': dict(yes, description='Naht danach in die nächste Falte legen'), 'view_id': vid, 'return_view': ret}, ['start', 'end']), 't_line', title='Schnittlinie')
    add('split_seam', 'Naht selbst zeichnen: Punkte entlang der gewünschten Naht, dazwischen rastet sie in Falten und auf Farbgrenzen ein. Reichen die Punkte nicht ringsum, läuft sie hinten '
        'herum von selbst weiter. Wählt die kleinere Seite aus.',
        S({'points': {'type': 'array', 'items': v3, 'minItems': 2, 'maxItems': 200, 'description': 'Punkte in mm (Projekt), der Reihe nach'},
           'pixels': {'type': 'array', 'items': px, 'minItems': 2, 'maxItems': 200, 'description': 'oder Bildpunkte der letzten Ansicht'},
           'ring': dict(yes, description='die Punkte liegen schon rings um das Teil'), 'part': part, 'snap': dict(yes, description='einrasten (Standard true), sonst kürzester Weg'),
           'view_id': vid, 'return_view': ret}), 't_seam', title='Naht zeichnen')
    add('split_mark', 'Magischer Pinsel: ein kleines Detail (Auge, Emblem, Schnalle, Schnürsenkel) kurz antippen oder übermalen – der Rand wird aus der Form gefunden, Farben helfen nur. '
        'Es wird nur markiert, noch nichts getrennt. Es gibt immer nur EIN markiertes Teil: Weitere Striche (auch daneben) kommen dazu, not_part=true nimmt eine übergelaufene Stelle weg '
        'und rechnet die Grenze neu. Erst nach split_mark_cut beginnt das nächste Teil. '
        'Vorher mit split_view (center, extent) nah heranholen.',
        S({'pixels': {'type': 'array', 'items': px, 'minItems': 1, 'maxItems': 200, 'description': 'Punkt oder Strich in Bildpunkten der letzten Ansicht'},
           'points': {'type': 'array', 'items': v3, 'minItems': 1, 'maxItems': 200, 'description': 'oder in mm (Projekt)'},
           'brush_mm': {'type': 'number', 'description': 'Halbmesser des Pinsels: etwa halb so breit wie das Detail (Standard 1.2 % der Figur)'},
           'not_part': dict(yes, description='diese Stelle gehört nicht dazu'),
           'steps': dict(whole, description='nächster weiterer (> 0) oder engerer (< 0) Rand der zuletzt markierten Stelle'),
           'edges': {'type': 'string', 'enum': ['auto', 'hard', 'soft'], 'description': 'auto (Standard), hard = nur scharfe Kanten, soft = nur weiche Übergänge'},
           'alike': dict(yes, description='alle anderen Stellen in der Farbe des Markierten dazunehmen (eine rote Scheibe markiert → alle); nur bei Modellen mit Farben'),
           'delete': dict(yes, description='alles Markierte entfernen'), 'part': part, 'view_id': vid, 'return_view': ret}), 't_mark', title='Detail markieren')
    add('split_mark_cut', 'alles Markierte als EIN Teil heraustrennen. Es reicht depth_mm in die Figur hinein (ebener Boden, wo es geht) und steckt mit play_mm Spiel in einer passenden Tasche. '
        'Was hinter anderen Stellen der Figur liegt, bleibt an ihr, damit es sich gerade herausziehen lässt.',
        S({'depth_mm': {'type': 'number', 'description': 'Standard 2'}, 'play_mm': {'type': 'number', 'description': 'Spiel rundum, Standard 0.15; beliebig genau'},
           'name': {'type': 'string'}, 'return_view': ret}), 't_mark_cut', title='Markiertes heraustrennen')
    add('split_hollow', 'Figur innen aushöhlen, zum Beispiel für ein Licht (Lampe, Laterne, Haus). Vorher die Fenster mit split_mark markieren (oder schon mit split_mark_cut heraustrennen): Hinter jedem ist der '
        'Hohlraum offen, eine schmale Leiste hält die Scheibe. Überall bleibt wall_mm Wand, die Decke ist schräg und druckt sich ohne Stützen. on=false macht die Figur wieder massiv.',
        S({'on': yes, 'wall_mm': {'type': 'number', 'description': 'Wandstärke, Standard 2'}, 'part': dict(part, description='Teil mit den Fenstern (Standard: das mit den meisten)'),
           'return_view': ret}), 't_hollow', title='Innen aushöhlen')
    add('split_plane', 'gerader Schnitt durch eine Ebene: point (mm) und axis oder normal. radius begrenzt ihn auf die Stelle um point (z. B. nur ein Bein).',
        S({'point': v3, 'axis': {'type': 'string', 'enum': ['x', 'y', 'z']}, 'normal': v3, 'part': part, 'radius': num, 'snap': yes, 'return_view': ret}, ['point']), 't_plane', title='Schnittebene')
    add('split_cut', 'Auswahl abtrennen (oder gleich candidate) und den Verbinder setzen. Die Naht folgt genau der Falte, beide Seiten passen spaltfrei aneinander.',
        S(dict({'candidate': whole, 'name': {'type': 'string'}, 'color': {'type': 'string', 'description': 'Hex, z. B. #d7a12c'}, 'return_view': ret}, **conn)), 't_cut', title='Trennen')
    add('split_auto', 'automatisch trennen: die empfohlenen Teile, die ersten count oder bestimmte candidates. preview=true zeigt nur, was getrennt würde.',
        S(dict({'count': whole, 'candidates': {'type': 'array', 'items': whole}, 'preview': yes, 'return_view': ret,
                'pairs': {'type': 'string', 'enum': ['together', 'separate'], 'description': 'Nachbarglieder mit gemeinsamer Naht (beide Beine unter einem Rock): zusammen mit einem '
                          'Verbinder (Standard) oder einzeln; siehe pairs in split_status'}}, **conn)), 't_auto', title='Automatisch trennen')
    add('split_connector', 'Verbinder eines Teils (part) oder aller Teile (all_parts) ändern: Art, Form, Toleranz, Dicke, Länge.',
        S(dict({'part': part, 'all_parts': yes, 'depth_mm': {'type': 'number', 'description': 'nur Details: Tiefe in der Figur (dazu tolerance = Spiel)'}, 'return_view': ret}, **conn)), 't_connector', title='Verbinder')
    add('split_size', 'Größe der GANZEN Figur ansehen oder ändern (ohne Angabe: nur ansehen, mit Vorschlägen für 1 mm und 2 mm Wand um die Verbinder). Verbinder behalten ihre mm.',
        S({'percent': num, 'height_mm': num, 'longest_mm': num, 'wall_mm': {'type': 'number', 'enum': [1, 2], 'description': 'so groß, dass überall diese Wand bleibt'}, 'return_view': ret}),
        't_size', title='Figurgröße')
    add('split_join', 'ein abgetrenntes Teil wieder fest mit seinem Nachbarn verbinden.', S({'part': part}, ['part']), 't_join', title='Wieder verbinden')
    add('split_rename', 'Teile benennen und färben.',
        S({'parts': {'type': 'array', 'minItems': 1, 'items': {'type': 'object', 'properties': {'part': part, 'name': {'type': 'string'}, 'color': {'type': 'string'}}, 'required': ['part']}}}, ['parts']),
        't_rename', title='Benennen')
    add('split_part', 'ein Teil genau: Maße, Volumen, Nachbarn, Verbinder, weitere Vorschläge darin.', S({'part': part}, ['part']), 't_part', False, 'Teil ansehen')
    add('split_check', 'zweite Prüfung jeder Trennung: geschlossen, passt zusammengesteckt, lässt sich herausziehen, Wandstärke um den Verbinder, Lage der Naht, Reste der anderen Seite.', S({'part': part}), 't_check', False, 'Prüfen')
    add('split_orient', 'Teile für den Druck ausrichten: Verbinder zur Platte (dort sieht man die Stützen später nicht), möglichst wenig sichtbare Stützstellen, nie eine im Gesicht, dünne Spitzen '
        'zuletzt (thin_spot = dünne Stelle, die lange alles allein trägt und abbrechen kann). Je Teil mehrere Lagen zur Wahl mit Messwerten. part + choice nimmt eine andere, part + direction legt eine eigene fest, on=false setzt die Figur wieder zusammen.',
        S({'on': yes, 'part': part, 'choice': dict(whole, description='Nummer aus choices'), 'direction': dict(v3, description='diese Seite des Teils (an der Figur gesehen) kommt zur Platte'),
           'return_view': ret}), 't_orient', title='Für den Druck ausrichten')
    add('split_face', 'Gesicht festlegen, damit dort nie eine Stütze hinkommt: pixel oder point = Nase, radius in mm. Ohne Angabe: zeigen, was erkannt wurde. In der 3MF-Datei ist die Stelle '
        'für Stützen gesperrt.', S({'pixel': px, 'point': dict(v3, description='Punkt in mm (Projekt)'), 'radius': num, 'direction': dict(v3, description='Blickrichtung (Standard: aus der Oberfläche)'),
                                    'add': dict(yes, description='weiteres Gesicht statt ersetzen'), 'protect': dict(yes, description='false = Schutz abschalten'), 'view_id': vid, 'return_view': ret}),
        't_face', title='Gesicht')
    add('split_undo', 'Schritte zurücknehmen (redo=true: wiederholen).', S({'steps': {'type': 'integer', 'minimum': 1, 'maximum': 60}, 'redo': yes, 'marks': dict(yes, description='nur Schritte von split_mark')}), 't_undo', title='Schritt zurück')
    add('split_finish', 'fertig: Teile als eigene Objekte ins Projekt übernehmen (apply=false: verwerfen). layout "assembled" = zusammengesetzt am alten Platz, "on_plate" = nebeneinander auf der '
        'Platte, "print" = für den Druck ausgerichtet wie split_orient (Standard, wenn schon ausgerichtet); colors "parts" = jedes Teil seine Farbe, "original" = wie vorher (Standard bei Figuren mit eigenen Farben, sonst "parts").',
        S({'apply': yes, 'layout': {'type': 'string', 'enum': ['assembled', 'on_plate', 'print']}, 'colors': {'type': 'string', 'enum': ['parts', 'original']}}), 't_finish', title='Übernehmen')
