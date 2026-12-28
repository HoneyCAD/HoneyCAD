# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Sprachen (Deutsch / English). Die Programmtexte im Quellcode sind deutsch; bei Englisch werden sie beim Anzeigen
uebersetzt (Tk-Optionen text/label, Meldungsfenster, Dateidialoge, Statuszeile, Fenstertitel, Listen).
Deutsch = keine Aenderung, kein Eingriff in tkinter. Umschalten: Optionen > Sprache (gilt nach dem Neustart).

Eintraege mit %s / %d / %.1f usw. gelten als Muster: sie passen auf den fertig formatierten Text; die Reihenfolge der
Platzhalter muss in beiden Sprachen gleich sein."""
import json
import os
import re
import sys

LANGS = {'de': 'Deutsch', 'en': 'English'}
LANG = 'de'


def _settings_path():
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get('HC_SETTINGS') or os.path.join(base, 'einstellungen.json')


def saved_lang():
    v = os.environ.get('HC_LANG')            # nur fuer Tests/Fehlersuche
    if v in LANGS:
        return v
    try:
        with open(_settings_path(), 'r', encoding='utf-8') as f:
            v = json.load(f).get('lang')
        return v if v in LANGS else None
    except Exception:  # noqa
        return None


EN = {
    # --- Menues / Knoepfe (Werkzeugleiste)
    'Datei ▾': 'File ▾', 'Datei-Menü': 'File menu',
    'Rückgängig (Strg+Z)': 'Undo (Ctrl+Z)', 'Wiederholen (Strg+Y)': 'Redo (Ctrl+Y)',
    'Kopieren': 'Copy', 'Kopieren (Strg+C)': 'Copy (Ctrl+C)',
    'Einfügen': 'Paste', 'Einfügen (Strg+V)': 'Paste (Ctrl+V)',
    'Duplizieren': 'Duplicate', 'Duplizieren (Strg+D)': 'Duplicate (Ctrl+D)',
    'Löschen': 'Delete', 'Löschen (Entf)': 'Delete (Del)',
    'Gruppieren': 'Group', 'Zu einem Körper vereinen, Löcher abziehen (Strg+G)': 'Merge into one body, subtract holes (Ctrl+G)',
    'Zusammenfügen': 'Merge', 'Mehrere Objekte zu EINEM Objekt mit einer Farbe verschmelzen (Strg+M)':
        'Fuse several objects into ONE object with a single colour (Ctrl+M)',
    'Trennen': 'Ungroup', 'Gruppe / zusammengefügtes Objekt wieder trennen (Strg+Shift+G)':
        'Split a group / merged object again (Ctrl+Shift+G)',
    'Ausrichten': 'Align',
    'Ausrichten: Objekte wählen, dann Basisobjekt anklicken und einen Punkt wählen':
        'Align: select objects, click the base object and pick a point',
    'Spiegeln ▾': 'Mirror ▾', 'Objekt spiegeln': 'Mirror object',
    'Drehen ▾': 'Rotate ▾', 'Objekt um 90° drehen': 'Rotate object by 90°',
    'Auf Plane (D)': 'To plane (D)', 'Objekt auf die Arbeitsfläche setzen (D)': 'Drop object onto the work plane (D)',
    'Selektives Glätten ▾': 'Selective rounding ▾',
    'Menü (Taste R = Ein/Aus): Ein-/Ausschalten, Kante/Ecke, Radius, Feinheit (Schritte) für die Rundung einzelner Kanten':
        'Menu (key R = on/off): switch on/off, edge/corner, radius, fineness (steps) for rounding single edges',
    'Lineal ▾': 'Ruler ▾',
    'Menü (Taste L = Ein/Aus): Nullpunkt setzen, Abstände des gewählten Objekts ablesen und eintippen':
        'Menu (key L = on/off): set the origin, read and type distances of the selected object',
    'Optionen ▾': 'Options ▾', 'Optionen: Design, Raster, Sprache …': 'Options: theme, grid, language …',
    'Perspektive': 'Perspective', 'Perspektive / Orthogonal (P)': 'Perspective / Orthographic (P)',
    'Orthogonal': 'Orthographic',
    'Drahtgittermodell': 'Wireframe',
    'Drahtgittermodell: nur Kanten zeigen, auch von innen sichtbar (GPU)': 'Wireframe: show edges only, visible from inside too (GPU)',
    'Drahtgittermodell braucht den GPU-Renderer (OpenGL)': 'Wireframe needs the GPU renderer (OpenGL)',
    'Drahtgittermodell an': 'Wireframe on', 'Volumenmodell': 'Solid model',
    'Eigene Farbe wählen': 'Choose custom colour', 'Farbe wählen': 'Choose colour',
    # --- Datei-Menue
    'Neu': 'New', 'Strg+N': 'Ctrl+N', 'Öffnen...': 'Open...', 'Strg+O': 'Ctrl+O', 'Speichern': 'Save', 'Strg+S': 'Ctrl+S',
    'Speichern unter...': 'Save as...', 'Importieren (STL/OBJ)...': 'Import (STL/OBJ)...',
    'Export als STL (3D-Druck)...': 'Export as STL (3D printing)...', 'Export als OBJ...': 'Export as OBJ...',
    'Beenden': 'Quit',
    # --- Optionen-Menue
    'Design: Hell': 'Theme: Light', 'Design: Dunkel': 'Theme: Dark', 'Hell': 'Light', 'Dunkel': 'Dark',
    'Design: %s': 'Theme: %s', 'Automatisch (10 mm)': 'Automatic (10 mm)', 'Plane-Raster anzeigen': 'Show plane grid',
    'Kantenglättung (Anti-Aliasing)': 'Edge smoothing (anti-aliasing)', 'Löcher durchsichtig anzeigen': 'Show holes transparent',
    'Plane-Raster: %s': 'Plane grid: %s', 'Sprache': 'Language',
    'Update …': 'Update …', 'Neue Version aus einem RAR/ZIP-Archiv einspielen': 'Install a new version from a RAR/ZIP archive',
    # --- Selektives Glaetten
    'Selektives Glätten einschalten (R)': 'Enable selective rounding (R)', 'Kante wählen': 'Pick edge', 'Ecke wählen': 'Pick corner',
    'Radius: Eigene Angabe …': 'Radius: custom value …', 'Standard': 'Standard', 'sehr fein': 'very fine',
    'maximal (Resin)': 'maximum (resin)', 'Feinheit: Eigene Angabe …': 'Fineness: custom value …',
    'sehr empfindlich, ~5°': 'very sensitive, ~5°', 'empfindlich, ~11°': 'sensitive, ~11°', 'Standard, ~22°': 'standard, ~22°',
    'nur deutliche Kanten, ~45°': 'clear edges only, ~45°', 'nur scharfe Kanten, ~90°': 'sharp edges only, ~90°',
    'Kantenerkennung: Eigene Angabe (0-100 %) …': 'Edge detection: custom value (0-100 %) …',
    'Radius %s mm': 'Radius %s mm', 'Feinheit: %s Schritte (%s)': 'Fineness: %s steps (%s)',
    'Kantenerkennung: %s %% (%s)': 'Edge detection: %s %% (%s)',
    'Kantenerkennung: Gerade Kanten': 'Edge detection: Straight edges',
    'Kantenerkennung: Gebogene Kanten': 'Edge detection: Curved edges',
    'Kantenerkennung: Runde Kanten': 'Edge detection: Round edges',
    'Selektives Glätten': 'Selective rounding',
    'Radius': 'Radius', 'Rundungsradius in mm (0.1 - 50):': 'Rounding radius in mm (0.1 - 50):',
    'Feinheit': 'Fineness', 'Schritte der Rundung (1 - 32, mehr = feiner):': 'Rounding steps (1 - 32, more = finer):',
    'Kantenerkennung': 'Edge detection',
    'Schwelle in Prozent (0 = auch glatte Kanten, 100 = nur volle Umkehr):':
        'Threshold in percent (0 = smooth edges too, 100 = full reversal only):',
    'eine Kante': 'an edge', 'eine Ecke': 'a corner', 'Kante': 'Edge', 'Ecke': 'Corner',
    'Selektives Glätten AN (%s, Radius %s mm, %d Schritte): %s anklicken. Esc/Button = aus':
        'Selective rounding ON (%s, radius %s mm, %d steps): click %s. Esc/button = off',
    'Selektives Glätten: %s, Radius %s mm, %d Schritte (Button einschalten)':
        'Selective rounding: %s, radius %s mm, %d steps (press the button to switch on)',
    'Selektives Glätten: erst genau ein (nicht gesperrtes) Objekt auswählen':
        'Selective rounding: first select exactly one (unlocked) object',
    'Objekt hat zu viele Flächen (%d) für die selektive Rundung': 'Object has too many faces (%d) for selective rounding',
    'Zu viele Kanten (%d) - Kantenerkennung (Schwelle) erhöhen': 'Too many edges (%d) - raise the edge detection threshold',
    'Keine Kanten bei dieser Schwelle gefunden (Kantenerkennung senken)': 'No edges found at this threshold (lower the edge detection)',
    'Keine Kanten bei %g %% Kantenerkennung gefunden (nur Kanten ab ~%d° Knick) - Wert senken, z. B. 50 %% für Quaderkanten': 'No edges found at %g %% edge detection (only edges from ~%d° bend) - lower the value, e.g. 50 %% for box edges',
    'Selektives Glätten ausgeschaltet': 'Selective rounding switched off',
    'Keine %s getroffen - näher an die Kante bzw. Ecke klicken (Esc = beenden)': 'No %s hit - click closer to the edge or corner (Esc = quit)',
    'Diese Kante gehört zu einer schon gerundeten Stelle - nicht noch einmal wählbar': 'This edge belongs to an already rounded spot - cannot be picked again',
    'Diese Ecke gehört zu einer schon gerundeten Stelle - nicht noch einmal wählbar': 'This corner belongs to an already rounded spot - cannot be picked again',
    'Ist bereits mit diesen Einstellungen (Radius %s mm, %d Schritte) gerundet': 'Already rounded with these settings (radius %s mm, %d steps)',
    'Diese Stelle konnte nicht gerundet werden (Radius evtl. zu groß oder Fläche zu klein/gebogen)':
        'This spot could not be rounded (radius maybe too large or face too small/curved)',
    'Die Kante grenzt an Rundungen mit verschiedenen Radien (%s mm) - gleichen Radius wählen':
        'The edge touches roundings with different radii (%s mm) - choose the same radius',
    'Rundung des ersten gerundeten Objekts (%s mm) für alles': 'Rounding of the first rounded object (%s mm) used for all',
    'Wird abgerundet ...': 'Rounding ...',
    'Rundung nicht plausibel (Ergebnis verworfen) - anderen Radius probieren': 'Rounding not plausible (result discarded) - try another radius',
    ' - Radius auf %s mm begrenzt (Fläche gebogen oder zu kurz)': ' - radius limited to %s mm (face curved or too short)',
    '%s mit %s mm abgerundet%s': '%s rounded with %s mm%s',
    # --- Ansichten
    '⌂ Home': '⌂ Home', 'Standardansicht (H)': 'Default view (H)', 'Einpassen': 'Fit', 'Alles einpassen (F)': 'Fit all (F)',
    'Oben': 'Top', 'Ansicht von oben': 'View from top', 'Vorne': 'Front', 'Ansicht von vorne': 'View from front',
    'Rechts': 'Right', 'Ansicht von rechts': 'View from right',
    'Technische Zeichnung als PDF...': 'Technical drawing as PDF...', 'Technische Zeichnung als PDF': 'Technical drawing as PDF',
    'Technische Zeichnung': 'Technical drawing', 'Vorderansicht': 'Front view', 'Draufsicht': 'Top view',
    'Seitenansicht von links': 'Left side view', 'Raumbild': 'Isometric view', 'Benennung': 'Title', 'Maßstab': 'Scale',
    'Maße B × T × H (mm)': 'Size W × D × H (mm)', 'Projektion': 'Projection', 'Methode 1': 'First angle', 'Erstellt mit': 'Created with',
    'Blatt (quer)': 'Sheet (landscape)', 'Automatisch': 'Automatic', 'Verdeckte Kanten gestrichelt zeichnen': 'Draw hidden edges dashed',
    'PDF nach dem Speichern öffnen': 'Open PDF after saving', 'Speichern...': 'Save...', 'PDF-Datei': 'PDF file',
    'Zeichnung als PDF-Datei speichern': 'Save the drawing as a PDF file', 'Zeichnung wird gerechnet ...': 'Computing drawing ...',
    'Auswahl: %s': 'Selection: %s', 'Nichts ausgewählt - alle sichtbaren Objekte': 'Nothing selected - all visible objects',
    'Zeichnung gespeichert: %s (Maßstab %s, Blatt %s)': 'Drawing saved: %s (scale %s, sheet %s)',
    ' - gewählter Maßstab passt nicht auf das Blatt': ' - chosen scale does not fit the sheet', '%d Objekte': '%d objects',
    'Vorderansicht, Draufsicht, Seitenansicht von links, Raumbild\nund die Hauptmaße. Vorn ist die Seite zu −Y.':
        'Front view, top view, left side view, isometric view\nand the overall dimensions. Front is the side towards −Y.',
    'Rückansicht': 'Rear view', 'Seitenansicht von rechts': 'Right side view', 'Untersicht': 'Bottom view', 'Übersicht': 'Overview',
    'Maße': 'Dimensions', 'Maßtabelle': 'Dimension table', 'Bauplan': 'Build plan', 'Blatt': 'Sheet', 'Inhalt': 'Content',
    'Blickrichtung': 'Viewing direction', 'verdeckt': 'hidden', 'sichtbar': 'visible',
    'Koordinatenmaße ab Ursprung links unten: h waagerecht, v senkrecht (mm)': 'Ordinate dimensions from the origin at bottom left: h horizontal, v vertical (mm)',
    'Nicht alle Werte haben Platz - vollständig in der Maßtabelle auf dem nächsten Blatt.': 'Not all values fit - the complete list is in the dimension table on the next sheet.',
    'Alle Werte in mm. Ursprung = linke untere Ecke der Ansicht; h nach rechts, v nach oben.': 'All values in mm. Origin = bottom left corner of the view; h to the right, v upwards.',
    'Größe der Ansicht (h × v)': 'Size of the view (h × v)',
    'Waagerechte Koordinaten h (jede Kante, jede Mitte)': 'Horizontal coordinates h (every edge, every centre)',
    'Senkrechte Koordinaten v (jede Kante, jede Mitte)': 'Vertical coordinates v (every edge, every centre)',
    'Kreise K (Bohrung, Zapfen, Zylinder): Nr | Ø | Mitte h | v | Mitte Welt | Linie': 'Circles K (hole, pin, cylinder): no | Ø | centre h | v | centre world | line',
    'Bögen B (Rundung): Nr | R | Mitte h | v | von° | bis° (gegen den Uhrzeigersinn, 0° = +h) | Mitte Welt | Linie':
        'Arcs B (fillet): no | R | centre h | v | from° | to° (counter-clockwise, 0° = +h) | centre world | line',
    'Gerade Kanten L: Nr | h1 v1 -> h2 v2 | Länge | Winkel zu +h | Linie': 'Straight edges L: no | h1 v1 -> h2 v2 | length | angle to +h | line',
    'Freie Kurven F (weder Gerade noch Kreisbogen): Nr | Bereich h | Bereich v | Punkte | Linie':
        'Free curves F (neither line nor arc): no | range h | range v | points | line',
    '%d weitere Einträge sind nicht aufgeführt (zu viele für die Tabelle).': '%d more entries are not listed (too many for the table).',
    'Bauplan zum Nachbauen mit den HoneyCAD-MCP-Werkzeugen': 'Build plan for rebuilding with the HoneyCAD MCP tools',
    'S5.body und S5.extra1 stehen für die id im Feld body bzw. den ersten Eintrag im Feld extra der Antwort von S5.':
        'S5.body and S5.extra1 stand for the id in the field body and the first entry of the field extra in the result of S5.',
    'Gehört nicht zum gezeichneten Modell (entstand nur nebenher).': 'Not part of the drawn model (a by-product only).',
    'Die Schritte der Reihe nach ausführen. S1, S2 ... stehen für die id, die der jeweilige Schritt zurückgibt. Maße in mm, Winkel in Grad, position = Mitte des Objekts, Dezimalpunkt. hole=true ist ein Loch: es wird beim Gruppieren abgezogen.':
        'Run the steps in order. S1, S2 ... stand for the id returned by that step. Sizes in mm, angles in degrees, position = centre of the object, decimal point. hole=true is a hole: it is subtracted when grouping.',
    'Für diese Auswahl gibt es keine Bauvorschrift (nur freie Netze). Die Maße stehen in den Ansichten und Maßtabellen.':
        'There is no build recipe for this selection (free meshes only). The dimensions are in the views and dimension tables.',
    'Ohne eigenes Blatt, weil spiegelgleich zur Gegenseite: ': 'No sheet of its own because it mirrors the opposite side: ',
    'Maßblätter: je Ansicht alle Maße und eine Maßtabelle': 'Dimension sheets: all dimensions and a table per view',
    'Bauplan zum Nachbauen (für eine KI über MCP)': 'Build plan for rebuilding (for an AI via MCP)',
    'Zeichnung gespeichert: %s (%d Blätter %s, Übersicht im Maßstab %s)': 'Drawing saved: %s (%d sheets %s, overview at scale %s)',
    'Übersicht mit Vorderansicht, Draufsicht, Seitenansicht und Raumbild.\nVorn ist die Seite zu −Y.':
        'Overview with front view, top view, side view and isometric view.\nFront is the side towards −Y.',
    'OBEN': 'TOP', 'UNTEN': 'BOTTOM', 'VORN': 'FRONT', 'HINTEN': 'BACK', 'RECHTS': 'RIGHT', 'LINKS': 'LEFT',
    # --- Eigenschaften-Panel
    'EIGENSCHAFTEN': 'PROPERTIES', 'Name': 'Name', 'Art': 'Type', 'Farbe': 'Colour', 'Volumenkörper': 'Solid', 'Loch': 'Hole',
    'Position (mm), Z = Höhe': 'Position (mm), Z = height', 'Größe (mm)': 'Size (mm)', 'Drehung (°)': 'Rotation (°)',
    'Kantenabrundung (mm), 0 = aus': 'Edge rounding (mm), 0 = off', 'Schritte der Rundung (1 - 20)': 'Rounding steps (1 - 20)',
    'Kantenabrundung': 'Edge rounding', 'Keine Rundung': 'No rounding', 'Geringe Rundung': 'Small rounding', 'Mittlere Rundung': 'Medium rounding',
    'Große Rundung': 'Large rounding', 'Feinheit der Rundung': 'Rounding fineness', 'Grob': 'Coarse', 'Fein': 'Fine', 'Sehr fein': 'Very fine', 'Rundung mit 16 Schritten: sehr glatt (mehr Flächen, etwas langsamer)': 'Rounding with 16 steps: very smooth (more faces, a bit slower)',
    'Rundung mit 4 Schritten: schnell, Facetten sichtbar': 'Rounding with 4 steps: fast, facets visible',
    'Rundung mit 10 Schritten: glatt (Standard)': 'Rounding with 10 steps: smooth (default)', 'Feinheit der Rundung (1 grob - 10 fein)': 'Rounding fineness (1 coarse - 10 fine)',
    'Auf Plane': 'To plane', 'Strg+G': 'Ctrl+G', 'Strg+Shift+G': 'Ctrl+Shift+G',
    'Verbundene Teile (Mehrfachauswahl)': 'Joined parts (multi-select)', 'Herauslösen': 'Extract',
    'Markierte Teile als eigene Objekte lösen; der Rest bleibt verbunden': 'Release selected parts as separate objects; the rest stays joined',
    'Teil löschen': 'Delete part', 'Markierte Teile entfernen; der Rest bleibt verbunden': 'Remove selected parts; the rest stays joined',
    'Objekte': 'Objects', 'Verstecken': 'Hide', 'Auswahl ein-/ausblenden (Strg+H)': 'Show/hide selection (Ctrl+H)',
    'Alle zeigen': 'Show all', 'Alle Objekte einblenden (Strg+Shift+H)': 'Show all objects (Ctrl+Shift+H)',
    'Sperren': 'Lock', 'Auswahl sperren/entsperren (Strg+L)': 'Lock/unlock selection (Ctrl+L)',
    'Importieren': 'Import', 'STL/OBJ-Datei importieren': 'Import STL/OBJ file',
    '  (versteckt)': '  (hidden)', '  [gesperrt]': '  [locked]', '  [Loch]': '  [hole]', '  (zusammengefügt)': '  (merged)',
    'Gesperrt': 'Locked', 'Entsperrt': 'Unlocked', 'Form-Parameter': 'Shape parameters',
    # --- Formen
    'Quader': 'Box', 'Zylinder': 'Cylinder', 'Kugel': 'Sphere', 'Kegel': 'Cone', 'Pyramide': 'Pyramid', 'Keil': 'Wedge',
    'Dach': 'Roof', 'Halbkugel': 'Hemisphere', 'Torus': 'Torus', 'Röhre': 'Tube', 'Sechskant': 'Hexagon', 'Dreieck': 'Triangle',
    'Stern': 'Star', 'Herz': 'Heart', 'Rund-Quader': 'Rounded box', 'Paraboloid': 'Paraboloid', 'Rundes Dach': 'Round roof',
    'Ikosaeder': 'Icosahedron', 'Zahnrad': 'Gear', 'Zahnräder': 'Gears', 'Biegeradius (x Breite)': 'Bend radius (x width)', 'Biegeradius (x Ø)': 'Bend radius (x Ø)', 'Biegen: erst genau eine Röhre, einen Zylinder oder Quader auswählen': 'Bend: first select exactly one tube, cylinder or box', 'Verdrehen: erst genau eine Röhre, einen Zylinder oder Quader auswählen': 'Twist: first select exactly one tube, cylinder or box', 'Schrauben': 'Screws', 'Schraube': 'Screw', 'Kopf: Durchmesser (mm)': 'Head: diameter (mm)', 'Kopf: Länge (mm)': 'Head: length (mm)', 'Gewinde: Durchmesser (mm)': 'Thread: diameter (mm)', 'Gewinde: Länge (mm)': 'Thread: length (mm)', 'Toleranz (mm)': 'Tolerance (mm)', 'Zurück': 'Back', 'Schrägzahnrad': 'Helical gear', 'Feder': 'Spring', 'Text': 'Text',
    'Basis': 'Basic', 'Spezial': 'Special', 'Generator': 'Generators', 'Gruppe': 'Group', 'Import': 'Import',
    'Unbenannt': 'Untitled', 'Zusammengefügt': 'Merged', 'Zusammen': 'Merged',
    'Seiten': 'Sides', 'Wanddicke fest (mm, 0 = massiv)': 'Fixed wall thickness (mm, 0 = solid)',
    'Ø oben Anteil (0-0.95)': 'Top Ø ratio (0-0.95)', 'Ø oben fest (mm)': 'Fixed top Ø (mm)', 'Detail': 'Detail',
    'Innen-Ø Anteil (0.001-0.95)': 'Inner Ø ratio (0.001-0.95)', 'Innen-Ø fest (mm)': 'Fixed inner Ø (mm)',
    'Zacken': 'Points', 'Innenradius (0.1-0.9)': 'Inner radius (0.1-0.9)', 'Rundung (0.01-0.5)': 'Rounding (0.01-0.5)',
    'Zähne': 'Teeth', 'Zahnhöhe (0.03-0.45)': 'Tooth height (0.03-0.45)', 'Bohrung (0-0.8)': 'Bore (0-0.8)',
    'Schrägung (°)': 'Helix angle (°)', 'Windungen': 'Coils', 'Drahtdicke (0.01-0.2)': 'Wire thickness (0.01-0.2)',
    'Schrift (arial, times, verdana, impact)': 'Font (arial, times, verdana, impact)',
    # --- Statuszeile
    'Bereit': 'Ready', 'Bereit  (HoneyCAD v%s)': 'Ready  (HoneyCAD v%s)',
    'Plane (mm)  Breite X:': 'Plane (mm)  Width X:', 'Länge Y:': 'Length Y:', 'Raster (mm):': 'Grid (mm):', 'Aus': 'Off',
    'Plane-Größe in den Einstellungen speichern': 'Save plane size in the settings',
    'Plane-Größe %s x %s mm gespeichert - gilt bei jedem Start': 'Plane size %s x %s mm saved - applies at every start',
    'Ungültiger oder negativer Wert - Standard 200 mm gesetzt': 'Invalid or negative value - default 200 mm set',
    'Objekt ist gesperrt (Strg+L zum Entsperren)': 'Object is locked (Ctrl+L to unlock)',
    'Verschieben  ΔX %.1f  ΔY %.1f': 'Move  ΔX %.1f  ΔY %.1f', 'Größe  %s × %s × %s mm': 'Size  %s × %s × %s mm',
    '"%s": auf die Arbeitsfläche ziehen oder klicken und dann auf eine Fläche klicken':
        '"%s": drag onto the work plane, or click and then click a surface',
    'Klicken Sie auf den Boden oder eine Fläche zum Ablegen (Esc = abbrechen)': 'Click the floor or a surface to place it (Esc = cancel)',
    'Ziehen oder klicken, dann\nFläche anklicken zum Ablegen': 'Drag or click, then\nclick a surface to place',
    '%s platziert': '%s placed', '%s hinzugefügt': '%s added', 'Nichts zum Rückgängigmachen': 'Nothing to undo',
    '%s%s – HoneyCAD v%s': '%s%s – HoneyCAD v%s', 'HoneyCAD v%s': 'HoneyCAD v%s',
    'Gruppe aus %d Teilen': 'Group of %d parts', 'Zusammengefügt (Teile in der Liste unten)': 'Merged (parts in the list below)',
    'Höhe über Plane: %.1f mm': 'Height above plane: %.1f mm', '%+g°   (Raster %g° - weiter weg = feiner)': '%+g°   (step %g° - further away = finer)',
    '%+.1f° (frei)': '%+.1f° (free)', 'Drehung um %s: %s': 'Rotation about %s: %s',
    'Negative Werte werden ignoriert': 'Negative values are ignored', 'Maximaler Rundungsradius: 5 mm': 'Maximum rounding radius: 5 mm',
    'Kleinster Rundungsradius: 0.1 mm': 'Smallest rounding radius: 0.1 mm',
    'Bewegung wiederholt': 'Movement repeated', 'Dupliziert - verschieben/drehen, dann Strg+D wiederholt die Bewegung':
        'Duplicated - move/rotate, then Ctrl+D repeats the movement',
    'Zum Gruppieren/Zusammenfügen mindestens 2 Objekte auswählen': 'Select at least 2 objects to group/merge',
    'Gruppe ist leer (Loch entfernt alles)': 'Group is empty (hole removes everything)', 'Keine Gruppe ausgewählt': 'No group selected',
    'Zuerst in der Liste ein oder mehrere Teile auswählen': 'First select one or more parts in the list',
    '%d Teil(e) %s': '%d part(s) %s', 'gelöscht': 'deleted', 'herausgelöst': 'extracted',
    'Zusammengefügt (Farbe des ersten Objekts)': 'Merged (colour of the first object)', 'Gruppiert': 'Grouped',
    '%d Objekte': '%d objects', '%d Objekt(e) kopiert': '%d object(s) copied',
    'Drehwinkel in Grad um %s eingeben (relativ zur jetzigen Lage), Enter bestätigt': 'Enter the rotation angle in degrees about %s (relative to the current position), Enter confirms',
    'Um %s um %+g° gedreht': 'Rotated about %s by %+g°',
    'Fehler bei der Berechnung:\n%s': 'Calculation error:\n%s', 'Berechnung fehlgeschlagen:\n%s': 'Calculation failed:\n%s',
    'Kanten werden berechnet ...': 'Calculating edges ...', 'Kanten werden berechnet ... %d / %d': 'Calculating edges ... %d / %d',
    'Kantenabrundung': 'Edge rounding', 'Kanten abgerundet (%s mm)': 'Edges rounded (%s mm)', 'Keine Rundung vorhanden': 'No rounding present',
    'Radius auf %s mm begrenzt (kleinste Maße)': 'Radius limited to %s mm (smallest dimensions)',
    'Zu viele Flächen (%d) zum Runden - Rundung zurücksetzen oder Objekt vereinfachen': 'Too many faces (%d) to round - reset the rounding or simplify the object',
    'Rundung nicht plausibel (Ergebnis verworfen) - bitte anderen Radius oder andere Schritte probieren':
        'Rounding not plausible (result discarded) - please try another radius or other steps',
    'Keine scharfen Kanten gefunden': 'No sharp edges found',
    'An engen oder spitzen Stellen wurde der Radius automatisch verkleinert': 'The radius was reduced automatically at narrow or pointed spots',
    'Zu viele Flächen (%d) für diese Operation. Bitte die Schritte der Rundung verringern.':
        'Too many faces (%d) for this operation. Please reduce the rounding steps.',
    # --- Ausrichten
    'Ausrichten: Basisobjekt anklicken (bleibt stehen). Esc = beenden': 'Align: click the base object (it stays in place). Esc = quit',
    'Ausrichten beendet': 'Align finished', 'Zum Ausrichten mindestens 2 Objekte auswählen': 'Select at least 2 objects to align',
    'Punkt am Basisobjekt anklicken: die anderen Objekte richten sich daran aus': 'Click a point on the base object: the other objects align to it',
    'Ausgerichtet an %s (%s)': 'Aligned to %s (%s)', 'Minimum': 'Minimum', 'Mitte': 'Centre', 'Maximum': 'Maximum', 'Spiegeln %s': 'Mirror %s',
    # --- Dateien
    'HoneyCAD': 'HoneyCAD', 'Es gibt ungespeicherte Änderungen.\nJetzt speichern?': 'There are unsaved changes.\nSave now?',
    'STL-Datei': 'STL file', 'OBJ-Datei': 'OBJ file', 'Modell öffnen': 'Open model', 'Speichern unter': 'Save as', 'Öffnen': 'Open',
    'HoneyCAD Modell': 'HoneyCAD model', 'HoneyCAD_Modell': 'HoneyCAD_Model',
    'Gespeichert: %s': 'Saved: %s', 'Nichts zu exportieren': 'Nothing to export', 'Export': 'Export',
    'Es gibt nicht gruppierte Löcher.\n\nJa = Löcher von allen Körpern abziehen\nNein = Löcher ignorieren':
        'There are ungrouped holes.\n\nYes = subtract holes from all solids\nNo = ignore holes',
    'Exportiert: %s (%d Dreiecke)': 'Exported: %s (%d triangles)', 'Datei konnte nicht gelesen werden:\n%s': 'File could not be read:\n%s',
    'STL/OBJ importieren': 'Import STL/OBJ', '3D-Modelle': '3D models', 'Alle': 'All',
    '%s importiert (%s Dreiecke) - %s x %s x %s mm': '%s imported (%s triangles) - %s x %s x %s mm',
    'Das Modell hat %s Dreiecke und wird die Darstellung stark verlangsamen.\nTrotzdem importieren?':
        'The model has %s triangles and will slow the display down a lot.\nImport anyway?',
    'Keine Dreiecke gefunden': 'No triangles found', '-Import': '-import',
    'Import - Größe': 'Import - size', 'Breite X (mm)': 'Width X (mm)', 'Länge Y (mm)': 'Length Y (mm)', 'Höhe Z (mm)': 'Height Z (mm)',
    'Skalierung (%)': 'Scale (%)', 'Proportional': 'Proportional', 'Original (100 %)': 'Original (100 %)',
    'Zurück auf die Größe der gewählten Einheit': 'Back to the size of the selected unit', 'Abbrechen': 'Cancel',
    'Bitte gültige Werte größer 0 eingeben.': 'Please enter valid values greater than 0.',
    # --- GPU / Update
    'Bitte Grafiktreiber aktualisieren (OpenGL 3.3 nötig) und HoneyCAD nicht über Remote-Desktop oder eine virtuelle Maschine starten.':
        'Please update the graphics driver (OpenGL 3.3 required) and do not start HoneyCAD over Remote Desktop or in a virtual machine.',
    'Bitte HoneyCAD neu starten und die Frage nach den Paketen mit "Ja" beantworten (oder in einer Konsole:  pip install --target libs moderngl manifold3d).':
        'Please restart HoneyCAD and answer the package question with "Yes" (or in a console:  pip install --target libs moderngl manifold3d).',
    'HoneyCAD - nur CPU-Modus': 'HoneyCAD - CPU mode only',
    'HoneyCAD läuft ohne GPU-Beschleunigung, das ist deutlich langsamer.\n\n%s\n\n%s':
        'HoneyCAD is running without GPU acceleration, which is much slower.\n\n%s\n\n%s',
    'Das Paket "manifold3d" (schnelle Gruppierung/Löcher) konnte nicht geladen werden.': 'The package "manifold3d" (fast grouping/holes) could not be loaded.',
    'Das Paket "moderngl" (GPU-Anzeige) konnte nicht geladen werden.': 'The package "moderngl" (GPU display) could not be loaded.',
    'GPU nicht verfügbar:': 'GPU not available:', 'GPU-Renderer deaktiviert:': 'GPU renderer disabled:',
    'Es konnte kein OpenGL-3.3-Kontext erstellt werden (%s).': 'No OpenGL 3.3 context could be created (%s).',
    'Update': 'Update', 'Update-Archiv wählen (RAR oder ZIP)': 'Choose update archive (RAR or ZIP)', 'Archiv': 'Archive',
    'Das Archiv ist neuer.': 'The archive is newer.', 'Das Archiv hat dieselbe Version.': 'The archive has the same version.',
    'ACHTUNG: Das Archiv ist ÄLTER als die installierte Version.': 'WARNING: The archive is OLDER than the installed version.',
    'Das Archiv passt nicht zu dieser Version:\nDieses Programm ist die %s-Version, das Archiv enthält die %s-Version.':
        'The archive does not match this version:\nThis program is the %s version, the archive contains the %s version.',
    'Installiert: v%s\nIm Archiv: v%s\n%s\n\nEinstellungen und der Ordner Modelle bleiben erhalten. %s\n\nUpdate jetzt einspielen?':
        'Installed: v%s\nIn archive: v%s\n%s\n\nSettings and the Modelle folder are kept. %s\n\nInstall the update now?',
    'HoneyCAD wird dafür geschlossen und startet nach dem Update automatisch neu.': 'HoneyCAD will be closed for this and restarts automatically after the update.',
    'Die alte Version wird in _backup gesichert.': 'The old version is backed up in _backup.',
    'Update konnte nicht gestartet werden:\n%s': 'Update could not be started:\n%s',
    'Update fehlgeschlagen:\n%s\n\nDie alte Version liegt in _backup.': 'Update failed:\n%s\n\nThe old version is in _backup.',
    'Update auf v%s eingespielt.\n\n%s\n\nHoneyCAD jetzt schließen? Beim nächsten Start sind die Änderungen aktiv.':
        'Updated to v%s.\n\n%s\n\nClose HoneyCAD now? The changes are active at the next start.',
    'Zum Entpacken von RAR-Dateien wird WinRAR oder 7-Zip benötigt - beides wurde nicht gefunden.\nAlternativ das Archiv als .zip packen.':
        'WinRAR or 7-Zip is needed to unpack RAR files - neither was found.\nAlternatively pack the archive as .zip.',
    'Entpacken fehlgeschlagen:\n': 'Unpacking failed:\n',
    'Im Archiv wurde keine HoneyCAD-Version gefunden (weder honeycad.py + hc noch HoneyCAD.exe + _internal).':
        'No HoneyCAD version was found in the archive (neither honeycad.py + hc nor HoneyCAD.exe + _internal).',
    'Sicherung der alten Version: _backup\\v%s': 'Backup of the old version: _backup\\v%s', '%d Dateien aktualisiert': '%d files updated',
    'Entfernt (nicht mehr benötigt): hc\\%s': 'Removed (no longer needed): hc\\%s',
    'echo HoneyCAD wird aktualisiert - bitte warten ...': 'echo Updating HoneyCAD - please wait ...',
    'if errorlevel 8 (echo FEHLER beim Kopieren & pause & exit /b 1)': 'if errorlevel 8 (echo ERROR while copying & pause & exit /b 1)',
    'Kamera gleitet nach dem Loslassen aus': 'Camera glides on after release',
    'Kamera gleitet nach schnellem Wischen aus': 'Camera glides on after a quick swipe',
    'Kamera bleibt beim Loslassen stehen': 'Camera stops when released',
    'Sanfte Kamera (weiches Drehen und Zoomen)': 'Smooth camera (soft orbit and zoom)',
    'Sanfte Kamera an (weiches Drehen, Schieben und Zoomen)': 'Smooth camera on (soft orbit, pan and zoom)',
    'Sanfte Kamera aus (direkte Steuerung)': 'Smooth camera off (direct control)',
    'Spiegeln (M)': 'Mirror (M)',
    'Spiegeln (M): drei Pfeile am Objekt - Pfeil anklicken spiegelt das Objekt an dieser Achse (gelbe Vorschau)': 'Mirror (M): three arrows on the object - click an arrow to mirror the object along that axis (yellow preview)',
    'Spiegeln: erst ein Objekt auswählen': 'Mirror: select an object first',
    'Spiegeln AN: Pfeil anklicken = Objekt an dieser Achse spiegeln (gelbe Vorschau beim Überfahren). M / Esc = aus': 'Mirror ON: click an arrow = mirror the object along that axis (yellow preview on hover). M / Esc = off',
    'Spiegeln ausgeschaltet': 'Mirror switched off',
    'Gespiegelt an %s (Strg+Z = rückgängig)': 'Mirrored along %s (Ctrl+Z = undo)',
    # --- Lineal
    'Lineal ausgeschaltet': 'Ruler switched off',
    'Lineal AN: einmal auf die Arbeitsfläche klicken = Lineal setzen. Nullpunkt ziehen = verschieben, anklicken = um 90° drehen, Symbol daneben = Endpunkt/Mittelpunkt. Zahl anklicken = eintippen. L / Esc = aus':
        'Ruler ON: click the work plane once to place it. Drag the origin = move, click it = rotate 90°, icon next to it = end point/midpoint. Click a number to type a value. L / Esc = off',
    'Lineal um 90° gedreht': 'Ruler rotated by 90°',
    'Lineal misst jetzt ab Mittelpunkt': 'Ruler now measures from the midpoint',
    'Lineal misst jetzt ab Endpunkt': 'Ruler now measures from the end point',
    'Mittelpunkt verwenden': 'Use midpoint', 'Endpunkt verwenden': 'Use end point',
    'Lineal-Nullpunkt entfernt - neu anklicken': 'Ruler origin removed - click again',
    'Lineal-Nullpunkt (%s / %s / 0)': 'Ruler origin (%s / %s / 0)', 'Lineal-Nullpunkt am Objekt (%s / %s / %s)': 'Ruler origin on object (%s / %s / %s)',
    'Verschoben: %s-Abstand %s mm': 'Moved: %s distance %s mm',
    'Lineal: gesperrte Objekte lassen sich nicht verschieben': 'Ruler: locked objects cannot be moved',
    'Lineal: Nullpunkt auf Arbeitsfläche anklicken (Alt+Klick = an Objekt)': 'Ruler: click the origin on the work plane (Alt+click = on object)',
    'Lineal aktivieren (L)': 'Enable ruler (L)', 'Nullpunkt entfernen': 'Remove origin', 'Lineal': 'Ruler',
    # --- Paket-Abfrage (setup_pakete)
    'HoneyCAD braucht für volle Leistung ein paar Zusatzpakete, die auf diesem Rechner fehlen:\n\n':
        'For full performance HoneyCAD needs a few extra packages that are missing on this computer:\n\n',
    'Schnelle Zahlenrechnung - Grundlage für alle Geometrie-Berechnungen.': 'Fast number crunching - the basis of all geometry calculations.',
    'Bilder und Text (Anzeige, Symbole, Textobjekte).': 'Images and text (display, symbols, text objects).',
    'Mathe-Werkzeuge für Geometrie und Rundungen.': 'Maths tools for geometry and rounding.',
    'Erzeugt die glatten Oberflächen bei der Kantenabrundung.': 'Creates the smooth surfaces for edge rounding.',
    'Beschleunigt die Rundung um ein Vielfaches (sonst Minuten statt Sekunden).': 'Speeds up rounding many times over (otherwise minutes instead of seconds).',
    'Schnelle, saubere Boolesche Operationen (Gruppieren, Löcher, Zusammenfügen) - auch bei 50+ Objekten.':
        'Fast, clean boolean operations (group, holes, merge) - even with 50+ objects.',
    'Grafikkarten-Anzeige (GPU): flüssiges Arbeiten mit sehr vielen Objekten.': 'Graphics card display (GPU): smooth work with very many objects.',
    '\nWarum? Ohne diese Pakete ist HoneyCAD langsamer oder kann Funktionen nicht anbieten.\nWohin? Die Pakete werden nur in den Ordner\n%s\ninstalliert - nichts am restlichen System wird verändert, und du kannst den Ordner jederzeit löschen.\nDafür wird einmalig eine Internetverbindung benötigt (ca. 100-300 MB).\n\nJetzt installieren?':
        '\nWhy? Without these packages HoneyCAD is slower or cannot offer some functions.\nWhere? The packages are installed only into the folder\n%s\n- nothing else on the system is changed, and you can delete the folder at any time.\nAn internet connection is needed once (about 100-300 MB).\n\nInstall now?',
    'HoneyCAD – Installation': 'HoneyCAD – Installation', 'HoneyCAD – Pakete installieren?': 'HoneyCAD – Install packages?',
    'Installation abgeschlossen.': 'Installation finished.',
    'Nicht alles konnte installiert werden.\nHoneyCAD startet trotzdem, ggf. mit eingeschränkten Funktionen.':
        'Not everything could be installed.\nHoneyCAD starts anyway, possibly with limited functions.',
    'Fehler: %s': 'Error: %s', 'Pakete werden installiert - bitte warten ...': 'Installing packages - please wait ...',
    # --- Sprachwechsel
    'Die Sprache wird nach dem Neustart von HoneyCAD wirksam.': 'The language takes effect after HoneyCAD is restarted.',
    'Sprache: %s': 'Language: %s',
    'Genaue Umrisse bei Erhöhung': 'Exact outlines when raised',
    'Genaue Umrisse bei Erhöhung an (Umriss folgt der Form)': 'Exact outlines on (outline follows the shape)',
    'Genaue Umrisse aus: Umriss = Rechteck aus Breite und Länge (X/Y)': 'Exact outlines off: outline = rectangle of width and length (X/Y)',
    'Schatten von Objekten': 'Object shadows', 'Schatten von Objekten an': 'Object shadows on',
    'Schatten von Objekten aus': 'Object shadows off',
    'Schatten braucht den GPU-Renderer (OpenGL)': 'Shadows need the GPU renderer (OpenGL)',
    'Größe (mm) und Skalierung (%)': 'Size (mm) and scale (%)',
    'Skalierung %s %%: %s x %s x %s mm': 'Scale %s %%: %s x %s x %s mm',
    'Ansicht ▾': 'View ▾', 'Kanten anzeigen': 'Show edges', 'Glatte Schattierung (rund, Facetten unsichtbar)': 'Smooth shading (round, facets hidden)',
    'Ansicht-Menü: Volumen, Drahtgitter, X-Ray, einfarbig, Überhang-Analyse, Rückseiten prüfen':
        'View menu: solid, wireframe, X-ray, single colour, overhang analysis, back-face check',
    'X-Ray (durchsichtig)': 'X-ray (transparent)', 'Einfarbig (Ton-Ansicht)': 'Single colour (clay view)',
    'Überhang-Analyse (3D-Druck)': 'Overhang analysis (3D printing)', 'Rückseiten prüfen (rot)': 'Check back faces (red)',
    'X-Ray an': 'X-ray on', 'Einfarbige Ansicht an': 'Single colour view on',
    'Überhang-Analyse: rot = Überhang über 45°, gelb = 30-45°': 'Overhang analysis: red = overhang over 45°, yellow = 30-45°',
    'Rückseiten prüfen: rot = Rückseite sichtbar (Löcher/umgedrehte Flächen im Netz)':
        'Back-face check: red = back side visible (holes/flipped faces in the mesh)',
    'Diese Ansicht braucht den GPU-Renderer (OpenGL)': 'This view needs the GPU renderer (OpenGL)',
    'Bearbeiten ▾': 'Edit ▾', 'Entf': 'Del', 'UI-Größe anpassen …': 'Adjust UI size …', 'UI-Größe anpassen': 'Adjust UI size',
    'Icon-Größe anpassen …': 'Adjust icon size …', 'Icon-Größe anpassen': 'Adjust icon size', 'UI-Größe': 'UI size',
    'Die neue UI-Größe gilt nach einem Neustart. Jetzt neu starten?': 'The new UI size applies after a restart. Restart now?',
    'Größe der Icons (Gruppieren, Ausrichten, Spiegeln ...)': 'Icon size (group, align, mirror ...)', 'Standard (130 %)': 'Default (130 %)',
    'Icons auf Standardgröße zurücksetzen': 'Reset icons to default size', 'Schließen': 'Close', 'Funktionen ▾': 'Functions ▾', 'Spiegeln': 'Mirror',
    'Gruppieren (Strg+G)': 'Group (Ctrl+G)', 'Zusammenfügen (Strg+M)': 'Merge (Ctrl+M)',
    'Trennen (Strg+Shift+G)': 'Ungroup (Ctrl+Shift+G)', 'Strg+M': 'Ctrl+M',
    'Funktionen: Gruppieren, Zusammenfügen, Trennen, Ausrichten, Spiegeln, Auf Plane': 'Functions: group, merge, ungroup, align, mirror, to plane',
    'Strg+C': 'Ctrl+C', 'Strg+V': 'Ctrl+V', 'Strg+D': 'Ctrl+D',
    'Bearbeiten-Menü: Kopieren, Einfügen, Duplizieren, Löschen (mit Tastenkürzeln)':
        'Edit menu: copy, paste, duplicate, delete (with shortcuts)',
    'SVG importieren...': 'Import SVG...', 'SVG importieren': 'Import SVG', 'SVG-Grafik': 'SVG graphic',
    'SVG-Grafik importieren: Vorschau, Detail, Höhe, Größe': 'Import an SVG graphic: preview, detail, height, size',
    'Vorschau: ziehen = drehen, Mausrad = Zoom': 'Preview: drag = rotate, mouse wheel = zoom',
    'Objekte in der SVG: %d': 'Objects in the SVG: %d', '(%d ohne Fläche ignoriert)': '(%d without area ignored)',
    'Originalgröße: %.1f x %.1f mm': 'Original size: %.1f x %.1f mm',
    'Detail (Glätte 1-12)': 'Detail (smoothness 1-12)', 'Höhe Z (mm)': 'Height Z (mm)',
    '%d Teile, %d Dreiecke': '%d parts, %d triangles',
    'Keine Flächen in der SVG-Datei gefunden': 'No areas found in the SVG file',
    'Keine gefüllten Flächen in der SVG-Datei gefunden': 'No filled areas found in the SVG file',
    'Berechnung fehlgeschlagen:\n%s\n\n(Tipp: Detail verringern)': 'Calculation failed:\n%s\n\n(Tip: reduce the detail)',
    '%s importiert: %d Objekte - %.1f x %.1f x %.1f mm': '%s imported: %d objects - %.1f x %.1f x %.1f mm',
    'Objekte separieren': 'Separate objects',
    'Getrennte, nicht zusammenhängende Teile dieses Netzes (z.B. zwei Figuren in einer STL-Datei) zu eigenen Objekten machen':
        'Turn the separate, unconnected parts of this mesh (e.g. two figures in one STL file) into individual objects',
    'Objekte separieren: erst ein importiertes Netz auswählen': 'Separate objects: first select an imported mesh',
    'Objekte werden getrennt ...': 'Separating objects ...',
    'Nur ein zusammenhängendes Objekt - es gibt nichts zu trennen': 'Only one connected object - nothing to separate',
    '%d Objekte getrennt': '%d objects separated',
    'Schriftauswahl ...': 'Choose font ...', 'Schriftauswahl': 'Font selection', 'Suchen:': 'Search:',
    'Klick auf eine Schriftart wählt sie aus (Esc = abbrechen)': 'Click a font to select it (Esc = cancel)',
    '%d Schriften': '%d fonts', 'Keine Schrift gefunden': 'No font found',
    'Fenster mit allen installierten Schriften öffnen (Vorschau mit deinem Text), Klick wählt die Schrift':
        'Open a window with all installed fonts (preview with your text), click selects the font',
    'Schrift': 'Font', 'Detail (Glätte 1-12)': 'Detail (smoothness 1-12)',
    'Länge %s mm (%+g)': 'Length %s mm (%+g)',
    'Ende mitdrehen': 'Rotate the end too', 'Ende dreht mit': 'The end rotates along',
    'Verdrehung nur an der gewählten Stelle': 'Twist only at the chosen spot',
    'MCP-Server – HoneyCAD': 'MCP server – HoneyCAD',
    'KI-Programme können sich hier verbinden und Modelle lesen, bauen und ändern. Der Server läuft nur lokal auf diesem Rechner (127.0.0.1).':
        'AI programs can connect here to read, build and change models. The server only runs locally on this computer (127.0.0.1).',
    'Adresse': 'Address', 'Kopieren': 'Copy', 'Kopiert ✓': 'Copied ✓', 'Neu': 'New',
    'Token verlangen (empfohlen)': 'Require token (recommended)', 'Nur lesen (KI darf nichts ändern)': 'Read only (AI may not change anything)',
    'Port:': 'Port:', '(gilt ab dem nächsten Start; 0 = automatisch)': '(applies from the next start; 0 = automatic)',
    'Diesen Befehl in einem Terminal ausführen (einmalig):': 'Run this command once in a terminal:',
    'In die Datei claude_desktop_config.json eintragen (Einstellungen > Entwickler > Konfiguration bearbeiten). Die kleine Brücke honeycad_mcp_bridge.py liegt im HoneyCAD-Ordner:':
        'Add this to claude_desktop_config.json (Settings > Developer > Edit config). The small bridge honeycad_mcp_bridge.py is in the HoneyCAD folder:',
    'Andere': 'Others', 'Für Programme mit HTTP-MCP-Unterstützung (z. B. Cursor, VS Code): Adresse + Header':
        'For programs with HTTP MCP support (e.g. Cursor, VS Code): address + header',
    'Schneller Test in einer Konsole:': 'Quick test in a console:',
    'Werkzeuge': 'Tools', 'Protokoll': 'Log', '(noch keine Aufrufe)': '(no calls yet)',
    'Server ist aus': 'Server is off', 'Server startet ...': 'Server starting ...', 'Server läuft': 'Server running', 'Fehler': 'Error',
    'Server stoppen': 'Stop server', 'Server starten': 'Start server',
    'MCP-Server für KI-Programme (Claude, Cursor ...): Klick = starten und Zugangsdaten anzeigen':
        'MCP server for AI programs (Claude, Cursor ...): click = start and show the access data',
    'MCP-Server startet ...': 'MCP server starting ...', 'MCP-Server gestoppt': 'MCP server stopped',
    'MCP-Server läuft: %s': 'MCP server running: %s',
    'MCP: Nur-Lesen-Modus an': 'MCP: read-only mode on', 'MCP: KI darf wieder ändern': 'MCP: AI may change things again',
    'Neues Token erzeugt - die Befehle im Fenster enthalten es schon (alte Verbindungen müssen aktualisiert werden)':
        'New token created - the commands in the window already contain it (old connections must be updated)',
    'Biegung um X (°)': 'Bend about X (°)', 'Biegung um Y (°)': 'Bend about Y (°)', 'Biegung um Z (°)': 'Bend about Z (°)',
    'Anpassung: Tiefe im Objekt (mm)': 'Fit: depth in object (mm)', 'Anpassung: Drehung auf der Fläche (°)': 'Fit: rotation on the surface (°)',
    'Biegung löschen': 'Clear bend', 'Auto Anpassung': 'Auto fit', 'Auto Anpassung beenden': 'End auto fit', 'Anpassung lösen': 'Release fit',
    'Text biegen: drei Pfeile an der Textmitte ziehen (um X, Y oder Z) - Taste B': 'Bend text: drag one of the three arrows at the text centre (about X, Y or Z) - key B',
    'Alle Biegungen des Textes entfernen (gerader Text)': 'Remove all bends of the text (straight text)',
    'Text an die Oberfläche eines Objekts schmiegen: den runden Griff in der Textmitte über das Objekt ziehen':
        'Wrap the text onto the surface of an object: drag the round handle at the text centre over the object',
    'Angepassten Text wieder zu einem normalen Text machen': 'Turn fitted text back into normal text',
    'Text biegen: erst genau einen Text auswählen': 'Bend text: select exactly one text first',
    'Der Text ist an ein Objekt angepasst - erst "Anpassung lösen", dann biegen': 'The text is fitted to an object - use "Release fit" first, then bend',
    'Text biegen AN: einen der drei schwarzen Pfeile an der Textmitte ziehen (X, Y oder Z). Shift = frei. Esc/B = aus':
        'Bend text ON: drag one of the three black arrows at the text centre (X, Y or Z). Shift = free. Esc/B = off',
    'Text biegen ausgeschaltet': 'Bend text switched off', 'Keine Biegung vorhanden': 'No bend present', 'Biegung entfernt': 'Bend removed',
    'Auto Anpassung beendet (der Text bleibt angepasst; "Anpassung lösen" macht ihn wieder gerade)':
        'Auto fit ended (the text stays fitted; "Release fit" makes it straight again)',
    'Auto Anpassung: erst genau einen Text auswählen': 'Auto fit: select exactly one text first',
    'Auto Anpassung AN: Text an das Objekt darunter angepasst - den runden Griff in der Textmitte über die Fläche ziehen':
        'Auto fit ON: text fitted to the object below - drag the round handle at the text centre across the surface',
    'Auto Anpassung AN: den runden Griff in der Textmitte auf ein Objekt ziehen - der Text schmiegt sich an die Fläche. Esc = aus':
        'Auto fit ON: drag the round handle at the text centre onto an object - the text wraps onto the surface. Esc = off',
    'Der Text ist nicht angepasst': 'The text is not fitted', 'Anpassung gelöst - wieder ein normaler Text': 'Fit released - a normal text again',
    'Kein Objekt mehr unter dem Text - Anpassung unverändert': 'No object under the text any more - fit unchanged',
    'Auto Anpassung: Text folgt der Fläche - loslassen zum Ablegen': 'Auto fit: text follows the surface - release to drop',
    'Auto Anpassung: kein Objekt unter dem Mauszeiger': 'Auto fit: no object under the mouse pointer',
    'Detailgrad': 'Level of detail', 'Gering': 'Low', 'Mittel': 'Medium', 'Fein': 'Fine', 'Deformer Detailgrad: %s': 'Deformer level of detail: %s',
    'Deformer ▾': 'Deformer ▾', 'Deformer Modus aktivieren': 'Enable deformer mode', 'Deformer Modus deaktivieren': 'Disable deformer mode',
    'Stärke (Abstand in mm)': 'Strength (distance in mm)', 'Schärfe': 'Sharpness',
    'Stärke 0 = genauer Abdruck des Formers.\nSchärfe: hoch = harte Kante, niedrig = weicher Übergang.':
        'Strength 0 = exact imprint of the former.\nSharpness: high = hard edge, low = soft transition.',
    'Deformer: ein Objekt (Former) drückt seine Form in Echtzeit in ein anderes - Menü mit Ein/Aus, Stärke und Schärfe':
        'Deformer: one object (the former) presses its shape into another in real time - menu with on/off, strength and sharpness',
    'Deformer: erst den Former anklicken, dann das Objekt, das verformt werden soll': 'Deformer: click the former first, then the object to deform',
    'Der Deformer braucht den GPU-Renderer (OpenGL)': 'The deformer needs the GPU renderer (OpenGL)',
    'Deformer: es werden zwei Objekte gebraucht - ein Former und ein Objekt, das verformt wird': 'Deformer: two objects are needed - a former and an object to deform',
    'Deformer: 1. den FORMER anklicken (das Objekt, das seine Form eindrückt). Esc = abbrechen': 'Deformer: 1. click the FORMER (the object that presses its shape in). Esc = cancel',
    'Deformer: 2. das Objekt anklicken, das verformt werden soll': 'Deformer: 2. click the object to deform',
    'Deformer: bitte ein Objekt anklicken (Esc = abbrechen)': 'Deformer: please click an object (Esc = cancel)',
    'Das ist der Former - bitte ein ANDERES Objekt anklicken, das verformt werden soll': 'That is the former - please click ANOTHER object to deform',
    'Deformer AKTIV: den Former bewegen/drehen - er drückt seine Form in das Objekt. Regler im Menü "Deformer". Esc oder "Deformer Modus deaktivieren" = übernehmen':
        'Deformer ACTIVE: move/rotate the former - it presses its shape into the object. Sliders in the "Deformer" menu. Esc or "Disable deformer mode" = apply',
    'Deformer Modus aus (nichts verformt)': 'Deformer mode off (nothing deformed)',
    'Deformer beendet (Former oder Objekt fehlt)': 'Deformer ended (former or object missing)',
    'Deformer: Verformung übernommen (%d Dreiecke). Strg+Z = rückgängig': 'Deformer: deformation applied (%d triangles). Ctrl+Z = undo',
    'Deformer: 1. den Former anklicken (das Objekt, das drückt)': 'Deformer: 1. click the former (the object that presses)',
    'Deformer aktiv - Former bewegen. Esc = übernehmen': 'Deformer active - move the former. Esc = apply',
    'Verdrehen (T)': 'Twist (T)', 'Verdrehmodus beenden': 'End twist mode',
    'Biegen/Verdrehen löschen': 'Clear bends/twists',
    'Alle Biegungen und Verdrehungen entfernen (gerade Röhre)': 'Remove all bends and twists (straight tube)',
    'Röhre verdrehen: Anker wählen, dann den Dreh-Pfeil um die Röhre ziehen (Taste T). Mit wenigen Seiten entstehen Spiralformen':
        'Twist tube: pick an anchor, then drag the rotation arrow around the tube (key T). With few sides this gives spiral shapes',
    'Verdrehen: erst genau eine Röhre auswählen': 'Twist: select exactly one tube first',
    'Verdrehen AN: Maus an der Röhre entlang fahren, Klick setzt den Anker, Pfeil hoch/runter = Schicht verschieben, dann den Dreh-Pfeil um die Röhre ziehen (Pfeil am Zonenende = Länge). Esc/T = aus, B = Biegen':
        'Twist ON: move the mouse along the tube, click sets the anchor, arrow up/down = move layer, then drag the rotation arrow around the tube (arrow at the zone end = length). Esc/T = off, B = bend',
    'Biegen AN: Maus an der Röhre entlang fahren (1-mm-Schichten), Klick setzt den Anker, Pfeil hoch/runter = Schicht verschieben, dann einen schwarzen Pfeil ziehen. Esc/B = aus, T = Verdrehen':
        'Bend ON: move the mouse along the tube (1 mm layers), click sets the anchor, arrow up/down = move layer, then drag a black arrow. Esc/B = off, T = twist',
    'Anker bei h = %g mm - den Dreh-Pfeil um die Röhre ziehen (Pfeil hoch/runter = Schicht verschieben)':
        'Anchor at h = %g mm - drag the rotation arrow around the tube (arrow up/down = move layer)',
    'Keine Biegung oder Verdrehung vorhanden': 'No bend or twist present',
    'Biegungen und Verdrehungen entfernt': 'Bends and twists removed',
    'Verdrehzone: %s': 'Twist zone: %s',
    'Biegen (B)': 'Bend (B)', 'Biegemodus beenden': 'End bend mode', 'Biegungen löschen': 'Clear bends',
    'Biegeradius (x Außen-Ø)': 'Bend radius (x outer Ø)',
    'Röhre biegen: Anker an einer 1-mm-Schicht wählen, dann einen schwarzen Pfeil ziehen (Taste B)':
        'Bend tube: pick an anchor on a 1 mm layer, then drag a black arrow (key B)',
    'Alle Biegungen entfernen (gerade Röhre)': 'Remove all bends (straight tube)',
    'Biegen: erst genau eine Röhre auswählen': 'Bend: first select exactly one tube',
    'Biegen AN: Maus an der Röhre entlang fahren (1-mm-Schichten), Klick setzt den Anker, Pfeil hoch/runter = Schicht verschieben, dann einen schwarzen Pfeil ziehen. Esc/B = aus':
        'Bend ON: move the mouse along the tube (1 mm layers), click to set the anchor, arrow up/down = move the layer, then drag a black arrow. Esc/B = off',
    'Biegen ausgeschaltet': 'Bend mode off', 'Keine Biegung vorhanden': 'No bend present', 'Biegungen entfernt': 'Bends removed',
    'Anker bei h = %g mm - einen schwarzen Pfeil ziehen (Pfeil hoch/runter = Schicht verschieben)':
        'Anchor at h = %g mm - drag a black arrow (arrow up/down = move the layer)',
    'Anker bei h = %g mm': 'Anchor at h = %g mm', 'Biegen %s: %s': 'Bend %s: %s', 'um X': 'about X', 'um Y': 'about Y',
    'Markierte Teile (auch aus tieferen Ebenen) als neue eigene Objekte duplizieren; das Original bleibt verbunden':
        'Duplicate the selected parts (any level) as new separate objects; the original stays joined',
    '%d Teil(e) dupliziert - jetzt eigene Objekte (verschieben/drehen, dann Strg+D wiederholt die Bewegung)':
        '%d part(s) duplicated - now separate objects (move/rotate, then Ctrl+D repeats the movement)',
    'Herauslösen/Löschen geht nur für Teile der obersten Ebene (nicht für Teile in Teilen)':
        'Extract/delete only works for top-level parts (not for parts inside parts)',
}

try:                                    # Teil 2 der Texte (0.74.0); vorhandene Eintraege oben haben Vorrang
    from .i18n_en2 import EN2
    for _k, _v in EN2.items():
        EN.setdefault(_k, _v)
except Exception:   # noqa
    pass

HELP_EN = (
    "CONTROLS\n\n"
    "Shapes: right-click or drag onto the work plane\n\n"
    "Left mouse\n"
    "  Click: select, drag: move\n"
    "  Shift+click: multi-select\n"
    "  Drag on empty area: box select\n"
    "  Double-click: zoom to object\n\n"
    "Right mouse drag: rotate view\n"
    "Middle mouse (or Shift+right): pan\n"
    "Mouse wheel: zoom\n\n"
    "Handles on the selected object\n"
    "  Click dimensions: type a value\n"
    "  Coloured arrows: rotate about X/Y/Z\n"
    "     (close to the arrow = coarse, further away = finer,\n"
    "      click the arrow = type degrees)\n"
    "  □ white squares: size\n"
    "     (Shift = proportional, Alt = from centre)\n"
    "  ▼ black arrow: lift up/down\n"
    "  ● yellow dot: rotate about Z (Shift = free)\n\n"
    "Align: select objects, 'Align',\n"
    "  click the base object, pick a point\n"
    "Edge rounding: field on the left (mm)\n\n"
    "Hole: turns a shape into a cut-out. With\n"
    "'Group' the hole is subtracted.\n\n"
    "Keys\n"
    "  Del  delete          Ctrl+D  duplicate\n"
    "  Ctrl+G  group        Ctrl+Shift+G  ungroup\n"
    "  D  to plane          F  fit all\n"
    "  R  selective rounding on/off\n"
    "  L  ruler on/off (click a number = type)\n"
    "  M  mirror on/off (click an arrow)\n"
    "  B  bend tube on/off\n"
    "  T  twist tube on/off\n"
    "  Arrows  move (Shift = x10)\n"
    "  Page up/down  raise/lower\n"
    "  Ctrl+Z / Ctrl+Y  undo / redo\n"
    "  Ctrl+H  hide         Ctrl+L  lock\n"
    "  Ctrl+D, move, Ctrl+D: repeat the\n"
    "    movement (build rows/circles)\n"
)

_SPEC = re.compile(r'%[-+ #0]*\d*(?:\.\d+)?[sdgfi]|%%')
_NUM = r'([\s\d.,+\-−]*?(?:e[-+]?\d+)?)'      # Platz fuer %d, %g, %.1f: nur Zahlen, sonst wuerde aus „Aus einem Stück“ ein halber Text („%d Stück“)
_pat = None
_cache = {}
_active = False


def _build_patterns():
    pats = []
    for de, en in EN.items():
        if '%' not in de or not _SPEC.search(de):
            continue
        parts = _SPEC.split(de)
        specs = _SPEC.findall(de)
        rx = ''
        gi = 0
        for i, lit in enumerate(parts):
            rx += re.escape(lit)
            if i < len(specs):
                if specs[i] == '%%':
                    rx += '%'
                else:
                    rx += '(.*?)' if specs[i][-1] == 's' else _NUM
                    gi += 1
        enparts = _SPEC.split(en)
        enspecs = _SPEC.findall(en)
        pats.append((len(de) - len(specs) * 2, re.compile('^' + rx + '$', re.S), enparts, enspecs))
    pats.sort(key=lambda p: -p[0])
    return pats


def T(s):
    """Text in die aktuelle Sprache uebersetzen (Deutsch = unveraendert)."""
    if not _active or not isinstance(s, str) or not s:
        return s
    r = _cache.get(s)
    if r is not None:
        return r
    r = _tr(s)
    if len(_cache) < 5000:
        _cache[s] = r
    return r


def add(mapping):
    """Uebersetzungen nachtragen (Add-ons, seit 0.128.0): {deutsch: englisch}; gilt sofort fuer neu gesetzte Texte."""
    global _pat
    for de, en in (mapping or {}).items():
        if isinstance(de, str) and isinstance(en, str) and de:
            EN[de] = en
    _cache.clear()
    _pat = None


def _tr(s):
    global _pat
    if s in EN:
        return EN[s]
    m = re.match(r'^(.*\S) (\d+)$', s)           # "Quader 2"
    if m and m.group(1) in EN:
        return EN[m.group(1)] + ' ' + m.group(2)
    if s.startswith('✓  '):                       # Knopf unten im Werkzeugfenster: Haken + Text (allgemeine Muster kaemen sonst zuerst)
        return '✓  ' + T(s[3:])
    if not re.search('[A-Za-zÄÖÜäöü]{2}', s):
        return s
    if _pat is None:
        _pat = _build_patterns()
    for _w, rx, enparts, enspecs in _pat:
        mm = rx.match(s)
        if not mm:
            continue
        g = list(mm.groups())
        out = ''
        gi = 0
        for i, lit in enumerate(enparts):
            out += lit
            if i < len(enspecs):
                if enspecs[i] == '%%':
                    out += '%'
                else:
                    val = g[gi] if gi < len(g) else ''
                    gi += 1
                    out += T(val)
        return out
    return s


def init(lang=None):
    """Sprache festlegen (vor dem Anlegen der Oberflaeche) und - nur bei Nicht-Deutsch - tkinter einhaengen."""
    global LANG, _active
    LANG = lang if lang in LANGS else (saved_lang() or 'de')
    _active = LANG != 'de'
    _cache.clear()
    if _active:
        install()
    return LANG


_installed = False


def install():
    global _installed
    if _installed:
        return
    _installed = True
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog

    orig_opts = tk.Misc._options

    def _options(self, cnf, kw=None):
        if kw and ('text' in kw or 'label' in kw or 'accelerator' in kw):
            kw = dict(kw)
            for k in ('text', 'label', 'accelerator'):
                if isinstance(kw.get(k), str):
                    kw[k] = T(kw[k])
        if cnf and isinstance(cnf, dict) and ('text' in cnf or 'label' in cnf or 'accelerator' in cnf):
            cnf = dict(cnf)
            for k in ('text', 'label', 'accelerator'):
                if isinstance(cnf.get(k), str):
                    cnf[k] = T(cnf[k])
        return orig_opts(self, cnf, kw)

    tk.Misc._options = _options

    orig_title = tk.Wm.wm_title

    def wm_title(self, string=None):
        return orig_title(self, T(string) if isinstance(string, str) else string)

    tk.Wm.wm_title = wm_title
    tk.Wm.title = wm_title

    def wrap(mod, names, argidx, kwkeys):
        for nm in names:
            f = getattr(mod, nm, None)
            if f is None:
                continue

            def g(*a, _f=f, **k):
                a = [T(x) if (i in argidx and isinstance(x, str)) else x for i, x in enumerate(a)]
                for kk in kwkeys:
                    if isinstance(k.get(kk), str):
                        k[kk] = T(k[kk])
                return _f(*a, **k)
            setattr(mod, nm, g)

    wrap(messagebox, ('showinfo', 'showwarning', 'showerror', 'askyesno', 'askyesnocancel', 'askokcancel',
                      'askretrycancel', 'askquestion'), (0, 1), ('title', 'message'))
    wrap(simpledialog, ('askfloat', 'askinteger', 'askstring'), (0, 1), ('title', 'prompt'))

    for nm in ('askopenfilename', 'asksaveasfilename'):
        f = getattr(filedialog, nm)

        def g(*a, _f=f, **k):
            if isinstance(k.get('title'), str):
                k['title'] = T(k['title'])
            if k.get('filetypes'):
                k['filetypes'] = [(T(n), p) for n, p in k['filetypes']]
            return _f(*a, **k)
        setattr(filedialog, nm, g)
