# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Englische Texte, Teil 2 (seit 0.74.0): Aushoehlen, Deckel, Text-Schild, Verlauf, Oberflaeche, Eigenschaften, Zeichnung.
Wird von i18n.py in EN eingemischt (vorhandene Eintraege dort haben Vorrang). Regeln wie dort: Eintraege mit %s / %d sind Muster."""

EN2 = {
    # ---------------------------------------------------------------- Hauptfenster, Eigenschaften
    'Verjüngung': 'Taper', 'Oberfläche': 'Surface',
    'Form rechts anklicken oder auf die Plane ziehen.': 'Click a shape on the right or drag it onto the workplane.',
    'Oberfläche und Vorschaubilder aufbauen ...': 'Building interface and preview images ...',
    'Verlauf: alle bisherigen Stände ansehen, abspielen, etwas zurückholen - ohne den Entwurf zu ändern':
        'History: look at all earlier states, play them, bring something back - without changing the design',
    'Aushöhlen': 'Hollow',
    'Aushöhlen: erst einen Körper wählen - Wände gleicher Stärke, offene Seiten, stapelbar (Fenster mit allen Einstellungen)':
        'Hollow: select a body first - walls of equal thickness, open sides, stackable (window with all settings)',
    'Deckel: erst einen oben offenen Körper wählen - eingesteckt, übergestülpt, beidseitig, flach oder geschraubt':
        'Lid: select a body that is open at the top first - plugged in, slipped over, both, flat or screwed',
    'X, Y, Z (mm) - Z = Höhe über der Plane': 'X, Y, Z (mm) - Z = height above the workplane',
    'Länge oben (X, mm)': 'Length at top (X, mm)',
    'Länge der Oberseite in X - kleiner als unten = Verjüngung': 'Length of the top in X - smaller than the bottom = taper',
    'Breite oben (Y, mm)': 'Width at top (Y, mm)', 'Breite der Oberseite in Y': 'Width of the top in Y',
    'Länge unten (X, mm)': 'Length at bottom (X, mm)', 'Länge der Unterseite in X': 'Length of the bottom in X',
    'Breite unten (Y, mm)': 'Width at bottom (Y, mm)', 'Breite der Unterseite in Y': 'Width of the bottom in Y',
    'Die Oberseite ist um so viele Grad gegen die Unterseite verdreht (gleichmäßig über die Höhe; Regler -360 bis 360, Feld bis 720)':
        'The top is twisted against the bottom by this many degrees (evenly over the height; slider -360 to 360, field up to 720)',
    'Längenversatz (X, mm)': 'Length offset (X, mm)',
    'Die Oberseite ist in X verschoben: die Form neigt sich': 'The top is shifted in X: the shape leans',
    'Die Oberseite ist in Y verschoben: die Form neigt sich': 'The top is shifted in Y: the shape leans',
    'Abstand der Rillen, Zellen, Noppen ... (um eine Achse wird er so gerundet, dass das Muster an der Naht schließt)':
        'Spacing of the grooves, cells, knobs ... (around an axis it is rounded so that the pattern closes at the seam)',
    'Tiefe bzw. Höhe des Reliefs': 'Depth or height of the relief',
    'Automatisch: um die Achse bei runden Körpern (Becher), sonst rundum von drei Seiten. Stempel: entlang der Achse':
        'Automatic: around the axis for round bodies (cup), otherwise all round from three sides. Stamp: along the axis',
    'Flächen': 'Faces',
    'Wohin das Muster kommt: alle Flächen, nur die Seiten (Boden und Deckel glatt) oder alles außer dem Boden':
        'Where the pattern goes: all faces, only the sides (bottom and top smooth) or everything except the bottom',
    'Wie fein das Netz für das Muster unterteilt wird: grob = schnell und kleine Datei, fein = schärfere Kanten':
        'How finely the mesh is subdivided for the pattern: coarse = fast and small file, fine = sharper edges',
    '✦  Flächen anklicken': '✦  Click faces',
    'Einzelne Flächen für das Muster wählen: Fläche am Objekt anklicken (nochmal = abwählen); Esc beendet':
        'Choose single faces for the pattern: click a face on the object (again = deselect); Esc ends',
    'Mit gedrückter Maustaste einen Bereich auf dem Objekt umfahren: das Muster kommt nur hinein':
        'Hold the mouse button and trace an area on the object: the pattern goes only inside it',
    'Gezeichneten Bereich entfernen (das Muster gilt wieder für die gewählten Flächen)':
        'Remove the drawn area (the pattern applies to the chosen faces again)',
    '≋  Oberfläche aufbringen': '≋  Apply surface',
    'Die eingestellte Oberfläche jetzt berechnen und auf das Objekt bringen (vorher alles in Ruhe einstellen)':
        'Compute the surface as set and put it on the object now (set everything up first)',
    'Parametrisch importiert: %d Ebenen, %d Zylinder, %d Kegel, %d Kugeln, %d Tori, %d Dreiecke ohne Zuordnung - Punkte um max. %.3f mm eingerastet (%.0f s)':
        'Imported parametrically: %d planes, %d cylinders, %d cones, %d spheres, %d tori, %d unassigned triangles - points snapped by at most %.3f mm (%.0f s)',
    'Höhe über der Plane eingeben (mm), Enter bestätigt': 'Enter the height above the workplane (mm), Enter confirms',
    ' - an engen Stellen örtlich kleiner': ' - locally smaller in tight places',
    'Geometrie-Bibliothek (Schatten, Abstände)': 'Geometry library (shadows, distances)', 'Gleichungslöser': 'Equation solver',
    'Eigenschaften weich scrollen': 'Scroll properties smoothly',
    'Erst ein Muster wählen - dann Flächen anklicken oder einen Bereich zeichnen': 'Choose a pattern first - then click faces or draw an area',
    'Flächen anklicken: Klick wählt eine Fläche für das Muster, nochmal Klick wählt sie ab - Esc oder Knopf beendet':
        'Click faces: a click chooses a face for the pattern, another click deselects it - Esc or the button ends',
    'Bereich zu klein - mit gedrückter Maustaste einen Bereich auf dem Objekt umfahren':
        'Area too small - hold the mouse button and trace an area on the object',
    'Bereich gezeichnet (%d Punkte) - mit "Oberfläche aufbringen" anwenden': 'Area drawn (%d points) - apply with "Apply surface"',
    'Oberfläche eingestellt - mit "Oberfläche aufbringen" anwenden': 'Surface set - apply with "Apply surface"',
    'Oberfläche: nichts Neues einzustellen - erst Muster, Abstand, Tiefe ... wählen':
        'Surface: nothing new to set - choose pattern, spacing, depth ... first',
    'Muster von %s': 'Pattern of %s',
    'Das Muster ist ein eigenes Teil (%s) - Körper und Muster sind gewählt: mit "Gruppieren" zusammenhalten':
        'The pattern is a part of its own (%s) - body and pattern are selected: keep them together with "Group"',
    'Verjüngung entfernt': 'Taper removed', 'Verdrehung und Neigung entfernt': 'Twist and lean removed',
    'X und Y gelten für die Mitte des Objekts': 'X and Y refer to the centre of the object',
    'X und Y gelten für die linke vordere Ecke (kleinste X- und Y-Werte)': 'X and Y refer to the front left corner (smallest X and Y values)',
    'Muster eingraben (nach innen) oder aufsetzen (nach außen)': 'Engrave the pattern (inwards) or raise it (outwards)',
    'Achse, um die das Muster läuft (Z = aufrecht)': 'Axis the pattern runs around (Z = upright)',
    'Muster nur hier': 'Pattern only here', 'Das Muster kommt nur in den gezeichneten Bereich': 'The pattern goes only into the drawn area',
    'Hält das Muster fern': 'Keeps the pattern away',
    'Der gezeichnete Bereich bleibt glatt, das Muster kommt überall sonst hin': 'The drawn area stays smooth, the pattern goes everywhere else',
    'Muster als eigenes Teil (zweite Farbe)': 'Pattern as a part of its own (second colour)',
    ' - %d von %d Kantenstücken blieben scharf (zu kurz/zu spitz)': ' - %d of %d edge pieces stayed sharp (too short/too pointed)',
    'Rundung nicht möglich (Netz nicht geschlossen oder Form würde sich ändern)': 'Rounding not possible (mesh not closed or the shape would change)',
    'Rundung nicht plausibel (Ergebnis verworfen) - bitte anderen Radius probieren': 'Rounding not plausible (result discarded) - please try another radius',
    'Glatte Schattierung an (Darstellung, das Netz bleibt gleich)': 'Smooth shading on (display only, the mesh stays the same)',
    'Flache Schattierung: Facetten und Kanten sichtbar': 'Flat shading: facets and edges visible',
    'Update …': 'Update …',
    'Bereich zeichnen: mit gedrückter Maustaste auf dem Objekt einen Bereich umfahren - das Muster kommt nur hinein':
        'Draw area: hold the mouse button and trace an area on the object - the pattern goes only inside it',
    'Fläche %s - %d gewählt': 'Face %s - %d selected', 'gewählt': 'selected', 'abgewählt': 'deselected',
    'Das Muster "Bild" gibt es nur in der ersten Ebene': 'The pattern "Image" exists only in the first layer',
    'Bild für das Relief wählen (hell = hoch)': 'Choose an image for the relief (bright = high)',
    'Muster bleibt eins mit dem Körper: %s': 'Pattern stays one with the body: %s',
    'ragt heraus, der Körper ist wieder glatt': 'sticks out, the body is smooth again', 'füllt die Vertiefung': 'fills the recess',
    'Muster konnte nicht berechnet werden': 'The pattern could not be computed',
    'Oberfläche: Berechnung fehlgeschlagen (%s)': 'Surface: computation failed (%s)', 'Oberfläche entfernt': 'Surface removed',
    'Bezug': 'Reference', 'Zurücksetzen': 'Reset',
    'Verjüngung entfernen (oben und unten wieder gleich groß)': 'Remove the taper (top and bottom the same size again)',
    'Verdrehung und Neigung entfernen': 'Remove twist and lean',
    'Beim Aufbringen wird das Muster ein eigenes Objekt in einer zweiten Farbe (für ein zweites Filament): nach außen = was herausragt, nach innen = die Füllung der Vertiefung (Risse: Gold)':
        'When applied, the pattern becomes an object of its own in a second colour (for a second filament): outwards = what sticks out, inwards = the filling of the recess (cracks: gold)',
    'Oberfläche entfernen': 'Remove surface', 'Muster entfernen (glatter Körper)': 'Remove the pattern (smooth body)', 'Stärke': 'Strength',
    'Nur Objekt importieren': 'Import object only', 'Netz unverändert übernehmen (schnell)': 'Take the mesh as it is (fast)',
    'Parametrischer Import': 'Parametric import',
    'Ebenen, Zylinder, Kegel, Kugeln und Tori erkennen und die Punkte exakt darauf einrasten':
        'Detect planes, cylinders, cones, spheres and tori and snap the points exactly onto them',
    ' - noch ca. %d s': ' - about %d s left',
    'Text-Schild bearbeiten …': 'Edit text sign …',
    'Text, Schrift, Buchstabengröße, Schichten, Kante und Schlüsselring des Schilds ändern':
        'Change text, font, letter size, layers, edge and key ring of the sign',
    'Keine Kanten gefunden (Kantenerkennung "%s" erkennt Kanten ab ~%d° Knick) - z. B. "Runde Kanten" wählen':
        'No edges found (edge detection "%s" detects edges from a ~%d° bend) - choose "Round edges", for example',
    'Schrift ist zu fein für eine Rundung (Striche dünner als die kleinste Rundung) - Text größer machen':
        'The font is too fine for rounding (strokes thinner than the smallest rounding) - make the text larger',
    'Radius auf %s mm begrenzt (Strichstärke der Schrift)': 'Radius limited to %s mm (stroke width of the font)',
    'Zu viele Flächen (%d) zum Runden - bitte das Objekt vereinfachen (Deformer: Detailgrad Mittel/Gering)':
        'Too many faces (%d) to round - please simplify the object (deformer: detail level medium/low)',
    'Kantenerkennung: ': 'Edge detection: ',
    'Oberfläche: %s': 'Surface: %s', 'Oberfläche aufgebracht: %s (%.1f s)': 'Surface applied: %s (%.1f s)',
    'Muster': 'Pattern', 'Richtung': 'Direction', 'Achse': 'Axis', 'aus': 'off',
    'Parametrischer Import fehlgeschlagen:\n%s\n\nDas Modell wird normal importiert.': 'Parametric import failed:\n%s\n\nThe model is imported normally.',
    'Gruppe ist leer': 'Group is empty', 'Proportional': 'Proportional',
    'Parametrischer Import: erkennt die Flächen des Modells (Ebenen, Zylinder, Kegel, Kugeln, Tori)\nund rastet die Punkte exakt darauf ein - je nach Modell kann das etwas dauern.':
        'Parametric import: detects the faces of the model (planes, cylinders, cones, spheres, tori)\nand snaps the points exactly onto them - depending on the model this can take a while.',
    '✎  Bereich neu zeichnen': '✎  Redraw area', ' (Radius der Kantenabrundung)': ' (radius of the edge rounding)',
    'auswählen · ziehen = verschieben': 'select · drag = move', 'mehrere auswählen': 'select several', 'Leere Fläche': 'Empty area',
    'auf das Objekt zoomen': 'zoom to the object', 'Maßzahl': 'Dimension', 'Größe · Shift proportional': 'Size · Shift proportional',
    'löschen': 'delete', 'auf Plane · alles einpassen': 'onto workplane · fit all', 'Röhre biegen · verdrehen': 'bend · twist tube',
    'rückgängig / wiederholen': 'undo / redo',
    'um die Achse': 'around the axis', '  (noch nicht angewendet)': '  (not applied yet)',
    'eingestellt, noch nicht angewendet': 'set, not applied yet', 'Text-Schild': 'Text sign',
    'Diese Ecke konnte nicht gerundet werden (Radius %s mm zu groß für die Stelle oder keine klare Ecke) - kleineren Radius wählen':
        'This corner could not be rounded (radius %s mm too large for the spot or no clear corner) - choose a smaller radius',
    'Hinweis: Importierte Modelle (STL/OBJ) bestehen aus vielen Dreiecken -\ndas Runden kann hier etwas dauern (große Modelle bis etwa eine halbe Minute).':
        'Note: imported models (STL/OBJ) consist of many triangles -\nrounding can take a while here (large models up to about half a minute).',
    'Keine': 'None', 'keine glatt': 'none smooth', 'kein Muster gefunden': 'no pattern found',
    'Ein weiteres Muster darüberlegen': 'Put another pattern on top', 'Diese Ebene entfernen': 'Remove this layer',
    '%d Fläche%s gewählt': '%d face%s selected', ' - Radius verkleinert, %s mm passt hier nicht': ' - radius reduced, %s mm does not fit here',
    'Bitte HoneyCAD neu starten, dann gilt die neue Sprache.\nPlease restart HoneyCAD to apply the new language.':
        'Please restart HoneyCAD to apply the new language.\nBitte HoneyCAD neu starten, dann gilt die neue Sprache.',
    # ---------------------------------------------------------------- Verlauf
    'keine Änderung': 'no change', '%d Objekte geändert': '%d objects changed', '%s gelöscht': '%s deleted',
    '%d Objekte gelöscht': '%d objects deleted', 'Verlauf': 'History', 'Alle Schritte als Liste zeigen': 'Show all steps as a list',
    'Rückwärts abspielen': 'Play backwards', 'Vorwärts abspielen': 'Play forwards', 'In den Entwurf holen': 'Bring into the design',
    'Eine Kopie der ausgewählten Objekte dieses Standes (ohne Auswahl: alle) in den heutigen Entwurf holen':
        'Bring a copy of the selected objects of this state (no selection: all) into the current design',
    'Verlauf: der Entwurf bleibt unverändert - Regler ziehen oder abspielen': 'History: the design stays unchanged - drag the slider or play',
    'Verlauf gelöscht': 'History deleted', '%d Objekte zusammengefügt': '%d objects merged',
    'Verlauf: noch keine Schritte': 'History: no steps yet', '%s aus dem Verlauf in den Entwurf geholt': '%s brought from the history into the design',
    'Neues Projekt aus Stand %d (noch nicht gespeichert)': 'New project from state %d (not saved yet)',
    'Es gibt keine früheren Schritte zu löschen': 'There are no earlier steps to delete',
    'Den ganzen Verlauf löschen?': 'Delete the whole history?',
    'Der Entwurf bleibt genau so, wie er jetzt ist. Alle früheren Schritte werden endgültig entfernt - Rückgängig und dieser Blick können dann nicht mehr zurück.':
        'The design stays exactly as it is now. All earlier steps are removed for good - undo and this view can then no longer go back.',
    'Oberfläche %s': 'Surface %s', 'geändert': 'changed',
    'Verlauf schließen (der Entwurf bleibt, wie er ist)': 'Close the history (the design stays as it is)',
    'Früherer Stand': 'Earlier state', 'Späterer Stand': 'Later state', 'Verlauf löschen': 'Delete history',
    'Alle früheren Schritte endgültig entfernen; der Entwurf behält seinen jetzigen Stand': 'Remove all earlier steps for good; the design keeps its current state',
    'Neues Projekt aus diesem Stand': 'New project from this state',
    'Diesen Stand als neuen, ungespeicherten Entwurf übernehmen': 'Take this state as a new, unsaved design',
    'Diesen Stand exportieren': 'Export this state', 'Die Objekte dieses Standes als STL-Datei speichern': 'Save the objects of this state as an STL file',
    'Nächster Schritt:  %s': 'Next step:  %s', 'Stand %d von %d': 'State %d of %d', 'der aktuelle Stand': 'the current state',
    'Stand %d von %d als neues Projekt übernehmen?\n\nDer heutige Entwurf wird ersetzt (Rückgängig holt ihn zurück). Das neue Projekt ist noch nicht gespeichert.':
        'Take state %d of %d as a new project?\n\nThe current design is replaced (undo brings it back). The new project is not saved yet.',
    'Zurückschauen, ohne etwas zu ändern': 'Look back without changing anything', 'Tempo': 'Speed',
    'keiner - der älteste Stand': 'none - the oldest state', 'keiner - der neueste Stand': 'none - the newest state',
    '1 Schritt vor dem aktuellen Stand': '1 step before the current state', '%d Schritte vor dem aktuellen Stand': '%d steps before the current state',
    'verjüngt': 'tapered', 'Größe geändert (%s × %s × %s mm)': 'Size changed (%s × %s × %s mm)', 'Farbe geändert': 'Colour changed',
    'als Loch': 'as hole', 'als Volumenkörper': 'as solid', 'Form geändert': 'Shape changed',
    # ---------------------------------------------------------------- Ansichtswuerfel, MCP, Start
    ' – ziehen dreht die Ansicht': ' – drag to rotate the view', '%s – ziehen dreht die Ansicht': '%s – drag to rotate the view',
    'Der Server antwortet nicht (Zeitüberschreitung)': 'The server does not answer (timeout)',
    'Server konnte nicht starten: %s': 'The server could not start: %s', '  (nur lesen)': '  (read only)',
    'Wird gestartet ...': 'Starting ...', 'Zahl erwartet': 'Number expected',
    # ---------------------------------------------------------------- Zeichnung
    'Nichts zu zeichnen': 'Nothing to draw', 'Objekt passt in keinem Maßstab auf das Blatt': 'The object does not fit on the sheet at any scale',
    'Nicht über MCP einstellbar (nur in HoneyCAD selbst): %s.': 'Cannot be set via MCP (only in HoneyCAD itself): %s.',
    'Aushöhlung: Wand %s mm': 'Hollow: wall %s mm',
    'Objekt "%s" (%s) ist ein freies Netz ohne Bauvorschrift - Maße siehe Ansichten. Hülle: min %s, max %s.':
        'Object "%s" (%s) is a free mesh without build steps - for dimensions see the views. Bounds: min %s, max %s.',
    'Gruppe "%s" enthält Teile, die sich nicht nachbauen lassen.': 'Group "%s" contains parts that cannot be rebuilt.',
    'Gruppe "%s"': 'Group "%s"', 'Text-Schild "%s"': 'Text sign "%s"',
    # ---------------------------------------------------------------- Aushoehlen (Fenster)
    'Vorschau wird berechnet …': 'Computing preview …', 'Körper aushöhlen': 'Hollow a body', 'Wände gleicher Stärke': 'Walls of equal thickness',
    'Wandstärke': 'Wall thickness', 'Offene Seiten': 'Open sides', 'Geschlossen (Hohlraum innen)': 'Closed (cavity inside)',
    'Innere Kanten': 'Inner edges',
    'Gilt dort, wo Innenwände auseinanderlaufen, an einer Stufe oder Öffnung. Die Ecken eines einfachen Quaders bleiben innen scharf - runde zuerst seine Außenkanten, dann wird auch das Innere rund.':
        'Applies where inner walls diverge, at a step or opening. The corners of a plain box stay sharp inside - round its outer edges first, then the inside becomes round as well.',
    'Stapelbar': 'Stackable',
    'Ein Kragen rund um den oberen Rand und eine Nut unter der Wand, damit eine Box auf der nächsten steht. Der Boden bleibt flach auf dem Druckbett.':
        'A collar around the top rim and a groove under the wall, so that one box stands on the next. The bottom stays flat on the print bed.',
    'Aushöhlung entfernt - der Körper ist wieder voll': 'Hollow removed - the body is solid again', 'Wird ausgehöhlt…': 'Hollowing…',
    '   (mit der Maus drehen)': '   (rotate with the mouse)',
    'Die Wände wachsen nach innen, außen bleibt alles, wie es ist.': 'The walls grow inwards, the outside stays as it is.',
    'Wähle zuerst den Körper, der ausgehöhlt werden soll.': 'First select the body to be hollowed.',
    'Mehrere Seiten lassen sich kombinieren.': 'Several sides can be combined.', 'Keine Seite offen: rundum geschlossen.': 'No side open: closed all round.',
    'Keine Seite offen: rundum geschlossen': 'No side open: closed all round', 'Seite „%s“ offen lassen': 'Leave side "%s" open',
    'Höhe des Kragens': 'Collar height', 'Aushöhlung entfernen': 'Remove hollow', 'Der Körper wird wieder voll': 'The body becomes solid again',
    'Ausgehöhlt: Wand %s mm, offen: %s%s (%.1f s) - %s': 'Hollowed: wall %s mm, open: %s%s (%.1f s) - %s',
    ', stapelbar': ', stackable', 'rundum geschlossen': 'closed all round',
    'die Wand bleibt beim Vergrößern und Verkleinern gleich; „Aushöhlen“ erneut anklicken zum Ändern':
        'the wall stays the same when scaling up or down; click "Hollow" again to change it',
    'schräg gedrehter Körper: als festes Netz (die Wand skaliert mit)': 'obliquely rotated body: as a fixed mesh (the wall scales along)',
    'Schließen, ohne etwas zu ändern': 'Close without changing anything', 'Vorschau: %s': 'Preview: %s',
    'Keine Vorschau: mit diesen Einstellungen geht es nicht (Meldung darunter).': 'No preview: it does not work with these settings (message below).',
    '%s: zuerst genau einen Körper wählen (kein Loch)': '%s: select exactly one body first (not a hole)',
    'Gerundet': 'Rounded', 'Scharfkantig': 'Sharp', 'Aushöhlen: %s': 'Hollow: %s', 'Deckel: %s': 'Lid: %s',
    'Vorschau nicht möglich (%s).': 'Preview not possible (%s).', 'Kein Körper gewählt': 'No body selected',
    'Die Wand ist zu dünn zum Stapeln: mindestens %s mm.': 'The wall is too thin for stacking: at least %s mm.',
    'Die Wand ist zu dünn (mindestens %s mm).': 'The wall is too thin (at least %s mm).',
    'Ganz': 'Whole', 'Schnitt': 'Section', 'Zu': 'Closed', 'Offen': 'Open', 'Druck': 'Print',
    # ---------------------------------------------------------------- Deckel (Fenster)
    'Deckel': 'Lid', 'Ein Deckel für einen oben offenen Körper': 'A lid for a body that is open at the top', 'Deckel machen': 'Make lid',
    'Deckeldicke': 'Lid thickness', 'Deckel entsteht…': 'Making the lid…',
    'Deckel „%s“ liegt neben dem Körper, umgedreht mit der Platte nach unten': 'Lid "%s" lies beside the body, turned over with the plate down',
    '; der Körper wurde angepasst (Gewinde, Mulden oder Taschen)': '; the body was adapted (thread, recesses or pockets)',
    'Der Deckel folgt dem Umriss des Körpers und der Öffnung oben. Höhle den Körper vorher mit offener Oberseite aus. Der Deckel liegt danach daneben, umgedreht mit der Platte nach unten, fertig zum Drucken.':
        'The lid follows the outline of the body and the opening at the top. Hollow the body with an open top first. Afterwards the lid lies beside it, turned over with the plate down, ready to print.',
    'Wähle zuerst den Körper, für den der Deckel sein soll.': 'First select the body the lid is for.',
    'Passung': 'Fit', 'Spalt je Seite': 'Gap per side', 'Nocken': 'Lugs', 'Randtiefe': 'Rim depth', 'Randwand': 'Rim wall',
    'Höhe der Rastnase': 'Detent height',
    'Nocken außen oben am Körper und für jede eine L-förmige Nut innen im Rand des Deckels. Deckel aufstecken und im Uhrzeigersinn drehen. Nocken und Nuten sind unten 45° schräg, so drucken beide ohne Stützen. Hinter jeder verriegelten Nocke sitzt eine kleine Rastnase, über die sie hinwegschnappt, damit der Deckel nicht von selbst zurückdreht; 0 für keine, weniger, wenn er zu schwer dreht.':
        'Lugs on the outside at the top of the body and an L-shaped groove for each inside the rim of the lid. Put the lid on and turn it clockwise. Lugs and grooves are sloped 45° underneath, so both print without supports. Behind each locked lug sits a small detent it snaps over, so the lid does not turn back by itself; 0 for none, less if it turns too hard.',
    'Einschubseite': 'Insertion side', 'Rahmen über dem Deckel': 'Frame above the lid',
    'Die Kanten des Deckels laufen in Nuten in drei Wänden; die vierte ist bis zur Unterseite des Deckels abgesenkt, so gleitet er über sie hinein. Mit einem Rahmen liegt der Deckel so weit unter dem Rand, die Wände stehen um ihn herum, und er wird durch einen Schlitz eingeschoben. Die Nuten sind oben um 45° geschrägt: die Kiste druckt aufrecht, der Deckel auf seiner Oberseite, beide ohne Stützen.':
        'The edges of the lid run in grooves in three walls; the fourth is lowered to the underside of the lid, so it slides in over it. With a frame the lid lies that far below the rim, the walls stand around it, and it is pushed in through a slot. The grooves are sloped 45° at the top: the box prints upright, the lid on its top, both without supports.',
    'Rastnoppe': 'Snap knob', 'Griffrillen': 'Grip grooves', 'Halteband': 'Tether', 'Klappverschluss': 'Flip cap', 'Noppenhöhe': 'Knob height',
    'Eine kleine Noppe unter dem Ende des Deckels rastet hinter der Innenkante der Wand an der Einschubseite ein, damit der Deckel nicht von selbst herausrutscht.':
        'A small knob under the end of the lid snaps in behind the inner edge of the wall on the insertion side, so the lid does not slide out by itself.',
    'Vier Rillen quer über die Oberseite nahe dem Ende, für den Daumen; 45° schräg, drucken ohne Stützen.':
        'Four grooves across the top near the end, for the thumb; sloped 45°, print without supports.',
    'Gewinde': 'Thread', 'Gewindesteigung': 'Thread pitch', 'Umdrehungen': 'Turns', 'Zapfenwand': 'Plug wall',
    'Hält den Deckel am Körper, wenn er offen ist, wie bei einer Getränkeflasche: zwei offene Ringe, verbunden durch einen Steg, flach neben dem Deckel gedruckt, am besten aus PETG oder TPU. Der Körper bekommt dafür einen Wulst unter dem Deckel, der Deckel einen Kragen.':
        'Keeps the lid on the body when it is open, as on a drinks bottle: two open rings joined by a strap, printed flat beside the lid, best in PETG or TPU. For this the body gets a bead under the lid and the lid a collar.',
    'Öffnung': 'Opening',
    'Eine runde Öffnung in der Platte des Deckels, darin eine Klappe, bündig mit der Oberseite. Ein dünner Steg hinten an der Klappe ist ihr Scharnier: der Deckel bleibt drauf, und die Klappe geht nie verloren.':
        'A round opening in the plate of the lid with a flap in it, flush with the top. A thin strap at the back of the flap is its hinge: the lid stays on and the flap never gets lost.',
    'Magnete in den Ecken': 'Magnets in the corners', 'Magnetdurchmesser': 'Magnet diameter', 'Magnethöhe': 'Magnet height',
    'Spiel um den Magneten': 'Clearance around the magnet',
    'Taschen in den Ecken von Körper und Deckel, dazu ein Pfeiler in jeder Ecke des Hohlraums. 0.1 mm Spiel zum Einpressen, mehr zum Einkleben.':
        'Pockets in the corners of body and lid, plus a pillar in each corner of the cavity. 0.1 mm clearance for pressing in, more for gluing.',
    'Rastnoppen': 'Snap knobs', 'Scharnier': 'Hinge', 'Griff': 'Handle', '%s, nur der Deckel': '%s, lid only', ', nur der Deckel': ', lid only',
    'Lippentiefe': 'Lip depth', 'Tiefe von Lippe und Rand': 'Depth of lip and rim', 'Lippenwand': 'Lip wall', 'Wand von Lippe und Rand': 'Wall of lip and rim',
    'Die Flanken stehen 45° schräg, so drucken beide ohne Stützen. Tiefe und Höhe des Gewindes ergeben sich aus Steigung und Umdrehungen.':
        'The flanks are sloped 45°, so both print without supports. Depth and height of the thread follow from pitch and turns.',
    'Der Deckel passt auf einen Hals nach %s (%s): %s mm über das Gewinde, %s mm Steigung; er reicht %s mm hinunter. Ein Körper, der oben so breit ist wie der Hals unter dem Gewinde (%s bis %s mm), bekommt das Gewinde auch - sonst wird nur der Deckel gemacht. Die Maße sind Näherungen: vor dem Gebrauch an einem echten Hals prüfen.':
        'The lid fits a neck to %s (%s): %s mm across the thread, %s mm pitch; it reaches %s mm down. A body that is as wide at the top as the neck under the thread (%s to %s mm) gets the thread too - otherwise only the lid is made. The dimensions are approximations: check on a real neck before use.',
    'Noppen an Lippe oder Rand und Mulden dafür im Körper, damit der Deckel einrastet.': 'Knobs on lip or rim and recesses for them in the body, so the lid snaps in.',
    'Scharnier-Art': 'Hinge type', 'Scharnierseite': 'Hinge side', 'Stiftdurchmesser': 'Pin diameter', 'Verschlüsse': 'Latches',
    'Ein Clip schnappt über einen Stift unter dem Rand und einen an der Deckelkante (vorn oder gegenüber dem Scharnier). Die Clips liegen neben dem Deckel und werden auf der Seite gedruckt.':
        'A clip snaps over a pin under the rim and one on the lid edge (in front or opposite the hinge). The clips lie beside the lid and are printed on their side.',
    'Ein Deckel mit Drehzapfen liegt in der Öffnung: Rastnoppen, Verschlüsse und Griff gibt es dafür nicht.':
        'A lid with pivots lies in the opening: there are no snap knobs, latches or handle for it.',
    'Die Verschlüsse sitzen dort, wo der Griff wäre - mit Verschlüssen gibt es keinen Griff.': 'The latches sit where the handle would be - with latches there is no handle.',
    'Eine Lasche so dick wie die Platte, 6 mm über ihre Kante hinaus, zum Aufziehen des Deckels.': 'A tab as thick as the plate, 6 mm beyond its edge, for pulling the lid open.',
    'Der Deckel ließ sich nicht machen (%s).': 'The lid could not be made (%s).',
    'eigenes Gewinde: Steigung und Umdrehungen frei wählbar': 'own thread: pitch and turns freely selectable',
    'Der Körper bekommt oben außen ein Gewinde, der Deckel dasselbe innen im Rand. ': 'The body gets a thread outside at the top, the lid the same inside its rim. ',
    'Der Körper bekommt innen in der Öffnung ein Gewinde, der Deckel dasselbe an einem Zapfen unter der Platte. ':
        'The body gets a thread inside the opening, the lid the same on a plug under the plate. ',
    'Knöchel abwechselnd an Körper und Deckel, durch alle ein Loch für den Stift. 1.75 mm passt für ein Stück Filament.':
        'Knuckles alternating on body and lid, a hole for the pin through all of them. 1.75 mm fits a piece of filament.',
    'Je ein Stift von außen durch die Seitenwände in die Enden des Deckels. 1.75 mm passt für ein Stück Filament.':
        'One pin each from outside through the side walls into the ends of the lid. 1.75 mm fits a piece of filament.',
    'Auch hinten Verschlüsse': 'Latches at the back too',
    'Eine Mulde in der Wand des Körpers knapp unter der Deckelkante, damit ein Finger den Deckel anheben kann; 0.8 mm der Wand bleiben immer stehen.':
        'A recess in the wall of the body just below the lid edge, so a finger can lift the lid; 0.8 mm of the wall always remains.',
    'Keiner': 'None', 'Grifflasche': 'Pull tab', 'Griffmulde': 'Finger recess',
    'Stramm': 'Tight', 'Normal': 'Normal', 'Locker': 'Loose',
    # ---------------------------------------------------------------- Deckel (Rechnung: Arten, Hinweise, Meldungen)
    'Eingesteckt': 'Plugged in', 'Übergestülpt': 'Slipped over', 'Beidseitig': 'Both', 'Flach': 'Flat', 'Aufgeschraubt': 'Screwed on',
    'Eingeschraubt': 'Screwed in', 'Bajonett': 'Bayonet', 'Eingeschoben': 'Sliding', 'Drehzapfen': 'Pivot', 'Außen': 'Outside', 'Bündig': 'Flush',
    'Ein Deckel, der über Nocken außen oben am Körper gesteckt und zum Verriegeln gedreht wird, wie ein Bajonettverschluss. Für runde Körper: Zylinder, Rohr, runder Topf.':
        'A lid that is put over lugs on the outside at the top of the body and turned to lock, like a bayonet mount. For round bodies: cylinder, tube, round pot.',
    'Eine Platte, die durch eine Wand hineingeschoben wird und mit ihren Kanten in Nuten in den drei anderen Wänden läuft, wie bei einem hölzernen Federkasten. Für eine Kiste mit geraden Wänden.':
        'A plate that is pushed in through one wall and runs with its edges in grooves in the three other walls, as on a wooden pencil box. For a box with straight walls.',
    'Eine Platte so groß wie der Körper, darunter eine Lippe, die in die Öffnung greift.': 'A plate as large as the body with a lip underneath that reaches into the opening.',
    'Eine Platte eine Wand breiter als der Körper, darunter ein Rand, der außen herum greift.': 'A plate one wall wider than the body with a rim underneath that reaches around the outside.',
    'Platte eine Wand breiter als der Körper, darunter eine Lippe in die Öffnung und ein Rand außen herum: die Wand des Körpers sitzt dazwischen in einer Nut, wie bei einer Frischhaltedose.':
        'Plate one wall wider than the body, underneath a lip into the opening and a rim around the outside: the wall of the body sits between them in a groove, as on a food container.',
    'Nur eine Platte so groß wie der Körper, zum Auflegen oder Ankleben.': 'Just a plate as large as the body, to lay on or glue on.',
    'Deckel mit Gewinde innen im Rand, der auf dasselbe Gewinde außen oben am Körper geschraubt wird, wie bei einem Schraubglas. Für runde Körper.':
        'Lid with a thread inside its rim that is screwed onto the same thread outside at the top of the body, as on a screw-top jar. For round bodies.',
    'Platte auf dem Rand mit einem Gewindezapfen darunter, der in dasselbe Gewinde innen in der Öffnung geschraubt wird. Für runde Körper mit runder Öffnung.':
        'Plate on the rim with a threaded plug underneath that is screwed into the same thread inside the opening. For round bodies with a round opening.',
    'Hinter der Seite: der Deckel klappt ganz auf, die Knöchel stehen über.': 'Behind the side: the lid opens fully, the knuckles protrude.',
    'In der Wand: die Kiste behält ihr Maß, der Deckel öffnet bis etwa 140°.': 'In the wall: the box keeps its size, the lid opens to about 140°.',
    'Der Deckel liegt auf einer Auflage in der Öffnung und dreht sich auf zwei Stiften durch die Seitenwände, bis etwa 95°.':
        'The lid rests on a ledge in the opening and turns on two pins through the side walls, to about 95°.',
    'der 28-mm-Hals der meisten Wasser- und Limoflaschen': 'the 28 mm neck of most water and soft-drink bottles',
    'der ältere, höhere 28-mm-Flaschenhals': 'the older, taller 28 mm bottle neck',
    'Einmachglas, normale Öffnung': 'Preserving jar, regular mouth', 'Einmachglas, weite Öffnung': 'Preserving jar, wide mouth',
    'Der Körper ist nicht geschlossen. Schließe oder repariere ihn zuerst.': 'The body is not closed. Close or repair it first.',
    'Stapeln geht nur bei einem Körper, der nur oben offen ausgehöhlt ist.': 'Stacking only works with a body that is hollowed with only the top open.',
    'Die Wände können für diesen Körper nicht so dick sein. Bitte eine dünnere Wandstärke wählen.': 'The walls cannot be this thick for this body. Please choose a thinner wall.',
    'Der Körper konnte nicht ausgehöhlt werden. Bitte eine andere Wandstärke oder Öffnung wählen.': 'The body could not be hollowed. Please choose another wall thickness or opening.',
    'Der Körper ist zu niedrig für Kragen und Nut. Wähle einen niedrigeren Kragen oder schalte das Stapeln aus.':
        'The body is too low for collar and groove. Choose a lower collar or switch stacking off.',
    'Die Wände stehen nicht gerade: unten ist der Körper nicht so breit wie oben, eine Box würde nicht auf die nächste passen. Schalte das Stapeln aus.':
        'The walls are not straight: the body is not as wide at the bottom as at the top, one box would not fit onto the next. Switch stacking off.',
    'Kragen und Nut ließen sich an diesem Körper nicht bauen. Schalte das Stapeln aus oder wähle eine andere Wand.':
        'Collar and groove could not be built on this body. Switch stacking off or choose another wall.',
    'Der Deckel wäre leer.': 'The lid would be empty.',
    'Der Körper hat oben keine Öffnung. Höhle ihn zuerst mit offener Oberseite aus, oder nimm einen flachen Deckel.':
        'The body has no opening at the top. Hollow it with an open top first, or take a flat lid.',
    'Halteband und Klappverschluss gibt es für den aufgeschraubten Deckel und den Bajonettdeckel.': 'Tether and flip cap are available for the screwed-on lid and the bayonet lid.',
    'Ein Scharnier geht nur mit eingestecktem oder flachem Deckel: ein Rand außen herum würde beim Aufklappen an die Rückwand stoßen.':
        'A hinge only works with a plugged-in or flat lid: a rim around the outside would hit the back wall when opening.',
    'Verschlüsse gehen an einen Deckel „Eingesteckt“ oder „Flach“, der auf dem Rand liegt.': 'Latches go on a "Plugged in" or "Flat" lid that rests on the rim.',
    'Verschlüsse gehen an einen Deckel, der auf dem Rand liegt, nicht an einen Deckel mit Drehzapfen.': 'Latches go on a lid that rests on the rim, not on a lid with pivots.',
    'Verschlüsse sitzen dort, wo der Griff wäre: wähle Verschlüsse oder einen Griff.': 'Latches sit where the handle would be: choose latches or a handle.',
    'Ein Deckel mit Drehzapfen liegt in der Öffnung: Rastnoppen und Griff gehen damit nicht.': 'A lid with pivots lies in the opening: snap knobs and a handle do not work with it.',
    'Magnete gehen nur mit dem Scharnier außen: ein bündiges Scharnier oder ein Drehdeckel sitzt dort, wo ihre Taschen wären.':
        'Magnets only work with the outside hinge: a flush hinge or a pivot lid sits where their pockets would be.',
    'Rastnoppen brauchen eine Lippe oder einen Rand: nimm einen eingesteckten, übergestülpten oder beidseitigen Deckel.':
        'Snap knobs need a lip or a rim: take a plugged-in, slipped-over or both-sided lid.',
    'Eine Griffmulde sitzt unter der Deckelkante - bei einem Rand außen herum wäre sie verdeckt. Nimm die Grifflasche.':
        'A finger recess sits below the lid edge - with a rim around the outside it would be covered. Take the pull tab.',
    'Lippe oder Rand reichen tiefer, als der Körper hoch ist. Mach sie kürzer.': 'Lip or rim reach deeper than the body is high. Make them shorter.',
    'Dein Körper ist oben nicht rund, also wird nur der Deckel gemacht.': 'Your body is not round at the top, so only the lid is made.',
    'Der Deckel ließ sich nicht in einem Stück machen.': 'The lid could not be made in one piece.',
    'Gewinde, Nocken, Nuten, Mulden oder Taschen ließen sich nicht mit dem Körper verbinden.': 'Thread, lugs, grooves, recesses or pockets could not be joined to the body.',
    'Dieser Körper hat zu viele Flächen (%d) zum Aushöhlen. Vereinfache ihn zuerst.': 'This body has too many faces (%d) to hollow. Simplify it first.',
    'Dieser Körper hat auf der Seite „%s“ keine ebene Fläche, die geöffnet werden kann.': 'This body has no flat face on side "%s" that can be opened.',
    'Die Wand ist zu dünn zum Stapeln: mindestens %.1f mm.': 'The wall is too thin for stacking: at least %.1f mm.',
    'Der Körper konnte nicht ausgehöhlt werden (%s).': 'The body could not be hollowed (%s).',
    'Ein Schiebedeckel hält in seinen Nuten: Magnete, Scharnier, Verschlüsse und Grifflasche gehen damit nicht (Rastnoppe und Griffrillen schon).':
        'A sliding lid holds in its grooves: magnets, hinge, latches and pull tab do not work with it (snap knob and grip grooves do).',
    'Lippe oder Rand reichen tiefer als die Öffnung. Mach sie kürzer.': 'Lip or rim reach deeper than the opening. Make them shorter.',
    'An der Scharnierseite ist kein Platz für drei Knöchel: sie ist zu kurz oder zu stark gekrümmt (das Scharnier braucht eine gerade Seite).':
        'There is no room for three knuckles on the hinge side: it is too short or too curved (the hinge needs a straight side).',
    'Magnete brauchen einen oben offenen Körper mit Ecken.': 'Magnets need a body with corners that is open at the top.',
    'Der Körper ist für diese Magnete zu niedrig.': 'The body is too low for these magnets.',
    'In den Ecken des Körpers ist kein Platz für vier Magnete dieser Größe. Nimm kleinere Magnete oder einen größeren Körper.':
        'There is no room in the corners of the body for four magnets of this size. Take smaller magnets or a larger body.',
    'Magnete in den Ecken brauchen einen Körper mit Ecken (eine Kiste). Bei einem runden Körper ist dort kein Platz.':
        'Magnets in the corners need a body with corners (a box). A round body has no room there.',
    'Die Seite für den Griff ist zu kurz: eine Grifflasche braucht 16 mm.': 'The side for the handle is too short: a pull tab needs 16 mm.',
    'Die Öffnung ist für eine Lippe mit diesem Spalt zu klein. Nimm einen kleineren Spalt oder einen flachen Deckel.':
        'The opening is too small for a lip with this gap. Take a smaller gap or a flat lid.',
    'Ein Schraubdeckel braucht einen runden Körper: von oben gesehen muss er außen ein Kreis sein (Zylinder, Rohr, runder Topf), vom Rand hinunter, so weit das Gewinde reicht.':
        'A screw lid needs a round body: seen from above its outside must be a circle (cylinder, tube, round pot), from the rim down as far as the thread reaches.',
    '%s: %s mm über das Gewinde, %s mm Steigung; die Kappe reicht %s mm hinunter.': '%s: %s mm across the thread, %s mm pitch; the cap reaches %s mm down.',
    'Ein Bajonettdeckel braucht einen runden Körper: von oben gesehen muss er außen ein Kreis sein (Zylinder, Rohr, runder Topf), vom Rand hinunter, so weit der Deckel reicht.':
        'A bayonet lid needs a round body: seen from above its outside must be a circle (cylinder, tube, round pot), from the rim down as far as the lid reaches.',
    'Diese Nocken passen nicht mit Platz zum Drehen um den Körper. Nimm weniger Nocken.': 'These lugs do not fit around the body with room to turn. Take fewer lugs.',
    'Deckel aufstecken und %.0f° im Uhrzeigersinn drehen.': 'Put the lid on and turn it %.0f° clockwise.',
    'Ein Halteband braucht einen Körper, der zum Deckel gehört: hier wird nur der Deckel gemacht.': 'A tether needs a body that belongs to the lid: here only the lid is made.',
    'Halteband: zwei offene Ringe mit %d mm Steg, flach gedruckt (am besten PETG oder TPU); ein Ring schnappt unter den Kragen der Kappe, der andere über den Wulst am Körper.':
        'Tether: two open rings with a %d mm strap, printed flat (best PETG or TPU); one ring snaps under the collar of the cap, the other over the bead on the body.',
    'Klappverschluss: Öffnung %s mm, die Klappe hängt hinten an einem %s mm dünnen Steg; mit dem Fingernagel in der Rille anheben. Am besten PETG oder PP (PLA bricht nach wenigen Biegungen).':
        'Flip cap: opening %s mm, the flap hangs at the back on a %s mm thin strap; lift it with a fingernail in the groove. Best PETG or PP (PLA breaks after a few bends).',
    'Ein Schiebedeckel braucht eine Kiste: von oben gesehen müssen die Wände gerade verlaufen und bis unter die Nuten senkrecht stehen. Für einen runden Körper nimm einen Schraubdeckel oder einen Bajonettdeckel.':
        'A sliding lid needs a box: seen from above the walls must run straight and stand vertical to below the grooves. For a round body take a screw lid or a bayonet lid.',
    'Der Deckel ist zu dünn für seine Nuten: mach ihn mindestens 1.0 mm dick.': 'The lid is too thin for its grooves: make it at least 1.0 mm thick.',
    'Die Kiste ist für diesen Deckel zu flach. Nimm einen dünneren Deckel oder einen niedrigeren Rahmen.': 'The box is too shallow for this lid. Take a thinner lid or a lower frame.',
    'Eine Noppe unter dem Ende des Deckels rastet hinter der Wand an der Einschubseite ein.': 'A knob under the end of the lid snaps in behind the wall on the insertion side.',
    'Der Deckel wird von der Einschubseite eingeschoben%s.': 'The lid is pushed in from the insertion side%s.',
    ', er liegt %s mm unter dem Rand': ', it lies %s mm below the rim',
    'Die Öffnung ist für einen Drehdeckel zu klein.': 'The opening is too small for a pivot lid.',
    'Drehzapfen: je ein Stift %s mm (ein Stück Filament) von außen durch die Seitenwände in die Enden des Deckels schieben; der Deckel liegt auf einer Auflage in der Öffnung und öffnet bis etwa 95°.':
        'Pivots: push one %s mm pin each (a piece of filament) from outside through the side walls into the ends of the lid; the lid rests on a ledge in the opening and opens to about 95°.',
    'Die Seite für die Verschlüsse hat für so viele kein langes genug gerades Stück. Nimm weniger.': 'The side for the latches has no straight piece long enough for so many. Take fewer.',
    '%d Verschluss-Clip%s neben dem Deckel und %s auf der Seite gedruckt.': '%d latch clip%s beside the lid and %s printed on the side.',
    ' liegt': ' lies', 's liegen': 's lie', 'wird': 'is', 'werden': 'are',
    'Für Rastnoppen ist kein Platz: die Wand des Körpers ist für die Rastmulden zu dünn.': 'There is no room for snap knobs: the wall of the body is too thin for their recesses.',
    'In der Wand ist kein Platz für eine Griffmulde: sie braucht eine mindestens 1.2 mm dicke Wand und 5.8 mm Höhe unter der Deckelkante.':
        'There is no room in the wall for a finger recess: it needs a wall at least 1.2 mm thick and 5.8 mm of height below the lid edge.',
    'Die Seite für den Griff ist zu kurz: eine Griffmulde braucht 14 mm.': 'The side for the handle is too short: a finger recess needs 14 mm.',
    'Dieser Körper hat %s keine ebene Fläche, die geöffnet werden kann. Kugeln und freie Formen können so nicht ausgehöhlt werden.':
        'This body has no flat face %s that can be opened. Spheres and free shapes cannot be hollowed this way.',
    'oben': 'at the top', 'unten': 'at the bottom',
    'Ein Bajonettdeckel hält mit seinen Nocken: Magnete, Scharnier, Verschlüsse, Rastnoppen und Griff gehen damit nicht.':
        'A bayonet lid holds with its lugs: magnets, hinge, latches, snap knobs and handle do not work with it.',
    'Ein Schraubdeckel hält mit seinem Gewinde: Magnete, Scharnier, Verschlüsse, Rastnoppen und Griff gehen damit nicht.':
        'A screw lid holds with its thread: magnets, hinge, latches, snap knobs and handle do not work with it.',
    'Ein Drehdeckel braucht an den Enden der Scharnierseite gerade Seitenwände, mindestens 0.8 mm dick, für seine Stifte.':
        'A pivot lid needs straight side walls at the ends of the hinge side, at least 0.8 mm thick, for its pins.',
    'Die Öffnung ist für einen Drehdeckel zu klein. Nimm einen dünneren Stift oder das Scharnier außen.': 'The opening is too small for a pivot lid. Take a thinner pin or the outside hinge.',
    'Der Körper ist für das Scharnier zu niedrig. Nimm einen dünneren Stift oder einen höheren Körper.': 'The body is too low for the hinge. Take a thinner pin or a taller body.',
    'Der Körper ist für das Scharnier zu niedrig: unter den Knöcheln braucht es Platz für ihre Schräge. Nimm einen dünneren Stift oder einen höheren Körper.':
        'The body is too low for the hinge: below the knuckles there must be room for their slope. Take a thinner pin or a taller body.',
    'An der Scharnierseite ist kein Platz für drei Knöchel: sie ist zu kurz.': 'There is no room for three knuckles on the hinge side: it is too short.',
    'Deckeldicke auf %.1f mm erhöht, damit die Magnete Platz haben.': 'Lid thickness increased to %.1f mm so the magnets have room.',
    'Der Spalt ist zu groß für dieses Gewinde: höchstens %.2f mm, die halbe Gewindetiefe, sonst halten die Gewinde kaum.':
        'The gap is too large for this thread: at most %.2f mm, half the thread depth, otherwise the threads hardly hold.',
    'Der Körper ist zu niedrig für dieses Gewinde, das %.1f mm vom Rand hinunterreicht. Nimm weniger Umdrehungen oder eine kleinere Steigung.':
        'The body is too low for this thread, which reaches %.1f mm down from the rim. Take fewer turns or a smaller pitch.',
    'Ein eingeschraubter Deckel braucht einen runden Körper mit runder Öffnung: Außenseite und Öffnung müssen Kreise um dieselbe Mitte sein.':
        'A screwed-in lid needs a round body with a round opening: outside and opening must be circles around the same centre.',
    'Die Öffnung ist zu klein für dieses Gewinde.': 'The opening is too small for this thread.',
    'Dein Körper ist oben %s mm breit. Ein Hals nach %s braucht unter dem Gewinde %s bis %s mm, also wird nur der Deckel gemacht.':
        'Your body is %s mm wide at the top. A neck to %s needs %s to %s mm below the thread, so only the lid is made.',
    'Dein Körper ist oben %s mm breit und bekommt das Gewinde nach %s auch.': 'Your body is %s mm wide at the top and gets the thread to %s as well.',
    'Die Wand des Körpers ist zu dünn für die Nocken eines Bajonettdeckels: sie muss mindestens %.1f mm dick sein.':
        'The wall of the body is too thin for the lugs of a bayonet lid: it must be at least %.1f mm thick.',
    'Der Spalt ist zu groß für diese Nocken: höchstens %.2f mm, halb so viel, wie sie herausstehen, sonst hält der Deckel kaum.':
        'The gap is too large for these lugs: at most %.2f mm, half as much as they protrude, otherwise the lid hardly holds.',
    'Der Rand des Deckels ist zu kurz für diese Nocken: er muss mindestens %.1f mm hinunterreichen. Nimm eine größere Randtiefe.':
        'The rim of the lid is too short for these lugs: it must reach at least %.1f mm down. Take a larger rim depth.',
    'Der Körper ist zu niedrig für diesen Deckel, der %.1f mm vom Rand hinunterreicht. Nimm eine kleinere Randtiefe.':
        'The body is too low for this lid, which reaches %.1f mm down from the rim. Take a smaller rim depth.',
    'Zwischen Einstieg und Nocke ist kein Platz für die Rastnase. Nimm weniger Nocken oder stelle die Rastnase auf 0.':
        'There is no room for the detent between entry and lug. Take fewer lugs or set the detent to 0.',
    'Hinter jeder Nocke eine Rastnase (%s mm): der Deckel schnappt beim Zudrehen ein.': 'A detent (%s mm) behind each lug: the lid snaps in when it is closed.',
    'Der Rand des Deckels ist zu kurz für das Halteband: er muss mindestens %s mm hinunterreichen (mehr Umdrehungen oder eine größere Randtiefe).':
        'The rim of the lid is too short for the tether: it must reach at least %s mm down (more turns or a larger rim depth).',
    'Unter dem Deckel ist am Körper kein Platz für das Halteband: er muss dort noch %.1f mm rund und gleich breit sein.':
        'There is no room on the body below the lid for the tether: it must be round and equally wide for another %.1f mm there.',
    'Die Platte ist für einen Klappverschluss zu dünn: mach den Deckel mindestens %s mm dick.': 'The plate is too thin for a flip cap: make the lid at least %s mm thick.',
    'Ein Klappverschluss braucht eine runde Öffnung im Körper.': 'A flip cap needs a round opening in the body.',
    'Die Öffnung des Klappverschlusses ist für diesen Körper zu groß%s.': 'The opening of the flip cap is too large for this body%s.',
    ': höchstens %s mm': ': at most %s mm', ' - hier passt keiner hinein': ' - none fits here',
    'Der Rahmen ist zu niedrig: über dem Schlitz für den Deckel muss 1 mm der Wand stehen bleiben. Nimm mindestens %s mm (oder 0 für keinen Rahmen).':
        'The frame is too low: 1 mm of the wall must remain above the slot for the lid. Take at least %s mm (or 0 for no frame).',
    'Die Wände sind zu dünn für die Nuten: mit diesem Spalt müssen sie mindestens %.1f mm dick sein. Nimm einen kleineren Spalt oder dickere Wände.':
        'The walls are too thin for the grooves: with this gap they must be at least %.1f mm thick. Take a smaller gap or thicker walls.',
    'Der Deckel ist für Griffrillen zu schmal: sie brauchen 14 mm.': 'The lid is too narrow for grip grooves: they need 14 mm.',
    'Scharnier %s: %d Knöchel, Stift %s mm (ein Stück Filament) durch alle Knöchel schieben%s.': 'Hinge %s: %d knuckles, push a %s mm pin (a piece of filament) through all knuckles%s.',
    'bündig in der Wand': 'flush in the wall', 'außen': 'outside', '; der Deckel öffnet bis etwa 140°': '; the lid opens to about 140°',
    'Der Körper ist für die Verschlüsse zu niedrig: der Clip mit seiner Lasche reicht %.1f mm unter den Rand.':
        'The body is too low for the latches: the clip with its tab reaches %.1f mm below the rim.',
    'Für Rastnoppen ist die Lippe zu kurz: sie muss mindestens %.1f mm tief sein.': 'The lip is too short for snap knobs: it must be at least %.1f mm deep.',
    'Die Wand des Körpers ist zu dünn für das Gewinde eines Schraubdeckels: sie muss mindestens %.1f mm dick sein.':
        'The wall of the body is too thin for the thread of a screw lid: it must be at least %.1f mm thick.',
    'Die Wand des Körpers ist zu dünn für dieses Gewinde: sie muss mindestens %.1f mm dick sein.': 'The wall of the body is too thin for this thread: it must be at least %.1f mm thick.',
    'Die Öffnung ist nicht tief genug für diesen Zapfen, der %.1f mm vom Rand hinunterreicht. Nimm weniger Umdrehungen oder eine kleinere Steigung.':
        'The opening is not deep enough for this plug, which reaches %.1f mm down from the rim. Take fewer turns or a smaller pitch.',
    'Dein Körper ist für dieses Gewinde zu niedrig, also wird nur der Deckel gemacht.': 'Your body is too low for this thread, so only the lid is made.',
    'Dein Körper ist unter dem Rand nicht gleichmäßig rund, also wird nur der Deckel gemacht.': 'Your body is not evenly round below the rim, so only the lid is made.',
    'Die Wand deines Körpers ist für das Gewinde zu dünn, also wird nur der Deckel gemacht.': 'The wall of your body is too thin for the thread, so only the lid is made.',
    # ---------------------------------------------------------------- Parametrischer Import, Rundung, Kerne
    'Teilflächen zusammenfassen ...': 'Merging partial faces ...', '%d gebogene Flächen erkannt, Punkte einrasten ...': '%d curved faces detected, snapping points ...',
    'Ebenen neu triangulieren ...': 'Re-triangulating planes ...', 'gebogene Flächen fein neu vernetzen ...': 'Finely re-meshing curved faces ...',
    'gebogene Flächen erkennen (%d gefunden)': 'detecting curved faces (%d found)',
    'Profil nach dem Runden leer': 'Profile empty after rounding', 'Rundung ergibt kein geschlossenes Netz': 'Rounding does not give a closed mesh',
    'Rust-Kerne aus (%s)': 'Rust cores off (%s)', 'nicht gebaut': 'not built',
    # ---------------------------------------------------------------- Text-Schild
    'Buchstaben auf farbigen Schichten': 'Letters on coloured layers', 'Fertig': 'Done',
    'Schriftart wählen (alle Schriften des Systems)': 'Choose a font (all fonts of the system)', 'Buchstabengröße': 'Letter size',
    'Wie hoch die Großbuchstaben auf der Platte sind, von oben gesehen.': 'How tall the capital letters are on the plate, seen from above.',
    'Buchstaben untereinander': 'Letters one below the other', 'Unten eine Schicht anfügen': 'Add a layer at the bottom',
    'Unterste Schicht entfernen': 'Remove the bottom layer', 'Buchstabenkante': 'Letter edge', 'Loch für den Schlüsselring': 'Hole for the key ring',
    'Jede Schicht ist ein eigener Körper in eigener Farbe; das Schild ist ihre Gruppe (Gruppierung aufheben trennt sie). Für den mehrfarbigen Druck: Farbwechsel an den Höhen der Schichten.':
        'Each layer is a body of its own in its own colour; the sign is their group (ungrouping separates them). For multi-colour printing: colour change at the heights of the layers.',
    'Text-Schild: zuerst ein Text-Schild wählen (Kachel „Text-Schild“ bei den Basis-Formen legt eins ab)':
        'Text sign: select a text sign first (the tile "Text sign" among the basic shapes places one)',
    'Oben die Buchstaben, jede Zeile darunter ist eine Schicht in eigener Farbe. Jede Änderung siehst du sofort.':
        'The letters on top, each row below is a layer in its own colour. You see every change at once.',
    'Text-Schild: Änderungen verworfen': 'Text sign: changes discarded', 'Höhe\n(mm)': 'Height\n(mm)', 'Ohne\nLöcher': 'No\nholes',
    'Größe der Kante': 'Edge size', 'Lochdurchmesser': 'Hole diameter', 'Seite': 'Side', 'Lage an der Seite': 'Position on the side',
    'Schräg': 'Oblique', 'Von oben': 'From above', 'Rund': 'Round', 'Spitz': 'Pointed', 'Fase': 'Chamfer',
    'Ecken dieser Schicht: Rund, Schräg oder Spitz (anklicken wechselt)': 'Corners of this layer: round, bevelled or pointed (click to change)',
    'Schiebt die Lasche oben nach links oder rechts. 0 ist die Mitte.': 'Moves the tab at the top to the left or right. 0 is the centre.',
    'Schiebt die Lasche an ihrer Seite nach oben oder unten, zum Beispiel an einen Buchstaben, der weiter hinausreicht. 0 ist die Mitte.':
        'Moves the tab up or down along its side, for example to a letter that reaches further out. 0 is the centre.',
    'Farbe der Schicht %d': 'Colour of layer %d', 'Schriftart': 'Font', 'Schichten': 'Layers', 'Buchstaben': 'Letters',
    'Das Schild ließ sich nicht aufbauen (%s).': 'The sign could not be built (%s).',
    'Diese Schrift hat für diesen Text keine Zeichen. Wähle eine andere Schriftart oder einen anderen Text.':
        'This font has no characters for this text. Choose another font or another text.',
    'Das Schild wäre leer.': 'The sign would be empty.', 'Das Schild ließ sich nicht aufbauen.': 'The sign could not be built.',
    'Die unterste Schicht besteht aus %d Teilen - das Schild hält so nicht zusammen. Mach sie breiter oder wähle „Ohne Löcher“.':
        'The bottom layer consists of %d parts - the sign does not hold together like this. Make it wider or choose "No holes".',
    'Lage der Lasche auf %s mm begrenzt (sie bleibt an ihrer Seite).': 'Position of the tab limited to %s mm (it stays on its side).',
    'Die Buchstaben sind dünner: die Kante wird %s mm groß.': 'The letters are thinner: the edge becomes %s mm.',
    # ---------------------------------------------------------------- Oberflaeche (Muster)
    'Rändel': 'Knurl', 'Carbon (Köper)': 'Carbon (twill)', 'Körnung': 'Grain', 'Um die Achse': 'Around the axis', 'Alle Flächen': 'All faces',
    'Angeklickte Flächen': 'Clicked faces', 'keine Oberfläche': 'no surface', 'Körper ist nicht geschlossen': 'body is not closed',
    'das Muster verändert den Körper nicht': 'the pattern does not change the body',
    'als eigenes Teil muss das Muster ganz nach außen oder ganz nach innen gehen': 'as a part of its own the pattern must go entirely outwards or entirely inwards',
}

# Ansichtswuerfel: "Ansicht von vorne rechts oben" ...
_V = {'vorne': 'front', 'vorn': 'front', 'hinten': 'back', 'rechts': 'right', 'links': 'left', 'oben': 'top', 'unten': 'bottom'}
for _a in ('', 'vorne', 'vorn', 'hinten'):
    for _b in ('', 'rechts', 'links'):
        for _c in ('', 'oben', 'unten'):
            _p = [x for x in (_a, _b, _c) if x]
            if _p:
                EN2['Ansicht von ' + ' '.join(_p)] = 'View from ' + ' '.join(_V[x] for x in _p)

# Verlauf: "<Name> <was geschah>" und "<n> Objekte <was geschah>"
for _e in (
        'Oberfläche entfernt|surface removed',
        'Kanten abgerundet (%s mm)|edges rounded (%s mm)',
        'Rundung entfernt|rounding removed',
        'verdreht (%s°)|twisted (%s°)',
        'verjüngt|tapered',
        'Verjüngung entfernt|taper removed',
        'geneigt|leaned',
        'Neigung entfernt|lean removed',
        'gebogen|bent',
        'Biegung entfernt|bend removed',
        'verdreht|twisted',
        'Verdrehung entfernt|twist removed',
        'Größe geändert (%s × %s × %s mm)|size changed (%s × %s × %s mm)',
        'gedreht (%s°)|rotated (%s°)',
        'verschoben (%s mm)|moved (%s mm)',
        'Farbe geändert|colour changed',
        'als Loch|as hole',
        'als Volumenkörper|as solid',
        'umbenannt|renamed',
        'ausgeblendet|hidden',
        'eingeblendet|shown',
        'gesperrt|locked',
        'entsperrt|unlocked',
        'Form geändert|shape changed',
        'bearbeitet|edited',
        'fest eingerechnet (Netz)|built in permanently (mesh)',
        'Oberfläche %s|surface %s',
):
    _d, _n = _e.split('|')
    EN2['%s ' + _d] = '%s ' + _n
    EN2['%d Objekte ' + _d.split(' (')[0]] = '%d objects ' + _n.split(' (')[0]

EN2.update({'Letzter Schritt:  %s': 'Last step:  %s', '✓  %s': '✓  %s', '%d Objekte gruppiert': '%d objects grouped',
            'Gruppe getrennt (%d Teile)': 'Group separated (%d parts)', '%s umgewandelt': '%s converted', '%d Objekte ersetzt': '%d objects replaced',
            '%s hinzugefügt': '%s added', '%d Objekte hinzugefügt': '%d objects added'})

EN2.update({'Schnitt': 'Section', 'Schnittebene': 'Cutting plane', 'Anhang': 'Appendix',
            'der Schnittverlauf ist in den Ansichten als Strich-Punkt-Linie eingezeichnet': 'the cut is drawn in the views as a dash-dot line',
            'Gezeigt sind die Maße der wichtigen Kanten - alle Werte stehen in den Maßtabellen im Anhang.':
                'Shown are the dimensions of the important edges - all values are in the dimension tables in the appendix.'})

# ---------------------------------------------------------------- Maskottchen Biene (0.77.0)
EN2.update({'Biene anzeigen (Maskottchen)': 'Show bee (mascot)', 'Biene und Ansichtswürfel tauschen': 'Swap bee and view cube',
            'Größe der Biene …': 'Size of the bee …', 'Größe der Biene': 'Size of the bee',
            'Größe der Biene (Kantenlänge des Bildes in Pixeln)': 'Size of the bee (edge length of the image in pixels)',
            'Standard': 'Default', 'Größe der Biene auf den Standard zurücksetzen': 'Reset the size of the bee to the default',
            'Größe des Ansichtswürfels …': 'Size of the view cube …', 'Größe des Ansichtswürfels': 'Size of the view cube',
            'Größe des Ansichtswürfels (Prozent)': 'Size of the view cube (percent)',
            'Größe des Ansichtswürfels auf den Standard zurücksetzen': 'Reset the size of the view cube to the default',
            'Schließen': 'Close', 'Fenster schließen': 'Close the window',
            'Die Biene ist gerade ausgeschaltet (Optionen: Biene anzeigen).': 'The bee is switched off at the moment (Options: Show bee).',
            'Die Biene braucht den Grafikkarten-Renderer - hier nicht verfügbar': 'The bee needs the graphics-card renderer - not available here',
            'Biene eingeschaltet (Optionen: ausschalten, Platz tauschen, Größe)': 'Bee switched on (Options: switch off, swap places, size)',
            'Biene ausgeschaltet - der Ansichtswürfel steht wieder unten links': 'Bee switched off - the view cube is at the bottom left again'})

# ---------------------------------------------------------------- Projekte, Startmenue, automatisches Speichern (0.78.0)
EN2.update({
    'Startmenü (Projekte) …': 'Start menu (projects) …', 'Automatisch speichern': 'Save automatically',
    '+  Neues Modell': '+  New model', 'Zurück zum Modell  \u2715': 'Back to the model  \u2715', '\u25c0  Zurück': '\u25c0  Back',
    'Weiter  \u25b6': 'Next  \u25b6', 'Löschen': 'Delete', 'Bearbeiten': 'Edit', 'Seite %d von %d': 'Page %d of %d',
    '%d Projekte im Ordner „Modelle“': '%d projects in the folder "Modelle"', '1 Projekt im Ordner „Modelle“': '1 project in the folder "Modelle"',
    'Noch keine Projekte - mit „Neues Modell“ legst du das erste an.': 'No projects yet - create the first one with "New model".',
    'Vorschau entsteht …': 'Creating preview …', 'leer oder ohne Vorschau': 'empty or no preview', 'gerade geöffnet': 'currently open',
    'Gewählt: %s': 'Selected: %s', 'Kachel anklicken = wählen, Doppelklick = öffnen': 'Click a tile = select, double-click = open',
    'Projekt löschen': 'Delete project', 'Projekt „%s“ wirklich löschen?': 'Really delete project "%s"?',
    'Die Datei wird endgültig entfernt und lässt sich nicht zurückholen.': 'The file is removed for good and cannot be brought back.',
    'Ja (%d)': 'Yes (%d)', 'Ja': 'Yes', 'Nein': 'No',
    'Neues Projekt „%s“ angelegt und gespeichert - jede Änderung wird automatisch gesichert': 'New project "%s" created and saved - every change is saved automatically',
    'Projekt „%s“ geöffnet - jede Änderung wird automatisch gesichert': 'Project "%s" opened - every change is saved automatically',
    'Der Name darf nicht leer sein': 'The name must not be empty', 'Ein Projekt mit dem Namen „%s“ gibt es schon': 'A project named "%s" already exists',
    'Umbenennen ging nicht: %s': 'Renaming failed: %s', 'Projekt heißt jetzt „%s“': 'The project is now called "%s"',
    'Speichern ging nicht: %s': 'Saving failed: %s', 'Löschen ging nicht: %s': 'Deleting failed: %s', 'Projekt „%s“ gelöscht': 'Project "%s" deleted',
    'Automatisches Speichern eingeschaltet': 'Automatic saving switched on',
    'Automatisches Speichern ausgeschaltet - Speichern mit Strg+S': 'Automatic saving switched off - save with Ctrl+S',
    'Projektname ändern (Stift anklicken, Enter bestätigt, Esc bricht ab)': 'Change the project name (click the pencil, Enter confirms, Esc cancels)',
    'Bitte ein Projekt öffnen oder ein neues Modell anlegen': 'Please open a project or create a new model',
})

EN2['Projektname ändern (anklicken, Enter bestätigt, Esc bricht ab)'] = 'Change the project name (click it, Enter confirms, Esc cancels)'

EN2.update({'Design: Dunkel': 'Theme: dark', 'Design: Hell': 'Theme: light'})

# ---------------------------------------------------------------- Arbeitsplatte im Startmenue, Drucker-Auswahl (0.80.0)
EN2.update({
    'Arbeitsplatte:': 'Workplane:', 'Drucker-Modell wählen': 'Choose printer model', 'Suchen:': 'Search:',
    'Die Arbeitsplatte wird je Seite %d mm kleiner als das Druckbett eingetragen - so baust du nie über den Rand. Die Größe lässt sich danach frei ändern.':
        'The workplane is entered %d mm smaller than the print bed on each side - so you never build over the edge. You can change the size freely afterwards.',
    'Angaben der Hersteller, ohne Gewähr. Zwei Düsen: Druckbett mit einer Düse.': 'Manufacturer data, no guarantee. Two nozzles: bed with one nozzle.',
    'FDM-Drucker (Filament)': 'FDM printers (filament)', 'Resin-Drucker (Harz)': 'Resin printers', '%d Modelle': '%d models',
    'Platte %d × %d mm': 'Plane %d × %d mm', 'Druckbett %d × %d mm': 'Bed %d × %d mm', '%d Drucker in der Liste': '%d printers in the list',
    'Kein Drucker gefunden - die Größe lässt sich auch von Hand eintragen.': 'No printer found - you can also enter the size by hand.',
    'Arbeitsplatte: bitte zwei Maße zwischen 10 und 2000 mm eintragen': 'Workplane: please enter two dimensions between 10 and 2000 mm',
    'Arbeitsplatte für neue Modelle: %s × %s mm%s': 'Workplane for new models: %s × %s mm%s',
    ' (%s %s, Druckbett %d × %d mm)': ' (%s %s, bed %d × %d mm)',
})
EN2.update({'H2D (eine Düse)': 'H2D (one nozzle)', 'H2C (eine Düse)': 'H2C (one nozzle)', 'Voron (Bausatz)': 'Voron (kit)'})
EN2.update({'Startmenü vorbereiten ...': 'Preparing start menu ...', 'Fenster vorbereiten ...': 'Preparing window ...'})

# ---------------------------------------------------------------- Sprache im Startmenue (0.81.0)
EN2.update({'Sprache: %s': 'Language: %s', 'Neu starten': 'Restart', 'Neustart ging nicht: %s': 'Restart failed: %s',
            'Sprache gewählt - das Startmenü zeigt sie sofort, der Editor nach „Neu starten“':
                'Language chosen - the start menu shows it at once, the editor after "Restart"'})

# ---------------------------------------------------------------- Kettengeflecht (0.82.0)
EN2.update({
    'Kettengeflecht': 'Chainmail fabric', 'Drachenschuppen': 'Dragon scales', 'HoneyCAD-Gewebe': 'HoneyCAD fabric',
    'Dreieck-Gewebe': 'Triangle fabric', 'Bogenwaben': 'Arched honeycomb', 'Klassische Ringe': 'Classic rings',
    'Rechteck': 'Rectangle', 'Quadrat': 'Square', 'Kreis': 'Circle', 'Dreieck': 'Triangle', 'Sechseck': 'Hexagon',
    'Keine': 'None', 'Ösen am Rand': 'Eyelets on the edge', 'Art': 'Type', 'Form': 'Shape', 'Glieder': 'Links', 'Verbinder': 'Connectors',
    'Bügel': 'Loops', 'Schräg': 'Angled', 'Von oben': 'From above', 'Farbe': 'Colour', 'Reihen': 'Rows',
    'Sechseckige Platten, an allen sechs Kanten verkettet. Dicht, gleichmäßig beweglich, sehr haltbar.':
        'Hexagonal plates, linked on all six edges. Dense, moves evenly, very durable.',
    'Dreieckige Platten, an drei Kanten verkettet. Legt sich am besten um Rundungen (Arm, Schulter).':
        'Triangular plates, linked on three edges. Wraps best around curves (arm, shoulder).',
    'Quadratische Platten, an vier Kanten verkettet. Biegt sich vor allem längs und quer.':
        'Square plates, linked on four edges. Bends mainly lengthwise and crosswise.',
    'Schräge Schuppen, die sich wie Dachziegel überdecken, auf verketteten Ringen. Gedruckt mit den Ringen nach unten.':
        'Tilted scales that overlap like roof tiles, on linked rings. Printed with the rings facing down.',
    'Dreiecke mit gekappten Ecken: zwischen den Platten bleiben Öffnungen. Leicht, luftig, fällt weich.':
        'Triangles with cut corners: openings remain between the plates. Light, airy, drapes softly.',
    'Eckige Ringe ohne Platten wie beim Kettenhemd, jeder Ring greift in vier Nachbarn. Offen und sehr beweglich.':
        'Square rings without plates as in chain mail, each ring links into four neighbours. Open and very flexible.',
    'Bewegliche Fläche aus verketteten Gliedern - in einem Stück druckbar': 'Flexible sheet of interlocked links - prints in one piece',
    'Kettengeflecht: zuerst ein Kettengeflecht wählen (Reiter „Generator“, Ordner „Kettengeflecht“ legt eins ab)':
        'Chainmail fabric: select a chainmail fabric first (tab "Generators", folder "Chainmail fabric" places one)',
    'Kettengeflecht: Änderungen verworfen': 'Chainmail fabric: changes discarded',
    '%d Glieder · %s × %s × %s mm': '%d links · %s × %s × %s mm', ' · engste Stelle %s mm': ' · tightest spot %s mm',
    'Das Geflecht ließ sich nicht aufbauen (%s).': 'The fabric could not be built (%s).', 'Farbe des Geflechts': 'Colour of the fabric',
    'Glieder nebeneinander': 'Links side by side', 'Glieder quer durch die Form': 'Links across the shape',
    'Bei den Ringen zählt das Raster: die Ringe stehen versetzt, auf jedem zweiten Feld sitzt einer.':
        'For rings the grid counts: the rings are staggered, one sits on every second field.',
    'Die Form entsteht aus ganzen Gliedern; wie viele es genau sind, steht unter der Vorschau.':
        'The shape is made of whole links; the exact number is shown below the preview.',
    'Größe eines Glieds': 'Size of one link', 'Kleinste Größe mit dieser Stegdicke und Toleranz: %s mm.': 'Smallest size with this bar thickness and tolerance: %s mm.',
    'Toleranz (Spiel)': 'Tolerance (play)',
    'So viel Luft bleibt überall zwischen zwei Gliedern. 0.3 bis 0.5 mm für einen gut eingestellten Drucker; mehr, wenn Glieder verkleben oder das Material Fäden zieht (PETG, TPU).':
        'This much air remains everywhere between two links. 0.3 to 0.5 mm for a well-tuned printer; more if links fuse or the material strings (PETG, TPU).',
    'Stegdicke der Bügel': 'Bar thickness of the loops', 'Stegdicke der Ringe': 'Bar thickness of the rings', 'Dicke der Schuppe': 'Thickness of the scale',
    'Plattendicke': 'Plate thickness', 'Höhe der Stege': 'Height of the bars', 'Neigung der Schuppen': 'Tilt of the scales',
    'Steiler: die Schuppen stehen weiter ab und überdecken sich deutlicher. Flacher: glatter, aber die Unterseite druckt unsauberer.':
        'Steeper: the scales stand out more and overlap more clearly. Flatter: smoother, but the underside prints less cleanly.',
    'Beweglichkeit (längere Bügel)': 'Flexibility (longer loops)',
    'Längere Bügel lassen das Geflecht weiter fallen und knicken; kürzere halten die Platten straffer beieinander.':
        'Longer loops let the fabric drape and fold further; shorter ones keep the plates tighter together.',
    'Ecken kappen': 'Cut corners', 'Erste Schicht zurücksetzen (gegen Verkleben)': 'Inset first layer (against fusing)',
    'Jedes wievielte Randglied': 'Every n-th edge link',
    'Ösen an den freien Kanten: mehrere gedruckte Stücke lassen sich dort mit Faden, Schnur, Draht oder kleinen Ringen verbinden.':
        'Eyelets on the free edges: several printed pieces can be joined there with thread, cord, wire or small rings.',
    'Verbinder braucht es hier nicht: Faden oder Schnur läuft einfach durch die Ringe am Rand.':
        'No connectors needed here: thread or cord simply runs through the rings on the edge.',
    'ⓘ  Material-Info': 'ⓘ  Material info',
    'Womit ist bei PLA, PETG, ABS, TPU, Nylon und Harz zu rechnen: Druck, Verformung, Belastbarkeit':
        'What to expect from PLA, PETG, ABS, TPU, nylon and resin: printing, deformation, load capacity',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, ohne Stützen. Alle Glieder stecken lose in EINEM Körper. Schichthöhe 0.2 mm oder feiner.':
        'It is printed just as it lies here: plates on the print bed, no supports. All links sit loosely in ONE body. Layer height 0.2 mm or finer.',
    'So wie es hier liegt, wird es gedruckt, ohne Stützen: die Ringe auf dem Druckbett, die Schuppen wachsen schräg nach oben. Feine Schichten (0.12 bis 0.16 mm) machen die Unterseite der Schuppen sauberer.':
        'It is printed just as it lies here, without supports: the rings on the print bed, the scales grow upwards at an angle. Fine layers (0.12 to 0.16 mm) make the underside of the scales cleaner.',
    'So wie es hier liegt, wird es gedruckt, ohne Stützen: die unteren Stege auf dem Druckbett, die oberen als kurze Brücken.':
        'It is printed just as it lies here, without supports: the lower bars on the print bed, the upper ones as short bridges.',
    'Kettengeflecht bearbeiten …': 'Edit chainmail fabric …',
    'Art, Form, Anzahl und Größe der Glieder, Toleranz und Verbinder des Geflechts ändern':
        'Change type, shape, number and size of the links, tolerance and connectors of the fabric',
    'Das Geflecht wäre leer.': 'The fabric would be empty.', 'Nur ein Glied - für ein Geflecht die Anzahl erhöhen.': 'Only one link - increase the number for a fabric.',
    'Das sind %d Glieder - höchstens %d. Bitte die Anzahl kleiner wählen.': 'That is %d links - at most %d. Please choose a smaller number.',
    'Die Glieder sind für diese Stegdicke und Toleranz zu klein. Mindestens %s mm (oder Stege dünner / Toleranz kleiner wählen).':
        'The links are too small for this bar thickness and tolerance. At least %s mm (or choose thinner bars / a smaller tolerance).',
    'Achtung: an der engsten Stelle sind nur %s mm Luft zwischen zwei Gliedern.': 'Caution: at the tightest spot there is only %s mm of air between two links.',
    'Neigung auf %s° erhöht, damit die Schuppen der nächsten Reihe darunter Platz haben.': 'Tilt raised to %s° so the scales of the next row fit underneath.',
    '%d lose Glieder am Rand weggelassen.': '%d loose links on the edge left out.',
    # Material-Info
    'Kettengeflecht: Material-Info': 'Chainmail fabric: material info', 'Welches Material für das Kettengeflecht?': 'Which material for the chainmail fabric?',
    'Womit du rechnen kannst: Druck, Verformung, Belastbarkeit, Wärme': 'What you can expect: printing, deformation, load capacity, heat',
    'Material': 'Material', 'Druck': 'Printing', 'Verformung': 'Deformation', 'Belastbarkeit': 'Load capacity', 'Wärme / Alterung': 'Heat / ageing',
    'Fenster schließen': 'Close window',
    'PLA+ / PLA zäh': 'PLA+ / tough PLA', 'TPU (weich)': 'TPU (soft)', 'Harz (Resin)': 'Resin',
    'Einfach zu drucken, saubere Brücken und Überhänge - die beste Wahl für den ersten Versuch.': 'Easy to print, clean bridges and overhangs - the best choice for a first try.',
    'Steif und formtreu, die Glieder bewegen sich frei.': 'Stiff and true to shape, the links move freely.',
    'Hält Zug gut aus, bricht aber spröde: dünne Stege knicken bei Schlag oder starkem Verdrehen.': 'Withstands tension well but breaks brittle: thin bars snap on impact or strong twisting.',
    'Wird ab etwa 55-60 °C weich (Auto, Sonne): verzieht sich dann bleibend.': 'Softens from about 55-60 °C (car, sun): then warps permanently.',
    'Druckt wie PLA.': 'Prints like PLA.', 'Wie PLA, etwas nachgiebiger.': 'Like PLA, slightly more compliant.',
    'Deutlich zäher als PLA: Stege brechen später. Gut für Schmuck, Fidget und Kostümteile.': 'Clearly tougher than PLA: bars break later. Good for jewellery, fidgets and costume parts.',
    'Wärme wie PLA.': 'Heat as PLA.',
    'Zieht Fäden und klebt leichter zusammen: Toleranz 0.1-0.2 mm größer wählen, gut kühlen.': 'Strings and fuses more easily: choose 0.1-0.2 mm more tolerance, cool well.',
    'Etwas weicher, federt statt zu brechen.': 'Slightly softer, springs back instead of breaking.',
    'Zäh und reißfest - die haltbarste einfache Wahl für tragbare Teile und Dauerbelastung.': 'Tough and tear-resistant - the most durable simple choice for wearable parts and continuous load.',
    'Formstabil bis etwa 70-75 °C, wetterfest.': 'Dimensionally stable up to about 70-75 °C, weatherproof.',
    'Braucht geschlossenen Bauraum; die erste Schicht verzieht sich gern (große Flächen aus vielen kleinen Platten sind aber gutmütig). Brücken hängen eher durch: Stege nicht zu lang.':
        'Needs an enclosed chamber; the first layer tends to warp (large areas of many small plates are forgiving, though). Bridges sag more: keep bars short.',
    'Steif, leicht.': 'Stiff, light.', 'Zäh, schlagfest; ASA zusätzlich UV-beständig für draußen.': 'Tough, impact-resistant; ASA also UV-resistant for outdoors.',
    'Formstabil bis etwa 95 °C.': 'Dimensionally stable up to about 95 °C.',
    'Schwierig: Fäden, weiche Brücken. Toleranz mindestens 0.6-0.8 mm, langsam drucken.': 'Difficult: stringing, soft bridges. Tolerance at least 0.6-0.8 mm, print slowly.',
    'Jedes Glied gibt selbst nach: fühlt sich wie Stoff oder Gummi an.': 'Each link itself gives way: feels like cloth or rubber.',
    'Reißt praktisch nicht, Stege dehnen sich. Sehr angenehm zu tragen (Cosplay).': 'Practically does not tear, bars stretch. Very comfortable to wear (cosplay).',
    'Bleibt weich, verformt sich unter Dauerlast.': 'Stays soft, deforms under continuous load.',
    'Muss trocken sein, verzieht sich; für Geübte.': 'Must be dry, warps; for the experienced.',
    'Zäh-elastisch, gleitet gut: die Glieder laufen leicht.': 'Tough and elastic, slides well: the links run easily.',
    'Am belastbarsten und abriebfest - für echte Dauerbelastung.': 'Highest load capacity and abrasion-resistant - for real continuous load.',
    'Nimmt Feuchtigkeit auf und wird dann weicher.': 'Absorbs moisture and then becomes softer.',
    'Sehr feine Glieder möglich; hier liegen die Platten nicht auf dem Bett: schräg stellen und stützen, Toleranz 0.3-0.4 mm, gut auswaschen (sonst verkleben die Gelenke).':
        'Very fine links possible; here the plates do not lie on the bed: tilt and support, tolerance 0.3-0.4 mm, wash out well (otherwise the joints fuse).',
    'Standardharz ist hart und formtreu.': 'Standard resin is hard and true to shape.',
    'Standardharz ist spröde: Stege brechen leicht. Zähes ("ABS-like", "tough") oder flexibles Harz nehmen.':
        'Standard resin is brittle: bars break easily. Use tough ("ABS-like", "tough") or flexible resin.',
    'Altert im Sonnenlicht, wird mit der Zeit spröder.': 'Ages in sunlight, becomes more brittle over time.',
    'Die Angaben sind Erfahrungswerte für dünne Stege (1-1.5 mm), keine Messwerte. Ein kleines Probestück (3 × 3 Glieder) vor dem großen Druck zeigt, ob Toleranz und Material zusammenpassen.':
        'These are rules of thumb for thin bars (1-1.5 mm), not measurements. A small test piece (3 × 3 links) before the big print shows whether tolerance and material match.',
    'Die Stege reißen zuerst zwischen den Schichten. Dickere Stege, etwas höhere Düsentemperatur und weniger Lüfter machen sie haltbarer; eine kleinere Schichthöhe (0.12-0.16 mm) macht die geneigten Beine sauberer.':
        'The bars tear between the layers first. Thicker bars, a slightly higher nozzle temperature and less fan make them more durable; a smaller layer height (0.12-0.16 mm) makes the tilted legs cleaner.',
    'Kleben nach dem Druck Glieder zusammen: Geflecht einmal kräftig in alle Richtungen walken. Hilft das nicht, die Toleranz um 0.1 mm erhöhen und die Fase der ersten Schicht eingeschaltet lassen.':
        'If links stick together after printing: flex the fabric firmly in all directions once. If that does not help, raise the tolerance by 0.1 mm and keep the first-layer inset switched on.',
})

# ---------------------------------------------------------------- Kettengeflecht (0.83.0): nach den Vorlagen neu gebaut
EN2.update({
    'Dünne Sechseckplatten; darunter greifen an jeder Kante zwei Rohrbögen ineinander, ein Ring hält die Bögen zusammen.':
        'Thin hexagonal plates; underneath, two tube arcs interlock at every edge, a ring holds the arcs together.',
    'Dreieckplatten; drei Hakenbögen treffen sich über der Mitte und greifen über die Kanten in die Nachbarn.':
        'Triangular plates; three hooked arcs meet above the centre and reach over the edges into the neighbours.',
    'Sechseckplatten mit drei schrägen Laschen und einem gewellten Ring; die Ringe der Nachbarn laufen ineinander.':
        'Hexagonal plates with three sloped flaps and a wavy ring; the rings of the neighbours run through each other.',
    'Schräge Schuppen mit Grat auf verketteten Ringen; die Spitzen liegen über der nächsten Reihe.':
        'Tilted scales with a ridge on linked rings; the tips lie over the next row.',
    'Eckige Ringe auf zwei Ebenen wie beim Kettenhemd, jeder Ring greift in vier Nachbarn.':
        'Square rings on two levels as in chain mail, each ring links into four neighbours.',
    'Die Glieder sind für diese Stegdicke und Toleranz zu klein.': 'The links are too small for this bar thickness and tolerance.',
    'Das Geflecht hätte über %d Dreiecke. Bitte die Anzahl der Glieder kleiner wählen.':
        'The fabric would have more than %d triangles. Please choose fewer links.',
    'Schuppen um %s mm angehoben, damit sie von den Ringen der Nachbarn frei bleiben.':
        'Scales raised by %s mm so they stay clear of the neighbouring rings.',
    'Rastermaß': 'Pitch', 'Seitenlänge': 'Side length', 'Sichtseite': 'Visible side',
    'Seitenlänge eines Dreiecks. ': 'Side length of a triangle. ', 'Abstand von Glied zu Glied. ': 'Distance from link to link. ',
    'Kleinstes Maß mit dieser Dicke und Toleranz: %s mm.': 'Smallest size with this thickness and tolerance: %s mm.',
    'So viel Luft bleibt mindestens zwischen zwei Gliedern (am gebauten Glied gemessen). 0.2 bis 0.3 mm für einen gut eingestellten Drucker; mehr, wenn Glieder verkleben oder das Material Fäden zieht (PETG, TPU). Mehr Toleranz macht die Glieder größer.':
        'At least this much air remains between two links (measured on the built link). 0.2 to 0.3 mm for a well-tuned printer; more if links fuse or the material strings (PETG, TPU). More tolerance makes the links larger.',
    'Rohrdicke der Bögen': 'Tube thickness of the arcs', 'Breite des Rings': 'Width of the ring', 'Stegbreite der Ringe': 'Bar width of the rings',
    'Dicke der Schuppe (Mitte)': 'Thickness of the scale (centre)',
    'Die Vorlage hat 20°. Steiler: die Schuppen stehen weiter ab und überdecken sich deutlicher.':
        'The reference has 20°. Steeper: the scales stand out more and overlap more clearly.',
    'Ösen an den freien Kanten: mehrere gedruckte Stücke lassen sich dort mit Faden, Schnur, Draht oder kleinen Ringen verbinden. Ein Faden lässt sich auch direkt durch die Bögen am Rand ziehen.':
        'Eyelets on the free edges: several printed pieces can be joined there with thread, cord, wire or small rings. A thread can also be pulled directly through the arcs on the edge.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bögen und Ring nach oben, ohne Stützen. Schichthöhe 0.2 mm oder feiner.':
        'It is printed just as it lies here: plates on the print bed, arcs and ring upwards, no supports. Layer height 0.2 mm or finer.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bögen nach oben, ohne Stützen. Nach Fotos der Vorlage gebaut - ein kleines Probestück lohnt sich.':
        'It is printed just as it lies here: plates on the print bed, arcs upwards, no supports. Built from photos of the reference - a small test piece is worthwhile.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Laschen und Ring nach oben, ohne Stützen.':
        'It is printed just as it lies here: plates on the print bed, flaps and ring upwards, no supports.',
    'Die Stege reißen zuerst zwischen den Schichten. Dickere Stege, etwas höhere Düsentemperatur und weniger Lüfter machen sie haltbarer; eine kleinere Schichthöhe (0.12-0.16 mm) macht die geneigten Bögen sauberer.':
        'The bars tear between the layers first. Thicker bars, a slightly higher nozzle temperature and less fan make them more durable; a smaller layer height (0.12-0.16 mm) makes the tilted arcs cleaner.',
})

# ---------------------------------------------------------------- Kettengeflecht (0.84.0): glatte Rohre, exakt nach den Einzel-STL
EN2.update({
    'Dünne Sechseckplatten; an jeder Ecke ein runder Rohrbügel, der über die Kante in den Bügel des Nachbarn greift, dazu ein Pfosten und oben ein Ring.':
        'Thin hexagonal plates; at every corner a round tube hoop that reaches over the edge into the neighbour\'s hoop, plus a post and a ring on top.',
    'Dreieckplatten mit Mittelpfosten und drei dicken, rund umgelenkten Rohrarmen, die in die Arme der Nachbarn greifen.':
        'Triangular plates with a centre post and three thick, smoothly bent tube arms that hook into the neighbours\' arms.',
    'Sechseckplatten mit drei schrägen Laschen und einem kantigen Rahmen aus Stegen und Streben; die Rahmen greifen ineinander.':
        'Hexagonal plates with three sloped flaps and an angular frame of bars and struts; the frames interlock.',
    'Entwurf': 'Draft', 'Fein': 'Fine', 'Sehr fein': 'Very fine', 'Feinheit der Rohre': 'Tube smoothness',
    'Fein: runde Rohre mit 24 Seiten. Sehr fein: 36 Seiten wie die Vorlage, aber doppelt so viele Dreiecke. Entwurf: schnell, zum Ausprobieren.':
        'Fine: round tubes with 24 sides. Very fine: 36 sides like the reference, but twice as many triangles. Draft: fast, for trying things out.',
    'Rohrdicke': 'Tube thickness', 'Dicke von Steg und Strebe': 'Thickness of bar and strut',
    'So viel Luft bleibt mindestens zwischen zwei Gliedern (am gebauten Glied gemessen). Die Vorgabe ist das Spiel der Vorlage; mehr, wenn Glieder verkleben oder das Material Fäden zieht (PETG, TPU). Mehr Toleranz macht die Glieder größer.':
        'At least this much air remains between two links (measured on the built link). The default is the play of the reference; more if links fuse or the material strings (PETG, TPU). More tolerance makes the links larger.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bügel und Ring nach oben, ohne Stützen. Schichthöhe 0.2 mm oder feiner.':
        'It is printed just as it lies here: plates on the print bed, hoops and ring upwards, no supports. Layer height 0.2 mm or finer.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Arme nach oben, ohne Stützen.':
        'It is printed just as it lies here: plates on the print bed, arms upwards, no supports.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Laschen und Rahmen nach oben, ohne Stützen. Die Streben sind wie in der Vorlage nur 0.7 mm stark - mit „Dicke von Steg und Strebe“ werden sie kräftiger.':
        'It is printed just as it lies here: plates on the print bed, flaps and frame upwards, no supports. As in the reference the struts are only 0.7 mm thick - "Thickness of bar and strut" makes them stronger.',
})

# ---------------------------------------------------------------- Kettengeflecht (0.85.0): Stufe Grob, Feinheit von selbst
EN2.update({
    'Grob': 'Coarse',
    'Grob: 8 Seiten, für sehr große Stücke (eine volle Platte). Entwurf: 14 Seiten. Fein: 24 Seiten. Sehr fein: 36 Seiten wie die Vorlage. Jede Stufe hat etwa doppelt so viele Dreiecke; wird ein Stück zu groß, senkt HoneyCAD die Feinheit von selbst und sagt es.':
        'Coarse: 8 sides, for very large pieces (a full plate). Draft: 14 sides. Fine: 24 sides. Very fine: 36 sides like the reference. Each level has about twice as many triangles; if a piece gets too large, HoneyCAD lowers the smoothness itself and says so.',
    'Für so viele Glieder wurde die Feinheit auf „%s“ gesenkt (%s Dreiecke).': 'For this many links the smoothness was lowered to "%s" (%s triangles).',
})

# ---------------------------------------------------------------- GLB-Import (0.91.0)
EN2.update({
    'Importieren (STL/OBJ/GLB)...': 'Import (STL/OBJ/GLB)...', 'STL/OBJ/GLB importieren': 'Import STL/OBJ/GLB',
    'STL-, OBJ- oder GLB-Datei importieren': 'Import an STL, OBJ or GLB file',
    'Die GLB-Datei ist unvollständig.': 'The GLB file is incomplete.',
    'GLB-Version %d wird nicht gelesen (nur Version 2).': 'GLB version %d is not supported (version 2 only).',
    'Die GLB-Datei enthält keine Beschreibung (JSON).': 'The GLB file contains no description (JSON).',
    'Das ist keine GLB- oder glTF-Datei.': 'This is not a GLB or glTF file.',
    'Die zugehörige Datei „%s“ fehlt neben der glTF-Datei.': 'The companion file "%s" is missing next to the glTF file.',
    'Die Datei ist beschädigt (Daten reichen über das Ende hinaus).': 'The file is damaged (data runs past the end).',
    'Die Datei enthält ein unbekanntes Zahlenformat.': 'The file contains an unknown number format.',
    'Die Datei ist beschädigt (Knoten mit falscher Matrix).': 'The file is damaged (node with an invalid matrix).',
    'Die Datei ist verdichtet gespeichert (Draco/meshopt) - das wird nicht gelesen. Bitte ohne Verdichtung exportieren.':
        'The file is stored compressed (Draco/meshopt) - this cannot be read. Please export without compression.',
    'Die Datei ist beschädigt (%s).': 'The file is damaged (%s).',
    'Die Datei ist beschädigt (ungültige Zahlen).': 'The file is damaged (invalid numbers).',
    'Die Datei gibt %s mm als größte Seite an - das Modell wurde auf %d mm gebracht. Die Größe lässt sich beim Import ändern.':
        'The file states %s mm as its largest side - the model was brought to %d mm. The size can be changed during import.',
})

# ---------------------------------------------------------------- Mechanik-Generatoren (0.92.0): Zahnriemen, Getriebe, Schrauben
EN2.update({
    'Der Eingriffswinkel ist für diese Zahnhöhe zu groß (die Zahnlücke läuft unten spitz zu).':
        'The pressure angle is too large for this tooth height (the tooth gap comes to a point at the bottom).',
    'Zu wenige Zähne für diesen Modul - der Zahnfuß reicht bis zur Mitte.':
        'Too few teeth for this module - the tooth root reaches the centre.',
    'So viele Planeten haben bei diesen Zähnezahlen keinen Platz.':
        'There is no room for that many planets with these tooth counts.',
    'Die Planeten stoßen aneinander - weniger Planeten, kleinere Planeten oder eine größere Sonne wählen.':
        'The planets collide - choose fewer planets, smaller planets or a larger sun.',
    'Hohlrad': 'Ring gear',
    'Achsabstand': 'Centre distance',
    'Übersetzung': 'Ratio',
    'Länge': 'Length',
    'Teilung': 'Pitch',
    'Höhe': 'Height',
    'Der Schrägungswinkel des ersten Rads muss kleiner sein als der Achswinkel (beide Räder brauchen eine Schräge).':
        'The helix angle of the first gear must be smaller than the shaft angle (both gears need a helix).',
    'Schrägungswinkel': 'Helix angle',
    'Teilkreis-Ø': 'Pitch Ø',
    'Diese Schnecke geht nicht auf: Gänge zu dicht oder Zahnkopf spitz - Teilkreis größer oder weniger Gänge wählen.':
        'This worm does not work out: threads too close or tooth tip pointed - choose a larger pitch circle or fewer starts.',
    'Der Teilkreis der Schnecke ist für diesen Modul (und die Bohrung) zu klein.':
        'The pitch circle of the worm is too small for this module (and the bore).',
    'Steigungswinkel': 'Lead angle',
    'Steigung': 'Lead',
    'Rad-Ø': 'Wheel Ø',
    'Der Achsversatz ist zu groß (höchstens knapp die Hälfte des mittleren Radius).':
        'The axis offset is too large (at most just under half the mean radius).',
    'Für diesen Achsversatz gibt es keine Lage des Ritzels - Versatz kleiner wählen.':
        'There is no pinion position for this axis offset - choose a smaller offset.',
    'Achsversatz': 'Axis offset',
    'Tellerrad-Ø': 'Ring gear Ø',
    'Ritzelachse über der Unterseite des Tellerrads': 'Pinion axis above the underside of the ring gear',
    'Wälzradius des Ritzels in Zahnmitte': 'Pitch radius of the pinion at mid-face',
    'Achsversatz 0: das ist ein Spiralkegelrad-Paar (die Achsen schneiden sich).':
        'Axis offset 0: this is a spiral bevel pair (the axes intersect).',
    'Zahnkopf des Hohlrads auf %s mm gekürzt (sonst läge er unter dem Grundkreis).':
        'Ring gear addendum shortened to %s mm (it would otherwise lie below the base circle).',
    'Die Planeten sitzen nicht ganz gleichmäßig: gleichmäßig wird es, wenn (Sonne + Hohlrad = %d Zähne) durch die Zahl der Planeten teilbar ist.':
        'The planets are not spaced quite evenly: they are even when (sun + ring gear = %d teeth) is divisible by the number of planets.',
    '%d Zähne': '%d teeth',
    '%s : 1 (Sonne treibt, Hohlrad fest)': '%s : 1 (sun drives, ring gear fixed)',
    'Der Eingriffswinkel ist für diese Zahnhöhe zu groß (die Zähne laufen spitz zu).':
        'The pressure angle is too large for this tooth height (the teeth come to a point).',
    'Zahnstange': 'Rack',
    'Achse des Ritzels über der Wälzlinie': 'Pinion axis above the pitch line',
    'Weg je Umdrehung': 'Travel per revolution',
    'Rad 1': 'Gear 1',
    'Rad 2': 'Gear 2',
    'Schraubenräder berühren sich nur in einem Punkt: für leichte Lasten und Bewegung, nicht für große Kräfte.':
        'Crossed helical gears touch in one point only: for light loads and motion, not for large forces.',
    'Die Verzahnung ließ sich nicht aufbauen (ein Querschnitt ist leer).':
        'The teeth could not be built (a cross-section is empty).',
    'Die Verzahnung ließ sich nicht aufbauen (%s).': 'The teeth could not be built (%s).',
    'Radbreite auf %s mm begrenzt (breiter als die Schnecke dick ist, greift nichts mehr).':
        'Wheel width limited to %s mm (wider than the worm is thick, nothing meshes any more).',
    'Steigungswinkel %s°: selbsthemmend - das Rad kann die Schnecke nicht antreiben.':
        'Lead angle %s°: self-locking - the wheel cannot drive the worm.',
    'Zahnbreite auf %s mm begrenzt (höchstens gut ein Drittel der Kegellänge).':
        'Face width limited to %s mm (at most a good third of the cone distance).',
    'Das Ritzel wird vom Tellerrad nicht ganz erfasst - Versatz oder Zahnbreite kleiner wählen.':
        'The ring gear does not fully reach the pinion - choose a smaller offset or face width.',
    'Bei %d Zähnen ist der Zahnfuß unterschnitten (schwächer) - ab %d Zähnen oder mit größerem Eingriffswinkel nicht mehr.':
        'With %d teeth the tooth root is undercut (weaker) - not from %d teeth upward or with a larger pressure angle.',
    'Sonnenrad': 'Sun gear',
    'Ritzel': 'Pinion',
    'Schnecke': 'Worm',
    'Schneckenrad': 'Worm wheel',
    'Tellerrad': 'Ring gear',
    'Planetenrad': 'Planet gear',
    'Das Ritzel ließ sich nicht aufbauen (das Tellerrad erreicht es nicht).':
        'The pinion could not be built (the ring gear does not reach it).',
    'MXL (2.032 mm)': 'MXL (2.032 mm)',
    'XL (5.08 mm)': 'XL (5.08 mm)',
    'L (9.525 mm)': 'L (9.525 mm)',
    'Zu wenige Zähne für dieses Riemenprofil.': 'Too few teeth for this belt profile.',
    'Bei dieser Toleranz bleibt zwischen den Lücken der Scheibe kein Steg - Toleranz kleiner oder mehr Zähne wählen.':
        'With this tolerance no land remains between the pulley grooves - choose a smaller tolerance or more teeth.',
    'Der Riemen ist für diese Scheiben zu kurz.': 'The belt is too short for these pulleys.',
    'Riemen': 'Belt',
    'Außen-Ø der Scheiben': 'Outside Ø of the pulleys',
    'Zu wenige Zähne für einen runden Riemen.': 'Too few teeth for a round belt.',
    'Dicke': 'Thickness',
    'Ø rund gelegt': 'Ø laid round',
    'Riemen auf %d Zähne verlängert (kürzer passt er nicht um beide Scheiben).':
        'Belt lengthened to %d teeth (any shorter and it does not fit around both pulleys).',
    '%d Zähne, %s mm lang': '%d teeth, %s mm long',
    'Nur %s Zähne der kleinen Scheibe greifen - mindestens 6 sollten es sein (größere Scheibe oder größerer Achsabstand).':
        'Only %s teeth of the small pulley mesh - there should be at least 6 (larger pulley or larger centre distance).',
    'Wirk-Ø': 'Pitch Ø',
    'Zahnriemen': 'Timing belt',
    'Zahnriemenscheibe': 'Timing pulley',
    'Gegenscheibe': 'Mating pulley',
    'Zylinder (rund)': 'Cylinder (round)',
    'Linse (rund, flach)': 'Pan (round, flat)',
    'Senkkopf': 'Countersunk',
    'Ohne Kopf': 'No head',
    'Innensechskant': 'Hex socket',
    'Kreuzschlitz': 'Cross recess',
    'Schlitz': 'Slot',
    'Metrisch (60°)': 'Metric (60°)',
    'Trapez (30°)': 'Trapezoidal (30°)',
    'Diese Steigung ist für die Gewindeform zu klein.': 'This pitch is too small for the thread form.',
    'Die Steigung ist für diesen Durchmesser zu groß (das Gewinde reicht bis zur Mitte).':
        'The pitch is too large for this diameter (the thread reaches the centre).',
    'Die Schlüsselweite ist für dieses Gewinde zu klein.': 'The width across flats is too small for this thread.',
    'Kern-Ø': 'Minor Ø',
    'Linsenköpfe sind nur bis M10 genormt - die Kopfmaße darüber sind hochgerechnet.':
        'Pan heads are standardised only up to M10 - head sizes above that are extrapolated.',
    'Kopf': 'Head',
    'Mutter': 'Nut',
    'Schlüsselweite %s, Höhe %s mm': 'across flats %s, height %s mm',
    '(%d-gängig)': '(%d starts)',
    'Sonnenrad in der Mitte, Planeten ringsum, außen das Hohlrad im Ring. Mit Pfeilverzahnung in einem Stück druckbar - die Räder halten sich gegenseitig.':
        'Sun gear in the middle, planets around it, the ring gear in a ring outside. With herringbone teeth it prints in one piece - the gears hold each other.',
    'Schnecke und genau dazu abgewälztes Schneckenrad: große Untersetzung auf kleinem Raum, die Achsen kreuzen sich im rechten Winkel.':
        'Worm and a worm wheel generated exactly to match: a large reduction in little space, the axes cross at right angles.',
    'Tellerrad mit Bogenzähnen und dazu abgewälztes Ritzel; mit Achsversatz (Hypoid) sitzt das Ritzel neben der Mitte und wird größer und kräftiger.':
        'Ring gear with curved teeth and a pinion generated to match; with an axis offset (hypoid) the pinion sits beside the centre and becomes larger and stronger.',
    'Zwei Schrägzahnräder, deren Achsen sich kreuzen (meist 90°) - für leichte Bewegungen.':
        'Two helical gears whose axes cross (usually 90°) - for light motion.',
    'Zahnstange, auf Wunsch mit passendem Ritzel: macht aus Drehen eine gerade Bewegung.':
        'Rack, optionally with a matching pinion: turns rotation into straight motion.',
    'Zahnriemen nach Normprofil - rund, um zwei Scheiben gelegt oder als offenes Stück. Aus biegsamem Material (TPU) drucken.':
        'Timing belt with a standard profile - round, laid around two pulleys or as an open length. Print from flexible material (TPU).',
    'Zahnriemenscheibe nach Normprofil mit Bordscheiben, Bohrung und Nabe; auf Wunsch mit Gegenscheibe und Riemen.':
        'Timing pulley with a standard profile, flanges, bore and hub; optionally with a mating pulley and belt.',
    'Schraube mit echtem Gewinde: Normgröße wählen oder alle Maße frei einstellen; Kopf und Werkzeugaufnahme nach Wahl.':
        'Screw with a real thread: pick a standard size or set every dimension freely; head and drive of your choice.',
    'Sechskantmutter mit echtem Gewinde - Normgröße oder freie Maße, auf Wunsch mit passender Schraube.':
        'Hex nut with a real thread - standard size or free dimensions, optionally with a matching screw.',
    'So wie es hier liegt, wird es gedruckt - alle Räder in einem Stück, ohne Stützen. Mit Pfeilverzahnung lassen sich die Räder danach nicht mehr auseinandernehmen (und nicht einzeln zusammenstecken).':
        'It is printed just as it lies here - all gears in one piece, no supports. With herringbone teeth the gears cannot be taken apart afterwards (nor assembled one by one).',
    'Das Rad liegt flach. Die Schnecke am besten stehend drucken; bei 20° Eingriffswinkel hängen ihre Flanken über - feine Schichten oder 30° wählen.':
        'The wheel lies flat. Print the worm standing if possible; at a 20° pressure angle its flanks overhang - choose fine layers or 30°.',
    'Das Tellerrad liegt flach mit den Zähnen nach oben, das Ritzel steht auf seiner großen Stirnseite. „Nebeneinander zum Drucken“ legt beide so hin.':
        'The ring gear lies flat with the teeth up, the pinion stands on its large end face. "Side by side for printing" lays both out that way.',
    'Beide Räder flach drucken („Nebeneinander zum Drucken“) und dann mit gekreuzten Achsen im angegebenen Achsabstand lagern.':
        'Print both gears flat ("Side by side for printing") and then mount them with crossed axes at the given centre distance.',
    'So wie es hier liegt, wird es gedruckt: Zahnstange und Ritzel liegen flach, die Zähne stehen senkrecht - ohne Stützen.':
        'It is printed just as it lies here: rack and pinion lie flat, the teeth stand upright - no supports.',
    'Der Riemen wird hochkant gedruckt (die Zähne stehen senkrecht). TPU 95A oder weicher; 100 % Füllung.':
        'The belt is printed on edge (the teeth stand upright). TPU 95A or softer; 100 % infill.',
    'Die Scheibe liegt auf ihrer Bordscheibe; die schrägen Borde drucken ohne Stützen.':
        'The pulley lies on its flange; the sloped flanges print without supports.',
    'Die Schraube steht auf dem Kopf (Gewinde nach oben) und druckt ohne Stützen. Feine Schichten (0.1 bis 0.16 mm) machen das Gewinde sauber; kleine Gewinde unter M5 werden gedruckt schnell schwach.':
        'The screw stands on its head (thread up) and prints without supports. Fine layers (0.1 to 0.16 mm) make the thread clean; small threads below M5 quickly become weak when printed.',
    'Die Mutter liegt flach und druckt ohne Stützen. Feine Schichten (0.1 bis 0.16 mm) machen das Gewinde sauber.':
        'The nut lies flat and prints without supports. Fine layers (0.1 to 0.16 mm) make the thread clean.',
    'So viel Luft bleibt im Eingriff zwischen zwei Zahnflanken. 0.15 mm passt für einen gut eingestellten Drucker; mehr, wenn die Räder klemmen oder in einem Stück gedruckt verkleben.':
        'This much air remains between two tooth flanks in mesh. 0.15 mm suits a well-tuned printer; more if the gears bind or fuse when printed in one piece.',
    'So viel größer als der Riemenzahn wird die Lücke der Scheibe ringsum. 0.15 mm passt für gekaufte Riemen auf gedruckten Scheiben.':
        'The pulley groove becomes this much larger than the belt tooth all round. 0.15 mm suits bought belts on printed pulleys.',
    'So viel Luft bleibt zwischen Schraube und Mutter rundum, auch an den Flanken. 0.15 mm passt für gekaufte Gegenstücke aus Metall; für zwei gedruckte Teile 0.2 bis 0.3 mm.':
        'This much air remains between screw and nut all round, on the flanks too. 0.15 mm suits bought metal counterparts; for two printed parts 0.2 to 0.3 mm.',
    'Planetengetriebe': 'Planetary gear set',
    'Schnecke mit Schneckenrad': 'Worm with worm wheel',
    'Kegelräder (Hypoid)': 'Bevel gears (hypoid)',
    'Schraubenräder': 'Crossed helical gears',
    'Schraube mit Gewinde': 'Screw with thread',
    'Links': 'Left',
    'Gerade': 'Straight',
    'Pfeil': 'Herringbone',
    'Pfeil: zwei gegenläufige Schrägverzahnungen übereinander - läuft ruhig und hält die Räder in ihrer Lage.':
        'Herringbone: two opposed helical toothings stacked - runs smoothly and keeps the gears in position.',
    'Zusammengebaut': 'Assembled',
    'Nebeneinander zum Drucken': 'Side by side for printing',
    'Bohrung': 'Bore',
    'Abflachung der Bohrung (D-Welle)': 'Flat on the bore (D shaft)',
    'Bordhöhe über dem Riemen': 'Flange height above the belt',
    'Borddicke': 'Flange thickness',
    'Die Normgröße setzt alle Maße darunter; jedes lässt sich danach einzeln ändern.':
        'The standard size sets all dimensions below; each can then be changed individually.',
    'Gewinde-Durchmesser': 'Thread diameter',
    'Steigung (Abstand der Gänge)': 'Pitch (distance between threads)',
    'Gangzahl': 'Number of starts',
    'Regelgewinde: die Steigung der Normgröße. Feingewinde: kleinere Steigung. Mehrgängig: schnellerer Vorschub bei gleicher Gangtiefe. Links: zieht sich gegen den Uhrzeigersinn an.':
        'Coarse thread: the pitch of the standard size. Fine thread: smaller pitch. Multi-start: faster feed at the same thread depth. Left: tightens anticlockwise.',
    'Zähne der Sonne': 'Sun teeth',
    'Zähne der Planeten': 'Planet teeth',
    'Anzahl der Planeten': 'Number of planets',
    'Das Hohlrad bekommt Sonne + 2 × Planet Zähne. Gleichmäßig sitzen die Planeten, wenn (Sonne + Hohlrad) durch ihre Anzahl teilbar ist.':
        'The ring gear gets sun + 2 × planet teeth. The planets are evenly spaced when (sun + ring gear) is divisible by their number.',
    'Verzahnung': 'Teeth',
    'Modul (Zahngröße)': 'Module (tooth size)',
    'Eingriffswinkel: 20° ist üblich; 25° macht den Zahnfuß kräftiger und erlaubt weniger Zähne.':
        'Pressure angle: 20° is usual; 25° makes the tooth root stronger and allows fewer teeth.',
    'Breite': 'Width',
    'Außenring': 'Outer ring',
    'Wandstärke um das Hohlrad': 'Wall thickness around the ring gear',
    'Bohrungen': 'Bores',
    'Bohrung der Sonne': 'Sun bore',
    'Abflachung (D-Welle)': 'Flat (D shaft)',
    'Bohrung der Planeten': 'Planet bore',
    'Teile': 'Parts',
    'Teilkreis-Durchmesser': 'Pitch circle diameter',
    'Übersetzung = Zähne des Rads : Gangzahl. Ein kleiner Teilkreis oder mehr Gänge machen den Steigungswinkel größer; unter etwa 6° hemmt das Getriebe selbst.':
        'Ratio = wheel teeth : number of starts. A small pitch circle or more starts make the lead angle larger; below about 6° the gearing is self-locking.',
    'Kehle (das Rad umschließt die Schnecke)': 'Throat (the wheel wraps around the worm)',
    'Bohrung der Schnecke': 'Worm bore',
    'Bohrung des Rads': 'Wheel bore',
    'Zähne des Ritzels': 'Pinion teeth',
    'Zähne des Tellerrads': 'Ring gear teeth',
    'Modul (am Außenrand)': 'Module (at the outer edge)',
    'Zahnbreite': 'Face width',
    'Achsen': 'Axes',
    '0 = Spiralkegelräder (die Achsen schneiden sich). Mit Versatz läuft die Ritzelachse an der Radachse vorbei - das Ritzel wird größer; höchstens knapp die Hälfte des mittleren Radius.':
        '0 = spiral bevel gears (the axes intersect). With an offset the pinion axis passes beside the gear axis - the pinion becomes larger; at most just under half the mean radius.',
    'Spiralwinkel der Zähne': 'Spiral angle of the teeth',
    'Dicke unter den Zähnen': 'Thickness below the teeth',
    'Wellenstumpf: Länge': 'Shaft stub: length',
    'Wellenstumpf: Durchmesser (0 = von selbst)': 'Shaft stub: diameter (0 = automatic)',
    'Räder': 'Gears',
    'Zähne Rad 1': 'Teeth gear 1',
    'Zähne Rad 2': 'Teeth gear 2',
    'Modul (Zahngröße, im Normalschnitt)': 'Module (tooth size, normal section)',
    'Achswinkel': 'Shaft angle',
    'Schrägungswinkel von Rad 1': 'Helix angle of gear 1',
    'Rad 2 bekommt den Rest bis zum Achswinkel (bei 90° und 45° also ebenfalls 45°). Beide Räder haben dieselbe Gangrichtung.':
        'Gear 2 gets the remainder up to the shaft angle (so at 90° and 45° also 45°). Both gears have the same hand.',
    'Bohrung Rad 1': 'Bore gear 1',
    'Bohrung Rad 2': 'Bore gear 2',
    'Gegenstück': 'Counterpart',
    'Rad 2 dazu': 'Add gear 2',
    'Anzahl der Zähne': 'Number of teeth',
    'Höhe unter den Zähnen': 'Height below the teeth',
    'Ritzel dazu': 'Add pinion',
    'Bohrung des Ritzels': 'Pinion bore',
    'Profil': 'Profile',
    'Scheibe': 'Pulley',
    'Riemenbreite': 'Belt width',
    'Der Zahnbereich wird 1 mm breiter als der Riemen.': 'The toothed section becomes 1 mm wider than the belt.',
    'Bordscheiben': 'Flanges',
    'Bohrung und Nabe': 'Bore and hub',
    'Nabe: Durchmesser (0 = keine)': 'Hub: diameter (0 = none)',
    'Nabe: Höhe': 'Hub: height',
    'Gegenscheibe und Riemen dazu': 'Add mating pulley and belt',
    'Zähne der Gegenscheibe': 'Mating pulley teeth',
    'Zähne des Riemens': 'Belt teeth',
    'Bohrung der Gegenscheibe': 'Mating pulley bore',
    'Eine': 'One',
    'Beide': 'Both',
    'Bohrung Scheibe 1': 'Bore pulley 1',
    'Bohrung Scheibe 2': 'Bore pulley 2',
    'Länge (unter dem Kopf; Senkkopf: mit Kopf)': 'Length (under the head; countersunk: with head)',
    'Gewindelänge (0 = ganz)': 'Thread length (0 = full)',
    'Schlüsselweite / Kopfdurchmesser': 'Across flats / head diameter',
    'Kopfhöhe': 'Head height',
    'Werkzeug': 'Drive',
    'Mutter dazu': 'Add nut',
    'Mutter: Schlüsselweite': 'Nut: across flats',
    'Mutter: Höhe': 'Nut: height',
    'Schlüsselweite': 'Across flats',
    'Schraube dazu': 'Add screw',
    'Schraube: Länge': 'Screw: length',
    'Ganzes Getriebe': 'Whole gear set',
    'Nur Sonne': 'Sun only',
    'Nur Planet': 'Planet only',
    'Nur Hohlrad': 'Ring gear only',
    'Schnecke und Rad': 'Worm and wheel',
    'Nur Schnecke': 'Worm only',
    'Nur Rad': 'Wheel only',
    'Nur Ritzel': 'Pinion only',
    'Nur Tellerrad': 'Ring gear only',
    'Zähne Scheibe 1': 'Teeth pulley 1',
    'Zähne Scheibe 2': 'Teeth pulley 2',
    'Länge = Zähne × Teilung. Für „Um zwei Scheiben“ ergibt sich der Achsabstand aus der Riemenlänge; er steht unter der Vorschau.':
        'Length = teeth × pitch. For "Around two pulleys" the centre distance follows from the belt length; it is shown below the preview.',
    'Beide Scheiben dazu': 'Add both pulleys',
    'Es ist kein Teil gewählt.': 'No part is selected.',
    'Feinheit auf „%s“ gesenkt (sonst über %d Dreiecke).': 'Detail lowered to "%s" (otherwise over %d triangles).',
    'Das Teil „%s“ ließ sich mit diesen Maßen nicht aufbauen.': 'The part "%s" could not be built with these dimensions.',
    'Um zwei Scheiben': 'Around two pulleys',
    'Offenes Stück': 'Open length',
    'Maße einstellen - das Teil baut sich sofort neu': 'Set the dimensions - the part rebuilds immediately',
    'Toleranz': 'Tolerance',
    'Entwurf rechnet schnell und reicht zum Einstellen; Fein und Sehr fein machen Rundungen glatter und brauchen länger.':
        'Draft computes quickly and is enough for adjusting; Fine and Very fine make curves smoother and take longer.',
    'Mehrere Teile liegen als EIN Objekt im Entwurf; „Objekte separieren“ macht einzelne Objekte daraus.':
        'Several parts lie in the design as ONE object; "Separate objects" turns them into individual objects.',
    'Generator: zuerst ein Teil aus den Ordnern „Zahnräder“, „Zahnriemen“ oder „Schrauben“ wählen (Reiter „Generator“)':
        'Generator: first select a part from the folders "Gears", "Timing belts" or "Screws" (tab "Generator")',
    'Generator: Änderungen verworfen': 'Generator: changes discarded',
    'Von der Seite': 'From the side',
    ' · %d Teile': ' · %d parts',
    'Farbe des Teils': 'Colour of the part',
    'Das Teil ließ sich nicht aufbauen (%s).': 'The part could not be built (%s).',
    'Generator bearbeiten …': 'Edit generator …',
    'Maße, Zähnezahlen, Toleranz und Gegenstück dieses Teils ändern':
        'Change dimensions, tooth counts, tolerance and counterpart of this part',
})

# 0.93.0 Export nur der Auswahl
EN2.update({
    'Die Auswahl enthält keinen sichtbaren Körper – nichts exportiert': 'The selection contains no visible solid – nothing exported',
    'Nur die Auswahl exportiert (%d von %d Objekten): %s (%d Dreiecke)': 'Only the selection exported (%d of %d objects): %s (%d triangles)',
})

# 0.94.0 Federn (hc/springcalc.py), Kachelbilder aus dem Zwischenspeicher
EN2.update({
    'Federn': 'Springs',
    'Druckfeder': 'Compression spring',
    'Kegelfeder': 'Conical spring',
    'Zugfeder': 'Extension spring',
    'Schenkelfeder': 'Torsion spring',
    'Spiralfeder': 'Spiral spring',
    'Blattfeder': 'Leaf spring',
    'Wellenfeder': 'Wave spring',
    'Mäanderfeder': 'Meander spring',
    'Planarfeder': 'Planar spring',
    'Eigener Wert': 'Own value',
    'Vorschaubild: %s': 'Preview image: %s',
    'der gestreckten Lage': 'it is straight',
    'dem Block': 'solid height',
    'dem Anliegen der Windungen': 'the coils touch',
    'Die Feder ließ sich mit diesen Maßen nicht aufbauen.':
        'The spring could not be built with these dimensions.',
    'Der Draht ist für diesen Durchmesser zu breit - innen bleibt kein Loch.':
        'The wire is too wide for this diameter - no hole remains inside.',
    'Steigung / Luft dazwischen': 'Pitch / gap between coils',
    'Federrate (Richtwert)': 'Spring rate (guide value)',
    'Federweg bis Block': 'Travel to solid height',
    'Unter 0.4 mm Luft verkleben die Windungen beim Drucken leicht.':
        'With less than 0.4 mm gap the coils easily fuse during printing.',
    'Schlanke Feder: sie knickt beim Zusammendrücken seitlich aus - auf einem Dorn oder in einer Hülse führen.':
        'Slender spring: it buckles sideways when compressed - guide it on a pin or in a sleeve.',
    'Länge über alles / Körper': 'Overall length / body',
    'Ø innen / außen': 'Ø inside / outside',
    'Körperlänge / Windungen': 'Body length / coils',
    'Die Spirale ist zu kurz - mehr Windungen wählen.':
        'The spiral is too short - choose more turns.',
    'Die Windungen berühren sich - mehr Luft zwischen den Windungen wählen.':
        'The turns touch - choose a larger gap between the turns.',
    'Die Nabe ist für diese Bohrung zu klein (mindestens 1 mm Wand).':
        'The hub is too small for this bore (at least 1 mm wall).',
    'Freie Bandlänge': 'Free strip length',
    'Aufziehen, bis die Windungen anliegen': 'Winding up until the turns touch',
    'Die Feder ist für diese Stege zu schmal - breiter wählen oder Stege enger setzen.':
        'The spring is too narrow for these bars - make it wider or set the bars closer.',
    'Die Stege berühren sich - mehr Luft zwischen den Stegen wählen.':
        'The bars touch - choose a larger gap between the bars.',
    'Federrate (Richtwert, in Längsrichtung)': 'Spring rate (guide value, lengthwise)',
    'Druck: Stege berühren sich nach etwa': 'Compression: bars touch after about',
    'Unter 0.4 mm Luft verkleben die Stege beim Drucken leicht.':
        'With less than 0.4 mm gap the bars easily fuse during printing.',
    'Zwischen Nabe und Ring ist kein Platz für die Arme - Ring schmaler, Nabe kleiner oder außen größer wählen.':
        'There is no room for the arms between hub and ring - choose a narrower ring, a smaller hub or a larger outside diameter.',
    'Die Arme berühren sich - weniger Arme, kleinerer Umschlingungswinkel oder schmalere Arme.':
        'The arms touch - fewer arms, a smaller wrap angle or narrower arms.',
    'Luft zwischen den Armen': 'Gap between the arms',
    'Federrate (Richtwert, senkrecht zur Scheibe)':
        'Spring rate (guide value, perpendicular to the disc)',
    'Unter 0.4 mm Luft verkleben die Arme beim Drucken leicht.':
        'With less than 0.4 mm gap the arms easily fuse during printing.',
    'Der Ring ist für diesen Durchmesser zu breit - innen bleibt kein Loch.':
        'The ring is too wide for this diameter - no hole remains inside.',
    'Die Wellenhöhe muss größer sein als die Dicke (mindestens Dicke + 0.3 mm).':
        'The wave height must be larger than the thickness (at least thickness + 0.3 mm).',
    'Höhe entspannt': 'Free height',
    'Federweg bis flach': 'Travel until flat',
    'Die Festigkeit des Werkstoffs ist vor %s erreicht - die Feder verformt sich dann bleibend.':
        'The strength of the material is reached before %s - the spring then deforms permanently.',
    'Die Windungen berühren sich. Länge mindestens %s mm - oder weniger Windungen, dünnerer Draht.':
        'The coils touch. Length at least %s mm - or fewer coils, thinner wire.',
    'Außen-Ø unten / oben': 'Outside Ø bottom / top',
    'Belastbar bis etwa': 'Usable up to about',
    'Dorn höchstens': 'Pin at most',
    'etwa %s°': 'about %s°',
    'Die Wölbung ist zu hoch - höchstens die halbe Länge.':
        'The camber is too high - at most half the length.',
    'Das Blatt ist für diese Wölbung zu dick.': 'The leaf is too thick for this camber.',
    'Federrate (Richtwert, Last in der Mitte)': 'Spring rate (guide value, load in the middle)',
    'Federrate (Richtwert, Last am Ende)': 'Spring rate (guide value, load at the end)',
    'Für die Löcher ist der Ring zu schmal (mindestens Loch + 2 mm) - weggelassen.':
        'The ring is too narrow for the holes (at least hole + 2 mm) - omitted.',
    'Aus diesem Werkstoff federt sie nur ein kurzes Stück elastisch. Für den ganzen Weg ein weiches Material (TPU) wählen oder dünner bauen.':
        'In this material it springs elastically only for a short distance. For the full travel choose a soft material (TPU) or make it thinner.',
    'Die Wellen steigen nur mit %s° - unter 40° hängen ihre Unterseiten beim Drucken durch: mit Stützen drucken oder höhere / mehr Wellen wählen.':
        'The waves rise at only %s° - below 40° their undersides sag during printing: print with supports or choose higher / more waves.',
    'Die Öse ist größer als die Feder. Höchstens %s mm Innendurchmesser.':
        'The eye is larger than the spring. At most %s mm inside diameter.',
    'Federweg bis gestreckt': 'Travel until straight',
    'Für das Loch ist die Feder zu schmal (Breite mindestens Loch + 2 mm) - weggelassen.':
        'The spring is too narrow for the hole (width at least hole + 2 mm) - omitted.',
    'Schraubendruckfeder: drückt zurück, wenn man sie zusammenschiebt. Flache Endringe geben oben und unten eine gerade Auflage.':
        'Helical compression spring: pushes back when you press it together. Flat end rings give a straight seat at top and bottom.',
    'Kegelige Druckfeder: unten weit, oben eng - steht sicher und wird beim Zusammendrücken sehr flach, wenn die Windungen ineinander passen.':
        'Conical compression spring: wide at the bottom, narrow at the top - stands firmly and becomes very flat when compressed if the coils fit inside each other.',
    'Zugfeder mit Ösen oder Haken an beiden Enden: zieht zurück, wenn man sie auseinanderzieht.':
        'Extension spring with eyes or hooks at both ends: pulls back when you pull it apart.',
    'Schenkelfeder (Drehfeder): die beiden Schenkel federn gegeneinander, wie bei einer Wäscheklammer. Sie sitzt auf einem Dorn.':
        'Torsion spring: the two legs spring against each other, as in a clothes peg. It sits on a pin.',
    'Flache Spiralfeder wie in einer Uhr: die Nabe dreht sich gegen das äußere Ende. Im 3D-Druck die zuverlässigste Feder - sie liegt flach, die Schichten laufen längs des Bands.':
        'Flat spiral spring as in a clock: the hub turns against the outer end. The most reliable spring in 3D printing - it lies flat, the layers run along the strip.',
    'Blattfeder: gewölbt mit Augen an beiden Enden (Last in der Mitte) oder gerade mit Befestigungsblock (Last am freien Ende). Bei der gewölbten muss ein Auge wandern können (Langloch oder Schwinge) - sind beide fest, ist sie um ein Vielfaches härter.':
        'Leaf spring: cambered with eyes at both ends (load in the middle) or straight with a mounting block (load at the free end). With the cambered one, one eye must be able to move (slot or shackle) - if both are fixed, it is many times stiffer.',
    'Wellenfeder: gewellte Ringe übereinander, an den Scheiteln verbunden. Braucht bei gleicher Kraft viel weniger Höhe als eine Schraubenfeder.':
        'Wave spring: wavy rings on top of each other, joined at the crests. Needs much less height than a coil spring for the same force.',
    'Flache Zickzack-Feder für Zug und Druck: liegt flach auf der Platte und lässt sich gut in andere Teile einbauen.':
        'Flat zigzag spring for tension and compression: lies flat on the bed and is easy to build into other parts.',
    'Scheibe mit Spiralarmen (Membranfeder): die Nabe federt senkrecht zur Scheibe und bleibt dabei genau in der Mitte.':
        'Disc with spiral arms (diaphragm spring): the hub springs perpendicular to the disc and stays exactly centred.',
    'Stehend drucken, auf dem Endring. Die Windungen hängen frei über: mit Stützen drucken. Rechteckiger Draht wird gleichmäßiger als runder. PETG oder Nylon; PLA bricht und setzt sich schnell.':
        'Print upright, on the end ring. The coils overhang freely: print with supports. Rectangular wire prints more evenly than round wire. PETG or nylon; PLA breaks and takes a set quickly.',
    'Stehend drucken, mit der weiten Seite nach unten. Die Windungen hängen frei über: mit Stützen drucken. PETG oder Nylon.':
        'Print upright, wide side down. The coils overhang freely: print with supports. PETG or nylon.',
    'Liegend mit Stützen drucken - so laufen die Schichten durch die Ösen und sie reißen nicht ab. PETG oder Nylon.':
        'Print lying down with supports - then the layers run through the eyes and they do not tear off. PETG or nylon.',
    'Stehend mit Stützen oder liegend drucken. Die Schenkel so belasten, dass sich die Feder zuzieht (enger wird).':
        'Print upright with supports or lying down. Load the legs so that the spring winds up (gets tighter).',
    'So wie sie hier liegt, wird sie gedruckt - ohne Stützen. Wände statt Füllung wählen (so viele Umrisslinien, dass das Band massiv wird). PETG; für viel Drehwinkel ein dünnes, langes Band.':
        'It is printed just as it lies here - without supports. Choose walls instead of infill (enough perimeters to make the strip solid). PETG; for a large angle of rotation use a thin, long strip.',
    'So wie sie hier liegt, wird sie gedruckt: auf der Seite, ohne Stützen. Dann laufen die Schichten längs durch das Blatt und es bricht nicht zwischen den Lagen.':
        'It is printed just as it lies here: on its side, without supports. Then the layers run lengthwise through the leaf and it does not break between layers.',
    'So wie sie hier liegt, wird sie gedruckt. Mit Endringen liegt sie flach auf. Die Wellen müssen steil genug sein (ab etwa 40°), sonst hängen sie durch. PETG oder TPU.':
        'It is printed just as it lies here. With end rings it lies flat. The waves must be steep enough (from about 40°), otherwise they sag. PETG or TPU.',
    'So wie sie hier liegt, wird sie gedruckt - ohne Stützen. Wände statt Füllung wählen, damit die Stege massiv werden.':
        'It is printed just as it lies here - without supports. Choose walls instead of infill so that the bars become solid.',
    'So wie sie hier liegt, wird sie gedruckt - ohne Stützen, 100 % Füllung. Dünne Scheiben federn weit; der Ring wird festgeschraubt, die Nabe bewegt sich.':
        'It is printed just as it lies here - without supports, 100 % infill. Thin discs spring far; the ring is screwed down, the hub moves.',
    'Werkstoff': 'Material',
    'Steifigkeit (E-Modul)': "Stiffness (Young's modulus)",
    'Nur für die Kennwerte unter der Vorschau (Federrate, belastbarer Weg) - die Form ändert sich nicht. Richtwerte für massives Material; gedruckte Federn sind weicher und geben unter Dauerlast nach.':
        'Only for the figures below the preview (spring rate, usable travel) - the shape does not change. Guide values for solid material; printed springs are softer and yield under continuous load.',
    'Draht': 'Wire',
    'Drahtbreite (quer)': 'Wire width (across)',
    'Drahthöhe (in Achsrichtung)': 'Wire height (along the axis)',
    'Drahtdurchmesser': 'Wire diameter',
    'Rechteckiger Draht druckt gleichmäßiger und liegt flach auf. Breiter macht die Feder viel härter, mehr Windungen oder ein größerer Durchmesser machen sie weicher.':
        'Rectangular wire prints more evenly and lies flat. Wider makes the spring much stiffer, more coils or a larger diameter make it softer.',
    'Enden': 'Ends',
    'Mit Endringen steht die Feder gerade und druckt sicher an. Die Länge zählt von Auflage zu Auflage.':
        'With end rings the spring stands straight and sticks to the bed reliably. The length counts from seat to seat.',
    'Rechteckig': 'Rectangular',
    'Flache Endringe': 'Flat end rings',
    'Band': 'Strip',
    'Banddicke': 'Strip thickness',
    'Bandbreite (Höhe der Feder)': 'Strip width (spring height)',
    'Luft zwischen Windungen': 'Gap between coils',
    'Dünn und lang (viele Windungen) gibt viel Drehwinkel; die Dicke macht die Feder am stärksten härter. Die Luft bestimmt, wie weit sie sich aufziehen lässt.':
        'Thin and long (many turns) gives a large angle of rotation; the thickness stiffens the spring the most. The gap determines how far it can be wound up.',
    'Nabe': 'Hub',
    'Durchmesser der Nabe': 'Hub diameter',
    'Äußeres Ende': 'Outer end',
    'Loch im Auge': 'Hole in the eye',
    'Wickelrichtung': 'Winding direction',
    'Wölbung (Pfeilhöhe)': 'Camber (rise)',
    'Länge: von Auge zu Auge bzw. das freie Stück vor dem Block. Die Dicke geht mit der dritten Potenz ein: doppelt so dick ist achtmal so hart. Die Länge ebenso: doppelt so lang ist achtmal so weich.':
        'Length: from eye to eye, or the free part in front of the block. The thickness enters with the third power: twice as thick is eight times as stiff. So does the length: twice as long is eight times as soft.',
    'Augen': 'Eyes',
    'Loch in den Augen': 'Hole in the eyes',
    'Loch in der Mitte': 'Hole in the middle',
    '0 = ohne Augen bzw. ohne Loch in der Mitte.':
        '0 = without eyes, or without a hole in the middle.',
    'Befestigungsblock': 'Mounting block',
    'Länge des Blocks': 'Block length',
    'Dicke des Blocks': 'Block thickness',
    'Anzahl der Löcher': 'Number of holes',
    'Durchmesser der Löcher': 'Hole diameter',
    'Ring': 'Ring',
    'Mittlerer Durchmesser': 'Mean diameter',
    'Breite des Rings (quer)': 'Ring width (across)',
    'Wellen': 'Waves',
    'Wellen je Umfang': 'Waves per turn',
    'Höhe einer Lage': 'Height of one layer',
    'Anzahl der Lagen': 'Number of layers',
    'Mehr Wellen machen die Feder viel härter (vierte Potenz), mehr Lagen weicher und geben mehr Federweg. Jede zweite Lage ist um eine halbe Welle versetzt.':
        'More waves make the spring much stiffer (fourth power), more layers make it softer and give more travel. Every second layer is offset by half a wave.',
    'Flache Endringe oben und unten': 'Flat end rings at top and bottom',
    'Stege': 'Bars',
    'Anzahl der Stege': 'Number of bars',
    'Breite der Feder': 'Spring width',
    'Stegdicke': 'Bar thickness',
    'Luft zwischen den Stegen': 'Gap between the bars',
    'Höhe (Druckhöhe)': 'Height (print height)',
    'Breiter oder mehr Stege: weicher. Dickere Stege: viel härter. Die Luft ist zugleich der Federweg auf Druck.':
        'Wider or more bars: softer. Thicker bars: much stiffer. The gap is also the travel in compression.',
    'Außendurchmesser': 'Outside diameter',
    'Breite des Außenrings': 'Width of the outer ring',
    'Arme': 'Arms',
    'Anzahl der Arme': 'Number of arms',
    'Breite der Arme': 'Arm width',
    'Umschlingungswinkel': 'Wrap angle',
    'Lange Arme (großer Winkel) und eine dünne Scheibe federn weich und weit. Drei Arme halten die Nabe am besten in der Mitte.':
        'Long arms (large angle) and a thin disc spring softly and far. Three arms keep the hub centred best.',
    'Befestigung': 'Mounting',
    'Löcher im Außenring': 'Holes in the outer ring',
    'Gangrichtung': 'Coil direction',
    'Innendurchmesser der Öse': 'Inside diameter of the eye',
    'Federnde Windungen': 'Active coils',
    'Gekaufte Zugfedern liegen Windung an Windung. Gedruckt würden sie verschmelzen - deshalb bleibt etwas Luft (ab 0.4 mm sicher).':
        'Bought extension springs lie coil against coil. Printed, they would fuse - so a small gap remains (0.4 mm or more is safe).',
    'Volle Windungen': 'Full coils',
    'Winkel der Schenkel': 'Angle of the legs',
    'Winkel zwischen den beiden Schenkeln: 180° = sie zeigen in entgegengesetzte Richtungen, 0° = in dieselbe.':
        'Angle between the two legs: 180° = they point in opposite directions, 0° = in the same direction.',
    'Schenkel': 'Legs',
    'Länge Schenkel 1 (unten)': 'Length of leg 1 (bottom)',
    'Länge Schenkel 2 (oben)': 'Length of leg 2 (top)',
    'Auge': 'Eye',
    'Haken': 'Hook',
    'Glatt': 'Plain',
    'Gewölbt': 'Cambered',
    'Gerade mit Block': 'Straight with block',
    'Laschen mit Loch': 'Tabs with hole',
    'Länge (entspannt)': 'Length (relaxed)',
    'Durchmesser unten': 'Diameter at the bottom',
    'Durchmesser oben': 'Diameter at the top',
    'Die Durchmesser zählen von Drahtmitte zu Drahtmitte. Wächst der Durchmesser je Windung um mehr als die Drahtbreite, passen die Windungen ineinander und die Feder lässt sich fast flach drücken.':
        'The diameters count from wire centre to wire centre. If the diameter grows by more than the wire width per coil, the coils fit inside each other and the spring can be pressed almost flat.',
    'Ösen': 'Eyes',
    'Nur Endringe': 'End rings only',
    'Generator: zuerst ein Teil aus den Ordnern „Zahnräder“, „Zahnriemen“, „Federn“ oder „Schrauben“ wählen (Reiter „Generator“)':
        'Generator: first select a part from the folders "Gears", "Timing belts", "Springs" or "Screws" (tab "Generator")',
})

# 0.96.0 Vasen (hc/vasecalc.py, hc/vasemode.py)
EN2.update({
    'Vasen': 'Vases',
    'Vase': 'Vase',
    'Klassische Vase': 'Classic vase',
    'Flaschenvase': 'Bottle vase',
    'Kugelvase': 'Ball vase',
    'Tulpenvase': 'Tulip vase',
    'Trompetenvase': 'Trumpet vase',
    'Zylindervase': 'Cylinder vase',
    'Kegelvase': 'Cone vase',
    'Sanduhrvase': 'Hourglass vase',
    'Tropfenvase': 'Teardrop vase',
    'Klassisch': 'Classic',
    'Flasche': 'Bottle',
    'Amphore': 'Amphora',
    'Tulpe': 'Tulip',
    'Trompete': 'Trumpet',
    'Sanduhr': 'Hourglass',
    'Tropfen': 'Teardrop',
    'Urne': 'Urn',
    'Schale': 'Bowl',
    'Blume': 'Flower',
    'Sonne': 'Sun',
    'Raute': 'Diamond',
    'Mond': 'Moon',
    'Spirale': 'Spiral',
    'Ausblenden': 'Fade out',
    'Überblenden': 'Cross-fade',
    'Kacheln': 'Tile',
    'Das Bild ist zu klein.': 'The image is too small.',
    'Der Boden ist dicker, als die Vase hoch ist.': 'The bottom is thicker than the vase is high.',
    'Die Vase ist an einer Stelle zu eng (unter 4 mm Durchmesser).':
        'The vase is too narrow at one point (less than 4 mm diameter).',
    'Die Verzierung ist für diese enge Stelle zu tief.':
        'The decoration is too deep for this narrow point.',
    'Die Vase ließ sich mit diesen Maßen nicht aufbauen.':
        'The vase could not be built with these dimensions.',
    'Größter Durchmesser': 'Largest diameter',
    'Massiv: im Slicer den Vasenmodus (Spiralisieren) einschalten - er druckt nur die Außenhaut in einem Zug.':
        'Solid: switch on vase mode (spiralize) in the slicer - it prints only the outer skin in one continuous pass.',
    'Größter Überhang': 'Largest overhang',
    'Schmaler Fuß: die Vase kippt leicht.': 'Narrow foot: the vase tips over easily.',
    'Innen bleibt kein Platz: Wand dünner wählen oder den Hals weiter machen.':
        'No room remains inside: choose a thinner wall or widen the neck.',
    'Das Loch im Boden ist für den Fuß zu groß - weggelassen.':
        'The hole in the bottom is too large for the foot - omitted.',
    'Öffnung innen': 'Opening inside',
    'Inhalt bis zum Rand': 'Capacity to the rim',
    'Material (Wand voll gedruckt)': 'Material (wall printed solid)',
    'Volumen (massiv)': 'Volume (solid)',
    'Die Wand neigt sich bis %s° nach außen - über etwa 50° hängt sie beim Drucken durch.':
        'The wall leans outwards by up to %s° - beyond about 50° it sags during printing.',
    'Das Bild ließ sich nicht lesen (%s).': 'The image could not be read (%s).',
    'Das Muster ist feiner als 1.6 mm - so feine Rippen verlaufen beim Drucken. Weniger Wiederholungen wählen.':
        'The pattern is finer than 1.6 mm - ribs this fine blur during printing. Choose fewer repeats.',
    '%s cm³, etwa %s g PLA': '%s cm³, about %s g PLA',
    'Noch kein Bild gewählt - „Bild wählen …“.': 'No image chosen yet - "Choose image …".',
    'Bild bearbeiten': 'Edit image',
    'Hell wird hoch, dunkel bleibt tief - die Vorschau zeigt die abgewickelte Wand':
        'Bright becomes high, dark stays low - the preview shows the unrolled wall',
    'Anderes Bild wählen …': 'Choose another image …',
    'Eine andere Bilddatei laden; die Bearbeitung bleibt':
        'Load another image file; the editing is kept',
    'Die Vorschau zeigt die Wand einmal rundum, flach ausgebreitet, die Bildmitte in der Mitte. Der linke und der rechte Rand stoßen auf der Vase hinten aneinander - „Naht zeigen“ legt diese Stelle in die Mitte.':
        'The preview shows the wall once around, laid out flat, with the image centre in the middle. The left and right edges meet at the back of the vase - "Show seam" puts that spot in the middle.',
    'Wand rundum %s mm × Höhe %s mm': 'Wall around %s mm × height %s mm',
    'Bild für die Vase wählen': 'Choose image for the vase',
    'Bild': 'Image',
    'Als Relief': 'As relief',
    'Vorschau als beleuchtetes Relief statt als Helligkeit':
        'Preview as a lit relief instead of brightness',
    'Naht zeigen': 'Show seam',
    'Die Stelle, an der Ende und Anfang aneinanderstoßen, in die Mitte legen':
        'Put the spot where end and beginning meet in the middle',
    'Relief von %s bis %s mm': 'Relief from %s to %s mm',
    'Bild %d × %d Punkte; rundum %d-mal, %d Reihe(n): je Feld %s × %s mm':
        'Image %d × %d pixels; %d times around, %d row(s): %s × %s mm per field',
    'Spiegeln braucht rundum eine gerade Zahl - es sind %d Felder.':
        'Mirroring needs an even number around - there are %d fields.',
    'Bilder': 'Images',
    'Alle Dateien': 'All files',
    'Vase aus einer Grundform (Fuß, Bauch, Hals, Öffnung), mit rundem, eckigem oder gewelltem Querschnitt. Die Außenwand trägt auf Wunsch ein Muster, ein Bild als Relief (hell = hoch) oder einzelne Ornamente.':
        'Vase from a basic shape (foot, belly, neck, opening), with a round, polygonal or wavy cross-section. On request the outer wall carries a pattern, an image as relief (bright = high) or individual ornaments.',
    'Stehend drucken, ohne Stützen. „Hohl“ druckt wie jedes Teil (Wand ab 1.2 mm wird dicht). „Massiv“ ist für den Vasenmodus des Slicers (Spiralisieren): eine einzige Bahn, sehr schnell und ohne Naht - dann den Boden im Slicer einstellen. Ein Relief bis etwa 1.5 mm druckt sauber; „Druckbar halten“ schrägt seine Unterseiten an.':
        'Print upright, without supports. "Hollow" prints like any part (a wall of 1.2 mm or more becomes watertight). "Solid" is for the slicer\'s vase mode (spiralize): a single pass, very fast and without a seam - then set the bottom in the slicer. A relief of up to about 1.5 mm prints cleanly; "Keep printable" bevels its undersides.',
    'Stelle rundum (0 = vorn)': 'Position around (0 = front)',
    'Höhe an der Vase': 'Height on the vase',
    'Größe': 'Size',
    'Drehung': 'Rotation',
    'Höhe (unter 0 = vertieft)': 'Height (below 0 = sunk)',
    'Anzahl rundum (Kranz)': 'Count around (wreath)',
    'Zuschnitt': 'Crop',
    'Spiegeln (links und rechts tauschen)': 'Mirror (swap left and right)',
    'Links abschneiden': 'Cut off left',
    'Rechts abschneiden': 'Cut off right',
    'Oben abschneiden': 'Cut off top',
    'Unten abschneiden': 'Cut off bottom',
    'Helligkeit': 'Brightness',
    'Kontrast von selbst ausnutzen': 'Use full contrast automatically',
    'Kontrast': 'Contrast',
    'Mitteltöne': 'Midtones',
    'Hell und dunkel tauschen': 'Swap bright and dark',
    'Hell wird hoch, dunkel bleibt tief. Ein flaues Bild nutzt nur einen Teil der Reliefhöhe - mehr Kontrast gibt mehr Tiefe.':
        'Bright becomes high, dark stays low. A flat image uses only part of the relief height - more contrast gives more depth.',
    'Glätten und Stufen': 'Smoothing and steps',
    'Glätten': 'Smooth',
    'Stufen (0 = stufenlos)': 'Steps (0 = continuous)',
    'Glätten nimmt das Rauschen aus Fotos - sonst wird die Wand rau. Stufen machen aus dem Bild wenige klare Ebenen.':
        'Smoothing takes the noise out of photos - otherwise the wall becomes rough. Steps turn the image into a few clear levels.',
    'Rundum': 'Around',
    'Ausblenden: ein Bild, das an den Rändern in die glatte Wand übergeht (für Fotos). Überblenden: Ende und Anfang gehen ineinander über. Spiegeln: jedes zweite Bild steht spiegelverkehrt - schließt immer. Kacheln: für Muster, die von sich aus aneinander passen.':
        'Fade out: one image that blends into the smooth wall at its edges (for photos). Cross-fade: end and beginning blend into each other. Mirror: every second image is mirrored - always closes. Tile: for patterns that fit together by themselves.',
    'Wiederholungen rundum': 'Repeats around',
    'Reihen (0 = von selbst)': 'Rows (0 = automatic)',
    'Bildbreite im Feld': 'Image width in the field',
    'Seitenverhältnis halten': 'Keep aspect ratio',
    'Rand ausblenden': 'Fade the edge',
    'Breite der Überblendung': 'Width of the cross-fade',
    'Drehung um die Vase': 'Rotation around the vase',
    'Ornament %d': 'Ornament %d',
    'Druckbar halten': 'Keep printable',
    'Überhang der Verzierung begrenzen': 'Limit the overhang of the decoration',
    'Nach oben darf die Wand je Schicht nur begrenzt nach außen wachsen, sonst hängt sie durch. Die Unterseiten von Relief und Ornamenten werden dafür angeschrägt. 45° druckt fast jeder Drucker.':
        'Going up, the wall may only grow outwards by a limited amount per layer, otherwise it sags. The undersides of relief and ornaments are bevelled for this. Almost any printer prints 45°.',
    'Grundform': 'Basic shape',
    'Die Grundform setzt die Maße darunter; jedes lässt sich danach einzeln ändern.':
        'The basic shape sets the dimensions below; each can then be changed individually.',
    'Durchmesser Fuß': 'Foot diameter',
    'Durchmesser Bauch': 'Belly diameter',
    'Bauch sitzt bei': 'Belly sits at',
    'Durchmesser Hals': 'Neck diameter',
    'Hals sitzt bei': 'Neck sits at',
    'Durchmesser Öffnung': 'Opening diameter',
    'Rundung der Kurve': 'Roundness of the curve',
    '0 % = straff: die Kurve geht nie über die eingestellten Durchmesser hinaus. 100 % = weich und bauchig; der Bauch wird dann etwas weiter als eingestellt (der größte Durchmesser steht unter der Vorschau).':
        '0 % = taut: the curve never exceeds the diameters set. 100 % = soft and bulbous; the belly then becomes slightly wider than set (the largest diameter is shown below the preview).',
    'Querschnitt': 'Cross-section',
    'Anzahl der Ecken': 'Number of corners',
    'Ecken abrunden': 'Round the corners',
    'Anzahl der Blätter': 'Number of petals',
    'Tiefe der Wellen': 'Depth of the waves',
    'Schmale Seite': 'Narrow side',
    'Verdrehung über die Höhe': 'Twist over the height',
    'Wand': 'Wall',
    'Bodendicke': 'Bottom thickness',
    'Loch im Boden (0 = keins)': 'Hole in the bottom (0 = none)',
    'Verzierung der Außenwand': 'Decoration of the outer wall',
    'In der Höhe strecken': 'Stretch in height',
    'Schrägung (Spirale)': 'Slant (spiral)',
    'Reliefhöhe': 'Relief height',
    'Erhaben steht aus der Wand heraus. Vertieft liegt in der Wand: das Höchste ist bündig mit der Oberfläche, nichts steht über. Die Wand wird dafür um die Reliefhöhe dicker, innen bleibt sie glatt.':
        'Raised stands out of the wall. Sunk lies in the wall: the highest part is flush with the surface, nothing protrudes. The wall becomes thicker by the relief height for this; inside it stays smooth.',
    'Hoch und tief tauschen': 'Swap high and low',
    'Bereich von': 'Area from',
    'Bereich bis': 'Area to',
    'Weicher Übergang': 'Soft transition',
    'Ornamente': 'Ornaments',
    'Anzahl der Ornamente': 'Number of ornaments',
    'Einzelne Zeichen an frei gewählter Stelle; mit „Anzahl rundum“ wird daraus ein Kranz. Sie ersetzen an ihrer Stelle das Muster.':
        'Individual symbols at a freely chosen spot; "Count around" turns them into a wreath. They replace the pattern at their spot.',
    'Bild wählen …': 'Choose image …',
    'Bild bearbeiten …': 'Edit image …',
    'Vieleck': 'Polygon',
    'Blüte': 'Blossom',
    'Oval': 'Oval',
    'Hohl': 'Hollow',
    'Massiv (Vasenmodus)': 'Solid (vase mode)',
    'Lippe rund': 'Rounded lip',
    'Lippe flach': 'Flat lip',
    'Erhaben': 'Raised',
    'Vertieft': 'Sunk',
    'Noch kein Bild gewählt. Je heller eine Stelle im Bild, desto höher wird sie auf der Wand.':
        'No image chosen yet. The brighter a spot in the image, the higher it becomes on the wall.',
    'Bild: %s': 'Image: %s',
    'Generator: zuerst ein Teil aus den Ordnern „Zahnräder“, „Zahnriemen“, „Federn“, „Vasen“ oder „Schrauben“ wählen (Reiter „Generator“)':
        'Generator: first select a part from the folders "Gears", "Timing belts", "Springs", "Vases" or "Screws" (tab "Generator")',
    'Naturstein': 'Natural stone', 'Holz': 'Wood', 'Rinde': 'Bark',
})

# 0.97.0 Lochformen
EN2.update({
    'Schlitzlänge': 'Slot length', 'Loch drehen': 'Rotate hole',
    'Rund: Durchmesser. Sechskant und Quadrat: Schlüsselweite (von Fläche zu Fläche). Dreieck: Kantenlänge. Schlitz: Breite. Eine eckige Form oder ein Schlitz hält das Teil gegen Verdrehen.':
        'Round: diameter. Hexagon and square: width across flats. Triangle: edge length. Slot: width. An angular shape or a slot keeps the part from turning.',
})

# ---------------------------------------------------------------- 0.98.0: Projektordner, Verlauf mitspeichern, Muster aus aller Welt
EN2.update({
    'Projekt „%s“ gelöscht - sein Ordner bleibt, weil noch andere Dateien darin liegen': 'Project "%s" deleted - its folder stays because other files are still in it',
    # Vase: Musterauswahl
    'Anderes Muster wählen': 'Choose another pattern', 'Muster wählen': 'Choose pattern', 'Treffer in allen Ordnern': 'Matches in all folders',
    'Ordner': 'Folders', '%d Muster': '%d patterns', 'Alle Ordner': 'All folders', 'Zurück zur Liste der Ordner': 'Back to the list of folders',
    'Grundmuster': 'Basic patterns', 'Griechisch': 'Greek', 'Ägyptisch': 'Egyptian', 'Chinesisch': 'Chinese', 'Japanisch': 'Japanese',
    'Afrikanisch': 'African', 'Indianisch (Nordamerika)': 'Native American', 'Keltisch': 'Celtic', 'Orientalisch': 'Oriental (Islamic)',
    'Mittelamerika': 'Mesoamerican',
    'Mäander': 'Greek key (meander)', 'Laufender Hund': 'Running dog (wave scroll)', 'Eierstab': 'Egg-and-dart', 'Lorbeer': 'Laurel',
    'Lotosfries': 'Lotus frieze', 'Wasserlinien': 'Water lines', 'Federkleid': 'Feathers', 'Dreieckband': 'Triangle band',
    'Donnermuster': 'Thunder pattern (leiwen)', 'Münzmuster': 'Coin pattern', 'Fenstergitter': 'Window lattice', 'Wolken': 'Clouds',
    'Seigaiha (Meereswellen)': 'Seigaiha (sea waves)', 'Asanoha (Hanfblatt)': 'Asanoha (hemp leaf)', 'Kikkō (Schildkröte)': 'Kikkō (tortoise shell)',
    'Kagome (Korbgeflecht)': 'Kagome (basket weave)', 'Kuba-Rauten': 'Kuba diamonds', 'Bogolan': 'Bogolan (mud cloth)', 'Kente-Felder': 'Kente blocks',
    'Stufenraute': 'Stepped diamond', 'Pfeilband': 'Arrow band', 'Wolkentreppen': 'Cloud terraces', 'Flechtband': 'Braid', 'Spiralband': 'Spiral band',
    'Triskele': 'Triskele', 'Achtstern': 'Eight-pointed star', 'Vierpass': 'Quatrefoil', 'Stufenmäander': 'Stepped fret', 'Schlangenband': 'Serpent band',
    'Ein Band wie Mäander oder Lotosfries setzt sich beim Auswählen als Streifen an den Bauch - „Bereich von“ und „Bereich bis“ verschieben oder verbreitern ihn. Muster aus den Länder-Ordnern erscheinen immer in ganzen Reihen.':
        'A band such as the Greek key or the lotus frieze is placed as a stripe at the belly when you pick it - "Area from" and "Area to" move or widen it. Patterns from the country folders always appear in whole rows.',
    '%d-mal rundum, %d Reihe(n), je Feld %s × %s mm': '%d times around, %d row(s), each cell %s × %s mm',
    '%d-mal rundum, je Feld %s mm breit': '%d times around, each cell %s mm wide',
    'Das Muster ist in der Höhe verzerrt - %d Wiederholungen rundum passen zum Bereich.': 'The pattern is distorted in height - %d repeats around fit the area.',
    # Vase: Relief im Bild-Fenster
    'Relief auf der Vase': 'Relief on the vase', 'Tiefe (Reliefhöhe)': 'Depth (relief height)', 'Bild umkehren (hell \u2194 dunkel)': 'Invert image (light \u2194 dark)',
    'Die Tiefe ist der Weg vom dunkelsten zum hellsten Punkt. Erhaben: das Bild steht aus der Wand heraus. Vertieft: es liegt in der Wand. Umgekehrt wird dunkel hoch und hell tief.':
        'The depth is the distance from the darkest to the brightest point. Raised: the image stands out of the wall. Sunk: it lies in the wall. Inverted, dark becomes high and bright becomes low.',
})

# ---------------------------------------------------------------- 0.99.0: Haken (hc.hookcalc) - nur ergaenzen, vorhandene Texte bleiben
for _k, _v in {
    'Haken': 'Hooks', 'Wandhaken': 'Wall hook', 'Deckenhaken': 'Ceiling hook', 'Türhaken': 'Over-door hook', 'Regalhaken': 'Shelf hook',
    'Lochwandhaken': 'Pegboard hook', 'S-Haken': 'S-hook', 'Garderobenhaken': 'Coat hook', 'Werkzeughaken': 'Tool hook',
    'Schwerlasthaken': 'Heavy-duty hook', 'Doppelhaken': 'Double hook', 'Klebehaken': 'Adhesive hook', 'Magnethaken': 'Magnet hook',
    'Klemmhaken': 'Clip hook', 'Ösenhaken': 'Eye hook',
    'Keine': 'None', 'Strebe': 'Strut', 'Verstärkt': 'Reinforced', 'Voll': 'Solid', 'Normal': 'Normal', 'Aufgebogen': 'Turned up', 'Knauf': 'Knob',
    'Gerade': 'Straight', 'Schrauben': 'Screws', 'Schlüsselloch': 'Keyhole', 'Kleben': 'Adhesive', 'Magnete': 'Magnets', 'Senkkopf': 'Countersunk',
    'Zylinderkopf': 'Cheese head', 'Ohne Senkung': 'No recess', 'Klemmen': 'Clamp', 'Klemmnase': 'Clamping nose', 'Klemme': 'Clip', 'Öse': 'Eye',
    'Lose aufschieben': 'Slide on loosely', 'Schraube von unten': 'Screw from below', 'Schraube von oben': 'Screw from above',
    'Nur einhängen': 'Hang only', 'Offen einhängen': 'Hang open', 'Eine Schraube': 'One screw', 'Zwei Schrauben': 'Two screws',
    'Euro 10 × 10 / 38': 'Euro 10 × 10 / 38', 'Zoll 1/4 / 25.4': 'Inch 1/4 / 25.4', 'Eigene Maße': 'Own dimensions',
    'Viereckige Löcher': 'Square holes', 'Runde Löcher': 'Round holes', 'Liegend (so drucken)': 'Lying (print like this)',
    'Stehend (wie er hängt)': 'Upright (as it hangs)',
    'Stütze': 'Support', 'Verstärkung': 'Reinforcement', 'Befestigung': 'Mounting', 'Wandplatte': 'Wall plate', 'Deckenplatte': 'Ceiling plate',
    'Werkstoff und Lage': 'Material and position', 'Tür': 'Door', 'Brett': 'Board', 'Lochwand': 'Pegboard',
    'Ausladung (lichte Tiefe)': 'Reach (clear depth)', 'Öffnung (lichte Weite)': 'Opening (clear width)', 'Dicke': 'Thickness', 'Breite': 'Width',
    'Neigung des Arms nach oben': 'Upward slope of the arm', 'Höhe der Spitze': 'Height of the tip', 'Innenradius der Biegung': 'Inner radius of the bend',
    'Durchmesser des Knaufs': 'Diameter of the knob', 'Ausrundung der Ecken': 'Corner fillet', 'Haken übereinander': 'Hooks one above another',
    'Abstand der Haken': 'Distance between hooks', 'Dicke der Stütze': 'Thickness of the support', 'Stütze reicht am Arm bis': 'Support reaches along the arm to',
    'Stütze reicht an der Wand hinab': 'Support reaches down the wall', 'Stütze reicht am Schenkel hinab': 'Support reaches down the leg',
    'Stütze reicht an der Platte hinab': 'Support reaches down the plate', 'Stütze reicht an der Platte bis': 'Support reaches along the plate to',
    'Stütze reicht am Stiel hinab': 'Support reaches down the stem', 'Dicke der Platte': 'Plate thickness', 'Platte über dem Arm': 'Plate above the arm',
    'Platte unter dem Arm (und der Stütze)': 'Plate below the arm (and the support)', 'Länge der Platte': 'Plate length',
    'Schraube (Durchmesser)': 'Screw (diameter)', 'Kopfdurchmesser': 'Head diameter', 'Anzahl der Magnete': 'Number of magnets',
    'Magnet: Durchmesser': 'Magnet: diameter', 'Magnet: Höhe': 'Magnet: height', 'Länge des Stiels': 'Stem length',
    'Dicke der Tür': 'Door thickness', 'Spiel': 'Play', 'Dicke über der Tür': 'Thickness above the door', 'Dicke der Schenkel': 'Leg thickness',
    'Länge vorn': 'Front length', 'Länge hinten': 'Back length', 'Haken sitzt unter der Türkante': 'Hook sits below the door edge',
    'Klemmnase drückt': 'Clamping nose presses', 'Dicke des Bretts': 'Board thickness', 'Tiefe der Klammer': 'Clamp depth',
    'Dicke der Klammer': 'Clamp thickness', 'Klemmung (Öffnung enger als das Brett)': 'Clamping (opening narrower than the board)',
    'Lochabstand': 'Hole spacing', 'Lochgröße': 'Hole size', 'Dicke der Lochwand': 'Pegboard thickness',
    'Oberer Zapfen greift hinter die Platte': 'Upper peg hooks behind the board', 'Dicke der Platte am Haken': 'Plate thickness on the hook',
    'Haken sitzt unter dem oberen Loch': 'Hook sits below the upper hole', 'Obere Öffnung (Stange)': 'Upper opening (rod)',
    'Untere Öffnung': 'Lower opening', 'Abstand der beiden Mitten': 'Distance between the two centres', 'Umgriff oben': 'Wrap at the top',
    'Umgriff unten': 'Wrap at the bottom', 'Öffnung der Klemme': 'Clip opening',
    # Kennwerte
    'Tragkraft (Richtwert, Dauerlast)': 'Load capacity (guide value, sustained load)', '%s kg je Haken': '%s kg per hook',
    'Schwächste Stelle': 'Weakest point', 'Durchbiegung bei dieser Last': 'Deflection at this load', 'Gewicht (voll gedruckt)': 'Weight (printed solid)',
    'etwa %s g': 'about %s g', 'Bohrbild': 'Drilling pattern', 'zwei Löcher im Abstand %s mm': 'two holes %s mm apart',
    'ein Loch, %s mm unter der Oberkante': 'one hole, %s mm below the top edge', 'Schraube': 'Screw',
    'steht %s mm aus der Wand vor; der Haken wird von oben eingehängt': 'protrudes %s mm from the wall; the hook is hung on from above',
    '%d Taschen Ø %s × %s mm in der Rückseite': '%d pockets Ø %s × %s mm in the back', 'Klebefläche': 'Adhesive area',
    'von oben in die Türkante, Loch Ø %s mm in der Mitte': 'from above into the door edge, hole Ø %s mm in the middle',
    'von unten ins Brett, %s mm von der Kante': 'from below into the board, %s mm from the edge',
    'Passt auf Türen bis': 'Fits doors up to', '%s mm Dicke; über der Tür trägt er %s mm auf': '%s mm thick; it adds %s mm above the door',
    'Passt auf Bretter von': 'Fits boards of', '%s mm Dicke (Öffnung %s mm)': '%s mm thickness (opening %s mm)', 'Zapfen': 'Pegs',
    '%s × %s mm für Löcher %s mm im Abstand %s mm; Platte bis %s mm dick': '%s × %s mm for holes %s mm at %s mm spacing; board up to %s mm thick',
    'Klemmt auf Stangen': 'Clips onto rods', 'Ø %s mm (Öffnung %s mm)': 'Ø %s mm (opening %s mm)', 'Innen Ø %s mm': 'Inside Ø %s mm',
    'Hängt über Stangen bis': 'Hangs over rods up to',
    'am Armansatz': 'at the root of the arm', 'am Ende des Arms': 'at the end of the arm', 'in der Biegung der Spitze': 'in the bend of the tip',
    'an der Stütze': 'at the support', 'am Fuß der Stütze': 'at the foot of the support', 'in der Platte': 'in the plate', 'am Stiel': 'at the stem',
    'im Bogen': 'in the bow', 'im Band über der Tür': 'in the band above the door', 'am hinteren Schenkel': 'at the back leg',
    'im vorderen Schenkel': 'in the front leg', 'im unteren Schenkel der Klammer': 'in the lower leg of the clamp',
    'im Steg der Klammer': 'in the web of the clamp', 'im oberen Schenkel der Klammer': 'in the upper leg of the clamp',
    'in der Ecke der Klammer': 'in the corner of the clamp', 'am oberen Zapfen': 'at the upper peg', 'im oberen Bogen': 'in the upper bow',
    'am Mittelstück': 'at the middle section', 'im unteren Bogen': 'in the lower bow', 'oben am Scheitel': 'at the top of the crown',
    'unten am Scheitel': 'at the bottom of the crown',
    # Hinweise und Meldungen
    'Die Ausladung ist für diesen Innenradius zu klein.': 'The reach is too small for this inner radius.',
    'Die Haken sitzen zu dicht übereinander - „Abstand der Haken“ vergrößern.': 'The hooks are too close together - increase "Distance between hooks".',
    'Die Tragkraft ließ sich für diese Form nicht abschätzen.': 'The load capacity could not be estimated for this shape.',
    'Unter 3 mm Dicke ist ein Haken eher ein Clip - für leichte Dinge.': 'Below 3 mm thickness a hook is more of a clip - for light things.',
    'Die Platte wurde oben verlängert, damit die Befestigung Platz hat.': 'The plate was extended at the top so the mounting has room.',
    'Die Platte wurde unten verlängert, damit die zweite Schraube Platz hat.': 'The plate was extended at the bottom so the second screw has room.',
    'Die Platte wurde verlängert, damit Haken, Stütze und Befestigung Platz haben.': 'The plate was extended so hook, support and mounting have room.',
    'Der Stiel ist zu kurz - die Öffnung über der Spitze braucht mindestens 5 mm.': 'The stem is too short - the opening above the tip needs at least 5 mm.',
    'An der Decke zieht die Last die Schrauben gerade heraus - Dübel und Schrauben passend zur Decke wählen.': 'On the ceiling the load pulls the screws straight out - choose plugs and screws to suit the ceiling.',
    'Bei einem hängenden Haken bricht zuerst der Stiel - die Stütze versteift nur den Ansatz an der Platte. Mehr Tragkraft bringt „Verstärkt“ (dickerer Rücken) oder ein dickerer Haken.':
        'On a hanging hook the stem breaks first - the support only stiffens the junction with the plate. "Reinforced" (thicker spine) or a thicker hook gives more load capacity.',
    'Der Haken sitzt zu hoch - „Haken sitzt unter der Türkante“ vergrößern.': 'The hook sits too high - increase "Hook sits below the door edge".',
    'Der vordere Schenkel wurde verlängert, damit Haken und Stütze Platz haben.': 'The front leg was extended so hook and support have room.',
    'Der Spalt über der Tür ist oft nur 2 bis 4 mm - vor dem Druck nachmessen, sonst schließt die Tür nicht.': 'The gap above the door is often only 2 to 4 mm - measure before printing, otherwise the door will not close.',
    'Für die Klemmnase ist der hintere Schenkel kurz - sie federt kaum.': 'The back leg is short for the clamping nose - it hardly springs.',
    'Die Klammer wurde vertieft, damit der Haken darunter Platz hat.': 'The clamp was deepened so the hook below has room.',
    'Für die Schraube ist die Klammer kurz - „Tiefe der Klammer“ vergrößern.': 'The clamp is short for the screw - increase "Clamp depth".',
    'Eine dicke Klammer federt kaum - zum Klemmen lieber 3 bis 4 mm.': 'A thick clamp hardly springs - for clamping prefer 3 to 4 mm.',
    'Der Haken sitzt zu hoch - „Haken sitzt unter dem oberen Loch“ vergrößern.': 'The hook sits too high - increase "Hook sits below the upper hole".',
    'Die Zapfen sind schmaler als der Haken und sitzen an einer Seite - so liegt beim Drucken alles auf.': 'The pegs are narrower than the hook and sit on one side - that way everything rests on the bed when printing.',
    'Lochwände unterscheiden sich - Lochgröße, Abstand und Plattendicke vor dem Druck nachmessen.': 'Pegboards differ - measure hole size, spacing and board thickness before printing.',
    'Der Abstand der Mitten wurde vergrößert - die beiden Bögen brauchen Platz.': 'The distance between the centres was increased - the two bows need room.',
    'So eng lässt sich die Klemme bei diesen Maßen nicht schließen - der Abstand der Mitten ist zu groß oder die Stange zu dick.': 'The clip cannot close this tightly with these dimensions - the distance between the centres is too large or the rod too thick.',
    'Für die Schraube ist der Haken schmal - Breite mindestens Kopfdurchmesser + 4 mm.': 'The hook is narrow for the screw - width at least head diameter + 4 mm.',
    'Die obere Schraube sitzt hinter der Hakenspitze - „Platte über dem Arm“ vergrößern, dann lässt sich der Schraubendreher gerade ansetzen.':
        'The upper screw sits behind the tip of the hook - increase "Plate above the arm", then the screwdriver can be applied straight.',
    'Unter Stahl trägt ein Magnet seine volle Haftkraft - sie ist die Grenze, nicht der Haken.': 'Under steel a magnet carries its full holding force - that is the limit, not the hook.',
    'An der Decke zieht die Last den Klebestreifen gerade ab - nur für sehr leichte Dinge.': 'On the ceiling the load pulls the adhesive strip straight off - only for very light things.',
    'Magnete halten an der Wand gegen Abrutschen nur etwa 15 % ihrer angegebenen Haftkraft - meist geben sie eher nach als der Haken.':
        'On a wall, magnets resist sliding with only about 15 % of their stated holding force - they usually give way before the hook does.',
    'Geklebt hält meist der Klebestreifen weniger als der Haken (ein Streifen 20 × 50 mm laut Hersteller bis 2 kg auf glatten Flächen).':
        'When glued, the adhesive strip usually holds less than the hook (one 20 × 50 mm strip up to 2 kg on smooth surfaces according to the manufacturer).',
    'Die Platte ist für den Magneten zu dünn - mindestens Magnethöhe + 1 mm.': 'The plate is too thin for the magnet - at least magnet height + 1 mm.',
    'Die Magnete passen nicht auf die Platte - Platte größer oder weniger Magnete wählen.': 'The magnets do not fit on the plate - choose a larger plate or fewer magnets.',
    # Erklaerungen im Fenster
    'Unter der Vorschau steht die Tragkraft als Richtwert für eine Dauerlast: gerechnet am Profil, mit vierfacher Sicherheit gegen Bruch, für liegend gedruckte Haken mit 4 bis 5 Wandlinien. Kunststoff gibt unter Last langsam nach, PLA wird ab etwa 55 °C weich (Auto, Fensterbank) - für schwere Dinge PETG. Oft hält die Befestigung weniger als der Haken.':
        'Below the preview you find the load capacity as a guide value for a sustained load: calculated on the profile, with a fourfold safety margin against breaking, for hooks printed lying with 4 to 5 wall lines. Plastic slowly yields under load, PLA softens from about 55 °C (car, window sill) - use PETG for heavy things. The mounting often holds less than the hook.',
    'So wie er hier liegt, wird er gedruckt: auf der Seite, ohne Stützmaterial. Dann laufen die Bahnen durch Arm und Spitze durch, die Last reißt keine Schichten auseinander. 4 bis 5 Wandlinien bringen mehr als viel Füllung. Mit „Stehend“ zeigt die Vorschau ihn, wie er hängt - gedruckt wird trotzdem liegend.':
        'It is printed the way it lies here: on its side, without support material. The print lines then run through arm and tip, and the load does not tear layers apart. 4 to 5 wall lines do more than a lot of infill. With "Upright" the preview shows it the way it hangs - it is still printed lying.',
    'Platte an der Wand, Arm mit aufgebogener Spitze, Knauf oder geradem Ende. Befestigt mit Schrauben, Schlüsselloch, Klebestreifen oder Magneten. Eine Stütze unter dem Arm macht ihn um ein Mehrfaches tragfähiger.':
        'Plate on the wall, arm with turned-up tip, knob or straight end. Mounted with screws, keyhole, adhesive strips or magnets. A support under the arm makes it several times stronger.',
    'Platte an der Decke, Stiel nach unten, Bogen und Spitze. Die Last hängt mittig unter der Platte.': 'Plate on the ceiling, stem downwards, bow and tip. The load hangs centred below the plate.',
    'Wird über das Türblatt gehängt - ohne Bohren. Der dünne Steg liegt auf der Türkante, hinten hält ein Schenkel dagegen.':
        'Is hung over the door leaf - no drilling. The thin band rests on the door edge, a leg at the back holds against it.',
    'Klammer, die auf ein Brett, einen Regalboden oder eine Tischplatte geschoben wird; der Haken hängt darunter - für Taschen, Kopfhörer, Kabel.':
        'Clamp that is pushed onto a board, a shelf or a table top; the hook hangs below - for bags, headphones, cables.',
    'Haken für Lochwände: der obere Zapfen wird schräg durch das Loch geführt und greift hinter die Platte, der untere stützt ab.':
        'Hook for pegboards: the upper peg is passed through the hole at an angle and hooks behind the board, the lower one braces.',
    'S-Haken zum Einhängen über Stangen, Rohre und Körbe; oben offen, als Klemme, die auf der Stange einrastet, oder als geschlossene Öse.':
        'S-hook for hanging over rods, pipes and baskets; open at the top, as a clip that snaps onto the rod, or as a closed eye.',
    'Runde Ecken tragen mehr als scharfe: an einer scharfen Innenecke reißt ein Haken zuerst.': 'Round corners carry more than sharp ones: a hook tears first at a sharp inner corner.',
    'Die Stütze leitet die Last als Druckstrebe in die Platte. „Strebe“ ist ein schräger Stab, „Verstärkt“ ein Fachwerk aus dickerer Strebe und Pfosten, „Voll“ ein geschlossenes Dreieck. Sie soll mindestens bis zur Mitte des Arms reichen.':
        'The support carries the load into the plate as a compression strut. "Strut" is a slanted bar, "Reinforced" a truss of a thicker strut and a post, "Solid" a closed triangle. It should reach at least to the middle of the arm.',
    'Bei einem hängenden Haken bricht zuerst der Stiel. „Strebe“ und „Voll“ versteifen den Ansatz an der Platte; „Verstärkt“ macht zusätzlich Stiel und Rücken des Bogens anderthalbmal so dick - das bringt die Tragkraft.':
        'On a hanging hook the stem breaks first. "Strut" and "Solid" stiffen the junction with the plate; "Reinforced" additionally makes the stem and the spine of the bow one and a half times as thick - that gives the load capacity.',
    'Hier bricht zuerst die Ecke der Klammer unter dem Brett. „Verstärkt“ macht Steg und unteren Schenkel der Klammer sowie den Rücken des Hakens dicker. Für eine Stütze ist unter dem Brett kein Platz.':
        'Here the corner of the clamp below the board breaks first. "Reinforced" makes the web and lower leg of the clamp and the spine of the hook thicker. There is no room for a support below the board.',
    'Schrauben: ein Loch über dem Arm, das zweite darunter. Ohne zweite Schraube stützt sich die Platte unten an der Wand ab.':
        'Screws: one hole above the arm, the second below. Without a second screw the plate braces against the wall at the bottom.',
    'Schlüsselloch: der Haken wird auf eine Schraube gehängt, die aus der Wand vorsteht, und nach unten geschoben - abnehmbar ohne Werkzeug.':
        'Keyhole: the hook is hung on a screw protruding from the wall and pushed down - removable without tools.',
    'Kleben: glatte Rückseite für doppelseitiges Klebeband oder Klebestreifen. Die Platte so groß wählen wie den Streifen (z. B. 20 × 50 mm).':
        'Adhesive: smooth back for double-sided tape or adhesive strips. Choose the plate as large as the strip (e.g. 20 × 50 mm).',
    'Magnete: runde Taschen in der Rückseite; die Magnete einkleben. An einer senkrechten Fläche rutschen Magnete früh.':
        'Magnets: round pockets in the back; glue the magnets in. On a vertical surface magnets slide early.',
    'Klemme: die Öffnung ist kleiner als die Stange - der Haken rastet beim Aufdrücken ein. 80 % hält gut und lässt sich noch aufdrücken.':
        'Clip: the opening is smaller than the rod - the hook snaps on when pressed. 80 % holds well and can still be pressed on.',
}.items():
    EN2.setdefault(_k, _v)
for _k, _v in {
    'Höhe der Stütze': 'Height of the support', 'Länge der Stütze': 'Length of the support', 'Platte unter dem Arm': 'Plate below the arm',
    'Haken unter der Türkante': 'Hook below the door edge', 'Haken unter oberem Loch': 'Hook below the upper hole',
    'Zapfen hinter der Platte': 'Peg behind the board', 'Klemmung (Öffnung enger)': 'Clamping (opening narrower)', 'Ohne': 'None',
    'Einhängen': 'Hang on', 'Lose': 'Loose', 'Euro 38': 'Euro 38', 'Zoll 25.4': 'Inch 25.4', 'Eigene': 'Own', 'Offen': 'Open',
    'Liegend (Druck)': 'Lying (print)', 'Stehend (hängend)': 'Upright (hanging)',
    'Euro: Werkstatt-Lochwand aus Blech mit quadratischen Löchern 10 × 10 mm im Abstand 38 mm. Zoll: Platten mit runden Löchern (1/4 Zoll) im Abstand 25.4 mm.':
        'Euro: workshop pegboard of sheet metal with square holes 10 × 10 mm at 38 mm spacing. Inch: boards with round holes (1/4 inch) at 25.4 mm spacing.',
    'Der Haken sitzt zu hoch - „Haken unter der Türkante“ vergrößern.': 'The hook sits too high - increase "Hook below the door edge".',
    'Der Haken sitzt zu hoch - „Haken unter oberem Loch“ vergrößern.': 'The hook sits too high - increase "Hook below the upper hole".',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.99.1: Gesamtpruefung - sichtbare Texte, die noch kein Englisch hatten
for _k, _v in {
    'Außen-Ø': 'Outer Ø', 'Verdrehen: %s (Zone %g mm)': 'Twist: %s (zone %g mm)', '  (Zone %g mm)': '  (zone %g mm)',
    'Deformer beendet: %s': 'Deformer finished: %s', '☰ Schritte': '☰ Steps', 'Anfang': 'Start', 'manifold3d fehlt': 'manifold3d is missing',
    'Die Wand muss mindestens %.1f mm dick sein.': 'The wall must be at least %.1f mm thick.', '  Keine  ▾': '  None  ▾',
    '%s Dreiecke, %s%s': '%s triangles, %s%s', 'um die Achse': 'around the axis', 'rundum': 'all around', 'Stempel': 'Stamp',
    ', %d Muster am Umfang': ', %d patterns around', '↺  Bereich entfernen': '↺  Remove area', '✎  Bereich zeichnen': '✎  Draw area',
    'Kanten aller Seiten abrunden: %s': 'Round the edges of all sides: %s', 'Verschoben entlang %s: %s mm': 'Moved along %s: %s mm',
    'Ebene %d bearbeiten': 'Edit layer %d', '+ Ebene': '+ Layer', 'gezeichneter Bereich (%d Punkte)': 'drawn area (%d points)',
    'Text biegen um %s: %s': 'Bend text about %s: %s', 'Netz vorbereitet': 'Mesh prepared', 'Punkte eingerastet': 'Points snapped',
    '%d Ebenen erkannt': '%d planes detected', 'Selbsttest fehlgeschlagen: %s': 'Self-test failed: %s', 'Rundung fehlgeschlagen: %s': 'Rounding failed: %s',
    'Einstellungen laden ...': 'Loading settings ...', 'Schatten vorbereiten ...': 'Preparing shadows ...', 'Grundform vorbereiten: %s': 'Preparing basic shape: %s',
    'Datei der Biene fehlt': 'Bee file is missing', 'Keine scharfen Kanten gefunden': 'No sharp edges found',
}.items():
    EN2.setdefault(_k, _v)
for _k, _v in {'1 Objekt': '1 object', 'Objekt': 'Object'}.items():
    EN2.setdefault(_k, _v)
for _k, _v in {
    'Die Platte wurde oben verlängert, damit die Schraube über der Hakenspitze sitzt und der Schraubendreher gerade ansetzen kann.':
        'The plate was extended at the top so the screw sits above the tip of the hook and the screwdriver can be applied straight.',
    'Schrauben: ein Loch über der Hakenspitze (so lässt sich der Schraubendreher gerade ansetzen - die Platte wächst dafür nach oben mit), das zweite unter dem Arm. Ohne zweite Schraube stützt sich die Platte unten an der Wand ab.':
        'Screws: one hole above the tip of the hook (so the screwdriver can be applied straight - the plate grows upwards for this), the second below the arm. Without a second screw the plate braces against the wall at the bottom.',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.100.0: Gefaelle in der Laenge, Zulaufen in der Laenge
for _k, _v in {
    'Gefälle in der Länge': 'Slope along the length', 'Zulaufen in der Länge': 'Narrowing along the length',
    'Tieferes Ende': 'Lower end', 'Höhe am Ende (mm)': 'Height at the end (mm)', 'Gefälle (°)': 'Slope (°)', 'Wölbung (%)': 'Curve (%)',
    'Bogen beginnt bei': 'Curve starts at', 'Seiten abgesenkt (mm)': 'Sides lowered (mm)', 'Seitenbogen (%)': 'Side curve (%)',
    'Schmales Ende': 'Narrow end', 'Breite am Ende (mm)': 'Width at the end (mm)', 'Beginnt bei (%)': 'Starts at (%)',
    'Hinten': 'Back', 'Vorne': 'Front', 'Links': 'Left', 'Rechts': 'Right',
    'Einem Ende': 'One end', 'Mitte (symmetrisch)': 'Middle (symmetric)', 'Gewölbt aus der Mitte': 'Arched about the middle',
    'An diesem Ende ist die Oberseite niedriger; das andere Ende behält die Höhe des Körpers':
        'The top is lower at this end; the other end keeps the height of the body',
    'Höhe am tieferen Ende. Auch am Objekt: den Punkt oben am tieferen Ende ziehen':
        'Height at the lower end. Also on the object: drag the dot on top of the lower end',
    'Dasselbe als Winkel: Höhenunterschied über die Länge': 'The same as an angle: difference in height over the length',
    '0 = gerade Oberseite; über 0 wölbt sie sich nach oben, unter 0 hängt sie durch': '0 = straight top; above 0 it bulges upwards, below 0 it sags',
    'Einem Ende: ein Ende hoch, das andere tief. Mitte: beide Enden fallen gleich ab. Gewölbt aus der Mitte: die Neigung bleibt, die Wölbung biegt sie um ihre Mitte':
        'One end: one end high, the other low. Middle: both ends drop evenly. Arched about the middle: the slope stays, the curve bends it about its middle',
    'Senkt beide längeren Seiten gleichmäßig ab; die Mitte behält die volle Höhe': 'Lowers both longer sides evenly; the middle keeps the full height',
    '0 = gerade Linie von der Mitte zu den Rändern; über 0 wie eine Kuppel, unter 0 hängt sie durch':
        '0 = straight line from the middle to the edges; above 0 like a dome, below 0 it sags',
    'Gefälle und abgesenkte Seiten entfernen': 'Remove the slope and the lowered sides',
    'Von oben gesehen laufen beide langen Seiten gleichmäßig zu diesem Ende zusammen': 'Seen from above, both long sides run in evenly towards this end',
    'Breite am schmalen Ende; 0 ergibt eine Spitze. Auch am Objekt: den Punkt an der Seite des schmalen Endes ziehen':
        'Width at the narrow end; 0 makes a point. Also on the object: drag the dot at the side of the narrow end',
    'Wo in der Länge das Zulaufen beginnt: 0 % am breiten Ende, 50 % in der Mitte': 'Where along the length the narrowing begins: 0 % at the wide end, 50 % in the middle',
    '0 = gerade Seiten; über 0 wölben sie sich nach außen wie ein Bootsbug, unter 0 ziehen sie sich ein':
        '0 = straight sides; above 0 they bulge outwards like the bow of a boat, below 0 they are drawn in',
    'Zulaufen entfernen (wieder überall gleich breit)': 'Remove the narrowing (the same width everywhere again)',
    'Gefälle entfernt': 'Slope removed', 'Zulaufen entfernt': 'Narrowing removed',
    'Höhe am Ende: %s mm': 'Height at the end: %s mm', 'Breite am Ende: %s mm': 'Width at the end: %s mm',
}.items():
    EN2.setdefault(_k, _v)
for _e in ('Gefälle geändert|slope changed', 'Gefälle entfernt|slope removed', 'Zulaufen geändert|narrowing changed', 'Zulaufen entfernt|narrowing removed'):
    _d, _n = _e.split('|')
    EN2['%s ' + _d] = '%s ' + _n
    EN2['%d Objekte ' + _d] = '%d objects ' + _n

# ---------------------------------------------------------------- 0.101.0: Deformer - Netz beim Uebernehmen vereinfachen
for _k, _v in {
    'Netz beim Übernehmen vereinfachen': 'Simplify the mesh when applying',
    'Flache Stellen bekommen wieder große Dreiecke,\nder Abdruck bleibt, wie er ist.': 'Flat areas get large triangles again,\nthe imprint stays as it is.',
    'Deformer: Verformung übernommen und vereinfacht (%d statt %d Dreiecke, Abweichung höchstens %s mm). Strg+Z = rückgängig':
        'Deformer: deformation applied and simplified (%d instead of %d triangles, deviation at most %s mm). Ctrl+Z = undo',
    'Deformer: Netz wird beim Übernehmen vereinfacht': 'Deformer: the mesh is simplified when applying',
    'Deformer: Netz wird beim Übernehmen nicht vereinfacht': 'Deformer: the mesh is not simplified when applying',
}.items():
    EN2.setdefault(_k, _v)
EN2.setdefault('Deformer: Der Former berührt das Objekt schon. Für einen formtreuen Abdruck den Former erst abheben und dann hineindrücken',
               'Deformer: the former already touches the object. For a true-to-shape imprint lift the former off first, then press it in')

# ---------------------------------------------------------------- 0.102.0: SVG Generator (Bild -> SVG)
for _k, _v in {
    'SVG Generator': 'SVG Generator', 'SVG Generator...': 'SVG Generator...',
    'Bild für den SVG Generator öffnen': 'Open an image for the SVG Generator',
    '%s vektorisiert: %d Teile - %.1f x %.1f x %.1f mm': '%s vectorised: %d parts - %.1f x %.1f x %.1f mm',
    'Original': 'Original', 'Flächen (2D)': 'Areas (2D)', '3D': '3D',
    'Hintergrund anklicken': 'Click background', 'Kein Bild geladen': 'No image loaded', 'Bild öffnen...': 'Open image...',
    'Bild öffnen': 'Open image', 'Farben': 'Colours', 'Farbmodus': 'Colour mode', 'RGB': 'RGB', 'CMYK': 'CMYK',
    'Graustufen': 'Greyscale', 'Anzahl der Farben': 'Number of colours',
    'Ähnliche Farben verschmelzen': 'Merge similar colours', 'Sortieren nach': 'Sort by', 'Ähnlichkeit': 'Similarity',
    'Fläche': 'Area',
    'Farbfeld = Farbe ändern   Name = umbenennen   Strg+Klick = mehrere wählen':
        'Swatch = change colour   Name = rename   Ctrl+click = select several',
    'Zusammenführen': 'Merge', 'Teil umfärben...': 'Recolour part...', 'Teil weglassen': 'Leave part out',
    'Hintergrund': 'Background', 'Automatisch entfernen': 'Remove automatically', 'Klicks zurücknehmen': 'Undo clicks',
    'Umrisse': 'Outlines', 'Glättung': 'Smoothing', 'Ecken erhalten': 'Keep corners', 'Ausgabe': 'Output',
    'Gleiche Farben zu einem Teil zusammenfassen': 'Combine equal colours into one part',
    'Farbwert im Namen (Hex bzw. CMYK)': 'Colour value in the name (hex or CMYK)',
    '100 % = längste Seite 100 mm': '100 % = longest side 100 mm',
    'Bitte ein Bild öffnen.': 'Please open an image.', 'Bitte zuerst ein Bild öffnen.': 'Please open an image first.',
    'SVG speichern...': 'Save SVG...', 'SVG speichern': 'Save SVG', 'Ins Projekt übernehmen': 'Add to project',
    'Original: entfernter Hintergrund ist kariert.   Klick = Teil wählen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben':
        'Original: the removed background is chequered.   Click = select part   Mouse wheel = zoom   drag right button = move',
    'Flächen: so wird die SVG.   Klick = Teil wählen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben':
        'Areas: this is what the SVG will be.   Click = select part   Mouse wheel = zoom   drag right button = move',
    '3D-Vorschau: ziehen = drehen, Mausrad = Zoom': '3D preview: drag = rotate, mouse wheel = zoom',
    'Hintergrund anklicken: nur die zusammenhängende Fläche unter dem Klick wird entfernt (gleiche Farben im Motiv bleiben)':
        'Click background: only the connected area under the click is removed (equal colours inside the motif stay)',
    'Bild konnte nicht gelesen werden:\n%s': 'The image could not be read:\n%s',
    '%d x %d Bildpunkte': '%d x %d pixels', '(gerechnet wird mit %d x %d)': '(computed at %d x %d)',
    'ergibt %d': 'gives %d',
    'Das Bild ist freigestellt (durchsichtiger Hintergrund).': 'The image is cut out (transparent background).',
    'Hintergrund erkannt: %s (%d %% des Bildes)': 'Background found: %s (%d %% of the image)',
    'Kein einheitlicher Hintergrund gefunden - bei Bedarf anklicken.': 'No uniform background found - click it if needed.',
    '%d Klick(s)': '%d click(s)',
    '%d Farben, %d Teile, %d Flächen, %d Kurvenstücke': '%d colours, %d parts, %d areas, %d curve segments',
    'Es bleibt keine Fläche übrig.': 'No area is left.',
    'Gewähltes Teil: %s (%.1f %% der Fläche)': 'Selected part: %s (%.1f %% of the area)',
    '- wird weggelassen': '- is left out', 'Farbe ändern': 'Change colour',
    'Zum Zusammenführen mindestens zwei Farben wählen (Strg+Klick auf die Zeilen).':
        'To merge, select at least two colours (Ctrl+click on the rows).',
    'Erst in der Vorschau ein Teil anklicken.': 'Click a part in the preview first.',
    'Datei konnte nicht gespeichert werden:\n%s': 'The file could not be saved:\n%s',
    'Vom Bild bleibt nichts übrig - der Hintergrund deckt alles ab': 'Nothing is left of the image - the background covers everything',
    'Keine Flächen gefunden': 'No areas found', 'RGBA-Bild erwartet': 'RGBA image expected',
    # Farbnamen
    'Schwarz': 'Black', 'Dunkelgrau': 'Dark grey', 'Grau': 'Grey', 'Hellgrau': 'Light grey', 'Weiß': 'White', 'Creme': 'Cream',
    'Beige': 'Beige', 'Dunkelrot': 'Dark red', 'Rot': 'Red', 'Hellrot': 'Light red', 'Rosa': 'Rose', 'Pink': 'Pink',
    'Magenta': 'Magenta', 'Orange': 'Orange', 'Hellorange': 'Light orange', 'Gelb': 'Yellow', 'Hellgelb': 'Light yellow',
    'Ocker': 'Ochre', 'Hellbraun': 'Light brown', 'Braun': 'Brown', 'Dunkelbraun': 'Dark brown', 'Oliv': 'Olive',
    'Gelbgrün': 'Yellow green', 'Hellgrün': 'Light green', 'Grün': 'Green', 'Dunkelgrün': 'Dark green', 'Mint': 'Mint',
    'Türkis': 'Turquoise', 'Petrol': 'Teal', 'Hellblau': 'Light blue', 'Blau': 'Blue', 'Dunkelblau': 'Dark blue',
    'Flieder': 'Lilac', 'Violett': 'Violet', 'Dunkelviolett': 'Dark violet',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.103.0: SVG Generator - Toleranz, Grundplatte, Magnete, Entf
for _k, _v in {
    'Original: entfernter Hintergrund ist kariert.   Klick = Teil wählen   Entf = Teil weglassen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben':
        'Original: the removed background is chequered.   Click = select part   Del = leave part out   Mouse wheel = zoom   drag right button = move',
    'Flächen: so wird die SVG.   Klick = Teil wählen   Entf = Teil weglassen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben':
        'Areas: this is what the SVG will be.   Click = select part   Del = leave part out   Mouse wheel = zoom   drag right button = move',
    'Magnete: Klick auf die Grundplatte = setzen   Magnet ziehen = verschieben (rastet auf Mitte und Flucht)   Klick auf einen Magneten = wegnehmen':
        'Magnets: click on the base plate = place   drag a magnet = move (snaps to centre and alignment)   click on a magnet = remove',
    'Entf = Gewähltes weglassen   Strg+Z = rückgängig': 'Del = leave the selection out   Ctrl+Z = undo',
    'Rückgängig': 'Undo', 'Unterseite': 'Underside',
    'Passung (Teile einzeln drucken und zusammenstecken)': 'Fit (print the parts separately and plug them together)',
    'Toleranz zwischen den Teilen': 'Tolerance between the parts',
    'Jedes Teil wird ringsum um diesen Wert kleiner\n(Fuge zwischen zwei Teilen = doppelter Wert).':
        'Every part shrinks by this value all around\n(gap between two parts = twice the value).',
    'Grundplatte': 'Base plate', 'Grundplatte hinzufügen': 'Add base plate', 'Farbe der Grundplatte': 'Colour of the base plate',
    'Rechteck': 'Rectangle', 'Umriss des Motivs': 'Outline of the motif', 'Form': 'Shape',
    'Höhe (mm)': 'Height (mm)', 'Rand (mm)': 'Margin (mm)', 'Eckenradius (mm)': 'Corner radius (mm)',
    'Magnete (Aussparungen in der Grundplatte, von unten)': 'Magnets (recesses in the base plate, from below)',
    'Aussparungen für Magnete': 'Recesses for magnets', 'Magnet wählen...': 'Choose magnet...', 'Magnet wählen': 'Choose magnet',
    'Rund': 'Round', 'Quadrat': 'Square', 'Balken': 'Bar',
    'Länge / Ø (mm)': 'Length / Ø (mm)', 'Breite (mm)': 'Width (mm)', 'Toleranz (mm)': 'Tolerance (mm)', 'Drehung (°)': 'Rotation (°)',
    'Anzahl': 'Count', 'Setzen / verschieben': 'Place / move', 'Automatisch verteilen': 'Distribute automatically',
    'Gängige Neodym-Magnete (Maße in mm)': 'Common neodymium magnets (dimensions in mm)',
    'Rund: Durchmesser x Höhe.  Quadrat und Balken: Länge x Breite x Höhe.\nAndere Maße lassen sich im Fenster von Hand eintragen.':
        'Round: diameter x height.  Square and bar: length x width x height.\nOther dimensions can be typed into the window by hand.',
    'Übernehmen': 'Apply',
    'Erst „Grundplatte hinzufügen“ und „Aussparungen für Magnete“ einschalten.': 'Switch on "Add base plate" and "Recesses for magnets" first.',
    'Bitte gültige Werte eingeben.': 'Please enter valid values.',
    'Platte %s x %s mm, Gesamthöhe %s mm': 'Plate %s x %s mm, total height %s mm',
    '%d von Hand gesetzt': '%d placed by hand', '%d selbst verteilt': '%d distributed automatically',
    'Aussparung %s mm tief': 'recess %s mm deep', 'Kein Magnet gesetzt': 'No magnet placed',
    'Magnet %d: X %s mm, Y %s mm (von der Mitte)': 'Magnet %d: X %s mm, Y %s mm (from the centre)',
    '%d Teile sind schmaler als die doppelte Toleranz und entfallen': '%d parts are narrower than twice the tolerance and are dropped',
    'Die Grundplatte besteht aus %d getrennten Stücken (Form „Rechteck“ verbindet alles)':
        'The base plate consists of %d separate pieces (shape "Rectangle" connects everything)',
    'Der Magnet passt nicht auf die Grundplatte': 'The magnet does not fit on the base plate',
    'Die Grundplatte ist nicht dicker als der Magnet: die Aussparung geht ganz durch (ab %s mm bleibt ein Boden)':
        'The base plate is not thicker than the magnet: the recess goes all the way through (from %s mm a floor remains)',
    '%d Magnet(e) liegen nicht ganz auf der Grundplatte': '%d magnet(s) are not completely on the base plate',
    'Magnet-Aussparungen': 'Magnet recesses',
}.items():
    EN2.setdefault(_k, _v)

for _k, _v in {
    'Jedes Teil wird ringsum um diesen Wert kleiner\n(Fuge zwischen zwei Teilen = doppelter Wert).\nAuch der Rand der Grundplatte geht um diesen Wert zurück\nund schließt so mit den Teilen ab.':
        'Every part shrinks by this value all around\n(gap between two parts = twice the value).\nThe edge of the base plate recedes by this value too\nand so ends flush with the parts.',
    'Löcher in der Platte füllen': 'Fill holes in the plate',
    'Umriss: eine ausgefüllte Form wie das Motiv, ohne Hintergrund.\nRechteck: so groß wie das ganze Motiv (verbindet lose Teile).':
        'Outline: one filled shape like the motif, without background.\nRectangle: as large as the whole motif (connects loose parts).',
    'Von der Grundplatte bleibt bei dieser Toleranz nichts übrig': 'Nothing is left of the base plate at this tolerance',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.104.0: Umrisse der Objekte
for _k, _v in {
    'Umrisse der Objekte immer dezent zeigen': 'Always show object outlines subtly',
    'Umrisse der Objekte an (sichtbare Kanten, dezent)': 'Object outlines on (visible edges, subtle)',
    'Umrisse der Objekte aus': 'Object outlines off',
}.items():
    EN2.setdefault(_k, _v)

for _k, _v in {
    'Standard wiederherstellen': 'Restore defaults',
    'Alle Einstellungen des SVG Generators auf Standard zurücksetzen?\n\nFarbänderungen und Hintergrund-Klicks am Bild bleiben.':
        'Reset all settings of the SVG Generator to their defaults?\n\nColour changes and background clicks on the image are kept.',
    'Einstellungen auf Standard zurückgesetzt.': 'Settings reset to defaults.',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.105.0: Rundung zusammengefuegter Koerper (Rollkugel)
for _k, _v in {
    'Kanten des ganzen Körpers werden berechnet ...': 'Calculating the edges of the whole body ...',
    'Wird abgerundet (Rollkugel) ...': 'Rounding (rolling ball) ...',
    'Dünne Stellen (schmaler als der doppelte Radius) wurden dabei abgetragen oder gefüllt':
        'Thin spots (narrower than twice the radius) were removed or filled in the process',
    'Schnittkanten nicht gerundet (die Berechnung dauert zu lange) - nur die Teile sind gerundet':
        'Cut edges not rounded (the calculation takes too long) - only the parts are rounded',
    'Schnittkanten nicht gerundet (Radius zu groß für dünne Stellen) - nur die Teile sind gerundet':
        'Cut edges not rounded (radius too large for thin spots) - only the parts are rounded',
    'Schnittkanten nicht gerundet (Wand nur etwa %s mm dick - Radius höchstens %s mm) - nur die Teile sind gerundet':
        'Cut edges not rounded (wall only about %s mm thick - radius at most %s mm) - only the parts are rounded',
    'Schnittkanten nicht gerundet (zu viele Flächen) - nur die Teile sind gerundet':
        'Cut edges not rounded (too many faces) - only the parts are rounded',
    'Schnittkanten nicht gerundet (Netz nicht geschlossen) - nur die Teile sind gerundet':
        'Cut edges not rounded (mesh not closed) - only the parts are rounded',
    'Schnittkanten nicht gerundet (keine scharfen Kanten) - nur die Teile sind gerundet':
        'Cut edges not rounded (no sharp edges) - only the parts are rounded',
    'Schnittkanten nicht gerundet (Ergebnis nicht sauber) - nur die Teile sind gerundet':
        'Cut edges not rounded (result not clean) - only the parts are rounded',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.107.0: exakte Kantenabrundung (hc.brep, OpenCascade)
for _k, _v in {
    'Auslaufende dünne Stege (dünner als der doppelte Radius) wurden abgetragen':
        'Tapering thin fins (thinner than twice the radius) were removed',
    'Radius auf %s mm begrenzt (engste Stelle des Körpers)': 'Radius limited to %s mm (narrowest spot of the body)',
    'An %d Kanten war keine Rundung möglich': 'No rounding was possible on %d edges',
    ' - Radius auf %s mm begrenzt (engste Stelle)': ' - radius limited to %s mm (narrowest spot)',
    ' - Radius auf %s mm begrenzt (größer passt er nicht um die runden Ecken)': ' - radius limited to %s mm (a larger one does not fit around the rounded corners)',
    'Exakte Kantenabrundung (OpenCascade): makellose Rundungen an Grundformen und zusammengefügten Körpern in Sekunden.':
        'Exact edge rounding (OpenCascade): flawless rounding of basic shapes and joined bodies within seconds.',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.107.1: Feinheit standardmaessig Grob
EN2.setdefault('Rundung mit 4 Schritten: schnell (Standard)', 'Rounding with 4 steps: fast (default)')
EN2.setdefault('Rundung mit 10 Schritten: glatt', 'Rounding with 10 steps: smooth')

# ---------------------------------------------------------------- 0.108.0: Fase (Chamfer), Knopf 'Oberflaeche aufbringen' zweizeilig
for _k, _v in {
    'Abrundung (Fillet)': 'Rounding (fillet)', 'Fase (Chamfer)': 'Chamfer',
    'Kanten rund machen: eine Kugel rollt an der Kante entlang': 'Round the edges: a ball rolls along the edge',
    'Kanten schräg abnehmen: gleicher Abstand von der Kante auf beiden Flächen':
        'Cut the edges at an angle: equal distance from the edge on both faces',
    'Keine Fase': 'No chamfer', 'Geringe Fase': 'Small chamfer', 'Mittlere Fase': 'Medium chamfer', 'Große Fase': 'Large chamfer',
    'Kanten aller Seiten fasen: %s': 'Chamfer the edges on all sides: %s',
    'Kanten gefast (%s mm)': 'Edges chamfered (%s mm)',
    'Fase auf %s mm begrenzt (engste Stelle des Körpers)': 'Chamfer limited to %s mm (narrowest spot of the body)',
    '(noch nicht angewendet)': '(not applied yet)',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.109.0: Fase (Chamfer) im selektiven Glaetten
for _k, _v in {
    'Abstand %s mm': 'Distance %s mm', 'Abstand: Eigene Angabe …': 'Distance: custom value …',
    'Abstand der Fase von der Kante in mm (0.1 - 50):': 'Chamfer distance from the edge in mm (0.1 - 50):',
    'Menü (Taste R = Ein/Aus): Ein-/Ausschalten, Kante/Ecke, Abrundung oder Fase, Radius, Feinheit (Schritte) für einzelne Kanten':
        'Menu (key R = on/off): switch on/off, edge/corner, rounding or chamfer, radius, fineness (steps) for single edges',
    'Selektives Glätten AN (%s, Fase %s mm): %s anklicken. Esc/Button = aus':
        'Selective rounding ON (%s, chamfer %s mm): click %s. Esc/button = off',
    'Selektives Glätten: %s, Fase %s mm (Button einschalten)': 'Selective rounding: %s, chamfer %s mm (press the button to switch on)',
    'Ist bereits mit diesen Einstellungen (Fase %s mm) gefast': 'Already chamfered with these settings (chamfer %s mm)',
    'Diese Ecke gehört zu einer schon bearbeiteten Stelle - nicht noch einmal wählbar':
        'This corner belongs to an already processed spot - cannot be picked again',
    'Diese Ecke lässt sich nicht fasen (Kanten teils innen, teils außen - oder kein Platz für %s mm)':
        'This corner cannot be chamfered (edges partly inner, partly outer - or no room for %s mm)',
    'Wird gefast ...': 'Chamfering ...',
    '%s mit %s mm gefast%s': '%s chamfered with %s mm%s',
    ' - Fase auf %s mm begrenzt (engste Stelle)': ' - chamfer limited to %s mm (narrowest spot)',
    'Ecke mit %s mm gefast%s': 'Corner chamfered with %s mm%s',
    ' - Maß verkleinert, %s mm passt hier nicht': ' - size reduced, %s mm does not fit here',
    'Kante mit %s mm gefast (bleibt änderbar: Details/Größe ändern rechnet neu)':
        'Edge chamfered with %s mm (stays editable: changing details/size recalculates)',
    'Kante mit %s mm abgerundet (Rollkugel, bleibt änderbar: Details/Größe ändern rundet neu)':
        'Edge rounded with %s mm (rolling ball, stays editable: changing details/size rounds again)',
    'Diese Kante konnte nicht gefast werden (Maß evtl. zu groß für die Stelle)':
        'This edge could not be chamfered (size possibly too large for this spot)',
}.items():
    EN2.setdefault(_k, _v)

# ---------------------------------------------------------------- 0.110.0: Andocken (Taste S, Magnet-Punkt)
for _k, _v in {
    'Andocken (S)': 'Snap to object (S)', 'Andocken': 'Snap to object',
    'Andocken (S): Objekt an ein anderes heften - Magnet-Punkt in der Mitte ziehen = passgenau an Ecken, Kanten und Mitten, Objekt ziehen = frei':
        'Snap to object (S): attach the object to another one - drag the magnet dot in the middle = exactly to corners, edges and '
        'centres, drag the object = freely',
    'Funktionen: Gruppieren, Zusammenfügen, Trennen, Ausrichten, Spiegeln, Auf Plane, Andocken':
        'Functions: group, merge, ungroup, align, mirror, to plane, snap to object',
    'Andocken · Punkt = Magnet': 'snap to object · dot = magnet',
    'Andocken: erst ein Objekt auswählen, dann S drücken': 'Snap to object: select an object first, then press S',
    'Andocken: ein gewähltes Objekt ist gesperrt (Strg+L zum Entsperren)': 'Snap to object: a selected object is locked (Ctrl+L to unlock)',
    'Andocken AN: Magnet-Punkt ziehen = passgenau an Ecken, Kanten und Mitten · Objekt ziehen = frei anheften · S / Esc = aus':
        'Snap to object ON: drag the magnet dot = exactly to corners, edges and centres · drag the object = attach freely · S / Esc = off',
    'Beim Ziehen gedrückt halten:': 'Hold while dragging:', 'Strg': 'Ctrl', 'Shift': 'Shift', 'nicht drehen': 'do not turn',
    'in das Objekt hinein': 'into the object',
    'ungedreht auf der Platte': 'on the plate without turning', 'ungedreht an „%s“': 'to “%s” without turning',
    'ungedreht versenkt in „%s“': 'sunk into “%s” without turning',
    # Ueberschriften im Eigenschaften-Feld, die im englischen Programm noch deutsch waren
    'Eigenschaften': 'Properties', 'Verdrehung & Neigung': 'Twist & lean', 'Aktionen & Teile': 'Actions & parts',
    'Andocken ausgeschaltet': 'Snap to object switched off',
    'Magnet-Punkt: ziehen = passgenau andocken (Ecken, Kanten, Mitten)': 'Magnet dot: drag = snap exactly (corners, edges, centres)',
    'Objekt ziehen = frei an eine Fläche heften (ohne Magnet)': 'Drag the object = attach it freely to a face (no magnet)',
    'Andocken mit Magnet %s: %s, %s - loslassen setzt ab': 'Snapping with magnet %s: %s, %s - release to place',
    'Andocken mit Magnet %s: %s - loslassen setzt ab': 'Snapping with magnet %s: %s - release to place',
    'Andocken frei %s - loslassen setzt ab': 'Attaching freely %s - release to place',
    'an „%s“': 'to “%s”', 'auf der Platte': 'on the plate',
    'frei (keine Kante in der Nähe)': 'free (no edge nearby)',
    'bündig': 'flush', 'mittig': 'centred', 'Mitte auf Kante': 'centre on edge', 'Kante auf Mitte': 'edge on centre',
    'Kante an Ecke': 'edge at corner', 'Mitte an Ecke': 'centre at corner', 'Raster': 'grid',
    'Angedockt an „%s“': 'Snapped to “%s”', 'Auf die Platte gesetzt': 'Placed on the plate',
    'versenkt in „%s“': 'sunk into “%s”',
}.items():
    EN2.setdefault(_k, _v)

# 0.111.0: technische Zeichnung nach ISO (hc/techdraw.py, Einstellfenster hc/drawingmode.py)
for _k, _v in {
    'durch': 'thru', 'tief': 'deep', '(von unten)': '(from below)', '(von hinten)': '(from the back)', '(von rechts)': '(from the right)',
    'Ecke bei': 'corner at', 'Ellipse': 'Ellipse', 'Senkung': 'Countersink', 'Lochkreis': 'Bolt circle', 'Ellipsoid': 'Ellipsoid',
    'Kuppel': 'Dome', 'hoch': 'high', 'Ring außen': 'Ring outside', 'Wulst': 'section', 'Vierkantrohr, innen': 'Square tube, inside',
    'Kant': 'gon', 'innen gleiches Vieleck': 'same polygon inside', 'Hülle ungedreht': 'envelope unrotated', 'Spitze': 'tip',
    'gedreht': 'rotated', 'Rohr': 'Tube', 'Baugruppe': 'Assembly', 'Format': 'Size', 'Datum': 'Date', 'Erstellt': 'Created',
    'Zeichnungsnummer': 'Drawing number', 'Maßeinheit': 'Unit',
    'Drehung „%s“: zuerst um X, dann Y, dann Z (Weltachsen)': 'Rotation “%s”: first about X, then Y, then Z (world axes)',
    'Fase %s × 45°': 'Chamfer %s × 45°', '(alle Außenkanten)': '(all outer edges)', '(alle Kanten)': '(all edges)',
    'Alle Kanten gefast %s × 45°': 'All edges chamfered %s × 45°', 'Alle Kanten gerundet R%s': 'All edges rounded R%s',
    '„%s“ ist schräg verzerrt (Gruppe ungleich skaliert) – nicht maßlich dargestellt.':
        '“%s” is sheared (group scaled unevenly) – not dimensioned.',
    'Nichts zu zeichnen': 'Nothing to draw', 'Keine Grundformen': 'No basic shapes', 'keine exakte Form': 'no exact shape',
    'Ansicht leer': 'View empty', 'Passt auf kein Blatt': 'Does not fit on any sheet',
    'Ein Blatt nach ISO: Vorderansicht, Draufsicht, Seitenansicht von links, Raumbild,\nBemaßung und Schriftfeld. Vorn ist die Seite zu −Y.':
        'One sheet to ISO: front view, top view, left side view, isometric view,\ndimensions and title block. Front is the side towards −Y.',
    'Werkstoff (optional)': 'Material (optional)', 'Raumbild zeigen': 'Show isometric view',
    'Zeichnung gespeichert: %s (%s, Maßstab %s)': 'Drawing saved: %s (%s, scale %s)',
    'Zeichnung gespeichert (vereinfachte Übersicht - %s): %s': 'Drawing saved (simplified overview - %s): %s',
    'Kant-Kegel': 'gon cone',
    'Zahnrad (HoneyCAD-Form „gear“): %d Zähne, Zahnhöhe-Anteil %s, Bohrung-Anteil %s': 'Gear (HoneyCAD shape “gear”): %d teeth, tooth depth ratio %s, bore ratio %s',
    'Verdrehung %s°': 'twist %s°', 'Zahnrad, %d Zähne': 'Gear, %d teeth', '32-Eck': '32-gon',
    'Sonnenrad': 'Sun gear', 'Planetenrad': 'Planet gear', 'Hohlrad': 'Ring gear', 'gerade': 'spur', 'rechts': 'right', 'links': 'left',
    'schräg β = %s° (%s)': 'helical β = %s° (%s)', 'Pfeilverzahnung β = %s°': 'herringbone β = %s°',
    'Verzahnung „%s“: z = %d, m = %s, α = %s°, %s': 'Gearing “%s”: z = %d, m = %s, α = %s°, %s',
    'Teilkreis Ø%s (Strich-Punkt), Kopfkreis Ø%s, Fußkreis Ø%s, Zahnbreite %s': 'Pitch circle Ø%s (dash-dot), tip Ø%s, root Ø%s, face width %s',
    'Teilkreis Ø%s (Strich-Punkt), Außen-Ø %s, Zahnbreite %s': 'Pitch circle Ø%s (dash-dot), outer Ø %s, face width %s',
    'HoneyCAD-Generator „%s“ (style %s): %s; Drehung um z %s°, Mitte = Hülle': 'HoneyCAD generator “%s” (style %s): %s; rotation about z %s°, centre = envelope',
    'Vorgabe': 'defaults', '(alle Kanten des Teils)': '(all edges of the part)', '(alle freien Kanten des Teils)': '(all free edges of the part)',
    'Gerundete Teile, die in ein Nachbarteil ragen: dort ohne Rundung (das Teil steckt im Nachbarteil)':
        'Rounded parts reaching into a neighbouring part: no rounding there (the part sits inside the neighbour)',
    'Drehungen: zuerst um X, dann Y, dann Z (Weltachsen); Maße der Lage ab Mitte des Teils':
        'Rotations: first about X, then Y, then Z (world axes); positions measured to the centre of the part',
    'Rundungen / Fasen in den Ansichten nicht gezeichnet (Maße siehe Angaben)':
        'Roundings / chamfers not drawn in the views (sizes see notes)',
    'Sechskant SW': 'Hexagon AF', 'Vierkant SW': 'Square AF', 'Abflachung %s': 'flat %s',
    'Drehung um z %s°': 'rotation about z %s°', 'bis in den Hohlraum': 'into the cavity',
    'Schnitte zeigen': 'Show sections',
    'Pfeilverzahnung β = %s° (%s Hälfte %s, %s %s)': 'herringbone β = %s° (%s half %s, %s %s)',
    'untere': 'lower', 'obere': 'upper', 'linke': 'left', 'rechte': 'right', 'vordere': 'front', 'hintere': 'rear',
    'rechtssteigend': 'right-hand', 'linkssteigend': 'left-hand', 'Netz': 'Mesh',
    'HoneyCAD-Generator „%s“ (style %s): %s; %s, Mitte = Hülle': 'HoneyCAD generator “%s” (style %s): %s; %s, centre = envelope',
    'Steigungsrichtung der Sonne (bei Pfeil: ihrer unteren Hälfte). Planeten und Hohlrad bekommen von selbst die Gegenrichtung, damit alles ineinandergreift.':
        'Helix direction of the sun gear (herringbone: of its lower half). Planets and ring gear get the opposite direction by themselves, so everything meshes.',
    # 0.113.0 Gussform
    'Gussform': 'Mold',
    'Gussform: erst ein Objekt wählen - geteilter Block mit Rand, Steckern und Gießlöchern zum Ausgießen (Fenster mit Vorschau und X-Ray)':
        'Mold: select an object first - split block with rim, pins and pour holes for casting (window with preview and X-ray)',
    'Geteilter Block um das Objekt - mit Rand, Steckern und Gießlöchern':
        'Split block around the object - with rim, pins and pour holes',
    'Gussform machen': 'Make mold',
    'Trennfläche': 'Parting plane',
    '%s-Achse': '%s axis',
    'Die Trennfläche steht quer zur %s-Achse': 'The parting plane is perpendicular to the %s axis',
    'Lage (0 = Mitte)': 'Position (0 = center)',
    'Standard: mitten durch das Objekt; die Stelle lässt sich frei verschieben.':
        'Default: through the middle of the object; the position can be moved freely.',
    'Block': 'Block',
    'Abstand zum Objekt': 'Distance to the object',
    'Spiel (Rand und Stecker)': 'Clearance (rim and pins)',
    'Rand (Steg und Stufe)': 'Rim (ridge and step)',
    'Randbreite': 'Rim width',
    'Randhöhe': 'Rim height',
    'Stecker': 'Pins',
    '4 Stecker (gerundet)': '4 pins (rounded)',
    'Ecken': 'Corners',
    'Seitenmitten': 'Side centers',
    'an Hälfte 1': 'on half 1',
    'an Hälfte 2': 'on half 2',
    'Hälfte 1 (orange) bekommt Stecker und Steg, Hälfte 2 (gelb) die Löcher und die Stufe':
        'Half 1 (orange) gets the pins and the ridge, half 2 (yellow) the holes and the step',
    'Hälfte 2 (gelb) bekommt Stecker und Steg, Hälfte 1 (orange) die Löcher und die Stufe':
        'Half 2 (yellow) gets the pins and the ridge, half 1 (orange) the holes and the step',
    'Durchmesser': 'Diameter',
    'Abstand vom Außenrand': 'Distance from the outer edge',
    'Abstand automatisch': 'Automatic distance',
    'So nah wie möglich am Rand; liegt ein Stecker über dem Objekt, rückt er zur nächsten freien Stelle':
        'As close to the edge as possible; if a pin lies over the object, it moves to the next free spot',
    'Die Höhe der Stecker wird berechnet. Im X-Ray: grün = passt, rot = kein Platz.':
        'The pin height is calculated. In X-ray: green = fits, red = no room.',
    'Gießlöcher': 'Pour holes',
    'Größe neuer Löcher (Ø)': 'Size of new holes (Ø)',
    '+ Gießloch hinzufügen': '+ Add pour hole',
    'Neues Loch mit der eingestellten Größe - Seite und Lage danach wählen':
        'New hole with the set size - choose side and position afterwards',
    'Gießloch %d': 'Pour hole %d',
    'Lage %s': 'Position %s',
    'Gießloch %d entfernen': 'Remove pour hole %d',
    'Lage 0 / 0 = mitten auf das Objekt (entlang der Schnittachse: auf die Trennfläche). Die Löcher werden aus der zusammengesetzten Form geschnitten - sie passen an beiden Hälften, Rand und Stecker verdecken sie nicht.':
        'Position 0 / 0 = aimed at the middle of the object (along the cut axis: on the parting plane). The holes are cut from the assembled mold - they fit on both halves, rim and pins do not cover them.',
    'Ablage': 'Placement',
    'Beide Hälften liegen danach mit der offenen Seite nach oben nebeneinander rechts neben dem Objekt - fertig zum Drucken. Das Objekt bleibt unverändert.':
        'Afterwards both halves lie side by side, open side up, to the right of the object - ready to print. The object stays unchanged.',
    'Der Block umschließt das Objekt mit wenig Abstand und wird an der Trennfläche geteilt. „X-Ray“ zeigt durch die Form: grün = Stecker passt, blau = Gießloch, rot = da stimmt etwas nicht.':
        'The block encloses the object with a small distance and is split at the parting plane. “X-Ray” shows through the mold: green = pin fits, blue = pour hole, red = something is wrong.',
    'Hälften': 'Halves',
    'Gussform: zuerst genau ein Objekt wählen (kein Loch)': 'Mold: first select exactly one object (not a hole)',
    'Gussform: das Objekt dieser Form gibt es nicht mehr - wähle ein Objekt für eine neue Form':
        'Mold: the object of this mold no longer exists - select an object for a new mold',
    'Das Objekt der Gussform fehlt.': 'The object of the mold is missing.',
    'Block %s × %s × %s mm, Hälften %s / %s mm dick': 'Block %s × %s × %s mm, halves %s / %s mm thick',
    'Stecker Ø %s mm, %s mm hoch (berechnet) - Löcher Ø %s mm, %s mm tief':
        'Pins Ø %s mm, %s mm high (calculated) - holes Ø %s mm, %s mm deep',
    'Stecker %s zur Seite gerückt (Objekt im Weg)': 'Pins %s moved aside (object in the way)',
    'Gießlöcher: %d': 'Pour holes: %d',
    'Gussform entsteht …': 'Making the mold …',
    'Die Gussform ließ sich nicht machen (%s).': 'The mold could not be made (%s).',
    'Gussform: %s': 'Mold: %s',
    'Gussform: beide Hälften liegen rechts neben „%s“, offene Seite oben':
        'Mold: both halves lie to the right of “%s”, open side up',
    'bitte prüfen: %s': 'please check: %s',
    '%s Gussform %d': '%s mold %d', '%s Gussform Außenwand': '%s mold outer wall',
    '%s Gussform 1a': '%s mold 1a', '%s Gussform 1b': '%s mold 1b', '%s Gussform 2a': '%s mold 2a', '%s Gussform 2b': '%s mold 2b',
    'Das Objekt ist leer.': 'The object is empty.',
    'Der Schnitt liegt zu nah an der Außenseite des Blocks - Lage näher zur Mitte schieben.':
        'The cut is too close to the outside of the block - move the position closer to the middle.',
    'Der Schnitt trifft das Objekt nicht - es liegt ganz in einer Hälfte.':
        'The cut does not hit the object - it lies entirely in one half.',
    'Randhöhe auf %s mm verringert (die Hälfte ist zu dünn).': 'Rim height reduced to %s mm (the half is too thin).',
    'Der Rand liegt sehr nah am Objekt (weniger als 1 mm Wand) - Abstand zum Objekt vergrößern.':
        'The rim is very close to the object (less than 1 mm wall) - increase the distance to the object.',
    'Für Stecker ist die Hälfte zu dünn - die Form hat keine Stecker.':
        'The half is too thin for pins - the mold has no pins.',
    'Die Stecker sind zu groß für die Trennfläche - kleinere Stecker wählen.':
        'The pins are too big for the parting plane - choose smaller pins.',
    'Stecker %d findet keinen Platz neben dem Objekt - Abstand zum Objekt vergrößern oder kleinere Stecker.':
        'Pin %d finds no room beside the object - increase the distance to the object or use smaller pins.',
    'Gießloch %d liegt nicht ganz auf der Außenseite - Lage ändern.':
        'Pour hole %d is not fully on the outside - change its position.',
    'Gießloch %d trifft das Objekt nicht - Lage ändern (X-Ray zeigt es rot).':
        'Pour hole %d does not hit the object - change its position (X-ray shows it in red).',
    'Gießloch %d liegt am Rand des Objekts und ist nur teilweise offen.':
        'Pour hole %d lies at the edge of the object and is only partly open.',
    'Gießloch %d schneidet Stecker %d - eines von beiden verschieben.': 'Pour hole %d cuts pin %d - move one of them.',
    'Eine Hälfte ist leer - Lage des Schnitts ändern.': 'One half is empty - change the position of the cut.',
    'Die Gussform ließ sich nicht sauber rechnen.': 'The mold could not be calculated cleanly.',
    # 0.116.2 Schnitt verschiebbar, Sechskant-Passstifte, Toleranz des Gewindes
    'So viel größer als das Ventilgewinde wird das Gewinde der Kappe gedruckt (im Durchmesser). Vorgabe 0.15 mm wie bei den anderen Gewinden; klemmt die Probe, mehr Spiel geben.':
        "The cap's thread is printed this much larger than the valve thread (in diameter). Default 0.15 mm as with the other threads; if the test piece binds, give more clearance.",
    'Toleranz des Gewindes (Spiel)':
        'Thread tolerance (clearance)',
    'Lage des Schnitts (0 = durch die Kappe)':
        'Cut position (0 = through the cap)',
    'Hälften: „Quer zu X“ gibt eine linke und eine rechte Hälfte, „Quer zu Y“ eine vordere und eine hintere. Die Vorschau zeigt die Schnittfläche orange und die Hälften in zwei Tönen. Beide liegen danach mit der Schnittfläche nach unten (ohne Stützen drucken) und werden zusammengeklebt.':
        'Halves: “Across X” gives a left and a right half, “Across Y” a front and a back half. The preview shows the cut face in orange and the halves in two shades. Both then lie with the cut face down (print without supports) and are glued together.',
    'Passstifte (Sechskant)':
        'Dowel pins (hexagonal)',
    'Schlüsselweite der Stifte':
        'Pin width across flats',
    'Spiel der Stifte (je Seite)':
        'Pin clearance (per side)',
    'Sechskant-Stifte richten die Hälften beim Kleben aus und verdrehen nicht. Es kommen zwei, wenn Platz ist - nur dort, wo die Löcher mit Wand ganz in der Figur bleiben (sie stoßen nirgends durch). Die Stifte liegen bei den Teilen.':
        'Hexagonal pins align the halves when gluing and do not twist. Two are placed if there is room - only where the holes stay completely inside the figure with a wall around them (they never break through). The pins come with the parts.',
    'Der Schnitt liegt neben der Figur - „Lage des Schnitts“ ändern.':
        'The cut lies beside the figure - change the “Cut position”.',
    'Schnitt quer zu %s bei %s mm (%s mm neben der Kappe)':
        'Cut across %s at %s mm (%s mm beside the cap)',
    'Passstifte: %d × Sechskant SW %s mm, %s mm lang - Löcher SW %s mm, je %s mm tief':
        'Dowel pins: %d × hexagon AF %s mm, %s mm long - holes AF %s mm, %s mm deep each',
    'Nur %d Passstift(e) passen, ohne die Figur zu durchstoßen - Schnitt verschieben oder kleinere Stifte.':
        'Only %d dowel pin(s) fit without breaking through the figure - move the cut or use smaller pins.',
    # 0.116.1 Ventilkappe in Figur, Passstifte
    'Passstifte':
        'Dowel pins',
    'Ventilkappe mit echtem Gewinde für Autoventil (Schrader), Dunlop- oder Presta-Ventil. Eine Ventilkappe in eine Figur einbauen: Figur wählen und die Kachel „Ventilkappe in Figur“ anklicken.':
        'Valve cap with a real thread for a car valve (Schrader), Dunlop or Presta valve. To build a valve cap into a figure: select the figure and click the tile “Valve cap in figure”.',
    'Eine Ventilkappe in eine Figur einbauen: Figur wählen und im Ordner „Ventilkappen“ die Kachel „Ventilkappe in Figur“ anklicken.':
        'To build a valve cap into a figure: select the figure and click the tile “Valve cap in figure” in the folder “Valve caps”.',
    'Einbau':
        'Installation',
    'Gewinde direkt':
        'Thread directly',
    'Kappe separat':
        'Separate cap',
    'Gewinde direkt: das Gewinde wird in die Figur geschnitten - die Figur aufrecht drucken. Kappe separat: eine Kappe mit dem Gewinde wird für sich gedruckt (so wird das Gewinde am saubersten); in der Figur entsteht ihre Form mit Spiel zum Einkleben.':
        'Thread directly: the thread is cut into the figure - print the figure upright. Separate cap: a cap with the thread is printed on its own (that gives the cleanest thread); the figure gets its shape with clearance for gluing it in.',
    'Spiel um die Kappe (zum Einkleben)':
        'Clearance around the cap (for gluing)',
    'Gedruckt':
        'Printed',
    'Filament 1.75 mm':
        'Filament 1.75 mm',
    'Durchmesser der Passstifte':
        'Diameter of the dowel pins',
    'Passstifte richten die Hälften beim Kleben aus: gedruckte Stifte liegen bei den Teilen; für Filament-Stifte Stücke von 1.75-mm-Filament abschneiden (Länge unter der Vorschau).':
        'Dowel pins align the halves when gluing: printed pins come with the parts; for filament pins cut pieces of 1.75 mm filament (length below the preview).',
    '%s (mit Ventilkappe)':
        '%s (with valve cap)',
    '%s (mit Ventilkappe, Hälfte 1)':
        '%s (with valve cap, half 1)',
    '%s (mit Ventilkappe, Hälfte 2)':
        '%s (with valve cap, half 2)',
    '%s (Kappe mit Gewinde)':
        '%s (threaded cap)',
    '%s (Passstift)':
        '%s (dowel pin)',
    'Kappe: Sechskant %s mm, %s mm hoch - Form in der Figur %s mm (Spiel %s mm)':
        'Cap: hexagon %s mm, %s mm high - shape in the figure %s mm (clearance %s mm)',
    'Gewinde direkt in der Figur: %s mm lang, Hohlraum %s mm tief':
        'Thread directly in the figure: %s mm long, cavity %s mm deep',
    'Für Passstifte ist auf der Schnittfläche kein Platz.':
        'There is no room for dowel pins on the cut face.',
    'Passstifte: %d Stück 1.75-mm-Filament, je %s mm lang abschneiden':
        'Dowel pins: %d pieces of 1.75 mm filament, cut each %s mm long',
    'Passstifte: %d × Ø %s mm, %s mm lang (Löcher je %s mm tief)':
        'Dowel pins: %d × Ø %s mm, %s mm long (holes %s mm deep each)',
    'Ventilkappe in Figur einbauen':
        'Build valve cap into figure',
    'Gewinde für das Reifenventil - direkt in der Figur oder als Kappe zum Einkleben':
        'Thread for the tyre valve - directly in the figure or as a cap to glue in',
    'Einbauen':
        'Build in',
    'Unten in die Figur kommt das Gewinde für das Reifenventil. „Von unten“ zeigt das Loch und die Kappe darunter, „X-Ray“ das Ventil (gelb-braun) in der Figur.':
        'The thread for the tyre valve goes into the bottom of the figure. “From below” shows the hole and the cap underneath, “X-Ray” the valve (yellow-brown) inside the figure.',
    'Die Figur wird an ihrem Platz ersetzt (Hälften liegen dort mit der Schnittfläche unten); Kappe und Stifte liegen rechts daneben. Das Original bleibt ausgeblendet im Projekt - später Teil wählen und die Kachel erneut anklicken, dann lässt sich alles ändern.':
        'The figure is replaced in its place (halves lie there with the cut face down); cap and pins lie to the right. The original stays hidden in the project - later select a part and click the tile again to change everything.',
    'Ventilkappe in Figur: erst eine Figur auswählen, dann die Kachel anklicken':
        'Valve cap in figure: first select a figure, then click the tile',
    'Ventilkappe in „%s“ eingebaut - das Original ist ausgeblendet (zum Ändern: Teil wählen, Kachel anklicken)':
        'Valve cap built into “%s” - the original is hidden (to change: select a part, click the tile)',
    'Ventilkappe in Figur':
        'Valve cap in figure',
    'Ventilkappe in Figur: Figur wählen und die Kachel anklicken (nicht ziehen)':
        'Valve cap in figure: select a figure and click the tile (do not drag)',
    # 0.116.0 Schraubdom, Ventilkappe
    'Schraubdom':
        'Screw boss',
    'Schraubdom: ein runder Dom für eine Schraube M1 bis M12 - mit gedrucktem Gewinde, Bohrung für einen Gewindeeinsatz, Kernloch für eine selbstschneidende Schraube, eingelegter Mutter oder als Durchgangsloch. Hohlkehle, Rippen und Grundplatte machen ihn stabil.':
        'Screw boss: a round boss for a screw M1 to M12 - with a printed thread, a hole for a threaded insert, a pilot hole for a self-tapping screw, an inserted nut or as a through hole. Fillet, ribs and base plate make it sturdy.',
    'Aufrecht drucken (Loch oben), ohne Stützen. Gewindeeinsätze mit dem Lötkolben gerade einschmelzen (bei PLA etwa 220 °C). Mutter: von unten einlegen, bevor das Teil montiert wird.':
        'Print upright (hole on top), without supports. Melt threaded inserts in straight with a soldering iron (around 220 °C for PLA). Nut: insert it from below before the part is assembled.',
    'So viel größer werden gedrucktes Gewinde, Kernloch, Durchgangsloch und Mutterfalle (im Durchmesser). Die Bohrung für Gewindeeinsätze bleibt beim Tabellenmaß - der Einsatz braucht Übermaß.':
        'Printed thread, pilot hole, through hole and nut trap get this much larger (in diameter). The hole for threaded inserts keeps the table size - the insert needs interference.',
    'Gewinde gedruckt':
        'Printed thread',
    'Gewindeeinsatz':
        'Threaded insert',
    'Kernloch':
        'Pilot hole',
    'Durchgangsloch':
        'Through hole',
    'Gewinde gedruckt: die Schraube greift direkt (ab M3, besser ab M4). Gewindeeinsatz: Messinghülse mit dem Lötkolben einschmelzen - hält am besten. Kernloch: die Schraube schneidet sich ihr Gewinde selbst. Mutter: wird von unten eingelegt. Durchgangsloch: die Schraube geht hindurch.':
        'Printed thread: the screw grips directly (from M3, better from M4). Threaded insert: melt in a brass insert with a soldering iron - holds best. Pilot hole: the screw cuts its own thread. Nut: inserted from below. Through hole: the screw goes through.',
    'Bohrung für den Einsatz (0 = Tabelle)':
        'Hole for the insert (0 = table)',
    'Tiefe für den Einsatz (0 = Tabelle)':
        'Depth for the insert (0 = table)',
    'Schlüsselweite der Mutter (0 = Tabelle)':
        'Nut width across flats (0 = table)',
    'Höhe der Mutter (0 = Tabelle)':
        'Nut height (0 = table)',
    'Lochtiefe (0 = 2 × Schraube)':
        'Hole depth (0 = 2 × screw)',
    'Dom':
        'Boss',
    'Außendurchmesser (0 = von selbst)':
        'Outer diameter (0 = automatic)',
    'Fase oben':
        'Chamfer on top',
    'Hohlkehle am Fuß':
        'Fillet at the base',
    'Rippen':
        'Ribs',
    'Drei':
        'Three',
    'Vier':
        'Four',
    'Sechs':
        'Six',
    'Rippendicke':
        'Rib thickness',
    'Rippenlänge':
        'Rib length',
    'Rippenhöhe':
        'Rib height',
    'Breite der Platte':
        'Plate width',
    'Ventilkappe':
        'Valve cap',
    'Ventilkappe mit echtem Gewinde für Autoventil (Schrader), Dunlop- oder Presta-Ventil. Für eine Figur als Kappe: Objekt wählen und die Kachel „Figur als Ventilkappe“ anklicken.':
        'Valve cap with a real thread for a car valve (Schrader), Dunlop or Presta valve. For a figure as a cap: select the object and click the tile “Figure as valve cap”.',
    'Flache Kappe mit dem Deckel nach unten drucken (die Öffnung zeigt nach oben, das Gewinde steht senkrecht), gewölbte auf der Öffnung. Feines Gewinde: 0.1 bis 0.12 mm Schichthöhe. Erst eine Kappe zur Probe drucken und am Ventil ausprobieren.':
        'Print a flat cap with its top facing down (the opening points up, the thread stands vertically), a domed one on its opening. Fine thread: 0.1 to 0.12 mm layer height. Print one cap as a test first and try it on the valve.',
    'So viel größer als das Ventilgewinde wird das Gewinde der Kappe gedruckt (im Durchmesser). 0.3 mm passt meist; klemmt die Probe, mehr Spiel geben.':
        "The cap's thread is printed this much larger than the valve thread (in diameter). 0.3 mm usually fits; if the test piece binds, give more clearance.",
    'Ventil':
        'Valve',
    'Autoventil (AV)':
        'Car valve (AV)',
    'Dunlop (DV)':
        'Dunlop (DV)',
    'Presta (SV)':
        'Presta (SV)',
    'Eigenes':
        'Custom',
    'Autoventil: Auto, Motorrad, Mountainbike. Dunlop: Blitzventil am Holland- und Stadtrad. Presta: Rennrad (Sclaverand, französisches Ventil) - die Kappe sitzt auf dem Gewinde am Schaft; „Presta glatt“ für Ventile ohne Gewinde am Schaft (Kappe auf der Spitze). Ein anderes Ventil: „Eigenes“ und Gewinde messen.':
        'Car valve: car, motorcycle, mountain bike. Dunlop: Woods valve on Dutch and city bikes. Presta: road bike (Sclaverand, French valve) - the cap sits on the thread of the stem; “Presta smooth” for valves without a thread on the stem (cap on the tip). Another valve: “Custom” and measure the thread.',
    'Innen':
        'Inside',
    'Gewindelänge (0 = Richtwert)':
        'Thread length (0 = guide value)',
    'Innentiefe (0 = Richtwert)':
        'Inner depth (0 = guide value)',
    'Geriffelt':
        'Knurled',
    'Für eine Figur als Ventilkappe: Objekt wählen und im Ordner „Ventilkappen“ die Kachel „Figur als Ventilkappe“ anklicken.':
        'For a figure as a valve cap: select the object and click the tile “Figure as valve cap” in the folder “Valve caps”.',
    'Kappe':
        'Cap',
    'Einsatz zum Einkleben':
        'Insert to glue in',
    'Gewinde im Objekt':
        'Thread in the object',
    'Einsatz: ein kleiner Sechskant mit dem Gewinde wird für sich gedruckt (das Gewinde wird so am saubersten) und in das Loch der Figur geklebt. Gewinde im Objekt: ohne Kleben - die Figur dann aufrecht drucken.':
        'Insert: a small hexagon with the thread is printed on its own (that gives the cleanest thread) and glued into the hole of the figure. Thread in the object: no gluing - then print the figure upright.',
    'Spiel im Gewinde':
        'Thread clearance',
    'Klebespalt am Einsatz':
        'Glue gap around the insert',
    'Lage':
        'Position',
    'Verschieben in X':
        'Move in X',
    'Verschieben in Y':
        'Move in Y',
    'Sockel unter dem Objekt':
        'Base under the object',
    'Die Kappe sitzt unten dort, wo die Figur über die ganze Lochhöhe Material hat - möglichst in der Mitte. Steht sie auf Beinen oder ist sie unten zu schmal, gibt ein Sockel Halt.':
        'The cap sits at the bottom where the figure has material over the whole hole height - in the middle if possible. If it stands on legs or is too narrow at the bottom, a base gives it support.',
    'Höhe der Figur (0 = wie sie ist)':
        'Height of the figure (0 = as it is)',
    'Quer zu X':
        'Across X',
    'Quer zu Y':
        'Across Y',
    'Hälften: Schnitt durch die Achse der Kappe - „Quer zu X“ gibt eine linke und eine rechte Hälfte. Beide liegen mit der Schnittfläche nach unten (ohne Stützen drucken) und werden zusammengeklebt.':
        'Halves: cut through the axis of the cap - “Across X” gives a left and a right half. Both lie with the cut face down (print without supports) and are glued together.',
    'Autoventil (Schrader)':
        'Car valve (Schrader)',
    'Dunlop-/Blitzventil':
        'Dunlop/Woods valve',
    'Presta-/Sclaverand-Ventil':
        'Presta/Sclaverand valve',
    'Eigenes Gewinde':
        'Custom thread',
    '%s (Ventilkappe)':
        '%s (valve cap)',
    '%s (Ventilkappe, Hälfte 1)':
        '%s (valve cap, half 1)',
    '%s (Ventilkappe, Hälfte 2)':
        '%s (valve cap, half 2)',
    '%s (Einsatz mit Gewinde)':
        '%s (threaded insert)',
    ' (ruthex)':
        ' (ruthex)',
    'Der Schraubdom ließ sich mit diesen Maßen nicht aufbauen.':
        'The screw boss could not be built with these dimensions.',
    'Gedruckte Gewinde unter M3 halten kaum - nimm einen Gewindeeinsatz oder ein Kernloch.':
        'Printed threads below M3 hardly hold - use a threaded insert or a pilot hole.',
    'Die Schraube schneidet sich ihr Gewinde selbst - am besten eine Kunststoff- oder Blechschraube; eine metrische Schraube hält in PLA/PETG für wenige Male Ein- und Ausschrauben.':
        'The screw cuts its own thread - ideally a plastic or sheet-metal screw; a metric screw holds in PLA/PETG for a few times of screwing in and out.',
    'Das Loch ist tiefer als der Dom hoch ist - es geht ganz durch.':
        'The hole is deeper than the boss is high - it goes all the way through.',
    'Sehr schlanker Dom (höher als 3 × sein Durchmesser) - Rippen geben Halt.':
        'Very slender boss (taller than 3 × its diameter) - ribs give support.',
    'Durchgangsloch Ø %s mm (ISO 273 mittel)':
        'Through hole Ø %s mm (ISO 273 medium)',
    'Der Außendurchmesser ist zu klein für das Loch: mindestens %s mm.':
        'The outer diameter is too small for the hole: at least %s mm.',
    'Die Wand um das Loch ist nur %s mm dick (empfohlen %s mm) - Außendurchmesser vergrößern.':
        'The wall around the hole is only %s mm thick (recommended %s mm) - increase the outer diameter.',
    '%s × %s (Regelgewinde)':
        '%s × %s (coarse thread)',
    'Ø %s × %s mm, Wand %s mm':
        'Ø %s × %s mm, wall %s mm',
    'gedrucktes Gewinde %s × %s, %s mm tief':
        'printed thread %s × %s, %s mm deep',
    'Für %s sind keine Maße für Gewindeeinsätze hinterlegt - Bohrung und Tiefe aus dem Datenblatt deines Einsatzes eintragen.':
        'No threaded-insert dimensions are stored for %s - enter hole and depth from the data sheet of your insert.',
    'Bohrung für den Einsatz Ø %s × %s mm%s':
        'Hole for the insert Ø %s × %s mm%s',
    'Kernloch Ø %s mm (+ Spiel), %s mm tief':
        'Pilot hole Ø %s mm (+ clearance), %s mm deep',
    'Für %s ist keine Mutter hinterlegt - Schlüsselweite und Höhe deiner Mutter eintragen.':
        'No nut is stored for %s - enter width across flats and height of your nut.',
    'Mutter SW %s × %s mm von unten, Durchgang Ø %s mm':
        'Nut AF %s × %s mm from below, through hole Ø %s mm',
    'Feines Gewinde (Steigung %s mm): mit 0.1 bis 0.12 mm Schichthöhe drucken.':
        'Fine thread (pitch %s mm): print with 0.1 to 0.12 mm layer height.',
    'Für %s lässt sich kein Gewinde drucken - nimm ein Kernloch, eine Mutter oder ein Durchgangsloch.':
        'A thread cannot be printed for %s - use a pilot hole, a nut or a through hole.',
    '%s mm, Steigung %s mm':
        '%s mm, pitch %s mm',
    '%s (ISO 4570): Ø %s mm, Steigung %s mm':
        '%s (ISO 4570): Ø %s mm, pitch %s mm',
    'Presta glatt (5V2)':
        'Presta smooth (5V2)',
    'Presta-Ventil ohne Gewinde am Schaft':
        'Presta valve without thread on the stem',
    'Gewinde der Kappe':
        'Cap thread',
    'Kern Ø %s · Flanken Ø %s · Grund Ø %s mm':
        'minor Ø %s · pitch Ø %s · major Ø %s mm',
    'Presta ohne Gewinde am Schaft: die Kappe sitzt auf der Spitze (5V2) - an deinem Ventil nachprüfen.':
        'Presta without thread on the stem: the cap sits on the tip (5V2) - check on your valve.',
    'Weniger als 0.15 mm Spiel: gedruckte Feingewinde klemmen leicht - erst eine Kappe zur Probe drucken.':
        'Less than 0.15 mm clearance: printed fine threads tend to bind - print one cap as a test first.',
    'Eigenes Gewinde: Durchmesser und Steigung am Ventil messen (Gewindelehre oder Messschieber).':
        'Custom thread: measure diameter and pitch on the valve (thread gauge or caliper).',
    'Das Loch ließ sich nicht in das Objekt schneiden.':
        'The hole could not be cut into the object.',
    'Wand um das Loch: %s':
        'Wall around the hole: %s',
    'Der Außendurchmesser ist zu klein: mindestens %s mm (%s mm Wand um das Gewinde).':
        'The outer diameter is too small: at least %s mm (%s mm wall around the thread).',
    'Dunlop: die Kappe sitzt oben auf dem Ventileinsatz (wie bei Presta, 5V2) - an deinem Ventil nachprüfen.':
        'Dunlop: the cap sits on top of the valve insert (as with Presta, 5V2) - check it on your valve.',
    'Ø %s × %s mm, innen %s mm tief, Gewinde %s mm lang':
        'Ø %s × %s mm, %s mm deep inside, thread %s mm long',
    'Über dieser Stelle ist kein Material für den Sockel - Lage verschieben.':
        'There is no material above this spot for the base - move the position.',
    'Einsatz: Sechskant %s mm, %s mm hoch - Loch %s mm (Klebespalt %s mm)':
        'Insert: hexagon %s mm, %s mm high - hole %s mm (glue gap %s mm)',
    'Gewinde im Objekt: %s mm lang, Hohlraum %s mm tief':
        'Thread in the object: %s mm long, cavity %s mm deep',
    'Objekt auf %s %% skaliert':
        'Object scaled to %s %%',
    'reicht':
        'sufficient',
    'zu dünn':
        'too thin',
    'Figur als Ventilkappe':
        'Figure as valve cap',
    'Gewinde für das Reifenventil - mit Einsatz oder direkt im Objekt':
        'Thread for the tyre valve - with an insert or directly in the object',
    'Ventilkappe machen':
        'Make valve cap',
    'Unten in das Objekt kommt das Gewinde für die Ventilkappe. „Von unten“ zeigt das Loch und den Einsatz darunter, „X-Ray“ das Ventil (gelb-braun) in der Kappe.':
        'The thread for the valve cap goes into the bottom of the object. “From below” shows the hole and the insert underneath, “X-Ray” the valve (yellow-brown) inside the cap.',
    'Ansicht':
        'View',
    'Von unten':
        'From below',
    'Das Objekt bleibt unverändert. Die Figur (oder ihre Hälften) und der Einsatz liegen danach rechts daneben, so wie sie gedruckt werden: die Figur aufrecht, Hälften mit der Schnittfläche unten, der Einsatz mit dem Deckel unten.':
        'The object stays unchanged. The figure (or its halves) and the insert then lie to the right of it, the way they are printed: the figure upright, halves with the cut face down, the insert with its top down.',
    'Ventilkappe entsteht …':
        'Making valve cap …',
    'Figur als Ventilkappe: zuerst genau ein Objekt wählen (kein Loch), dann die Kachel anklicken':
        'Figure as valve cap: first select exactly one object (not a hole), then click the tile',
    'Das Objekt der Ventilkappe fehlt.':
        'The object of the valve cap is missing.',
    'Ventilkappe: die Teile liegen rechts neben „%s“, fertig zum Drucken':
        'Valve cap: the parts lie to the right of “%s”, ready to print',
    'Ventilkappe: das Ausgangsobjekt gibt es nicht mehr - wähle ein Objekt für eine neue Kappe':
        'Valve cap: the source object no longer exists - select an object for a new cap',
    'Schraubdom mit Gewinde':
        'Screw boss with thread',
    'Schraubdom für Mutter':
        'Screw boss for a nut',
    'Ventilkappen':
        'Valve caps',
    'Um das Loch fehlt Material (%d %% der Wand) - Sockel einschalten oder Lage verschieben.':
        'Material is missing around the hole (%d %% of the wall) - switch on the base or move the position.',
    'Das Objekt ist niedriger als das Loch (%s mm) - Höhe vergrößern oder Sockel einschalten.':
        'The object is lower than the hole (%s mm) - increase the height or switch on the base.',
    'Die Ventilkappe ließ sich nicht machen (%s).':
        'The valve cap could not be made (%s).',
    # 0.115.1 QR-Code: Escape-Sequenzen
    'Escape-Sequenzen berücksichtigen':
        'Interpret escape sequences',
    '\\F für FNC1, \\t für TAB, \\n für ENTER (\\\\ für einen Backslash)':
        '\\F for FNC1, \\t for TAB, \\n for ENTER (\\\\ for a backslash)',
    'Kennung':
        'Identifier',
    'GS1 - FNC1 am Anfang':
        'GS1 - FNC1 at the start',
    # 0.115.0 QR-Code, Hirth-Verzahnung
    'Hirth-Verzahnung':
        'Hirth coupling',
    'Hirth-Verzahnung: Stirnzähne, die zur Mitte zusammenlaufen - zwei gleiche Scheiben greifen ineinander, zentrieren sich selbst und übertragen Drehmoment. Für Gelenke, die in Stufen einrasten, Kupplungen und Verstellungen.':
        'Hirth coupling: face teeth that converge towards the centre - two identical discs mesh, centre themselves and transmit torque. For joints that lock in steps, couplings and adjusters.',
    'Mit den Zähnen nach oben drucken, ohne Stützen. Beide Scheiben sind gleich - einfach zweimal drucken; das Gegenstück wird umgedreht aufgesetzt. Eine Schraube durch die Bohrung hält sie zusammen.':
        'Print with the teeth facing up, without supports. Both discs are identical - simply print twice; the counterpart is placed on top upside down. A screw through the bore holds them together.',
    'So viel Luft bleibt senkrecht zu den Flanken zwischen den beiden Scheiben. 0.1 bis 0.2 mm: sie sitzen ohne Wackeln, wenn eine Schraube sie zusammenzieht.':
        'This much air remains perpendicular to the flanks between the two discs. 0.1 to 0.2 mm: they sit without wobbling when a screw pulls them together.',
    'Symmetrisch':
        'Symmetric',
    'Sägezahn':
        'Sawtooth',
    'Neigung der steilen Flanke':
        'Tilt of the steep flank',
    'Steile Flanke auf der anderen Seite':
        'Steep flank on the other side',
    'Zahnhöhe am Rand':
        'Tooth height at the rim',
    'Die Zähne werden nach außen höher, alle Flanken haben dieselbe Neigung. Den Flankenwinkel zeigt die Vorschau. Sägezahn: wie eine Ratsche - in die eine Richtung rastet es über, in die andere sperrt es.':
        'The teeth get higher towards the outside, all flanks have the same slope. The preview shows the flank angle. Sawtooth: like a ratchet - it clicks over in one direction and locks in the other.',
    'Gegenstück dazu':
        'Add counterpart',
    'QR-Code':
        'QR code',
    'QR-Code aus Text oder Webadresse - nur der Code, erhaben auf einer Platte (zweifarbig für den Mehrfarbdruck) oder in die Platte graviert.':
        'QR code from text or a web address - just the code, raised on a plate (two colours for multicolour printing) or engraved into the plate.',
    'Flach drucken. Erhaben: Platte hell, Code dunkel - beim Mehrfarbdruck den Code als eigenes Teil abtrennen („Objekte separieren“) oder ab der Codehöhe einen Filamentwechsel einstellen. Graviert: die Vertiefung ausmalen oder per Filamentwechsel füllen. Danach mit dem Handy testen.':
        'Print flat. Raised: plate light, code dark - for multicolour printing split the code off as its own part (“Separate objects”) or set a filament change at the code height. Engraved: paint the recess or fill it with a filament change. Then test it with your phone.',
    'Text oder Adresse':
        'Text or address',
    'Webadresse, Text, WLAN-Zugang (WIFI:T:WPA;S:Name;P:Passwort;;) oder Kontakt - so, wie ihn das Handy lesen soll. Die Vorschau zeigt, wie viele Bytes passen.':
        'Web address, text, Wi-Fi access (WIFI:T:WPA;S:Name;P:Password;;) or contact - exactly as the phone should read it. The preview shows how many bytes fit.',
    'Fehlerkorrektur':
        'Error correction',
    'Eine höhere Stufe wird noch gelesen, wenn ein Teil des Codes verschmutzt oder beschädigt ist, braucht aber mehr Module.':
        'A higher level can still be read when part of the code is dirty or damaged, but needs more modules.',
    'Bauart':
        'Design',
    'Nur Code':
        'Code only',
    'Graviert':
        'Engraved',
    'Modulgröße':
        'Module size',
    'Breite des Codes':
        'Width of the code',
    'Ruhezone (4 Module Rand)':
        'Quiet zone (4-module margin)',
    'Scanner brauchen rundum einen leeren Rand von 4 Modulen - hier der Rand der Platte.':
        'Scanners need an empty margin of 4 modules all around - here the edge of the plate.',
    'Höhen':
        'Heights',
    'Höhe des Codes':
        'Height of the code',
    'Gravurtiefe':
        'Engraving depth',
    'Eckenradius der Platte':
        'Corner radius of the plate',
    'Gib einen Text für den Code ein.':
        'Enter a text for the code.',
    'Module unter 0.8 mm lassen sich schwer lesbar drucken - eine Faustregel, keine Garantie. Mach den Code breiter, kürze den Text oder senke die Fehlerkorrektur.':
        'Modules below 0.8 mm are hard to print legibly - a rule of thumb, not a guarantee. Make the code wider, shorten the text or lower the error correction.',
    'Module':
        'Modules',
    'Ein Code ohne Platte hat keinen eigenen Rand: lass 4 Module rundherum frei.':
        'A code without a plate has no margin of its own: leave 4 modules free all around.',
    'Platte':
        'Plate',
    'Zu lang: %d von höchstens %d Byte. Kürze den Text oder wähle eine niedrigere Fehlerkorrektur.':
        'Too long: %d of at most %d bytes. Shorten the text or choose a lower error correction.',
    '%d von %d Byte (Version %d)':
        '%d of %d bytes (version %d)',
    '%d × %d, je %s mm - Code %s × %s mm':
        '%d × %d, %s mm each - code %s × %s mm',
    'noch lesbar, wenn %d %% des Codes beschädigt sind':
        'still readable when %d %% of the code is damaged',
    '%s × %s × %s mm, Rand %s mm':
        '%s × %s × %s mm, margin %s mm',
    'Die Gravur muss mindestens 0.2 mm flacher sein als die Platte.':
        'The engraving must be at least 0.2 mm shallower than the plate.',
    'QR-Platte':
        'QR plate',
    '%s° zwischen den Flanken am Rand. Eine Kopie, um 180° um X gedreht, greift hinein - alle %s°.':
        '%s° between the flanks at the rim. A copy rotated 180° about X meshes with it - every %s°.',
    'Flache Flanke %s° zur Fläche am Rand. Eine Kopie, um 180° um X gedreht, greift hinein - alle %s°.':
        'Flat flank %s° to the face at the rim. A copy rotated 180° about X meshes with it - every %s°.',
    'Der Innendurchmesser der Zähne muss mindestens 4 mm kleiner sein als der Außendurchmesser.':
        'The inner diameter of the teeth must be at least 4 mm smaller than the outer diameter.',
    'Die Bohrung ist zu groß für die Scheibe.':
        'The bore is too big for the disc.',
    'Die Hirth-Verzahnung ließ sich mit diesen Maßen nicht aufbauen.':
        'The Hirth coupling could not be built with these dimensions.',
    'Die Flanken sind sehr steil - die Teile drücken sich unter Last auseinander. Mehr Zähne oder weniger Zahnhöhe.':
        'The flanks are very steep - the parts push each other apart under load. More teeth or less tooth height.',
    'Die Flanken sind sehr flach - die Verbindung rutscht unter Drehmoment leicht durch. Weniger Zähne oder mehr Zahnhöhe.':
        'The flanks are very flat - the coupling slips easily under torque. Fewer teeth or more tooth height.',
    'Flanken':
        'Flanks',
    '%d, Teilung %s°':
        '%d, pitch %s°',
    'dasselbe Teil, um 180° um X gedreht; Spiel %s mm senkrecht zu den Flanken':
        'the same part, rotated 180° about X; clearance %s mm perpendicular to the flanks',
    'Hirth-Scheibe':
        'Hirth disc',
    'Hirth-Scheibe (Gegenstück)':
        'Hirth disc (counterpart)',
    'QR Code':
        'QR codes',
    # 0.114.1 Rastscharnier, Finger, X-Ray
    'Für Schraubenlöcher sind die Finger zu schmal - weniger Knöchel oder kleinere Löcher.':
        'The fingers are too narrow for screw holes - fewer knuckles or smaller holes.',
    'Die Finger sind dicker als der Knöchel - Blätter dünner oder Knöchel größer.':
        'The fingers are thicker than the knuckle - thinner leaves or bigger knuckles.',
    'Öffnet':
        'Opens',
    'Die Nocken sind kaum höher als das Spiel - die Raste ist schwach. Nocken höher oder Spiel kleiner.':
        'The bumps are hardly higher than the clearance - the detent is weak. Higher bumps or less clearance.',
    'Raste':
        'Detent',
    'Öffnungswinkel auf %d° begrenzt - weiter treffen sich die Blätter („Finger“ klappen ganz herum).':
        'Opening angle limited to %d° - beyond that the leaves meet (“Fingers” fold all the way round).',
    'von 0° bis %d°':
        'from 0° to %d°',
    'Für die Rastmulden ist kein Platz - Knöchel größer, Stift dünner oder flachere Nocken (mindestens Ø %s mm).':
        'There is no room for the detent recesses - bigger knuckles, thinner pin or flatter bumps (at least Ø %s mm).',
    '%s: Nocken %s mm hoch, die Klammer federt %s mm':
        '%s: bumps %s mm high, the clip springs %s mm',
    'Blatt mit Stift und Nocken':
        'Leaf with pin and bumps',
    ' (ganz herum)':
        ' (all the way round)',
    'Finger klappen aneinander vorbei':
        'fingers fold past each other',
    'Finger greifen ineinander, flach (%s mm hoch)':
        'fingers interlock, flat (%s mm high)',
    'Rastscharnier':
        'Detent hinge',
    'Durchgehend':
        'Continuous',
    'alle 90°':
        'every 90°',
    'alle 60°':
        'every 60°',
    'alle 45°':
        'every 45°',
    'Blätter':
        'Leaves',
    'Finger so dick wie der Knöchel (zugeklappt flach)':
        'Fingers as thick as the knuckle (flat when closed)',
    'Finger: jeder Knöchel trägt sein eigenes Stück Blatt, die Finger beider Seiten wechseln sich ab wie zwei Kämme - so klappt das Scharnier ganz herum (360°).':
        'Fingers: each knuckle carries its own piece of leaf, the fingers of both sides alternate like two combs - so the hinge folds all the way round (360°).',
    'Rastscharnier: wie das Clip-Scharnier, aber der Stift trägt in der mittleren Klammer weiche Nocken, die in Mulden einrasten - es hält in festen Stellungen (alle 90°, 60° oder 45°) und klickt dazwischen.':
        'Detent hinge: like the snap-in hinge, but in the middle clip the pin carries soft bumps that click into recesses - it holds in fixed positions (every 90°, 60° or 45°) and clicks in between.',
    'Beide Teile flach drucken, ohne Stützen, dann das Blatt mit dem Stift in die Klammern drücken. Die mittlere Klammer federt bei jedem Klick - PETG oder ein zähes PLA nehmen.':
        'Print both parts flat, without supports, then press the leaf with the pin into the clips. The middle clip springs with every click - use PETG or a tough PLA.',
    'Höhe der Nocken':
        'Height of the bumps',
    'Die Nocken am Stift greifen in Mulden der mittleren Klammer. Sind sie höher als das Spiel, rastet es spürbar ein - je höher, desto fester hält es.':
        'The bumps on the pin engage recesses in the middle clip. If they are higher than the clearance, it clicks noticeably - the higher, the firmer it holds.',
    '360°-Scharnier':
        '360° hinge',
    'Finger':
        'Fingers',
    # 0.114.0 Scharniere
    'Für Schraubenlöcher ist das Blatt zu schmal - Blatt breiter oder Loch kleiner.':
        'The leaf is too narrow for screw holes - make the leaf wider or the hole smaller.',
    'Zu viele Knöchel für diese Länge - jeder braucht mindestens 2 mm.':
        'Too many knuckles for this length - each needs at least 2 mm.',
    'Knöchel':
        'Knuckles',
    'Zugeklappt':
        'Closed',
    'Für die Kegel ist kein Platz - Knöchel größer, länger oder weniger Spiel.':
        'There is no room for the cones - make the knuckles bigger or longer, or use less clearance.',
    'Das Scharnier ist zu kurz - mindestens 7 mm.':
        'The hinge is too short - at least 7 mm.',
    'Stift':
        'Pin',
    'Der Steg ist zu dick für die Platten - Steg dünner oder Platten dicker.':
        'The web is too thick for the plates - make the web thinner or the plates thicker.',
    'Steg':
        'Web',
    'Unter zwei Lagen reißt der Steg leicht - mindestens 0.4 mm bei 0.2-mm-Schichten.':
        'Below two layers the web tears easily - at least 0.4 mm with 0.2 mm layers.',
    'Über 0.8 mm wird der Steg steif und bricht beim Biegen eher - 0.4 bis 0.6 mm sind üblich.':
        'Above 0.8 mm the web gets stiff and tends to break when bent - 0.4 to 0.6 mm is usual.',
    'Die Knöchel sind zu klein: zugeklappt brauchen die Blätter %s mm, der Knöchel hat %s mm. Knöchel größer oder Blätter dünner machen.':
        'The knuckles are too small: closed, the leaves need %s mm, the knuckle has %s mm. Make the knuckles bigger or the leaves thinner.',
    'Die Blätter sind zu schmal für diese Knöchel - mindestens %s mm.':
        'The leaves are too narrow for these knuckles - at least %s mm.',
    '%d, je %s mm lang, Ø %s mm':
        '%d, each %s mm long, Ø %s mm',
    'Blätter %s mm auseinander':
        'leaves %s mm apart',
    'Kegel auf Ø %s mm verkleinert (mehr passt nicht in die Knöchel).':
        'Cone reduced to Ø %s mm (more does not fit into the knuckles).',
    'Die äußeren Knöchel sind zu kurz für Mutter und Schraubenkopf - weniger Knöchel oder länger.':
        'The outer knuckles are too short for nut and screw head - fewer knuckles or longer.',
    'Der Stift ist zu dick für die Knöchel - Stift dünner oder Knöchel größer (mindestens Ø %s mm).':
        'The pin is too thick for the knuckles - thinner pin or bigger knuckles (at least Ø %s mm).',
    'Unterteil mit Stift':
        'Lower part with pin',
    'Oberteil zum Abheben':
        'Upper part to lift off',
    'Ø %s mm, %s mm lang; Hülse Ø %s mm':
        'Ø %s mm, %s mm long; sleeve Ø %s mm',
    'Blatt mit Stift':
        'Leaf with pin',
    'Blatt mit Klammern':
        'Leaf with clips',
    'Klammern':
        'Clips',
    'Die Platten sind zu schmal - mindestens %s mm.':
        'The plates are too narrow - at least %s mm.',
    '%s mm dick (%s Lagen bei 0.2 mm), %s mm lang':
        '%s mm thick (%s layers at 0.2 mm), %s mm long',
    'Die Knöchel sind zu klein für %s - mindestens Ø %s mm.':
        'The knuckles are too small for %s - at least Ø %s mm.',
    'Die Knöchel sind zu klein für Mutter und Kopf von %s - mindestens Ø %s mm.':
        'The knuckles are too small for nut and head of %s - at least Ø %s mm.',
    '%s × %s mm (Zylinderkopf), Mutter in der Falle - anziehen, bis es streng genug geht':
        '%s × %s mm (socket head), nut in the trap - tighten until it is stiff enough',
    'Öffnung %s mm für einen Stift von %s mm - Blatt mit Stift hineindrücken':
        'Opening %s mm for a pin of %s mm - press the leaf with the pin in',
    'eigener Stift Ø %s mm, %s mm lang (z. B. Filament oder Nagel): sitzt in Blatt 1 fest, in Blatt 2 mit Spiel':
        'own pin Ø %s mm, %s mm long (e.g. filament or a nail): tight in leaf 1, with clearance in leaf 2',
    'Ø %s mm, mitgedruckt; Löcher Ø %s mm mit spitzem Dach':
        'Ø %s mm, printed in place; holes Ø %s mm with a pointed roof',
    'Ø %s mm, 45°':
        'Ø %s mm, 45°',
    'Scharnier mit Kegeln':
        'Hinge with cones',
    'Scharnier mit Stift':
        'Hinge with pin',
    'Aushebescharnier':
        'Lift-off hinge',
    'Clip-Scharnier':
        'Snap-in hinge',
    'Filmscharnier':
        'Living hinge',
    'Mitgedruckt':
        'Printed in place',
    'Eigener Stift':
        'Own pin',
    'Angesenkt':
        'Countersunk',
    'Knöchelscharnier ohne Stift: jeder zweite Knöchel trägt an beiden Seiten einen Kegel, der in einer Mulde des Nachbarn sitzt. Druckt in einem Stück liegend - ohne Brücke, ohne Stützen - und bewegt sich gleich.':
        'Knuckle hinge without a pin: every second knuckle carries a cone on both sides that sits in a recess of its neighbour. Prints in one piece lying flat - no bridge, no supports - and moves right away.',
    'So wie es liegt drucken: flach (180°), ohne Stützen. Geht es nach dem Druck schwer, ein paar Mal hin und her bewegen; klebt es zusammen, das Spiel erhöhen (0.4 bis 0.5 mm).':
        'Print it as it lies: flat (180°), without supports. If it moves stiffly after printing, move it back and forth a few times; if it is stuck, increase the clearance (0.4 to 0.5 mm).',
    'Länge (Achse)':
        'Length (axis)',
    'Blattbreite (je Seite)':
        'Leaf width (per side)',
    'Blattstärke':
        'Leaf thickness',
    'Eckenradius':
        'Corner radius',
    'Knöcheldurchmesser':
        'Knuckle diameter',
    'Kegeldurchmesser (0 = so groß wie es passt)':
        'Cone diameter (0 = as big as fits)',
    'Öffnungswinkel (180° = flach)':
        'Opening angle (180° = flat)',
    'Der Winkel ist nur zum Ansehen - gedruckt wird flach (180°).':
        'The angle is only for viewing - it is printed flat (180°).',
    'Schraubenlöcher':
        'Screw holes',
    'Löcher je Blatt':
        'Holes per leaf',
    'Angesenkt: für Senkkopfschrauben, auf der Seite, die beim Zuklappen zum anderen Blatt zeigt. Lochdurchmesser für M3: 3.4 mm, für M4: 4.5 mm.':
        'Countersunk: for countersunk screws, on the side that faces the other leaf when closed. Hole diameter for M3: 3.4 mm, for M4: 4.5 mm.',
    'Knöchelscharnier mit Stift: mitgedruckt (ein Stück), mit eigenem Stift (Filament, Nagel) oder mit einer Schraube samt Mutter - dann lässt sich die Reibung einstellen und das Scharnier hält jede Stellung.':
        'Knuckle hinge with a pin: printed in place (one piece), with your own pin (filament, nail) or with a screw and nut - then the friction can be adjusted and the hinge holds any position.',
    'Flach drucken, ohne Stützen - die Löcher haben ein spitzes Dach, damit nichts durchhängt. Eigener Stift oder Schraube kommen nach dem Druck hinein.':
        'Print flat, without supports - the holes have a pointed roof so nothing sags. Your own pin or the screw goes in after printing.',
    'Mitgedruckt: der Stift gehört zu Blatt 1 und läuft mit Spiel durch Blatt 2. Eigener Stift: z. B. 1.75-mm-Filament oder ein Nagel - sitzt in Blatt 1 fest, in Blatt 2 mit Spiel. Schraube: Zylinderkopf in der Senkung, Mutter in der Falle; je fester angezogen, desto mehr Reibung - das Scharnier hält dann jede Stellung.':
        'Printed in place: the pin belongs to leaf 1 and runs through leaf 2 with clearance. Own pin: e.g. 1.75 mm filament or a nail - tight in leaf 1, with clearance in leaf 2. Screw: socket head in the counterbore, nut in the trap; the tighter, the more friction - the hinge then holds any position.',
    'Aushebescharnier (Fahnenband): unten ein Knöchel mit Stift, oben eine Hülse. Die Tür lässt sich nach oben abheben.':
        'Lift-off hinge (flag hinge): below a knuckle with a pin, above a sleeve. The door can be lifted off upwards.',
    '„Nebeneinander zum Drucken“ stellt beide Teile auf: der Stift wächst gerade nach oben (stabil und rund), die Hülse steht auf ihrer Stirnseite.':
        '“Side by side for printing” stands both parts up: the pin grows straight upwards (strong and round), the sleeve stands on its end face.',
    'Knöchel und Stift':
        'Knuckles and pin',
    'Clip-Scharnier: das eine Blatt trägt den Stift, das andere oben offene Klammern, etwas schmaler als der Stift. Beide flach drucken, dann einrasten - zum Zerlegen wieder abziehen.':
        'Snap-in hinge: one leaf carries the pin, the other clips open at the top, slightly narrower than the pin. Print both flat, then snap them together - pull apart to disassemble.',
    'Beide Teile flach drucken, ohne Stützen (die Klammern haben ein 45°-Dach). Dann das Blatt mit dem Stift in die Klammern drücken.':
        'Print both parts flat, without supports (the clips have a 45° roof). Then press the leaf with the pin into the clips.',
    'Stift und Klammern':
        'Pin and clips',
    'Halt der Klammern':
        'Grip of the clips',
    'So viel schmaler als der Stift ist die Öffnung der Klammern. Mehr hält fester, braucht aber mehr Kraft beim Einrasten.':
        'The clip opening is this much narrower than the pin. More holds tighter but needs more force to snap in.',
    'Filmscharnier: zwei Platten, verbunden durch einen dünnen Steg, der sich biegt - ein Teil, ohne Spalt, für Klappdeckel und Dosen. Braucht zähes Material (PETG, PP, TPU, Nylon); PLA bricht schnell.':
        'Living hinge: two plates joined by a thin web that bends - one part, no gap, for flip lids and boxes. Needs a tough material (PETG, PP, TPU, nylon); PLA breaks quickly.',
    'Flach drucken, der Steg liegt unten. Im Slicer die Linien quer zur Biegelinie legen (z. B. 90°) und den Steg mindestens zwei Lagen dick - dann hält er viele Biegungen.':
        'Print flat with the web at the bottom. In the slicer, lay the lines across the bending line (e.g. 90°) and make the web at least two layers thick - then it survives many bends.',
    'Plattenbreite (je Seite)':
        'Plate width (per side)',
    'Plattenstärke':
        'Plate thickness',
    'Steglänge':
        'Web length',
    'Üblich sind 0.4 bis 0.6 mm (mindestens zwei Lagen). Dünner bricht er, dicker wird er steif. Ein längerer Steg biegt sich sanfter.':
        'Usual are 0.4 to 0.6 mm (at least two layers). Thinner breaks, thicker gets stiff. A longer web bends more gently.',
    'Der Spalt rund um alles, was sich bewegt (Knöchel, Stift, Kegel). 0.3 bis 0.4 mm passt für mitgedruckte Scharniere auf den meisten Druckern; mehr, wenn sie zusammenkleben, weniger, wenn sie wackeln.':
        'The gap around everything that moves (knuckles, pin, cones). 0.3 to 0.4 mm suits printed-in-place hinges on most printers; more if they stick together, less if they wobble.',
    'Scharniere':
        'Hinges',
    'Klavierband':
        'Piano hinge',
    'Reibungsscharnier':
        'Friction hinge',
    # 0.113.2 Gussform: Fuellmenge
    'Füllmenge: %s ml ≈ %s g (Dichte %s g/cm³)': 'Fill volume: %s ml ≈ %s g (density %s g/cm³)',
    'davon Figur %s ml, Gießlöcher %s ml': 'of which figure %s ml, pour holes %s ml',
    'Füllmenge': 'Fill volume', 'Dichte des Gießmaterials': 'Density of the casting material',
    'Die Füllmenge (unter der Vorschau) ist der Hohlraum der Figur plus die Gießlöcher bis zur Außenseite - so viel braucht die geschlossene Form. Dichte aus dem Datenblatt eintragen (Silikon meist um 1.1 g/cm³), dann stimmt auch das Gewicht für die Waage. Reste in Becher und Rührstab sind nicht eingerechnet.':
        'The fill volume (below the preview) is the cavity of the figure plus the pour holes up to the outside - that is how much the closed mold needs. Enter the density from the data sheet (silicone usually about 1.1 g/cm³), then the weight for the scale is right as well. Leftovers in cup and stirring stick are not included.',
    # 0.112.7 Import: Aufloesung waehlen
    'Netz wird ausgedünnt (Abweichung höchstens %s mm) ...': 'Thinning the mesh (deviation at most %s mm) ...',
    'Abweichung wird nachgemessen ...': 'Measuring the deviation ...', '%s - höchstens %s mm Abweichung': '%s - at most %s mm deviation',
    'wird ausgerechnet ...': 'calculating ...', 'Vorab ausrechnen': 'Calculate first',
    'Dreiecke und gemessene Abweichung dieser Stufe zeigen (dauert bei großen Dateien einige Sekunden)':
        'Show triangles and measured deviation of this level (takes a few seconds for large files)',
    'kaum etwas zu sparen - besser „Original“': 'hardly anything to save - better “Original”',
    '%s Dreiecke statt %s (%d %%), gemessen höchstens %s mm Abweichung': '%s triangles instead of %s (%d %%), measured deviation at most %s mm',
    'Die Abweichung gilt für die oben eingestellte Größe. Ausgedünnt wird nur, wo die Form es erlaubt:\nan Kanten und feinen Details (Augen, Rinde, Schrift) bleiben die Punkte, glatte Flächen\nbekommen größere Dreiecke. 0.1 mm sieht man beim FDM-Druck nicht.':
        'The deviation applies to the size set above. The mesh is only thinned where the shape allows it:\nat edges and fine details '
        '(eyes, bark, lettering) the points stay, smooth areas\nget larger triangles. 0.1 mm is not visible in FDM printing.',
    'Auflösung (die Datei hat %s Dreiecke)': 'Resolution (the file has %s triangles)',
    'Original - alle Dreiecke': 'Original - all triangles', 'Fein': 'Fine', 'Mittel': 'Medium', 'Grob': 'Coarse',
    '%s importiert: %s statt %s Dreiecke, Abweichung höchstens %s mm - %s x %s x %s mm':
        '%s imported: %s instead of %s triangles, deviation at most %s mm - %s x %s x %s mm',
    # 0.112.5 Verlauf schnell, Option "Verlauf speichern"
    'Verlauf speichern': 'Save history', 'Verlauf wird mit dem Projekt gespeichert': 'History is saved with the project',
    'Verlauf wird nicht mehr gespeichert (gilt nur bis zum Schließen; schon gespeicherte Schritte bleiben, bis „Verlauf löschen“)':
        'History is no longer saved (only until closing; steps already saved stay until “Delete history”)',
    # 0.112.4 Zeichnung: Rundungen/Fasen, Zusatzblaetter, Verzahnungsdaten
    'mm': 'mm', 'Ansichten aus dem Netz gezeichnet (sehr feine Form) - ohne Schnitte': 'Views drawn from the mesh (very fine shape) - without sections',
    'Ansichten aus dem Netz gezeichnet (feine Form)': 'Views drawn from the mesh (fine shape)',
    ' (Maße vor dem Strecken)': ' (dimensions before stretching)', 'Zähnezahl': 'Number of teeth', 'Eingriffswinkel': 'Pressure angle',
    'Profilverschiebung': 'Profile shift', 'Normalmodul': 'Normal module', 'Modul': 'Module', 'Kopfkreis-Ø (innen)': 'Tip diameter (inside)',
    'Kopfkreis-Ø': 'Tip diameter', 'Fußkreis-Ø (außen)': 'Root diameter (outside)', 'Fußkreis-Ø': 'Root diameter',
    'Achsabstand Sonne – Planet': 'Centre distance sun – planet', 'Anzahl Planeten': 'Number of planets',
    'Lage der Merkmale gedrehter Teile: siehe Zusatzblatt (Teil ungedreht)': 'Position of features of rotated parts: see extra sheet (part unrotated)',
    'Ansicht von hinten und von rechts: Teil um 180° um z gedreht (Vorderansicht = Rückseite)':
        'View from the back and from the right: part rotated 180° about z (front view = back)',
    'Unterseite: Teil um 180° um x gedreht (Draufsicht = Unterseite)': 'Underside: part rotated 180° about x (top view = underside)',
    'sehr feines Netz': 'very fine mesh', 'Pfeilverzahnung': 'Herringbone', 'ja': 'yes', 'Verzahnungsdaten „%s“': 'Gear data “%s”',
    'Planet': 'Planet', 'Kant, Umkreis': 'gon, circumcircle', 'Zähnezahl / Gangzahl': 'Number of teeth / starts', 'Axialmodul': 'Axial module',
    'Mittenkreis- / Teilkreis-Ø': 'Mean / pitch diameter', 'Länge / Radbreite': 'Length / face width', 'Bohrung-Ø': 'Bore diameter',
    'Verdrehung': 'Twist', 'Zahnrad „%s“ (HoneyCAD-Form, Trapezzähne)': 'Gear “%s” (HoneyCAD shape, trapezoid teeth)',
    '„%s“ ungedreht (eigene Lage, alle Maße der Merkmale)': '“%s” unrotated (own position, all feature dimensions)',
    'Modul (außen)': 'Module (outer)', 'Spiralwinkel': 'Spiral angle', 'Teilkreis-Ø außen (Tellerrad)': 'Outer pitch diameter (ring gear)',
    'Einzelteil „%s“': 'Single part “%s”', 'Einzelteil „%s“, ungedreht': 'Single part “%s”, unrotated', 'Rad': 'Wheel',
    'Höhe (Rücken bis Kopf)': 'Height (back to tip)', 'Gegenrad (Achswinkel %s°)': 'Mating gear (shaft angle %s°)',
    'Ritzel zu „%s“': 'Pinion for “%s”', 'Zahnbereich breit': 'Toothed width', 'Zahnriemenscheibe „%s“': 'Timing pulley “%s”',
    'Zahnriemen „%s“': 'Timing belt “%s”', 'Rad 1': 'Gear 1', 'Rad 2': 'Gear 2', 'Sonne': 'Sun', 'Schnecke': 'Worm',
    'Ritzel': 'Pinion', 'Tellerrad': 'Ring gear', 'Achswinkel': 'Shaft angle', 'Achsabstand': 'Centre distance',
    'Schrägungswinkel': 'Helix angle', 'Teilkreis-Ø': 'Pitch diameter', 'Zahnbreite': 'Face width', 'Verzahnung': 'Toothing',
    'Steigungswinkel': 'Lead angle', 'Steigung': 'Lead', 'Übersetzung': 'Ratio', 'Achsversatz': 'Offset', 'Teilung': 'Pitch',
    'Länge': 'Length', 'Profil': 'Profile', 'Wirk-Ø': 'Pitch diameter', 'Außen-Ø': 'Outside diameter', 'Bordscheiben': 'Flanges',
    'Breite': 'Width', 'Dicke': 'Thickness',
    # 0.112.2 Netze beim Gruppieren flicken
    '%s; kleine Netzfehler automatisch geflickt (%d Dreiecke umgedreht, %d Lücken geschlossen)':
        '%s; small mesh defects repaired automatically (%d triangles flipped, %d gaps closed)',
    'Ein Netz ist beschädigt (nicht geschlossen) und ließ sich nicht reparieren. Für den langsamen Notweg sind %d Flächen zu viele.':
        'A mesh is damaged (not closed) and could not be repaired. %d faces are too many for the slow fallback.',
}.items():
    EN2.setdefault(_k, _v)

# 0.117.0 Blindenschrift (hc.braille, Generator 'braille')
for _k, _v in {
    'Blindenschrift': 'Braille',
    'Deutsch': 'German', 'Englisch (UEB)': 'English (UEB)', 'Französisch': 'French', 'Spanisch': 'Spanish',
    'Italienisch': 'Italian', 'Niederländisch': 'Dutch', 'Portugiesisch': 'Portuguese',
    'Basisschrift (BSKDL 2018/2021)': 'German uncontracted braille (Basisschrift, BSKDL 2018/2021)',
    'Unified English Braille, ohne Kürzungen (Grade 1)': 'Unified English Braille, uncontracted (grade 1)',
    'Braille intégral (CBFU 2008)': 'Uncontracted braille (braille intégral, CBFU 2008)',
    'Signografía básica (CBE B 2, 2023)': 'Basic signography (signografía básica, CBE B 2, 2023)',
    'Braille integrale': 'Uncontracted braille (braille integrale)',
    'Braillestandaard 2019': 'Dutch braille standard 2019 (Braillestandaard)',
    'Grafia Braille, ohne Kürzungen': 'Grafia Braille, uncontracted',
    'Schrift: %s.': 'Code: %s.',
    'Für Schilder in den USA (ADA) ist Kurzschrift (Grade 2) vorgeschrieben - die erzeugt dieser Generator nicht.':
        'Signs in the USA (ADA) require contracted braille (grade 2) - this generator does not produce it.',
    'Nach einer Zahl folgt im Italienischen ein Leerfeld, bevor ein Buchstabe kommt.':
        'In Italian a number is followed by a blank cell before a letter.',
    'Louis-Braille-Ziffern sind nach CBFU für Schilder an öffentlichen Orten, Visitenkarten und Speisekarten zugelassen.':
        'According to the CBFU, Louis Braille digits are allowed for signs in public places, business cards and menus.',
    'Großbuchstaben werden im Deutschen in der Regel nicht gekennzeichnet - nur Abkürzungen, Einheiten und gemischte Schreibweisen (z. B. „GmbH“, „kW“). „Alle kennzeichnen“ markiert jeden Großbuchstaben.':
        'German braille usually does not mark capital letters - only abbreviations, units and mixed spellings (e.g. “GmbH”, “kW”). “Mark all” marks every capital letter.',
    'Nicht übertragbar (in den Regeln dieser Sprache nicht belegt) und weggelassen: %s':
        'Cannot be transcribed (not defined in the rules of this language) and left out: %s',
    'Es gibt nichts zu schreiben - bitte einen Text eingeben.': 'There is nothing to write - please enter a text.',
    'Die Punkte sind zu groß für den Punktabstand - sie würden sich berühren.':
        'The dots are too large for the dot spacing - they would touch each other.',
    'Sprache': 'Language', 'Zeichen': 'Characters', 'Punkte': 'Dots',
    '%d Zellen in %d Zeilen, %d Punkte': '%d cells in %d lines, %d dots',
    '%d Zellen in einer Zeile, %d Punkte': '%d cells in one line, %d dots',
    'Ø %s mm, %s mm hoch; Abstand %s / Zelle %s / Zeile %s mm': 'Ø %s mm, %s mm high; spacing %s / cell %s / line %s mm',
    'Ohne Platte liegen die Punkte lose - setze sie auf ein eigenes Teil (z. B. mit Andocken) und gruppiere.':
        'Without a plate the dots are loose - place them on a part of your own (e.g. with docking) and group them.',
    'Braille-Punkte': 'Braille dots', 'Braille-Platte': 'Braille plate',
    'Blindenschrift (Braille) aus Text: sieben Sprachen nach ihren amtlichen Regeln, 6-Punkt-Schrift ohne Kürzungen. Die Punkte sitzen als runde Kuppen in Normgröße auf einer hellen Platte - für Schilder, Türen, Schalter und Dosen.':
        'Braille from text: seven languages following their official rules, 6-dot braille without contractions. The dots are rounded domes of standard size on a light plate - for signs, doors, switches and boxes.',
    'Flach mit den Punkten nach oben drucken, mit feiner Schichthöhe (etwa 0.1 mm), damit die Kuppen rund werden. Mehrfarbig: Platte hell, Punkte dunkel - die Punkte als eigenes Teil abtrennen („Objekte separieren“) oder ab der Plattenhöhe die Farbe wechseln. Wichtige Schilder vor dem Anbringen von jemandem prüfen lassen, der Braille liest.':
        'Print flat with the dots facing up and a fine layer height (about 0.1 mm) so the domes come out round. Multi-colour: light plate, dark dots - split the dots off as a part of their own (“Separate objects”) or change the colour at the plate height. Have important signs checked by someone who reads braille before mounting them.',
    'Großbuchstaben: üblich': 'Capitals: usual', 'Alle kennzeichnen': 'Mark all',
    'Ziffern: Antoine': 'Digits: Antoine', 'Louis Braille': 'Louis Braille', 'Text': 'Text',
    'Blindenschrift (nur zum Lesen)': 'Braille (read only)', 'Zeilen': 'Lines',
    'Zeichen je Zeile (0 = nur Zeilenwechsel)': 'Cells per line (0 = only line breaks)',
    'Linksbündig': 'Left aligned', 'Mittig': 'Centred', 'Größe der Punkte': 'Dot size', 'Schild': 'Sign', 'Papier': 'Paper',
    'Eigene Maße': 'Own dimensions',
    'Schild: Punkte Ø 1.5 mm, 0.7 mm hoch, Abstand 2.5 mm, Zeichen 6.2 mm, Zeilen 10 mm - in den Bereichen der US-Norm ADA (Tabelle 703.3.1) und der australischen Braille-Behörde für Schilder. Papier: 0.5 mm hoch, Zeichen 6 mm (Braille-Autorität Niederlande/Flandern, UKAAF). Alle Abstände von Mitte zu Mitte.':
        'Sign: dots Ø 1.5 mm, 0.7 mm high, spacing 2.5 mm, characters 6.2 mm, lines 10 mm - within the ranges of the US ADA standard (table 703.3.1) and the Australian Braille Authority for signage. Paper: 0.5 mm high, characters 6 mm (Dutch/Flemish Braille Authority, UKAAF). All distances centre to centre.',
    'Punktdurchmesser': 'Dot diameter', 'Punkthöhe': 'Dot height', 'Punktabstand in der Zelle': 'Dot spacing in the cell',
    'Abstand der Zeichen': 'Character spacing', 'Abstand der Zeilen': 'Line spacing', 'Platte darunter': 'Plate underneath',
    'Rand um die Schrift': 'Margin around the braille', 'Eckenradius der Platte': 'Corner radius of the plate',
    '(nicht darstellbar: %s)': '(cannot be shown: %s)',
}.items():
    EN2.setdefault(_k, _v)

# 0.117.1 Druckerliste: Modelle mit Zusatz in Klammern
EN2.update({'H2D Pro (eine Düse)': 'H2D Pro (one nozzle)', 'H2C (linke Düse)': 'H2C (left nozzle)', 'H2C (rechte Düse)': 'H2C (right nozzle)',
            'X2D (Hauptdüse)': 'X2D (main nozzle)', 'Guider 3 Ultra (eine Düse)': 'Guider 3 Ultra (one nozzle)',
            'Method XL (eine Düse)': 'Method XL (one nozzle)'})

# 0.118.0 Loch-Schraube (Generator hc.screwhole, ersetzt die Kacheln M1-M12)
EN2.update({
    'Loch-Schraube': 'Screw hole',
    'Loch für eine Schraube zum Ausschneiden - ohne Gewinde: Normgröße M1 bis M24 wählen oder alle Maße frei einstellen, Kopf nach '
    'Wahl, auf Wunsch mit Aussparung für eine Mutter. Das Teil ist ein Loch: ins Teil schieben, beides wählen und gruppieren.':
        'Hole for a screw, to cut out - without a thread: pick a standard size M1 to M24 or set every dimension freely, any head, '
        'optionally with a pocket for a nut. The part is a hole: push it into your part, select both and group them.',
    'Der Kopf zeigt nach oben. Für einen versenkten Kopf die Loch-Schraube so weit hineinschieben, dass der Kopf bündig mit der '
    'Oberfläche abschließt (oder „Freiraum über dem Kopf“ nutzen). Waagerechte Löcher drucken etwas kleiner - dort eher mehr '
    'Toleranz geben.':
        'The head points up. For a recessed head push the screw hole in until the head is flush with the surface (or use '
        '"Clearance above the head"). Horizontal holes print a little smaller - give them more tolerance.',
    'So viel größer als die Schraube wird das Loch im Durchmesser - am Schaft, am Kopf und an der Mutter. 0.15 mm passt für einen '
    'gut eingestellten Drucker; klemmt die Schraube, mehr geben. Wird für die nächste Loch-Schraube gemerkt.':
        'This much larger than the screw the hole becomes in diameter - at the shank, the head and the nut. 0.15 mm suits a well '
        'tuned printer; if the screw binds, give more. Remembered for the next screw hole.',
    'Schraubendurchmesser': 'Screw diameter',
    'Freiraum über dem Kopf': 'Clearance above the head',
    'Freiraum: die Aussparung des Kopfs geht so viel weiter nach oben - dann sitzt der Kopf tiefer im Teil, und Schraubendreher '
    'oder Schlüssel passen hinein.':
        'Clearance: the pocket for the head continues upwards by this much - the head then sits deeper in the part, and a '
        'screwdriver or spanner fits in.',
    'Aussparung für eine Mutter am Ende': 'Pocket for a nut at the end',
    'Freiraum unter der Mutter': 'Clearance below the nut',
    'Sechskant am unteren Ende (Schlüsselweite + Toleranz, 0.3 mm höher als die Mutter): die Mutter wird von unten eingelegt und '
    'dreht nicht mit. Mit Freiraum sitzt sie tiefer im Teil.':
        'Hexagon at the lower end (across flats + tolerance, 0.3 mm taller than the nut): the nut is inserted from below and does '
        'not turn. With clearance it sits deeper in the part.',
    'Der Kopf muss breiter sein als die Schraube.': 'The head must be wider than the screw.',
    'Die Schraube ist nicht länger als ihr Senkkopf - Länge vergrößern.': 'The screw is not longer than its countersunk head - increase the length.',
    'Die Mutter muss breiter sein als die Schraube.': 'The nut must be wider than the screw.',
    'Der Schaft ist zu kurz für die Mutter - Länge vergrößern.': 'The shank is too short for the nut - increase the length.',
    'Ø %s mm (Schraube %s + Toleranz %s)': 'Ø %s mm (screw %s + tolerance %s)',
    'Ø %s mm, %s mm tief': 'Ø %s mm, %s mm deep',
    'Sechskant SW %s mm, %s mm tief': 'hexagon %s mm across flats, %s mm deep',
    'Senkung Ø %s mm, %s°': 'countersink Ø %s mm, %s°',
    'Sechskant SW %s mm, %s mm hoch': 'hexagon %s mm across flats, %s mm high',
    '%s mm Freiraum darunter': '%s mm clearance below',
    'Unter M2 sind Kopf und Mutter nicht genormt - ihre Maße sind von M2 verkleinert bzw. Richtwerte. Mit der echten Schraube '
    'vergleichen.':
        'Below M2, head and nut are not standardised - their sizes are scaled down from M2 or guide values. Compare with the real '
        'screw.',
})

# 0.118.1 Kachel-Leiste scrollbar
EN2.update({'Weich scrollen (Eigenschaften und Kacheln)': 'Scroll smoothly (properties and tiles)'})

# 0.119.0 Rundung: Fortschritt und Abbrechen unten links, Falten an Ecken
EN2.update({
    'Rechnung abbrechen - alles bleibt wie vor dem Klick (Esc)': 'Cancel the calculation - everything stays as before the click (Esc)',
    'Wird abgebrochen ...': 'Cancelling ...',
    'Rundung abgebrochen - alles wie vorher': 'Rounding cancelled - everything as before',
    'Form wird aufgebaut': 'Building the shape',
    'Platz an den Kanten wird gemessen': 'Measuring the room at the edges',
    'Kanten werden gerundet (Versuch %d)': 'Rounding edges (attempt %d)',
    'Netz wird erzeugt': 'Creating the mesh',
    'Netz wird erzeugt (Fläche %d von %d)': 'Creating the mesh (face %d of %d)',
    'Ecke wird nachgebessert (Versuch %d)': 'Touching up a corner (attempt %d)',
    'Kanten werden über das Netz gerundet': 'Rounding edges on the mesh',
    'An %d Stellen ist die Rundung nicht ganz sauber (dort treffen sich vier oder mehr Kanten)':
        'At %d spots the rounding is not quite clean (four or more edges meet there)',
})
EN2.update({
    'Schnittkanten nicht gerundet: %d Kanten sind kürzer, als die Rundung breit ist%s. Oft endet dort ein Loch genau an einer Wand - '
    'mit etwa 0.5 mm Abstand lässt sich alles runden. Nur die Teile sind gerundet':
        'Cut edges not rounded: %d edges are shorter than the rounding is wide%s. Often a hole ends exactly at a wall there - '
        'with about 0.5 mm clearance everything can be rounded. Only the parts are rounded',
    ' (z. B. bei x %s / y %s / z %s mm)': ' (e.g. at x %s / y %s / z %s mm)',
})

# 0.120.0 Rundung: ganzer Koerper in Scheiben, Ecken-Regel, zweiter Weg im Nebenprozess
EN2.update({
    'Rundung wird vorbereitet (Kante %d von %d)': 'Preparing the rounding (edge %d of %d)',
    'Kanten werden gerundet (Scheibe %d von %d)': 'Rounding edges (slice %d of %d)',
    'Scheiben werden zusammengefügt': 'Joining the slices',
    'Ecke wird nachgebessert (Streifen als Freiform)': 'Touching up a corner (strip as free-form surface)',
    'Ecke wird nachgebessert (Scheibe %d als Freiform)': 'Touching up a corner (slice %d as free-form surface)',
    'Ecke wird am ganzen Körper gerechnet (%d s)': 'Computing the corner on the whole body (%d s)',
    'Engstellen werden nachgebessert (Versuch %d)': 'Touching up narrow spots (attempt %d)',
    'An %d sehr kurzen Kanten kleiner gerundet (dort ist kein Platz für den vollen Radius)':
        'Rounded smaller at %d very short edges (no room for the full radius there)',
})

# ---------------------------------------------------------------- 0.121.0: Gussform-Menue, negative Gussform
EN2.update({
    'Gussform ▾': 'Mold ▾', 'Positive Gussform': 'Positive mold', 'Negative Gussform': 'Negative mold',
    'Gussform: erst ein Objekt wählen - positiv: geteilter Block mit Rand, Steckern und Gießlöchern zum Ausgießen; negativ: Silikonhaut um eine Figur mit zwei Formhälften, Grundplatte, Klemmen und Klammern (Fenster mit Vorschau und X-Ray)':
        'Mold: select an object first - positive: split block with rim, pins and pour holes for casting; negative: silicone skin around a figure with two mold halves, base plate, clips and clamps (window with preview and X-ray)',
    'Silikonhaut um die Figur, gestützt von zwei Formhälften': 'Silicone skin around the figure, supported by two mold halves',
    'Silikonhaut': 'Silicone skin', 'Trennung': 'Parting', 'Sockel': 'Plinth', 'Druckfertig': 'Ready to print',
    'Formhälfte': 'Mold half', 'Formhälfte 1': 'Mold half 1', 'Formhälfte 2': 'Mold half 2',
    'Klammer': 'Clamp', 'Klemme %d': 'Clip %d', 'Klammer %d': 'Clamp %d',
    'Unschärfe (füllt Ritzen)': 'Blur (fills gaps)',
    'Die Haut folgt der Figur wie ein unscharfer Doppelgänger: Spalten und Ritzen füllt sie, dünner als drei Viertel der Dicke wird sie nirgends.':
        'The skin follows the figure like a blurred double: it fills gaps and crevices and nowhere gets thinner than three quarters of the thickness.',
    'Jede Hälfte hat keinen Hinterschnitt in ihrer Zugrichtung - sie geht ab, und die Silikonhaut passt später wieder hinein. Passkegel richten die Hälften aus.':
        'Neither half has an undercut in its pull direction - it comes off, and the silicone skin fits back in later. Alignment cones line up the halves.',
    'Formhälften (grün)': 'Mold halves (green)',
    'Klemmen an den Trennfugen (blau)': 'Clips at the parting seams (blue)',
    'Klammern an Platte und Hälften (orange)': 'Clamps on plate and halves (orange)',
    'Die Klemmen werden oben über die Laschen geschoben und rasten ein. Die Klammern greifen unter die Platte und in eine Aussparung der Hälfte und ziehen sie mit Vorspannung auf die Platte.':
        'The clips are slid over the tabs from above and snap in. The clamps reach under the plate and into a recess of the half and pull it onto the plate with preload.',
    'Sockel (weiß) und Grundplatte (rot)': 'Plinth (white) and base plate (red)',
    'Sockel über der Platte': 'Plinth above the plate',
    'Der Sockel entsteht aus dem Fußabdruck der Figur und ist die Öffnung der Silikonhaut: durch sie wird die Figur herausgestülpt, später wird dort gegossen. Er sitzt in der Tasche der Grundplatte, drei Stifte halten ihn.':
        'The plinth is made from the footprint of the figure and is the opening of the silicone skin: the figure is pushed out through it, and later the cast is poured there. It sits in the pocket of the base plate, held by three pins.',
    'Gießen': 'Casting', 'Trichter oben (Ø)': 'Funnel at the top (Ø)', 'Entlüftungen automatisch': 'Automatic vents',
    'Dichte des Silikons': 'Density of the silicone',
    'Luft steigt nach oben: wo sie nicht zum Trichter kommt, bekommt die höchste Stelle eine Entlüftung bis oben. Die Silikonmenge (unter der Vorschau) enthält Trichter und Entlüftungen, nicht die Reste im Becher.':
        'Air rises: where it cannot reach the funnel, the highest point gets a vent up to the top. The silicone amount (below the preview) includes funnel and vents, not the leftovers in the cup.',
    'Spiel je Seite in mm, auf 0.01 mm genau eintippbar.': 'Clearance per side in mm, can be typed to 0.01 mm.',
    'Sockel in der Platte (Resin)': 'Plinth in the plate (resin)',
    'Hälften im Rand der Platte': 'Halves in the rim of the plate',
    'Klemmen an den Laschen (blau)': 'Clips on the tabs (blue)',
    'Klammern in den Aussparungen (orange)': 'Clamps in the recesses (orange)',
    'Passkegel der Hälften': 'Alignment cones of the halves',
    'Die Figur bleibt unverändert; der Sockel sitzt unter ihr - Figur und Sockel zusammen drucken.':
        'The figure stays unchanged; the plinth sits under it - print figure and plinth together.',
    'Die Teile liegen druckfertig rechts neben der Figur (Hälften mit der Außenseite nach unten)':
        'The parts lie ready to print to the right of the figure (halves with the outside down)',
    'Die Teile stehen zusammengebaut um die Figur': 'The parts stand assembled around the figure',
    'Die Hälften ziehen quer zur längeren Seite der Figur ab': 'The halves pull off across the longer side of the figure',
    'Die Hälften ziehen entlang der X-Achse ab': 'The halves pull off along the X axis',
    'Die Hälften ziehen entlang der Y-Achse ab': 'The halves pull off along the Y axis',
    'Die Haut folgt der Figur als unscharfer Doppelgänger. Gegossen wird oben in den Trichter; danach die Figur unten durch den Sockel herausstülpen und die Haut umgedreht zurück in die Hälften setzen. „X-Ray“: hellblau = Silikon, dunkelblau = Trichter und Entlüftungen.':
        'The skin follows the figure as a blurred double. Pour into the funnel at the top; then push the figure out at the bottom through the plinth and put the skin back into the halves upside down. “X-Ray”: light blue = silicone, dark blue = funnel and vents.',
    'Silikon: %s ml ≈ %s g (Dichte %s g/cm³)': 'Silicone: %s ml ≈ %s g (density %s g/cm³)',
    'Haut %s mm (überall mindestens %s mm), Stützform %s × %s × %s mm':
        'Skin %s mm (at least %s mm everywhere), support shell %s × %s × %s mm',
    'Sockel-Öffnung %s × %s mm, %s mm über der Platte': 'Plinth opening %s × %s mm, %s mm above the plate',
    'Trichter oben Ø %s mm, Entlüftungen: %d, Passkegel: %d': 'Funnel at the top Ø %s mm, vents: %d, alignment cones: %d',
    'Negative Gussform: ': 'Negative mold: ',
    'Negative Gussform: zuerst genau eine Figur wählen (kein Loch)': 'Negative mold: first select exactly one figure (not a hole)',
    'Negative Gussform: die Figur dieser Form gibt es nicht mehr - wähle eine Figur für eine neue Form':
        'Negative mold: the figure of this mold no longer exists - select a figure for a new mold',
    'Negative Gussform: %d Teile liegen druckfertig rechts neben „%s“, der Sockel unter ihr':
        'Negative mold: %d parts lie ready to print to the right of “%s”, the plinth under it',
    'Negative Gussform: %d Teile stehen zusammengebaut um „%s“': 'Negative mold: %d parts stand assembled around “%s”',
    'Die Figur hat unten keine Standfläche.': 'The figure has no footprint at the bottom.',
    'Der Hohlraum ließ sich nicht als geschlossenes Netz bauen.': 'The cavity could not be built as a closed mesh.',
    'Die Figur ist leer.': 'The figure is empty.',
    'Sockel vergrößert, damit die Figur durch die Öffnung passt': 'Plinth enlarged so that the figure fits through the opening',
    'Sockel zu klein für Passstifte - er sitzt nur in der Tasche': 'Plinth too small for alignment pins - it only sits in the pocket',
    'An %d Stelle(n) kann sich unter der Figur Luft fangen (größte %s mm³) - dort zuerst Silikon dünn aufpinseln':
        'Air can get trapped under the figure at %d spot(s) (largest %s mm³) - brush on a thin coat of silicone there first',
    'Ohne Entlüftung bleiben %d Luftblase(n) in der Form': 'Without vents, %d air bubble(s) stay in the mold',
})

# Negative Gussform 0.122.0: oben offen, Schale um die Figur, Keil-Klemmen
EN2.update({
    'Klemmen in den Einkerbungen (blau)':
        'Clips in the notches (blue)',
    'Über der Figur':
        'Above the figure',
    'Die Haut folgt der Figur wie ein unscharfer Doppelgänger: Spalten und Ritzen füllt sie, dünner als drei Viertel der Dicke wird sie nirgends. Bis zum Rand gegossen, liegt so viel Silikon über dem höchsten Punkt der Figur - darauf steht die Form später beim Gießen des Gipses.':
        'The skin follows the figure like a blurred double: it fills gaps and crevices and is nowhere thinner than three quarters of the thickness. Filled to the brim, this much silicone lies above the highest point of the figure - the mold stands on it later when the plaster is poured.',
    'Klemmen an den Leisten (blau)':
        'Clips on the flanges (blue)',
    'Klemmen je Seite':
        'Clips per side',
    'Die Haut folgt der Figur als unscharfer Doppelgänger, die Schale folgt der Haut. Die Form ist oben offen: Silikon hineingießen bis zum Rand. Danach die Figur unten durch den Sockel herausstülpen, die Haut zurück in die Hälften setzen und alles umdrehen - in den Sockel kommt der Gips. „X-Ray“: hellblau = Silikon.':
        'The skin follows the figure as a blurred double, the shell follows the skin. The mold is open at the top: pour the silicone in up to the brim. Then turn the figure out through the plinth at the bottom, put the skin back into the halves and turn everything over - the plaster goes into the plinth. "X-Ray": light blue = silicone.',
    'Haut %s mm (überall mindestens %s mm), %s mm über der Figur; oben offen: %d Öffnung(en)':
        'Skin %s mm (at least %s mm everywhere), %s mm above the figure; open at the top: %d opening(s)',
    'Form %s × %s × %s mm, Wand %s mm':
        'Mold %s × %s × %s mm, wall %s mm',
    ', Filament: Hälften %s cm³, Platte %s cm³':
        ', filament: halves %s cm³, plate %s cm³',
    'Klemmen: %d je Seite, Klammern: %d, Passkegel: %d':
        'Clips: %d per side, clamps: %d, alignment cones: %d',
    'Die Teile liegen druckfertig rechts neben der Figur (Hälften stehend wie zusammengebaut)':
        'The parts lie ready to print to the right of the figure (halves standing as assembled)',
    'Die Schale ist leer.':
        'The shell is empty.',
    'Der Hohlraum':
        'The cavity',
    'Die Schale':
        'The shell',
    'Die Schale hat keinen Fuß.':
        'The shell has no foot.',
    '%s ließ sich nicht als geschlossenes Netz bauen.':
        '%s could not be built as a closed mesh.',
    'Klemmen je Seite: 0 = automatisch (etwa alle 20 mm). Die Klemmen von der Seite auf die Leisten schieben, bis sie fest sitzen: Die Leisten werden nach innen dicker (Keil, 3.4 Grad) - die Klemme zieht die Hälften zusammen und hält von selbst, die Einkerbungen halten sie in der Höhe. Statt der Klemmen gehen auch Foldback-Klammern (ab 19 mm). Die Klammern (orange) von außen über Bodenflansch und Platte schieben; ihr Keil zieht die Hälften auf die Platte. Die Schale druckt stehend ohne Stützen; kleine flache Stellen innen druckt der Drucker als Brücke.':
        'Clips per side: 0 = automatic (about every 20 mm). Push the clips onto the flanges from the side until they sit tight: the flanges get thicker towards the inside (wedge, 3.4 degrees) - the clip pulls the halves together and holds by itself, the notches keep it at its height. Foldback clips (19 mm and up) work instead of the clips too. Push the clamps (orange) over the bottom flange and the plate from outside; their wedge pulls the halves onto the plate. The shell prints standing without supports; the printer bridges small flat spots inside.',
    'Die Form ist oben offen. Über jeder Kuppe, unter der sich Luft fangen würde, geht ein Hals bis zum Rand - so kommt die Luft hinaus. Fugen vorher mit Vaseline abdichten, die Figur dünn mit Silikon einpinseln, dann das Silikon in dünnem Strahl langsam in eine Öffnung gießen, bis zum Rand. Die Silikonmenge (unter der Vorschau) enthält die Hälse, nicht die Reste im Becher.':
        'The mold is open at the top. Every dome under which air would get trapped gets a neck up to the brim - so the air gets out. Seal the seams with petroleum jelly first and brush a thin coat of silicone onto the figure, then pour the silicone slowly in a thin stream into one opening, up to the brim. The amount of silicone (below the preview) includes the necks, not what is left in the cup.',
})

# Negative Gussform 0.123.0: Stuetzrippe quer zur Fuge, Grundplatte groesser
EN2.update({
    'Stützrippe quer (zum Umdrehen)':
        'Support rib (for flipping)',
    'Die Stützrippe steht in der Mitte quer zur Trennfuge, vom Boden bis zur Oberkante (wie im Video). Umgedreht - zum Gießen des Gipses - steht die Form so auf einem Kreuz aus Leisten, Stegen und Rippe und kippt nicht zur Seite.':
        'The support rib stands in the middle across the parting line, from the floor to the top edge (as in the video). Turned upside down - to pour the plaster - the mold stands on a cross of flanges, webs and rib and does not tip over sideways.',
    'Grundplatte größer (rundum)':
        'Base plate larger (all round)',
    '0 = die Platte folgt dem Boden der Hälften. Größer wird sie rundum glatt; an den Klammern bleibt eine Aussparung, damit sie weiter greifen.':
        '0 = the plate follows the floor of the halves. Made larger, it becomes smooth all round; at the clamps a recess remains so that they still grip.',
})

# Negative Gussform 0.124.0: Sockel groesser, Fuellmenge als Schrift auf der Rippe
EN2.update({
    'Sockel größer (rundum)':
        'Base larger (all round)',
    'Größerer Sockel = größere Öffnung in der Silikonhaut: Die Figur und später der Gips kommen leichter heraus.':
        'A larger base gives a larger opening in the silicone skin: the figure and later the plaster come out more easily.',
    'Füllmenge auf die Rippe schreiben':
        'Write fill amount on the rib',
    'Auf die Stützrippe von Hälfte 1 kommt die Füllmenge als Schrift, 0.4 mm erhaben (stehend ohne Stützen druckbar): Silikon in g aufgerundet + 10 g. Die Dichte oben bestimmt die Gramm.':
        'The fill amount is written on the support rib of half 1, raised 0.4 mm (prints standing without supports): silicone in g rounded up + 10 g. The density above determines the grams.',
    'Füllmenge: %d g (aufgerundet + %d g)':
        'Fill amount: %d g (rounded up + %d g)',
    ', steht auf der Stützrippe':
        ', written on the support rib',
    ' - für die Schrift ist auf der Rippe kein Platz':
        ' - no room on the rib for the lettering',
    ' - die Schrift braucht die Stützrippe':
        ' - the lettering needs the support rib',
})

# 0.125.0 - Negative Gussform: Klemmen oben an der Rippe, Klammern an den Enden und je Laengsseite
EN2.update({
    'Klammern je Längsseite':
        'Clamps per long side',
    'Klemmen je Seite und Klammern je Längsseite: 0 = automatisch (Klemmen etwa alle 20 mm, Klammern höchstens 50 mm auseinander, die äußeren an den Enden der Schale). Die Klemmen von der Seite auf die Leisten schieben, bis sie fest sitzen: Die Leisten werden nach innen dicker (Keil, 3.4 Grad) - die Klemme zieht die Hälften zusammen und hält von selbst, die Einkerbungen halten sie in der Höhe. Oben an der Stützrippe sitzt auf jeder Seite eine Klemme über der Fuge: von oben aufsetzen und hinunterdrücken, bis sie bündig mit der Oberkante ist - so bleibt die Fuge auch oben dicht. Statt der Klemmen gehen auch Foldback-Klammern (ab 19 mm). Die Klammern (orange) von außen über Bodenflansch und Platte schieben; ihr Keil zieht die Hälften auf die Platte - an beiden Enden unter den Leisten und an den Längsseiten, damit sich nichts abhebt. Die Schale druckt stehend ohne Stützen; kleine flache Stellen innen druckt der Drucker als Brücke.':
        'Clips per side and clamps per long side: 0 = automatic (clips about every 20 mm, clamps at most 50 mm apart, the outer ones at the ends of the shell). Push the clips onto the flanges from the side until they sit tight: the flanges get thicker towards the inside (wedge, 3.4 degrees) - the clip pulls the halves together and holds by itself, the notches keep it at its height. At the top of the support rib there is one clip across the seam on each side: put it on from above and press it down until it is flush with the top edge - this keeps the seam tight at the top as well. Foldback clips (19 mm and up) work instead of the clips too. Push the clamps (orange) over the bottom flange and the plate from the outside; their wedge pulls the halves onto the plate - at both ends under the flanges and along the long sides, so that nothing lifts off. The shell prints standing without supports; small flat spots inside are printed as bridges.',
    'Klemmen: %d je Seite + %d oben an der Rippe, Klammern: %d, Passkegel: %d':
        'Clips: %d per side + %d at the top of the rib, clamps: %d, alignment cones: %d',
    ' (oben an der Rippe ist kein Platz für Klemmen)':
        ' (no room for clips at the top of the rib)',
})

# 0.126.0 - Negative Gussform: Wanne wie im Video, Klammern ringsum, Ablage auf der Druckplatte
EN2.update({
    'Klemmen je Seite und Klammern je Längsseite: 0 = automatisch (Klemmen etwa alle 20 mm, Klammern ringsum höchstens 60 mm auseinander, die äußeren nahe den Ecken). Die Klemmen von der Seite auf die Leisten schieben, bis sie fest sitzen: Die Leisten werden nach innen dicker (Keil, 3.4 Grad) - die Klemme zieht die Hälften zusammen und hält von selbst, die Einkerbungen halten sie in der Höhe. Oben an der Stützrippe sitzt auf jeder Seite eine Klemme über der Fuge: von oben aufsetzen und hinunterdrücken, bis sie bündig mit der Oberkante ist - so bleibt die Fuge auch oben dicht. Statt der Klemmen gehen auch Foldback-Klammern (ab 19 mm). Die Klammern (orange) von außen über Boden und Platte schieben; ihr Keil zieht die Hälften auf die Platte - ringsum an den geraden Kanten der Wanne, damit sich nichts abhebt (auch Foldback-Klammern greifen dort). Die Schale druckt stehend ohne Stützen; kleine flache Stellen innen druckt der Drucker als Brücke.':
        'Clips per side and clamps per long side: 0 = automatic (clips about every 20 mm, clamps all around at most 60 mm apart, the outer ones near the corners). Push the clips onto the flanges from the side until they sit tight: the flanges get thicker towards the inside (wedge, 3.4 degrees) - the clip pulls the halves together and holds by itself, the notches keep it at its height. At the top of the support rib there is one clip across the seam on each side: put it on from above and press it down until it is flush with the top edge - this keeps the seam tight at the top as well. Foldback clips (19 mm and up) work instead of the clips too. Push the clamps (orange) over the bottom and the plate from the outside; their wedge pulls the halves onto the plate - all around the straight edges of the tray, so that nothing lifts off (foldback clips grip there as well). The shell prints standing without supports; small flat spots inside are printed as bridges.',
    'Grundplatte und Boden der Hälften bilden eine Wanne wie im Video: ein Rechteck um die ganze Form. Silikon, das unter der Schale austritt, läuft zwischen Boden und Platte weit, bevor es den Rand erreicht. Größer = noch mehr Platz.':
        'Base plate and the bottom of the halves form a tray as in the video: a rectangle around the whole mould. Silicone that seeps out under the shell has a long way between bottom and plate before it reaches the rim. Larger = even more room.',
    'Die Teile liegen druckfertig und aufgeräumt mitten auf der Druckplatte (Hälften stehend wie zusammengebaut)':
        'The parts lie ready to print, tidily arranged in the middle of the build plate (halves standing as assembled)',
    'Die Teile passen nicht zusammen auf die Druckplatte (%s × %s mm) - einzeln drucken':
        'The parts do not fit on the build plate together (%s × %s mm) - print them separately',
})

# 0.128.0 - Add-On Manager, Add-ons, Bild-Ebenen
EN2.update({
    'Add-On Manager …':
        'Add-On Manager …',
    'Add-On Manager':
        'Add-On Manager',
    'Add-ons erweitern HoneyCAD um eigene Funktionen. Jeder Ordner im Ordner „AddOn“ ist ein Add-on. Haken = aktiv – gilt sofort und auch nach dem Neustart.':
        'Add-ons extend HoneyCAD with functions of their own. Every folder in the folder "AddOn" is an add-on. Ticked = active – takes effect at once and also after a restart.',
    'Achtung: Add-ons sind Python-Programme und laufen mit allen Rechten von HoneyCAD. Aktiviere nur Add-ons aus Quellen, denen du vertraust.':
        'Caution: add-ons are Python programs and run with all the rights of HoneyCAD. Only switch on add-ons from sources you trust.',
    'Ordner öffnen':
        'Open folder',
    'Den Ordner „AddOn“ im Explorer öffnen':
        'Open the folder "AddOn" in Explorer',
    'Neu einlesen':
        'Rescan',
    'Ordner neu durchsuchen und aktive Add-ons neu laden (nach Änderungen am Code)':
        'Search the folder again and reload active add-ons (after changes to the code)',
    'Anleitung':
        'Tutorial',
    'Wie man ein eigenes Add-on schreibt (Text-Datei im Ordner „AddOn“)':
        'How to write an add-on of your own (text file in the folder "AddOn")',
    'Noch keine Add-ons. Lege im Ordner „AddOn“ einen Ordner mit addon.toml und __init__.py an (siehe Anleitung).':
        'No add-ons yet. Create a folder with addon.toml and __init__.py in the folder "AddOn" (see tutorial).',
    'von %s':
        'by %s',
    'Ort im Programm: %s':
        'Where in the program: %s',
    'Darf: %s':
        'Permissions: %s',
    'Ordner: %s':
        'Folder: %s',
    'aktiv':
        'active',
    'nicht ladbar: %s':
        'cannot be loaded: %s',
    'Add-on „%s“ aktiviert':
        'Add-on "%s" switched on',
    'Add-on „%s“ konnte nicht geladen werden':
        'Add-on "%s" could not be loaded',
    'Add-on „%s“ deaktiviert':
        'Add-on "%s" switched off',
    'Add-ons neu eingelesen: %d':
        'Add-ons rescanned: %d',
    'Anleitung fehlt: %s':
        'Tutorial missing: %s',
    'keine __init__.py im Ordner':
        'no __init__.py in the folder',
    'braucht HoneyCAD %s oder neuer':
        'needs HoneyCAD %s or newer',
    'Ordner fehlt':
        'folder missing',
    'Add-on: %s':
        'Add-on: %s',
    'Bild-Ebene':
        'Picture plane',
    'Bild-Ebenen sind nur Vorlagen und werden nicht exportiert':
        'Picture planes are only references and are not exported',
    'Bild-Ebenen sind Vorlagen und lassen sich nicht gruppieren':
        'Picture planes are references and cannot be grouped',
    'Menue "%s" gibt es nicht - moeglich: %s':
        'There is no menu "%s" - possible: %s',
})

# 0.129.0 - Negative Gussform ohne Sockel, Noppen frei setzen
EN2.update({
    'Sockel unter der Figur':
        'Socket under the figure',
    'Der Sockel entsteht aus dem Fußabdruck der Figur und ist die Öffnung der Silikonhaut: durch sie wird die Figur herausgestülpt, später wird dort gegossen. Er sitzt in der Tasche der Grundplatte, drei Stifte halten ihn. Ohne Haken gibt es keinen Sockel: Die Figur steht direkt auf der Platte, Noppen halten sie.':
        'The socket is made from the footprint of the figure and is the opening of the silicone skin: the figure is turned out through it, and later the cast is poured there. It sits in the pocket of the base plate, held by three pins. Unticked there is no socket: the figure stands directly on the plate, held by studs.',
    'Ohne Sockel steht die Figur mit ihren Füßen direkt auf der Grundplatte. Noppen auf der Platte greifen in Löcher der Figur und halten sie. Die Silikonhaut ist unten nur dort offen, wo die Figur auf der Platte steht.':
        'Without a socket the figure stands with its feet directly on the base plate. Studs on the plate reach into holes in the figure and hold it. The silicone skin is open at the bottom only where the figure stands on the plate.',
    'Draufsicht: grau die Figur, dunkler ihre Standfläche in Noppenhöhe. Klick auf eine freie Stelle setzt eine Noppe, ziehen verschiebt sie, Rechtsklick oder Entf nimmt sie weg, Pfeiltasten schieben die gewählte um 0.1 mm (mit Umschalt 1 mm). Gelb = steht nicht ganz unter der Figur (zu wenig Wand um das Loch).':
        'Top view: grey the figure, darker the area it stands on at stud height. A click on a free spot sets a stud, dragging moves it, right-click or Del removes it, the arrow keys move the chosen one by 0.1 mm (with Shift 1 mm). Yellow = not fully under the figure (too little wall around the hole).',
    'Noppen-Durchmesser':
        'Stud diameter',
    'Noppen-Höhe':
        'Stud height',
    'Die Löcher für die Noppen kommen als Loch-Objekt „Noppen-Löcher“ in die Figur (Noppe + Spiel). Die Figur bleibt unverändert: Figur und Noppen-Löcher zusammen wählen und exportieren („Löcher abziehen“ = Ja) oder gruppieren - dann drucken.':
        'The holes for the studs are added to the figure as a hole object "Stud holes" (stud + clearance). The figure itself stays unchanged: select the figure and the stud holes together and export them (answer "subtract holes" with Yes) or group them - then print.',
    'Die Figur bleibt unverändert; die Noppen-Löcher sitzen in ihr - Figur und Noppen-Löcher zusammen exportieren.':
        'The figure stays unchanged; the stud holes sit inside it - export the figure and the stud holes together.',
    'Noppen in den Löchern der Figur (Resin)':
        'Studs in the holes of the figure (resin)',
    'Noppen-Löcher':
        'Stud holes',
    'Noppe entfernen':
        'Remove stud',
    'Die gewählte Noppe wegnehmen (auch Rechtsklick oder Entf)':
        'Remove the chosen stud (also right-click or Del)',
    'Noppen wieder von selbst setzen: höchstens drei, je Fuß eine':
        'Set the studs automatically again: at most three, one per foot',
    'Noppe %d':
        'Stud %d',
    '%d Noppen - keine gewählt':
        '%d studs - none chosen',
    'Höchstens %d Noppen':
        'At most %d studs',
    'Erst eine Noppe anklicken':
        'Click a stud first',
    'Die Haut folgt der Figur als unscharfer Doppelgänger, die Schale folgt der Haut. Die Form ist oben offen: Silikon hineingießen bis zum Rand. Ohne Sockel steht die Figur auf Noppen der Grundplatte; die Haut ist unten nur dort offen, wo die Figur auf der Platte steht. „X-Ray“: hellblau = Silikon.':
        'The skin follows the figure as a blurred double, the shell follows the skin. The mould is open at the top: pour silicone in up to the rim. Without a socket the figure stands on studs of the base plate; the skin is open at the bottom only where the figure stands on the plate. "X-Ray": light blue = silicone.',
    'Ohne Sockel: Die Figur steht auf der Platte, %d Noppen Ø %s × %s mm (%d ganz unter der Figur)':
        'Without socket: the figure stands on the plate, %d studs Ø %s × %s mm (%d fully under the figure)',
    'Negative Gussform: %d Teile liegen druckfertig mitten auf der Druckplatte, der Sockel unter „%s“':
        'Negative mould: %d parts lie ready to print in the middle of the print bed, the socket under "%s"',
    'Negative Gussform: %d Teile liegen druckfertig mitten auf der Druckplatte, die Noppen-Löcher in „%s“':
        'Negative mould: %d parts lie ready to print in the middle of the print bed, the stud holes in "%s"',
    'Keine Noppen: Die Figur steht nur auf der Platte und kann verrutschen':
        'No studs: the figure only stands on the plate and can slip',
    'Noppe %s steht neben der Figur':
        'Stud %s stands beside the figure',
    'Noppen %s stehen neben der Figur':
        'Studs %s stand beside the figure',
    'Noppe %s steht nicht ganz unter der Figur (zu wenig Wand um das Loch)':
        'Stud %s is not fully under the figure (too little wall around the hole)',
    'Noppen %s stehen nicht ganz unter der Figur (zu wenig Wand um die Löcher)':
        'Studs %s are not fully under the figure (too little wall around the holes)',
})

# 0.129.2 - Negative Gussform: mehrere Figuren (je Figur ein Sockel, eigene Noppen)
EN2.update({
    'Die Sockel von %d Figuren berühren sich - ihre Abgüsse hängen unten zusammen (Figuren weiter auseinanderstellen oder die Sockel kleiner machen)':
        'The sockets of %d figures touch - their casts will be joined at the bottom (place the figures further apart or make the sockets smaller)',
    'Die Silikonhaut umschließt die %d Figuren als einen Block (kleinster Abstand %s mm) - eine eigene Haut bekommt jede ab etwa %s mm Abstand':
        'The silicone skin encloses the %d figures as one block (smallest gap %s mm) - each gets a skin of its own from a gap of about %s mm',
    '%d Sockel (jede Figur ihren), der größte %s × %s mm, %s mm über der Platte':
        '%d sockets (one per figure), the largest %s × %s mm, %s mm above the plate',
    'Noppen wieder von selbst setzen: je Figur höchstens drei, je Fuß eine':
        'Set the studs automatically again: at most three per figure, one per foot',
})

# 0.129.3 - Negative Gussform: kleine Klemmen oben in der Fuge
EN2.update({
    'Kleine Klemmen oben in der Fuge':
        'Small clips at the top of the seam',
    'Oben zwischen den Hälsen (und zwischen Leiste und erstem Hals) sitzt in jeder freien Stelle der Fuge eine kleinere Klemme - so geht die Fuge auch in der Mitte langer Formen nicht auf. Von oben aufsetzen und hinunterdrücken, bis sie bündig mit der Oberkante ist.':
        'At the top between the necks (and between the strip and the first neck) a smaller clip sits in every free spot of the seam - so the seam does not open in the middle of long moulds either. Put it on from above and press it down until it is flush with the top edge.',
    '%d kleine Klemmen oben in der Fuge':
        '%d small clips at the top of the seam',
})

# 0.130.0 - Stempel
EN2.update({
    'Stempel machen':
        'Make stamp',
    'Silikon-Stempel aus Schrift, Logo oder SVG':
        'Silicone stamp from text, logo or SVG',
    'Stempel: erst Schrift, Logo oder SVG wählen - Silikon-Stempel mit Gießkasten, Motivplatte, Knopf und Stiften (Fenster mit Vorschau und X-Ray)':
        'Stamp: select text, logo or SVG first - silicone stamp with casting box, motif plate, knob and pins (window with preview and X-ray)',
    '„%s“ ist kein geschlossener Körper.':
        '"%s" is not a closed solid.',
    '„%s“ ist kein geschlossener Körper (%s).':
        '"%s" is not a closed solid (%s).',
    '„%s“ hat von oben gesehen keine Fläche.':
        '"%s" has no area seen from above.',
    'Kein Motiv: zuerst Schrift, Logo oder SVG wählen.':
        'No motif: select text, logo or SVG first.',
    '„%s“ ist oben oder unten nicht flach – für den Stempel zählt nur sein Umriss von oben':
        '"%s" is not flat at the top or bottom - for the stamp only its outline from above counts',
    'Die Motiv-Teile sind verschieden tief (%s mm): Flachere Teile liegen im Stempel zurück und drucken nicht mit – Haken „Höhe angleichen“ setzen':
        'The motif parts have different depths (%s mm): shallower parts sit back in the stamp and do not print - tick "Equalize height"',
    '„%s“ ist %s mm hoch – graviert wird es %s mm tief (Tiefe oben)':
        '"%s" is %s mm high - it is engraved %s mm deep (depth above)',
    'Stellen des Motivs sind schmaler als %s mm – die Düse druckt sie nicht sauber (Motiv größer machen)':
        'Parts of the motif are narrower than %s mm - the nozzle does not print them cleanly (make the motif larger)',
    'Knopf Ø %s mm (kleiner, damit er in den Kasten passt)':
        'Knob Ø %s mm (smaller so that it fits into the box)',
    '%d statt %d Stifte (mehr passen nicht in den Stempel)':
        '%d instead of %d pins (no more fit into the stamp)',
    'Keine Rastkugeln: die Motivplatte ist für Ø %s mm zu dünn':
        'No snap balls: the motif plate is too thin for Ø %s mm',
    'Motivplatte im Kasten':
        'Motif plate in the box',
    'Stempel im Kasten':
        'Stamp in the box',
    'Rastkugeln in den Mulden':
        'Snap balls in the dimples',
    'Stifte in Tunneln und Kerben':
        'Pins in tunnels and notches',
    'Motivplatte in den Kasten drücken, bis die Rastkugeln einklicken, die Fuge ringsum mit etwas Vaseline abdichten. Silikon bis zur Kerbe gießen, die Stifte durch den Stempel schieben und ihn einhängen: Er hängt in der Luft, die Grate tauchen ins Silikon. Nach dem Aushärten am Knopf herausziehen - das Silikon hält in den Rillen. „X-Ray“: hellblau = Silikon.':
        'Press the motif plate into the box until the snap balls click in, seal the joint all round with a little Vaseline. Pour silicone up to the notch, slide the pins through the stamp and hang it in: it hangs in the air, the ridges dip into the silicone. After curing pull it out by the knob - the silicone holds in the grooves. "X-ray": light blue = silicone.',
    'Gießkasten':
        'Casting box',
    'Motivplatte':
        'Motif plate',
    'Stempelkissen':
        'Stamp pad',
    'Stift %d':
        'Pin %d',
    'Stempel: das Motiv dieses Stempels gibt es nicht mehr - wähle Schrift, Logo oder SVG für einen neuen':
        'Stamp: the motif of this stamp no longer exists - select text, logo or SVG for a new one',
    'Stempel: zuerst Schrift, Logo oder SVG wählen (kein Loch)':
        'Stamp: select text, logo or SVG first (no hole)',
    'Das Motiv des Stempels fehlt.':
        'The motif of the stamp is missing.',
    'Silikon: %s ml ≈ %s g (Dichte %s g/cm³), Füllmenge %d g (aufgerundet + %d g)':
        'Silicone: %s ml ≈ %s g (density %s g/cm³), fill amount %d g (rounded up + %d g)',
    ', steht außen auf dem Kasten':
        ', printed on the outside of the box',
    ' - für die Schrift ist außen kein Platz':
        ' - no room for the lettering on the outside',
    'Gießen bis %s mm über die Motivplatte (%s), dann den Stempel einhängen':
        'Pour up to %s mm above the motif plate (%s), then hang in the stamp',
    'Unterkante der Kerbe':
        'lower edge of the notch',
    'ohne Kerbe':
        'without notch',
    'Kasten %s × %s × %s mm (innen %s × %s), Motiv %s × %s mm, %s mm tief':
        'Box %s × %s × %s mm (inside %s × %s), motif %s × %s mm, %s mm deep',
    'Stempel: %d Grate, Knopf Ø %s mm, %d Stifte halbrund %s mm; Silikon %s mm unter den Graten':
        'Stamp: %d ridges, knob Ø %s mm, %d half-round pins %s mm; silicone %s mm below the ridges',
    'Rastkugeln Ø %s mm: greifen %s mm in die Motivplatte, Spiel in der Mulde %s mm':
        'Snap balls Ø %s mm: grip %s mm into the motif plate, play in the dimple %s mm',
    'Passt auf das Stempelkissen %s × %s mm':
        'Fits on the stamp pad %s × %s mm',
    'Größer als das Stempelkissen %s × %s mm - mehrmals tupfen':
        'Larger than the stamp pad %s × %s mm - dab several times',
    'Motiv (gelb)':
        'Motif (yellow)',
    'Tiefe des Motivs':
        'Depth of the motif',
    'Höhe angleichen (alle Teile gleich tief)':
        'Equalize height (all parts equally deep)',
    'So tief kommt das Motiv in die Motivplatte - so hoch stehen später die Buchstaben am Silikon. Mit Haken werden alle Teile des Motivs (zum Beispiel Schrift und Logo) gleich tief. Ohne Haken behält jedes Teil seine eigene Höhe, höchstens die Tiefe oben - flachere Teile liegen dann im Stempel zurück und drucken nicht mit.':
        'This deep the motif goes into the motif plate - this high the letters will later stand on the silicone. Ticked, all parts of the motif (for example text and logo) become equally deep. Unticked, each part keeps its own height, at most the depth above - shallower parts then sit back in the stamp and do not print.',
    'Abdruck spiegelverkehrt':
        'Mirrored print',
    'Ohne Haken liest sich der Abdruck wie das Motiv von oben in der Ansicht: Die Gravur in der Motivplatte steht dafür lesbar, der fertige Stempel ist - wie jeder Stempel - spiegelverkehrt.':
        'Unticked, the print reads like the motif seen from above in the view: the engraving in the motif plate reads normally for that, the finished stamp is - like every stamp - mirrored.',
    'Rand um das Motiv':
        'Margin around the motif',
    'Boden unter dem Motiv':
        'Floor below the motif',
    'Das Motiv ist der Umriss der gewählten Objekte von oben. Es sollte flach sein - oben und unten eben; sonst warnt das Fenster.':
        'The motif is the outline of the selected objects seen from above. It should be flat - level at top and bottom; otherwise the window warns.',
    'Gießkasten (rot)':
        'Casting box (red)',
    'Füllkerbe innen':
        'Fill notch inside',
    'Füllmenge außen aufdrucken':
        'Print fill amount on the outside',
    'Innen an beiden Stirnwänden sitzt die Füllkerbe: bis zu ihrer Unterkante gießen, dann den Stempel einhängen - seine Grate tauchen ein, und das Silikon steigt bis unter seine Platte. Außen auf der Längswand steht die Füllmenge, 0.4 mm erhaben: Silikon in g aufgerundet + 4 g (Reste im Becher). Die Dichte bestimmt die Gramm.':
        'Inside on both end walls sits the fill notch: pour up to its lower edge, then hang in the stamp - its ridges dip in and the silicone rises to just below its plate. On the outside of the long wall the fill amount is raised 0.4 mm: silicone in g rounded up + 4 g (residue in the cup). The density determines the grams.',
    'Rastkugeln (an jeder Wand eine)':
        'Snap balls (one on each wall)',
    'Kugel-Ø':
        'Ball Ø',
    'Kugel steht vor':
        'Ball protrudes',
    'Unten an jeder Wand sitzt eine Kugel, in der Motivplatte die passende Mulde: Platte von oben hineindrücken, bis sie einklickt (die Fase unten hilft über die Kugeln). Steht die Kugel weiter vor, sitzt die Platte strammer. Die Wände sind unten steif - wie stramm es wirklich klickt, zeigt erst der Druck.':
        'At the bottom of each wall sits a ball, in the motif plate the matching dimple: press the plate in from above until it clicks (the chamfer at the bottom helps over the balls). The further the ball protrudes, the tighter the plate sits. The walls are stiff at the bottom - how tight it really clicks only the print shows.',
    'Stempel (grün)':
        'Stamp (green)',
    'Silikon unter den Graten':
        'Silicone below the ridges',
    'Knopf-Ø':
        'Knob Ø',
    'Knopf-Höhe':
        'Knob height',
    'Der Stempel hängt an den Stiften über der Motivplatte. Unten hat er Grate (gleichseitige Dreiecke, 1 mm hoch abgeschnitten, alle 7 mm), unten breiter als oben: Das Silikon setzt sich in die Rillen und hält. Gedruckt wird er stehend auf den Graten, ohne Stützen.':
        'The stamp hangs on the pins above the motif plate. At the bottom it has ridges (equilateral triangles cut off 1 mm high, every 7 mm), wider at the bottom than at the top: the silicone settles into the grooves and holds. It is printed standing on the ridges, without supports.',
    'Stifte (braun)':
        'Pins (brown)',
    '2 Stifte':
        '2 pins',
    '4 Stifte':
        '4 pins',
    '6 Stifte':
        '6 pins',
    'Breite der Stifte':
        'Width of the pins',
    'Halbrunde Stifte, flach auf dem Bett gedruckt. Durch die Tunnel des Stempels schieben, dann den Stempel einhängen: Die Stifte liegen auf beiden Längswänden in den Kerben des Randes - so hängt er immer an derselben Stelle und gerade.':
        'Half-round pins, printed flat on the bed. Slide them through the tunnels of the stamp, then hang in the stamp: the pins lie on both long walls in the notches of the rim - so it always hangs at the same place and straight.',
    'Unterschied der Maße in mm: Das Teil ist um so viel kleiner als seine Öffnung (je Seite die Hälfte), auf 0.01 mm genau eintippbar.':
        'Difference of the sizes in mm: the part is this much smaller than its opening (half on each side), can be typed to 0.01 mm.',
    'Stempelkissen (grau)':
        'Stamp pad (grey)',
    'Trodat 9051 (wie Imprint 9071)':
        'Trodat 9051 (like Imprint 9071)',
    'Zum Vergleich dazulegen':
        'Add for comparison',
    'Die gängigen Größen der Stempelkissen. Ist der Stempel größer als das Kissen, mehrmals tupfen - das geht auch. Das Kissen wird nicht gedruckt.':
        'The common sizes of stamp pads. If the stamp is larger than the pad, dab several times - that works too. The pad is not printed.',
    'Die Teile liegen druckfertig nebeneinander mitten auf der Druckplatte':
        'The parts lie ready to print side by side in the middle of the print bed',
    'Die Teile stehen zusammengebaut mitten auf der Druckplatte':
        'The parts stand assembled in the middle of the print bed',
    'Das Motiv bleibt unverändert. Mit einem gewählten Teil öffnet „Stempel“ dieses Fenster wieder.':
        'The motif stays unchanged. With a part selected, "Stamp" opens this window again.',
    'Stempel entsteht …':
        'Making stamp …',
    'Der Stempel ließ sich nicht machen (%s).':
        'The stamp could not be made (%s).',
    'Stempel: %d Teile liegen druckfertig mitten auf der Druckplatte':
        'Stamp: %d parts lie ready to print in the middle of the print bed',
    'Stempel: %d Teile stehen zusammengebaut mitten auf der Druckplatte':
        'Stamp: %d parts stand assembled in the middle of the print bed',
    'Stempel: %s':
        'Stamp: %s',
})

# 0.130.1 - Stempel: Loch im Boden
EN2.update({
    'Loch im Boden (Motivplatte herausdrücken)':
        'Hole in the floor (push out the motif plate)',
    'Loch-Ø':
        'Hole Ø',
    'Mittig im Boden, unten 0.4 mm gefast: Durch das Loch lässt sich die Motivplatte von unten herausdrücken. Vor dem Gießen das Loch von unten mit Klebeband abkleben.':
        'In the middle of the floor, 0.4 mm chamfer at the bottom: push the motif plate out from below through the hole. Before casting, seal the hole from below with tape.',
    'Loch im Boden Ø %s mm - vor dem Gießen von unten mit Klebeband abkleben':
        'Hole in the floor Ø %s mm - seal it from below with tape before casting',
    'Loch im Boden Ø %s mm (kleiner, damit die Motivplatte ringsum aufliegt)':
        'Hole in the floor Ø %s mm (smaller, so the motif plate rests all around)',
})

# 0.130.3 - Gussformen: Info "Silikon entfernen", duenne Haut
EN2.update({
    'Silikon entfernen – was hilft, was nicht':
        'Removing silicone – what helps, what does not',
    'Was nicht hilft':
        'What does not help',
    'Flüssig, bevor es aushärtet':
        'Liquid, before it cures',
    'Lösen, wenn es sein muss':
        'Dissolving, if you have to',
    'Auf der Haut':
        'On the skin',
    'Ausgehärtet':
        'Cured',
    'Damit es überhaupt aushärtet':
        'So that it cures at all',
    'Aceton, Isopropanol (auch 99.9 %), Spülmittel und Wasser lösen Silikon kaum: Es ist unpolar und löst sich vor allem in Benzin-artigen Lösemitteln.':
        'Acetone, isopropanol (even 99.9 %), dish soap and water hardly dissolve silicone: it is non-polar and dissolves mainly in petroleum-type solvents.',
    'Nicht verschmieren: mit Spatel oder Küchenpapier aufnehmen, Reste trocken abwischen (fusselfreies Werkstatt-Papier). Kleine Mengen auf glatten Flächen einfach aushärten lassen und am Stück abziehen. Auf Glas und rauen, saugenden Flächen (Holz, Beton, Stoff) dagegen sofort entfernen - dort hält es nach dem Aushärten fest.':
        'Do not smear it: pick it up with a spatula or kitchen paper, wipe off the rest dry (lint-free shop towels). Small amounts on smooth surfaces: simply let them cure and peel them off in one piece. On glass and on rough, absorbent surfaces (wood, concrete, fabric), however, remove it at once - there it holds tight once cured.',
    'Terpentinersatz oder Waschbenzin lösen Silikon. Sparsam auf ein Tuch geben statt schütten, gut lüften (brennbar). Dazu Nitrilhandschuhe - sie halten diese Lösemittel am besten aus. Erst an einer verdeckten Stelle testen: Lösemittel greifen manche Werkstoffe an (z. B. Wachs, Modelliermasse, manche Kunststoffe). Vor neuem Silikon ganz ablüften lassen - Reste von echtem Terpentin oder Zitrusreiniger können das Aushärten stören.':
        'Mineral spirits (white spirit) or naphtha dissolve silicone. Put a little on a cloth instead of pouring it, ventilate well (flammable). Wear nitrile gloves - they withstand these solvents best. Test on a hidden spot first: solvents attack some materials (e.g. wax, modelling clay, some plastics). Let it evaporate completely before pouring new silicone - residues of real turpentine or citrus cleaner can stop the cure.',
    'Erst trocken abwischen, dann mit Speise- oder Babyöl einreiben und abwischen, danach Seife und warmes Wasser. Möglichst keine Lösemittel auf die Haut.':
        'First wipe off dry, then rub in cooking oil or baby oil and wipe it off, then soap and warm water. Avoid solvents on the skin where you can.',
    'Abziehen oder abrubbeln, aus Ritzen abschaben. Hartnäckige Reste mit Waschbenzin anquellen lassen, dann abschaben.':
        'Peel or rub it off, scrape it out of gaps. Let stubborn residues swell with naphtha, then scrape them off.',
    'Genau nach Gewicht abwiegen und gründlich mischen, auch am Boden und an den Wänden des Bechers - ungemischte Reste bleiben klebrig. Bei additionsvernetzendem (Platin-)Silikon keine Latexhandschuhe: Latex und schwefelhaltige Knete verhindern das Aushärten, der Hersteller Smooth-On empfiehlt Vinylhandschuhe. Bei neuem Material erst eine kleine Probe gießen.':
        'Weigh exactly and mix thoroughly, including the bottom and the walls of the cup - unmixed residues stay sticky. With addition-cure (platinum) silicone, no latex gloves: latex and sulphur-containing clay stop the cure, the manufacturer Smooth-On recommends vinyl gloves. With a new material, pour a small test first.',
    'Nach Herstellerangaben (Smooth-On, Dow) und Werkstatt-Versuchen.':
        'Based on manufacturer information (Smooth-On, Dow) and workshop tests.',
    'Dünne Haut: biegsamer beim Entformen, reißt aber leichter - dünnflüssiges Silikon langsam eingießen, damit es den engen Spalt ganz füllt':
        'Thin skin: more flexible when demoulding, but tears more easily - pour low-viscosity silicone slowly so that it fills the narrow gap completely',
})

# 0.131.0 - Stempel: vollstaendig (zwei Teile mit Gewinde), Duesen-Info
EN2.update({
    'Feinste Stellen etwa %s mm: zu fein, auch für eine 0.2-mm-Düse - das Motiv mindestens %d %% größer machen (0.2 mm) bzw. %d %% (0.4 mm)':
        'Finest details about %s mm: too fine even for a 0.2 mm nozzle - make the motif at least %d %% larger (0.2 mm) or %d %% (0.4 mm)',
    'Düse: 0.4 mm reicht (feinste Stellen über 5 mm)':
        'Nozzle: 0.4 mm is enough (finest details over 5 mm)',
    'Düse: 0.4 mm reicht (feinste Stellen etwa %s mm)':
        'Nozzle: 0.4 mm is enough (finest details about %s mm)',
    'Feinste Stellen etwa %s mm: mit einer 0.4-mm-Düse knapp - eine 0.2-mm-Düse druckt sie sauber, oder das Motiv %d %% größer machen':
        'Finest details about %s mm: tight with a 0.4 mm nozzle - a 0.2 mm nozzle prints them cleanly, or make the motif %d %% larger',
    'Feinste Stellen etwa %s mm: braucht eine 0.2-mm-Düse - oder das Motiv mindestens %d %% größer machen (dann reicht eine 0.4-mm-Düse)':
        'Finest details about %s mm: needs a 0.2 mm nozzle - or make the motif at least %d %% larger (then a 0.4 mm nozzle is enough)',
    'Für TPU wird eine 0.2-mm-Düse nicht empfohlen (verstopft leicht) - lieber das Motiv größer machen':
        'A 0.2 mm nozzle is not recommended for TPU (clogs easily) - better make the motif larger',
    'Unterteil %s mm hoch - so viel braucht das Gewindeloch':
        'Base %s mm high - the threaded hole needs that much',
    'Kopf Ø %s mm (größer, damit sein Kegel über das Gewinde reicht)':
        'Head Ø %s mm (larger, so that its cone reaches over the thread)',
    'Kopf %s mm hoch (niedriger geht bei diesem Durchmesser nicht rund)':
        'Head %s mm high (lower is not possible round at this diameter)',
    'Vollständig: zwei Teile direkt drucken - das Unterteil mit dem Motiv (am besten TPU, kopfüber: das Motiv oben, ohne Stützen und Brücken) und den Kopf (z. B. PLA, steht auf seinem Gewindezapfen). Kopf ins Unterteil schrauben, bis sein Kegel in der Senkung sitzt - fertig, ohne Silikon. „X-Ray“: Unterteil durchsichtig.':
        'Complete: print two parts directly - the base with the motif (best in TPU, upside down: motif on top, no supports or bridges) and the head (e.g. PLA, stands on its threaded stud). Screw the head into the base until its cone sits in the countersink - done, without silicone. "X-Ray": base transparent.',
    'Stempel aus Schrift, Logo oder SVG - zum Gießen in Silikon oder ganz gedruckt':
        'Stamp from text, logo or SVG - cast in silicone or fully printed',
    'Art des Stempels':
        'Type of stamp',
    'Höhe des Motivs':
        'Height of the motif',
    'Das Motiv steht als Relief unter dem Unterteil, so hoch wie eingestellt (üblich sind 1.5 bis 2 mm). Ohne Haken liest sich der Abdruck wie das Motiv von oben in der Ansicht.':
        'The motif stands as a relief under the base, as high as set (1.5 to 2 mm are usual). Without the tick the print reads like the motif seen from above in the view.',
    'Unterteil (grün)':
        'Base (green)',
    'Höhe des Unterteils':
        'Height of the base',
    'Trapez wie beim Stempel zum Gießen, die Seiten höchstens 45 Grad: kopfüber gedruckt (das Motiv oben) braucht es weder Stützen noch Brücken. Oben sitzen die Senkung und das Innengewinde (8 mm tief); das Loch endet als Kegel.':
        'Frustum like the stamp for casting, sides at most 45 degrees: printed upside down (motif on top) it needs neither supports nor bridges. On top sit the countersink and the internal thread (8 mm deep); the hole ends in a cone.',
    'Kopf-Höhe':
        'Head height',
    'Rund zum Greifen; unten ein 45-Grad-Kegel, der in der Senkung des Unterteils sitzt. Gedruckt steht der Kopf auf seinem Gewindezapfen, ohne Stützen.':
        'Round to grip; underneath a 45-degree cone that sits in the countersink of the base. Printed, the head stands on its threaded stud, without supports.',
    'Grobes Gewinde: Flanken 45 Grad, Grat und Grund flach - druckt senkrecht ohne Stützen und ohne scharfe Kanten. Spiel = Unterschied der Maße (je Seite die Hälfte), auf 0.01 mm genau eintippbar.':
        'Coarse thread: 45-degree flanks, flat crest and root - prints vertically without supports and without sharp edges. Play = difference of the sizes (half on each side), can be typed to 0.01 mm.',
    'Das Unterteil am besten in TPU drucken (hohe Füllung, damit die Fläche nicht nachgibt), den Kopf in PLA oder PETG. Das Motiv bleibt unverändert; mit einem gewählten Teil öffnet „Stempel“ dieses Fenster wieder.':
        'Best print the base in TPU (high infill so the face does not give way), the head in PLA or PETG. The motif stays unchanged; with a part selected, "Stamp" opens this window again.',
    'Vollständiger Stempel: Unterteil %s × %s × %s mm (Stempelfläche), Motiv %s × %s mm, %s mm hoch':
        'Complete stamp: base %s × %s × %s mm (stamp face), motif %s × %s mm, %s mm high',
    'Verschiedene Teile':
        'Separate parts',
    'Vollständig':
        'Complete',
    'Gießkasten, Motivplatte, Stempel und Stifte - der Stempel wird in Silikon gegossen':
        'Casting box, motif plate, stamp and pins - the stamp is cast in silicone',
    'Zwei Teile direkt drucken: Unterteil mit dem Motiv (z. B. TPU) und Kopf mit Gewinde - ohne Silikon':
        'Print two parts directly: base with the motif (e.g. TPU) and head with thread - without silicone',
    'Trodat 9052':
        'Trodat 9052',
    'Trodat 9053':
        'Trodat 9053',
    'Unterteil kopfüber (Motiv oben), Kopf auf dem Gewindezapfen - mitten auf der Druckplatte':
        'Base upside down (motif on top), head on its threaded stud - in the middle of the print bed',
    'Der Stempel steht zusammengeschraubt mitten auf der Druckplatte':
        'The stamp stands screwed together in the middle of the print bed',
    'Kopf Ø %s × %s mm; Gewinde Ø %s mm, Steigung %s mm, %s mm tief, Spiel %s mm':
        'Head Ø %s × %s mm; thread Ø %s mm, pitch %s mm, %s mm deep, play %s mm',
    'Stempel-Unterteil':
        'stamp base',
    'Stempelkopf':
        'stamp head',
    'Kopf-Ø':
        'Head Ø',
    'Gewinde-Ø':
        'Thread Ø',
    'Spiel im Gewinde':
        'Play in the thread',
    'Kopf':
        'Head',
    'Gewinde':
        'Thread',
    'Steigung':
        'Pitch',
    'Motiv':
        'Motif',
    'Mit Resin-Druck (SLA/MSLA) sind so feine Details kein Problem':
        'With resin printing (SLA/MSLA) such fine details are no problem',
    'Resin-Drucke vor dem Gießen ganz nachhärten (rundum belichten) - sonst kann Platin-Silikon an ihnen klebrig bleiben':
        'Fully post-cure resin prints before casting (expose them all round) - otherwise platinum silicone can stay sticky on them',
    'Genau nach Gewicht abwiegen und gründlich mischen, auch am Boden und an den Wänden des Bechers - ungemischte Reste bleiben klebrig. Bei additionsvernetzendem (Platin-)Silikon keine Latexhandschuhe: Latex und schwefelhaltige Knete verhindern das Aushärten, der Hersteller Smooth-On empfiehlt Vinylhandschuhe. Resin-Drucke vorher ganz nachhärten (rundum belichten), sonst bleibt Platin-Silikon an ihnen klebrig. Bei neuem Material erst eine kleine Probe gießen.':
        'Weigh exactly and mix thoroughly, including the bottom and the walls of the cup - unmixed residues stay sticky. With addition-cure (platinum) silicone, no latex gloves: latex and sulphur-containing clay stop the cure, the manufacturer Smooth-On recommends vinyl gloves. Fully post-cure resin prints beforehand (expose them all round), otherwise platinum silicone stays sticky on them. With a new material, pour a small test first.',
    'Resin-Drucke vor dem Gießen ganz nachhärten (rundum belichten) oder mit Acryl versiegeln (sprühen, pinseln oder tauchen) - sonst kann Platin-Silikon an ihnen klebrig bleiben':
        'Fully post-cure resin prints before casting (expose them all round) or seal them with acrylic (spray, brush or dip) - otherwise platinum silicone can stay sticky on them',
    'Genau nach Gewicht abwiegen und gründlich mischen, auch am Boden und an den Wänden des Bechers - ungemischte Reste bleiben klebrig. Bei additionsvernetzendem (Platin-)Silikon keine Latexhandschuhe: Latex und schwefelhaltige Knete verhindern das Aushärten, der Hersteller Smooth-On empfiehlt Vinylhandschuhe. Resin-Drucke vorher ganz nachhärten (rundum belichten) oder mit Acryl versiegeln (Acryllack oder -farbe sprühen, pinseln oder tauchen, ganz trocknen lassen), sonst bleibt Platin-Silikon an ihnen klebrig. Bei neuem Material erst eine kleine Probe gießen.':
        'Weigh exactly and mix thoroughly, including the bottom and the walls of the cup - unmixed residues stay sticky. With addition-cure (platinum) silicone, no latex gloves: latex and sulphur-containing clay stop the cure, the manufacturer Smooth-On recommends vinyl gloves. Fully post-cure resin prints beforehand (expose them all round) or seal them with acrylic (spray, brush or dip acrylic lacquer or paint, let it dry completely), otherwise platinum silicone stays sticky on them. With a new material, pour a small test first.',
    'Kopf Ø %s mm (größer, damit er über den Hals reicht)':
        'Head Ø %s mm (larger, so that it reaches over the neck)',
    'Hals-Höhe':
        'Neck height',
    'Oben rund zum Greifen, darunter der Hals mit leichter Taille für die Finger, unten ein 45-Grad-Kegel, der in der Senkung des Unterteils sitzt. Gedruckt steht der Kopf auf seinem Gewindezapfen, ohne Stützen.':
        'Round on top to grip, below it the neck with a slight waist for the fingers, underneath a 45-degree cone that sits in the countersink of the base. Printed, the head stands on its threaded stud, without supports.',
    'Kopf Ø %s mm, %s mm über dem Unterteil (Hals %s mm); Gewinde Ø %s mm, Steigung %s mm, %s mm tief, Spiel %s mm':
        'Head Ø %s mm, %s mm above the base (neck %s mm); thread Ø %s mm, pitch %s mm, %s mm deep, play %s mm',
    'Vollständig: zwei Teile direkt drucken - das Unterteil mit dem Motiv (kopfüber: das Motiv oben, ohne Stützen und Brücken; z. B. TPU - weich, kommt Silikon am nächsten - oder PLA, PETG) und den Kopf (z. B. PLA, steht auf seinem Gewindezapfen). Kopf ins Unterteil schrauben, bis sein Kegel in der Senkung sitzt - fertig, ohne Silikon. „X-Ray“: Unterteil durchsichtig.':
        'Complete: print two parts directly - the base with the motif (upside down: motif on top, no supports or bridges; e.g. TPU - soft, closest to silicone - or PLA, PETG) and the head (e.g. PLA, stands on its threaded stud). Screw the head into the base until its cone sits in the countersink - done, without silicone. "X-Ray": base transparent.',
    'Material nach Wunsch: TPU ist weich und kommt Silikon am nächsten, PLA oder PETG gehen auch (hohe Füllung, damit die Fläche nicht nachgibt); den Kopf z. B. in PLA oder PETG. Das Motiv bleibt unverändert; mit einem gewählten Teil öffnet „Stempel“ dieses Fenster wieder.':
        'Material as you like: TPU is soft and closest to silicone, PLA or PETG work too (high infill so the face does not give way); the head e.g. in PLA or PETG. The motif stays unchanged; with a part selected, "Stamp" opens this window again.',
    'Falls in TPU: dafür wird eine 0.2-mm-Düse nicht empfohlen (verstopft leicht) - dann lieber das Motiv größer machen oder PLA/PETG nehmen':
        'If in TPU: a 0.2 mm nozzle is not recommended for it (clogs easily) - then better make the motif larger or use PLA/PETG',
})

# 0.132.0: negative Gussform mit 4 Teilen
EN2.update({
    '4 Teile gehen hier nicht (für die Rippe als zweite Fuge ist kein Platz) - die Form hat 2 Teile':
        '4 parts are not possible here (there is no room for the rib as the second seam) - the mold has 2 parts',
    'Formteil 1a':
        'Mold part 1a',
    'Formteil 1b':
        'Mold part 1b',
    'Formteil 2a':
        'Mold part 2a',
    'Formteil 2b':
        'Mold part 2b',
    '4 Teile: Die Stützrippe ist die zweite Fuge - jede Hälfte ist dort noch einmal geteilt, jedes Teil zieht wie seine Hälfte ab. An beiden Enden der Rippe halten Leisten mit Klemmen (blau) und Passkegeln die Teile zusammen, die Klammern (orange) bleiben dort frei. Gut für lange Formen (mehrere Figuren) und kleine Druckplatten.':
        '4 parts: the support rib is the second seam - each half is split there once more, every part pulls off like its half. At both ends of the rib, strips with clips (blue) and alignment cones hold the parts together, the clamps (orange) keep clear of them. Good for long molds (several figures) and small print beds.',
    'Zwei Formhälften, geteilt an der Trennfläche':
        'Two mold halves, split at the parting surface',
    'Jede Hälfte zusätzlich an der Stützrippe geteilt - kleinere Teile zum Drucken und Abnehmen':
        'Each half additionally split at the support rib - smaller parts to print and remove',
    '4 Teile: jede Hälfte an der Stützrippe geteilt, dort an beiden Enden %d Klemmen und %d Passkegel':
        '4 parts: each half split at the support rib, there %d clips and %d alignment cones at both ends',
    '2 Teile':
        '2 parts',
    '4 Teile':
        '4 parts',
})

# 0.132.0: positive Gussform mit 4 Teilen und Aussenwand
EN2.update({
    'Die zweite Trennfläche liegt zu nah an der Außenseite des Blocks - Lage näher zur Mitte schieben.':
        'The second parting plane is too close to the outside of the block - move it closer to the middle.',
    'Die zweite Trennfläche trifft das Objekt nicht.':
        'The second parting plane does not hit the object.',
    'Für Passstifte liegt die zweite Trennfläche zu nah am Rand - die Teile dort ohne Passstifte.':
        'The second parting plane is too close to the edge for dowel pins - the parts have no dowel pins there.',
    'Ohne Stecker hat die zweite Trennfläche keine Passstifte.':
        'Without pins the second parting plane has no dowel pins.',
    'Ein Teil ist leer - Lage der zweiten Trennfläche ändern.':
        'A part is empty - change the position of the second parting plane.',
    'Teil %s zerfällt in %d Stücke (eines liegt lose zwischen Objekt und Trennflächen) - Lage oder Achse der zweiten Trennfläche ändern.':
        'Part %s falls apart into %d pieces (one lies loose between the object and the parting planes) - change the position or axis of the second parting plane.',
    'Passstift %d findet keinen Platz neben dem Objekt - Abstand zum Objekt vergrößern oder kleinere Stecker.':
        'Dowel pin %d finds no room next to the object - increase the distance to the object or choose smaller pins.',
    'Teil %s zerfällt':
        'Part %s falls apart',
    'Außenwand':
        'Outer wall',
    'Außenwand um die Form (statt Schraubzwingen)':
        'Outer wall around the mold (instead of screw clamps)',
    'Ein Rohr, das über die zusammengesetzte Form geschoben wird: Es hält die Teile zusammen und deckt die Fugen ab. Innen ist es um das Spiel je Seite größer als der Block (0.15 mm sitzt stramm - geht es zu schwer, mehr Spiel). Fasen an beiden Enden helfen beim Aufschieben, die Kanten des Blocks bekommen eine kleine Fase. Über den Gießlöchern hat die Wand Löcher: so aufschieben, dass sie übereinanderliegen. Sie druckt stehend ohne Stützen.':
        'A sleeve that slides over the assembled mold: it holds the parts together and covers the seams. Inside it is larger than the block by the clearance per side (0.15 mm fits snugly - if it is too tight, more clearance). Chamfers at both ends help sliding it on, the edges of the block get a small chamfer. Above the pour holes the wall has holes: slide it on so that they line up. It prints standing without supports.',
    'Alle Teile liegen danach mit der offenen Seite nach oben nebeneinander rechts neben dem Objekt (Außenwand und Passstifte stehend) - fertig zum Drucken. Das Objekt bleibt unverändert.':
        'Afterwards all parts lie next to each other to the right of the object, open side up (outer wall and dowel pins standing) - ready to print. The object stays unchanged.',
    '4 Teile: Jede Hälfte ist an der zweiten Trennfläche noch einmal geteilt - jedes Teil geht für sich vom Guss ab. Dort richten lose Passstifte die Teile aus (Ø wie die Stecker, einzeln stehend gedruckt); ihre Löcher haben oben eine Spitze, so druckt man sie ohne Stützen. Zusammen hält sie die Außenwand (unten), sonst Zwingen oder Gummibänder.':
        '4 parts: each half is split once more at the second parting plane - every part comes off the cast on its own. There, loose dowel pins align the parts (Ø like the pins, printed standing on their own); their holes have a point at the top, so they print without supports. The outer wall (below) holds everything together, otherwise clamps or rubber bands.',
    'Spiel je Seite':
        'Clearance per side',
    'Zwei Hälften, geteilt an der Trennfläche':
        'Two halves, split at the parting plane',
    'Jede Hälfte zusätzlich quer geteilt - schwierige Formen gehen leichter auseinander, kleinere Teile zum Drucken':
        'Each half additionally split crosswise - difficult molds come apart more easily, smaller parts to print',
    '4 Teile: zweite Trennfläche quer zur %s-Achse, %d lose Passstifte Ø %s × %s mm':
        '4 parts: second parting plane perpendicular to the %s axis, %d loose dowel pins Ø %s × %s mm',
    'Außenwand %s mm dick, innen %s × %s mm (Spiel %s mm je Seite), %s mm hoch':
        'Outer wall %s mm thick, inside %s × %s mm (clearance %s mm per side), %s mm high',
    'Wanddicke':
        'Wall thickness',
    'Lage der zweiten Trennfläche (0 = Mitte)':
        'Position of the second parting plane (0 = middle)',
    'Gussform: %d Teile liegen rechts neben „%s“, offene Seite oben':
        'Mold: %d parts lie to the right of “%s”, open side up',
    'Die zweite Trennfläche steht quer zur X-Achse':
        'The second parting plane is perpendicular to the X axis',
    'Die zweite Trennfläche steht quer zur Y-Achse':
        'The second parting plane is perpendicular to the Y axis',
    'Die zweite Trennfläche steht quer zur Z-Achse':
        'The second parting plane is perpendicular to the Z axis',
})

# 0.133.0: Profile der Generatoren (Profil waehlen, Profil-Manager)
EN2.update({
    'Bitte einen Namen eingeben.':
        'Please enter a name.',
    'Der Name darf nicht mit einem Leerzeichen oder Punkt enden oder mit einem Leerzeichen beginnen.':
        'The name must not end with a space or period or begin with a space.',
    'Der Name ist zu lang (höchstens %d Zeichen).':
        'The name is too long (at most %d characters).',
    'Diese Zeichen gehen in einem Namen nicht: %s':
        'These characters are not allowed in a name: %s',
    '„%s“ ist unter Windows ein reservierter Name - bitte einen anderen wählen.':
        '“%s” is a reserved name in Windows - please choose another one.',
    '„Standard“ sind die Vorgaben des Programms und bleiben geschützt - bitte einen anderen Namen wählen.':
        '“Standard” is the program defaults and stays protected - please choose another name.',
    'Das Profil „%s“ gibt es nicht (mehr).':
        'The profile “%s” does not exist (any more).',
    'Das Profil „%s“ gehört zu einem anderen Generator (%s).':
        'The profile “%s” belongs to another generator (%s).',
    'Ein Profil „%s“ gibt es schon.':
        'A profile “%s” already exists.',
    'SVG Generator':
        'SVG Generator',
    'Gussform (positiv)':
        'Mold (positive)',
    'Kettengeflecht (%s)':
        'Chainmail fabric (%s)',
    'Das Profil „%s“ lässt sich nicht lesen (%s).':
        'The profile “%s” cannot be read (%s).',
    'Profil wählen':
        'Choose profile',
    'Gespeicherte Einstellungen laden, speichern, umbenennen, löschen':
        'Load, save, rename, delete saved settings',
    'Das gewählte Profil übernehmen':
        'Apply the selected profile',
    'Die aktuellen Einstellungen unter dem Namen speichern':
        'Save the current settings under the name',
    'Das gewählte Profil bekommt den Namen aus dem Feld':
        'The selected profile gets the name from the field',
    'Das gewählte Profil löschen':
        'Delete the selected profile',
    'Profile – %s':
        'Profiles – %s',
    'Profil löschen':
        'Delete profile',
    'Der Ordner für Profile ist nicht beschreibbar (%s).':
        'The folder for profiles is not writable (%s).',
    'Gespeicherte Einstellungen dieses Generators. „Laden“ übernimmt das gewählte Profil (auch Doppelklick), „Speichern“ legt die aktuellen Einstellungen unter dem Namen ab. „Standard“ sind die Vorgaben des Programms und bleiben geschützt.':
        'Saved settings of this generator. “Load” applies the selected profile (also double-click), “Save” stores the current settings under the name. “Standard” is the program defaults and stays protected.',
    'Vorgaben des Programms (geschützt), HoneyCAD %s':
        'Program defaults (protected), HoneyCAD %s',
    'Gespeichert %s mit HoneyCAD %s':
        'Saved %s with HoneyCAD %s',
    'Die Profil-Datei lässt sich nicht schreiben (%s).':
        'The profile file cannot be written (%s).',
    'Das ging nicht (%s).':
        'That did not work (%s).',
    'Bitte zuerst ein Profil in der Liste wählen.':
        'Please select a profile in the list first.',
    'Profil speichern':
        'Save profile',
    '„Standard“ sind die Vorgaben des Programms und bleiben geschützt.':
        '“Standard” is the program defaults and stays protected.',
    'Bitte im Feld „Name“ den neuen Namen eintragen.':
        'Please enter the new name in the “Name” field.',
    'Das Profil „%s“ löschen? Das lässt sich nicht rückgängig machen.':
        'Delete the profile “%s”? This cannot be undone.',
    '(Vorgaben, geschützt)':
        '(defaults, protected)',
    'Das Profil „%s“ gibt es schon. Mit den aktuellen Einstellungen überschreiben?':
        'The profile “%s” already exists. Overwrite it with the current settings?',
    'Kettengeflecht (HoneyCAD-Gewebe)':
        'Chainmail fabric (HoneyCAD fabric)',
    'Kettengeflecht (Dreieck-Gewebe)':
        'Chainmail fabric (Triangle fabric)',
    'Kettengeflecht (Bogenwaben)':
        'Chainmail fabric (Arched honeycomb)',
    'Kettengeflecht (Drachenschuppen)':
        'Chainmail fabric (Dragon scales)',
    'Kettengeflecht (Klassische Ringe)':
        'Chainmail fabric (Classic rings)',
    'Individuell...':
        'Custom...',
    'Laden':
        'Load',
    'Umbenennen':
        'Rename',
    'passt zu den aktuellen Einstellungen':
        'matches the current settings',
    'Profil':
        'Profile',
    'Den Ordner mit den Profilen dieses Generators öffnen - zum Sichern oder Weitergeben: %s':
        'Open the folder with the profiles of this generator - to back them up or pass them on: %s',
    'Der Ordner ließ sich nicht öffnen (%s).':
        'The folder could not be opened (%s).',
})

# 0.134.0: Zerschneider
EN2.update({
    'Der Strich ist zu kurz.':
        'The stroke is too short.',
    'Aus dem Strich ergibt sich keine Seite - bitte neu zeichnen.':
        'The stroke does not give a side - please draw it again.',
    'Der Schnitt trifft das Objekt nicht - der Strich muss durch das Objekt gehen.':
        'The cut does not hit the object - the stroke has to go through the object.',
    'Mehr Facetten ging nicht - das Netz bleibt, wie es ist.':
        'More facets did not work - the mesh stays as it is.',
    'Die Form ist zu klein.':
        'The shape is too small.',
    'Orange entfernen':
        'Remove orange',
    'Blau entfernen':
        'Remove blue',
    'Beide behalten':
        'Keep both',
    'Jedes Dreieck in vier teilen - die Form bleibt gleich':
        'Split every triangle into four - the shape stays the same',
    'Ausdünnen, ohne die Form sichtbar zu ändern':
        'Thin out without visibly changing the shape',
    'Für den Schnitt nicht nötig: er rechnet exakt, auch bei groben Netzen.':
        'Not needed for the cut: it is computed exactly, even on coarse meshes.',
    'Gerader Schnitt durch das ganze Objekt':
        'Straight cut through the whole object',
    'Schnitt entlang einer frei gezeichneten Linie':
        'Cut along a freely drawn line',
    'Schnitt setzen':
        'Set cut',
    'Zeichnen einschalten: der Schnitt kommt aus der aktuellen Sicht':
        'Switch on drawing: the cut comes from the current view',
    'Was soll weg?':
        'What should go?',
    'Schnitt ausführen':
        'Execute cut',
    'Den gesetzten Schnitt ausführen - das Fenster bleibt offen':
        'Execute the set cut - the window stays open',
    'Den letzten Schritt im Zerschneider zurücknehmen (Strg+Z)':
        'Undo the last step in the cutter (Ctrl+Z)',
    'Die geschnittenen Teile in den Entwurf übernehmen':
        'Take the cut parts into the design',
    'Zuerst ausrichten (ziehen = drehen, Mausrad = Zoom, rechte Maustaste = verschieben, Würfel = gerade Ansicht), dann „Schnitt setzen“. Geschnitten wird durch das ganze Objekt, wie man es gerade sieht.':
        'First align (drag = rotate, mouse wheel = zoom, right mouse button = pan, cube = straight view), then “Set cut”. The cut goes through the whole object as you see it right now.',
    'Zerschneider: zuerst genau ein Objekt wählen (kein Loch)':
        'Cutter: first select exactly one object (no hole)',
    'Linie: von einem Rand zum anderen ziehen (Umschalt/Strg: 15°-Schritte). Sie wird bis über das Objekt verlängert.':
        'Line: drag from one edge to the other (Shift/Ctrl: 15° steps). It is extended across the object.',
    'Freihand: mit gedrückter Maustaste zeichnen. Die Enden laufen geradeaus weiter; Ende am Anfang = Form ausstechen.':
        'Freehand: draw with the mouse button held down. The ends continue straight on; end at the start = cut out the shape.',
    'Gesetzt: blau %s cm³, orange %s cm³ - „Schnitt ausführen“ oder neu zeichnen.':
        'Set: blue %s cm³, orange %s cm³ - “Execute cut” or draw again.',
    'Zerschneider: „%s“ ersetzt durch %d Teil(e)':
        'Cutter: “%s” replaced by %d part(s)',
    'Zerschneider: ':
        'Cutter: ',
    'Der Strich ist zu kurz - bitte durch das Objekt ziehen.':
        'The stroke is too short - please drag it through the object.',
    'Erst „Schnitt setzen“ und eine Linie durch das Objekt ziehen.':
        'First “Set cut” and drag a line through the object.',
    'Dann bliebe nichts übrig - die andere Seite wählen.':
        'Then nothing would be left - choose the other side.',
    'Weniger Facetten geht hier nicht, ohne die Form zu ändern.':
        'Fewer facets is not possible here without changing the shape.',
    'Facetten: %s Dreiecke':
        'Facets: %s triangles',
    'Viele Facetten - Drehen und Schneiden werden langsamer. „− Weniger Facetten“ dünnt aus.':
        'Many facets - rotating and cutting get slower. “− Fewer facets” thins them out.',
    '„Übernehmen“ setzt das Ergebnis in den Entwurf.':
        '“Apply” puts the result into the design.',
    'Die Schnitte verwerfen und das Fenster schließen?':
        'Discard the cuts and close the window?',
    'Nichts zum Zurücknehmen.':
        'Nothing to undo.',
    'Mehr Facetten geht nicht - es wären zu viele.':
        'More facets is not possible - there would be too many.',
    'Der Schnitt ließ sich nicht rechnen (%s).':
        'The cut could not be computed (%s).',
    'Mehr Facetten geht nicht: es wären über %s.':
        'More facets is not possible: there would be more than %s.',
    'Schnitt setzen: ':
        'Set cut: ',
    'Linie ziehen':
        'drag a line',
    'Freihand zeichnen':
        'draw freehand',
    'Zerschneider':
        'Cutter',
    'Facetten':
        'Facets',
    'Schnitt':
        'Cut',
    'Linie':
        'Line',
    'Freihand':
        'Freehand',
    '+ Mehr Facetten':
        '+ More facets',
    '− Weniger Facetten':
        '− Fewer facets',
    '%d Teil(e), zusammen %s cm³':
        '%d part(s), together %s cm³',
    'Leiste nach links blättern':
        'Scroll the toolbar to the left',
    'Leiste nach rechts blättern':
        'Scroll the toolbar to the right',
    'Zerschneider: erst ein Objekt wählen - aus der aktuellen Sicht mit einer Linie oder freihand durch das ganze Objekt schneiden, eine Seite entfernen oder beide behalten':
        'Cutter: first select an object - cut through the whole object from the current view with a line or freehand, remove one side or keep both',
    'Die Schnittfläche ist zu klein für Passstifte dieser Größe (mit %s mm Wand).':
        'The cut face is too small for dowel pins of this size (with %s mm wall).',
    'Keine Schnittfläche für Passstifte gefunden.':
        'No cut face found for dowel pins.',
    'Passstift %d auf %s mm gekürzt (sonst wäre die Wand dünner als %s mm).':
        'Dowel pin %d shortened to %s mm (otherwise the wall would be thinner than %s mm).',
    'Letzten Schnitt bearbeiten':
        'Edit last cut',
    'Linie verschieben, drehen oder ihre Enden ziehen - auch nach „Schnitt ausführen“':
        'Move or rotate the line or drag its ends - also after “Execute cut”',
    'Letzten Schnitt bearbeiten: an der Linie oder am Punkt ziehen = verschieben, am Ring ziehen = drehen (Umschalt: 15°-Schritte), bei der Linie die Enden ziehen. Danach „Schnitt ausführen“.':
        'Edit last cut: drag the line or the dot = move, drag the ring = rotate (Shift: 15° steps), drag the ends of a line. Then “Execute cut”.',
    'Länge (mm)':
        'Length (mm)',
    'Spiel (mm)':
        'Clearance (mm)',
    'Wand mindestens (mm)':
        'Wall at least (mm)',
    'Passstifte gibt es nur beim geraden Schnitt (Linie) - dieser Schnitt bleibt ohne.':
        'Dowel pins only come with a straight cut (line) - this cut stays without.',
    'Schnitt bearbeiten':
        'Edit cut',
    'Nur beim geraden Schnitt (Linie). Die Stifte druckt man einzeln stehend, beide Teile bekommen Löcher. Zu lange Stifte werden gekürzt, damit um jedes Loch überall die Wand bleibt.':
        'Only with a straight cut (line). The pins are printed standing on their own, both parts get holes. Pins that are too long are shortened so the wall stays everywhere around each hole.',
    'Noch kein Schnitt zum Bearbeiten.':
        'No cut to edit yet.',
    '%d Passstift(e) - beim Übernehmen stehen sie neben den Teilen':
        '%d dowel pin(s) - on apply they stand next to the parts',
})

# 0.134.1: Zerschneider-Ansicht, Stempel abgerundet
EN2.update({
    'Facetten sichtbar':
        'Show facets',
    'Kanten abrunden':
        'Round the edges',
    'Bodengitter':
        'Floor grid',
    'Unterkante und Ecken des Unterteils gerundet (0 = scharf), damit das Stempelkissen heil bleibt. Die Ecken werden doppelt so rund; neben dem Motiv bleibt immer der Rand.':
        'Bottom edge and corners of the base rounded (0 = sharp) so the ink pad stays intact. The corners get twice as round; next to the motif the border always stays.',
})

# 0.134.2: Passstifte - Platz in der ganzen Schnittflaeche
EN2.update({
    'Passstift auf %s mm gekürzt (sonst wäre die Wand dünner als %s mm).':
        'Pin shortened to %s mm (otherwise the wall would be thinner than %s mm).',
    'Passstifte auf %s mm gekürzt (sonst wäre die Wand dünner als %s mm).':
        'Pins shortened to %s mm (otherwise the wall would be thinner than %s mm).',
    'Kein Platz für einen Passstift dieser Größe (mit %s mm Wand) - hier passt höchstens %s mm.':
        'No room for a pin of this size (with a %s mm wall) - at most %s mm fits here.',
    'Hier hat auch der kleinste Passstift (1 mm) mit %s mm Wand keinen Platz.':
        'Even the smallest pin (1 mm) with a %s mm wall has no room here.',
})

# 0.134.3: Zerschneider - Durchgehender Schnitt, Passstift-Plan beim Setzen, Schnitt verschieben; Bodengitter
EN2.update({
    'Durchgehender Schnitt':
        'Continuous cut',
    'Schnitt verschieben':
        'Move cut',
    'Den gesetzten Schnitt parallel dorthin schieben, wo die Passstifte Platz haben':
        'Move the set cut in parallel to where the pins fit',
    'Der Strich trennt nichts ab - er muss ganz über das Teil gehen (oder „Durchgehender Schnitt“ einschalten).':
        'The stroke does not separate anything - it has to cross the whole part (or switch on "Continuous cut").',
    'Kein Platz für einen Passstift dieser Größe.':
        'No room for a pin of this size.',
    'Für die eingestellten Passstifte ist an diesem Schnitt kein Platz.':
        'There is no room for the chosen pins at this cut.',
    '„Schnitt verschieben“ legt ihn dorthin.':
        '"Move cut" puts it there.',
    'Trotzdem ohne Passstift schneiden?':
        'Cut anyway without a pin?',
    'Blau':
        'blue',
    'Orange':
        'orange',
    '%s mm weiter Richtung %s haben die Passstifte Platz (%s mm lang).':
        '%s mm further towards %s the pins fit (%s mm long).',
    'Schnitt %s mm Richtung %s verschieben':
        'Move cut %s mm towards %s',
    'Passstifte: %d Stück, %s mm lang (grün in der Vorschau).':
        'Pins: %d, %s mm long (green in the preview).',
    'Linie: ganz über das Teil ziehen, das ab soll (Umschalt/Strg: 15°-Schritte). Geschnitten wird nur entlang der Linie - in die Tiefe ganz durch.':
        'Line: drag across the whole part that should come off (Shift/Ctrl: 15° steps). Only along the line is cut - all the way through in depth.',
    'Freihand: mit gedrückter Maustaste zeichnen. Geschnitten wird nur entlang des Gezeichneten - in die Tiefe ganz durch; Ende am Anfang = Form ausstechen.':
        'Freehand: draw with the mouse button held. Only along the drawing is cut - all the way through in depth; end at the start = cut out the shape.',
    'Bodengitter an':
        'Floor grid on',
    'Bodengitter aus':
        'Floor grid off',
})
EN2.update({
    # 3MF-Export (0.135.0)
    'Export als 3MF (Teile und Farben, z. B. Bambu Studio)...':
        'Export as 3MF (parts and colours, e.g. Bambu Studio)...',
    '3MF-Datei': '3MF file',
    '3MF-Export': '3MF export',
    'Objekte: %d   Teile: %d   Filamente: %d': 'Objects: %d   Parts: %d   Filaments: %d',
    'Filament %d': 'Filament %d',
    'Die Teile sind diesen Filamenten schon zugeordnet. Bambu Studio übernimmt die Farben nicht aus der Datei: lege dort '
    'vor dem Öffnen mindestens %d Filamente an und stelle ihre Farben wie oben ein.':
        'The parts are already assigned to these filaments. Bambu Studio does not take the colours from the file: before '
        'opening it, set up at least %d filaments there and set their colours as shown above.',
    'Nichts zu exportieren - kein sichtbarer Körper.': 'Nothing to export - no visible body.',
    'Ungültige Koordinaten (NaN) im Netz.': 'Invalid coordinates (NaN) in the mesh.',
    'Teil %d': 'Part %d',
})
EN2.update({
    # Toleranz im Eigenschaften-Feld (0.136.0)
    'Toleranz:': 'Tolerance:',
    'Toleranz': 'Tolerance',
    'Objekt um die Toleranz vergrößern: jedes Maß wird um den Wert größer, die Oberfläche wandert rundum um die '
    'Hälfte nach außen (Löcher im Objekt werden kleiner). Bei einem Loch-Objekt wird das Loch größer.':
        'Enlarge the object by the tolerance: every dimension grows by the value, the surface moves outwards all around by '
        'half of it (holes in the object get smaller). For a hole object the hole gets larger.',
    'Objekt um die Toleranz verkleinern: jedes Maß wird um den Wert kleiner, die Oberfläche wandert rundum um die '
    'Hälfte nach innen (Löcher im Objekt werden größer). Bei einem Loch-Objekt wird das Loch kleiner.':
        'Shrink the object by the tolerance: every dimension shrinks by the value, the surface moves inwards all around by '
        'half of it (holes in the object get larger). For a hole object the hole gets smaller.',
    'Toleranz in mm (genau auf 0.01 mm, z. B. 0.12 oder 0.15): um so viel ändert ein Druck auf + oder − jedes '
    'Maß. Pfeiltasten: ±0.01 mm':
        'Tolerance in mm (exact to 0.01 mm, e.g. 0.12 or 0.15): each click on + or − changes every dimension by this much. '
        'Arrow keys: ±0.01 mm',
    'Toleranz: bitte eine Zahl in mm eingeben, z. B. 0.12': 'Tolerance: please enter a number in mm, e.g. 0.12',
    'Die Toleranz muss größer als 0 sein': 'The tolerance must be greater than 0',
    'Größte Toleranz: %s mm': 'Largest tolerance: %s mm',
    'Erst ein Objekt wählen, dann + oder − drücken': 'Select an object first, then press + or −',
    'Gesperrte Objekte und Bild-Ebenen bekommen keine Toleranz': 'Locked objects and image planes get no tolerance',
    'Toleranz abgebrochen - nichts geändert': 'Tolerance cancelled - nothing changed',
    'Toleranz nicht geändert': 'Tolerance not changed',
    'Toleranz %s mm auf %d Objekte': 'Tolerance %s mm on %d objects',
    'Toleranz %s mm: %s → %s mm (Rand je Seite %s mm)': 'Tolerance %s mm: %s → %s mm (surface per side %s mm)',
    'insgesamt %s mm': 'in total %s mm',
    'Toleranz wieder entfernt': 'tolerance removed again',
    'Toleranz %s mm': 'Tolerance %s mm',
    'Toleranz entfernt': 'Tolerance removed',
    'Toleranz: Oberfläche wird versetzt ...': 'Tolerance: offsetting the surface ...',
    'Toleranz: Überschneidungen werden gesucht ...': 'Tolerance: looking for self-intersections ...',
    'Toleranz: Problemstellen werden eingegrenzt ...': 'Tolerance: narrowing down problem spots ...',
    'Toleranz: Problemstellen werden ausgeglichen ...': 'Tolerance: repairing problem spots ...',
    'Toleranz: wird zusammengefügt ...': 'Tolerance: joining ...',
    'Bild-Ebenen haben keine Toleranz.': 'Image planes have no tolerance.',
    'Das Objekt ist zu klein für diese Toleranz (kleinstes Maß %s mm).':
        'The object is too small for this tolerance (smallest dimension %s mm).',
    'Das Objekt hat keine Flächen.': 'The object has no faces.',
    'Der Körper ist zu dünn für diese Toleranz.': 'The body is too thin for this tolerance.',
    'Bei dieser Toleranz bleibt vom Körper nichts übrig.': 'Nothing of the body remains with this tolerance.',
    'Die Toleranz ergab keinen geschlossenen Körper (%s).': 'The tolerance did not give a closed body (%s).',
    'Die Toleranz ergab keinen geschlossenen Körper.': 'The tolerance did not give a closed body.',
    'Die Toleranz ließ sich an dieser Form nicht sauber berechnen.': 'The tolerance could not be calculated cleanly for this shape.',
    'Diese Form ist für die Toleranz zu fein (%d Problemstellen). Nimm einen kleineren Wert.':
        'This shape is too fine for the tolerance (%d problem spots). Use a smaller value.',
    'Für diese Form fehlt das Rust-Modul (Prüfung auf Überschneidungen).': 'The Rust module is missing for this shape (check for self-intersections).',
    'Die Toleranz konnte nicht berechnet werden (%s).': 'The tolerance could not be calculated (%s).',
    'Der Körper ist nicht geschlossen. Schließe oder repariere ihn zuerst.':
        'The body is not closed. Close or repair it first.',
    'Getrennt: die Toleranz der Gruppe gilt nur für die Gruppe - die Teile sind wieder ohne Toleranz':
        'Ungrouped: the tolerance of the group only applies to the group - the parts are without tolerance again',
    'Toleranz wird berechnet ...': 'Calculating tolerance ...',
    'Toleranz: Oberfläche wird geglättet ...': 'Tolerance: smoothing the surface ...',
    'Toleranz abgebrochen - Größe zurückgenommen': 'Tolerance cancelled - size change undone',
    'Kleinste Toleranz: %s mm': 'Smallest tolerance: %s mm',
    'Selektives Glätten: Dieses Objekt hat eine Toleranz. Nimm sie erst mit − zurück, glätte die Kanten und drücke danach wieder +.':
        'Selective smoothing: this object has a tolerance. Remove it with − first, smooth the edges, then press + again.',
})

# ---------------------------------------------------------------- 0.137.0: SVG Generator - Konturverstaerkung, Plattenloecher
EN2.update({
    'Kontur (feine Linien druckbar machen)': 'Contour (make fine lines printable)',
    'Konturverstärkung': 'Contour reinforcement',
    'Farbe der Kontur': 'Contour colour',
    'Die Kontur wird ringsum um diesen Wert breiter (+) oder schmaler (−),\nLinien also um den doppelten Wert. Sie wächst nur in die Nachbarteile:\nUmriss und Löcher des Motivs bleiben. Danach gilt die Toleranz.':
        'The contour gets wider (+) or narrower (−) by this value on every side,\nso lines change by twice the value. It only grows into neighbouring parts:\nthe outline and holes of the motif stay. The tolerance is applied afterwards.',
    'Kontur: %s': 'Contour: %s',
    '%d Stücke, alle bleiben': '%d pieces, all remain',
    '%d Stücke:': '%d pieces:',
    '%d zu schmal (weniger als die Hälfte bleibt)': '%d too narrow (less than half remains)',
    '%d fallen weg': '%d are lost',
    '%d Teile verschwinden unter der verstärkten Kontur': '%d parts disappear under the reinforced contour',
    '%d feine Stücke der Kontur werden zu schmal oder fallen weg': '%d fine pieces of the contour become too narrow or are lost',
    # 0.138.0 Add-on-Knoepfe in der Menueleiste
    'Diese HoneyCAD-Fassung hat keinen Platz für Add-on-Knöpfe.': 'This HoneyCAD version has no place for add-on buttons.',
    'Ein Merkmal eines Add-ons braucht einen Schlüssel, der mit "x_" beginnt.': 'An add-on feature needs a key that starts with "x_".',
    'Das Netz ist leer oder ungültig.': 'The mesh is empty or invalid.',
    'Das Objekt steht nicht im Entwurf (z. B. weil gerade der Verlauf offen war) – bitte neu wählen.':
        'The object is not in the design (e.g. because the history was open) – please select it again.',
    'fest eingerechnet (Netz)': 'built in permanently (mesh)',
    # 0.140.0 Design Frutiger Aero
    'Design: Honigglas': 'Theme: Honey Glass',
    'Honigglas': 'Honey Glass',
    'Hintergrund (Honigglas)': 'Background (Honey Glass)',
    'Aus (ohne Bild)': 'Off (no picture)',
    'Himmel und Wellen': 'Sky and waves',
    'Weltkugel': 'Globe',
    'Palmenstrand': 'Palm beach',
    'Blätter und Meer': 'Leaves and sea',
    'Meer und Weltkugel (breit)': 'Sea and globe (wide)',
    'Bild auch hinter Eigenschaften und Kacheln': 'Image also behind properties and tiles',
    'Der Hintergrund gilt im Design Honigglas (Optionen > Design).':
        'The background applies to the Honey Glass theme (Options > Theme).',
    'Design: Hell ▾': 'Theme: Light ▾', 'Design: Dunkel ▾': 'Theme: Dark ▾',
    'Design: Honigglas ▾': 'Theme: Honey Glass ▾',
    'Das Hintergrundbild braucht die Grafikkarte (OpenGL).': 'The background image needs the graphics card (OpenGL).',
    'Ungültiger Wert': 'Invalid value', 'Zu klein': 'Too small', 'Zu groß': 'Too large',
    'Keine gültige Zahl.': 'Not a valid number.', 'Keine ganze Zahl.': 'Not a whole number.',
    'Der kleinste erlaubte Wert ist %s.': 'The smallest allowed value is %s.',
    'Der größte erlaubte Wert ist %s.': 'The largest allowed value is %s.',
    'Bitte noch einmal versuchen.': 'Please try again.',
})

# 0.144.0 - Negative Gussform nach Moldboxer: Dichtleiste, großer Einguss (Füllstück), Trennplatte (Mittelstück)
EN2.update({
    'Dichtleiste (Feder in der Nut)':
        'Sealing strip (tongue in the groove)',
    'Zweiteiliges Silikon (Trennplatte)':
        'Two-part silicone (parting plate)',
    'Trennplatte: Mittelstück aus Figur und Platte (PETG)':
        'Parting plate: middle piece of figure and plate (PETG)',
    'Dichtleiste (Feder und Nut)':
        'Sealing strip (tongue and groove)',
    'Dichtleiste an allen Fugen':
        'Sealing strip on all seams',
    'Spalten unter der Figur füllen (großer Einguss)':
        'Fill the gaps under the figure (large pour opening)',
    'Füllstück':
        'Filler piece',
    'Mittelstück (Figur + Trennplatte)':
        'Middle piece (figure + parting plate)',
    'Plattendicke':
        'Plate thickness',
    'Rillen rundum':
        'Grooves all around',
    'Rillen-Breite':
        'Groove width',
    'Rillen-Höhe':
        'Groove height',
    'Eingüsse oben je Figur':
        'Pour spouts at the top per figure',
    'Einguss-Durchmesser':
        'Pour spout diameter',
    'Stege je Fuge':
        'Ridges per seam',
    'Breite am Fuß':
        'Width at the base',
    'Höhe der Stege':
        'Height of the ridges',
    'Abstand zum Silikon':
        'Distance to the silicone',
    'Füllhöhe ab dem tiefsten Punkt':
        'Fill height from the lowest point',
    ', Ringe um die Standfläche':
        ', rings around the base',
    ', für Ringe um die Standfläche ist kein Platz':
        ', there is no room for rings around the base',
    ' - an der Fuge ist kein Platz':
        ' - there is no room at the seam',
    'Dichtleiste: %d Steg(e) je Fuge':
        'Sealing strip: %d ridge(s) per seam',
    'Füllstück bis %s mm über dem tiefsten Punkt: die Haut ist unten über die ganze Standfläche offen':
        'Filler piece up to %s mm above the lowest point: the skin is open at the bottom across the whole base',
    'Trennplatte %s mm: zwei Kammern (%d + %d Öffnungen)':
        'Parting plate %s mm: two chambers (%d + %d openings)',
    ', %d Klemmen für den Silikonguss (dunkelblau)':
        ', %d clips for pouring the silicone (dark blue)',
    ', Stege %s mm hoch (Wand dahinter)':
        ', ridges %s mm high (wall behind them)',
    'Trennplatte %s mm dick (eingestellt %s): das Loch der Passkegel braucht so viel Platz':
        'Parting plate %s mm thick (set: %s): the hole of the alignment cones needs that much room',
    'Lage der Trennfläche (0 = Mitte)':
        'Position of the parting plane (0 = middle)',
    ' - Steg %s reicht seitlich über die Form hinaus (Abstand oder Breite kleiner wählen)':
        ' - ridge %s reaches beyond the sides of the mould (choose a smaller distance or width)',
    ', %d Eingüsse oben':
        ', %d pour spouts at the top',
    ', %d lose Teilchen der Figur weggelassen':
        ', %d loose specks of the figure left out',
    'Klemme Silikonguss %d':
        'Silicone pour clip %d',
    'Klemme Silikonguss':
        'Silicone pour clip',
    'Negative Gussform mit Trennplatte: %d Teile liegen druckfertig mitten auf der Druckplatte - das Mittelstück (Figur + Platte) aus PETG drucken':
        'Negative mould with parting plate: %d parts lie ready to print in the middle of the print bed - print the middle piece (figure + plate) in PETG',
    'Ein Mittelstück - Figur und Trennplatte als EIN Teil aus PETG - teilt das Silikon in zwei Hälften. Die Figur ist dort um die Plattendicke auseinandergezogen, Hälfte 2 steht beim Silikonguss genauso weit versetzt; dafür gibt es eigene, breitere Klemmen (dunkelblau), Wanne und Klammern passen zu dieser Lage. Beide Kammern bis zum Rand füllen. Danach die Silikonhälften abziehen, zurück in die Formhälften legen, das Mittelstück weg, die Hälften mit den normalen Klemmen schließen und gießen: umgedreht durch die Standfläche oder aufrecht auf einer glatten Platte durch die Eingüsse oben. Die Rillen der Platte geben den Silikonhälften Nut und Feder - sie greifen ineinander und dichten. Der Abguss hat genau die Maße der Figur.':
        'A middle piece - figure and parting plate as ONE PETG part - splits the silicone into two halves. The figure is pulled apart there by the plate thickness, and half 2 sits offset by the same amount while the silicone is poured; for this there are separate, wider clips (dark blue), and the tray and clamps fit this position. Fill both chambers to the rim. Afterwards peel off the silicone halves, put them back into the mould halves, remove the middle piece, close the halves with the normal clips and cast: upside down through the base, or upright on a smooth board through the pour spouts at the top. The grooves of the plate give the silicone halves tongue and groove - they interlock and seal. The cast has exactly the size of the figure.',
    'Dichtleisten: Entlang jeder Fuge läuft nahe am Silikon ein Steg (Feder) an Hälfte 1, Hälfte 2 hat die passende Nut - bei 4 Teilen auch an der zweiten Fuge. Dazu Ringe um die Standfläche: Steg auf der Grundplatte, Nut im Boden der Hälften. Silikon, das in eine Fuge dringt, muss um jeden Steg herum - so geht kaum etwas verloren. Die Flanken stehen 45 Grad schräg: ohne Stützen druckbar. Das Spiel steht unten bei „Spiel“.':
        'Sealing ridges: along every seam a ridge (tongue) runs on half 1 close to the silicone, half 2 has the matching groove - with 4 parts also on the second seam. In addition rings around the base: a ridge on the base plate, a groove in the floor of the halves. Silicone that gets into a seam has to go around every ridge - so hardly anything is lost. The flanks are sloped at 45 degrees: printable without supports. The play is set below under "Play".',
    'Ein Füllstück schließt die Spalten zwischen Figur und Grundplatte - etwa zwischen den Beinen - bis zu dieser Höhe, nie über die Unterseite der Figur. Die Silikonhaut ist unten dann über die ganze Standfläche offen: dort fließt später Gips oder Wachs hinein, und das Silikon-Kreuz zwischen den Beinen wird kleiner (reicht die Höhe bis unter den Bauch, entfällt es). Mit Sockel füllt es über dem Sockel, ohne Sockel dürfen Noppen auch im Füllstück sitzen. Das Füllstück wird mit der Figur zusammen gedruckt (Objekt „Füllstück“), der Abguss bekommt es als Fuß mit.':
        'A filler piece closes the gaps between figure and base plate - for example between the legs - up to this height, never above the underside of the figure. The silicone skin is then open at the bottom across the whole base: later plaster or wax flows in there, and the silicone cross between the legs gets smaller (if the height reaches below the belly, it disappears). With a base it fills above the base; without a base studs may also sit in the filler. The filler is printed together with the figure (object "Filler piece"); the cast gets it as a foot.',
})

# 0.145.0 - Negative Gussform: Trichter oben, Durchbrüche (Warnung), Rechnung im Hintergrund
EN2.update({
    'Negative Gussform entsteht …':
        'Making the negative mould …',
    'Die Figur der Gussform fehlt.':
        'The figure of the mould is missing.',
    'Durchbruch: Das Silikon umschließt die Figur an %d Stelle(n) wie ein Ring - dort nur aufgeschnitten abziehbar':
        'Through-hole: the silicone wraps around the figure like a ring at %d place(s) - it only comes off there once cut open',
    'Durchbruch: Das Silikon umschließt die Figur an %d Stelle(n) wie ein Ring - dort nur aufgeschnitten abziehbar - ohne Trennplatte geht es ohne Schneiden':
        'Through-hole: the silicone wraps around the figure like a ring at %d place(s) - it only comes off there once cut open - without a parting plate it comes off without cutting',
    'Durchbruch: Das Silikon umschließt die Figur an %d Stelle(n) wie ein Ring - dort nur aufgeschnitten abziehbar - mit Trennplatte geht es ohne Schneiden':
        'Through-hole: the silicone wraps around the figure like a ring at %d place(s) - it only comes off there once cut open - with a parting plate it comes off without cutting',
})

# 0.146.0 - Negative Gussform: duenne Entlueftungen statt teurer Haelse
EN2.update({
    ', %d Entlüftung(en) Ø %s mm':
        ', %d vent(s) Ø %s mm',
})

# 0.150.0 - Farbplatte erstellen, Mal-Anleitung (PDF)
EN2.update({
    'Farbplatte erstellen...':
        'Create colour plate...',
    'Farbplatte erstellen':
        'Create colour plate',
    'Farben des Motivs den Acryl-Markern zuordnen':
        "Match the motif's colours to the acrylic markers",
    'Farbplatte einfügen':
        'Insert colour plate',
    'Je Stift ein Feld mit erhabener Nummer – zum Anmalen als Farbmuster. Dazu eine Mal-Anleitung als PDF: Nummern mit Linien zu den Flächen, auf DIN A4 aufgeteilt.':
        'One field with a raised number per marker – paint it as a colour sample. Plus a painting guide as PDF: numbers with lines to the areas, split onto A4 pages.',
    'Seite der Mal-Anleitung':
        'Page of the painting guide',
    'Farben im Motiv':
        'Colours in the motif',
    '%s – Draufsicht. Haken = wird bemalt, daneben der Stift (anklicken zum Ändern, sortiert nach Ähnlichkeit).':
        '%s – top view. Tick = gets painted, next to it the marker (click to change, sorted by similarity).',
    'Markierte Objekte':
        'Selected objects',
    'Alle sichtbaren Objekte (nichts markiert)':
        'All visible objects (nothing selected)',
    'Jede Farbe ein eigener Stift (Schattierungen bleiben getrennt)':
        'Each colour its own marker (shades stay separate)',
    'Zwei Farben teilen sich nur dann einen Stift, wenn der nächste freie deutlich schlechter passt.':
        'Two colours only share a marker if the next free one matches clearly worse.',
    'Farbplatte':
        'Colour plate',
    'Feldbreite':
        'Field width',
    'Feldhöhe':
        'Field height',
    'Nummer erhaben':
        'Raised number',
    'Felder je Spalte':
        'Fields per column',
    'Mal-Anleitung (PDF)':
        'Painting guide (PDF)',
    'Seiten: Übersicht mit Farbliste, dann je Ausschnitt eine Seite. Auto teilt so auf, dass die Teile mindestens in Originalgröße und die Nummern lesbar sind.':
        'Pages: overview with colour list, then one page per section. Auto splits so that the parts are at least at original size and the numbers stay readable.',
    'Ausschnitte: %s':
        'Sections: %s',
    'Kleinste Fläche mit Linie':
        'Smallest area with a line',
    'PDF speichern …':
        'Save PDF …',
    'Mal-Anleitung als PDF speichern und öffnen':
        'Save the painting guide as PDF and open it',
    'nicht bemalt':
        'not painted',
    'Keine Farbe zum Bemalen gewählt.':
        'No colour chosen for painting.',
    'Mal-Anleitung: %s':
        'Painting guide: %s',
    'Seite %d von %d · %d Stifte · %d Flächen mit Linie, %d Ausschnitt(e) in %d %%':
        'Page %d of %d · %d markers · %d areas with a line, %d section(s) at %d %%',
    'Mal-Anleitung speichern':
        'Save painting guide',
    'PDF konnte nicht geschrieben werden: %s':
        'Could not write the PDF: %s',
    'Mal-Anleitung gespeichert: %s (%d Seiten)':
        'Painting guide saved: %s (%d pages)',
    'Mal-Anleitung wird geschrieben …':
        'Writing the painting guide …',
    'Farbplatte eingefügt: %d Felder (%s)':
        'Colour plate inserted: %d fields (%s)',
    'Farbplatte: %s':
        'Colour plate: %s',
    'Farbplatte %s':
        'Colour plate %s',
    'Feld %s':
        'Field %s',
    'Nummer %s':
        'Number %s',
    'Keine Flächen gefunden':
        'No faces found',
    'Zu viele Farben (%d)':
        'Too many colours (%d)',
    'Motiv':
        'Motif',
    'HoneyCAD - Mal-Anleitung':
        'HoneyCAD - painting guide',
    'Seite %d von %d':
        'Page %d of %d',
    'Stifte: %s':
        'Markers: %s',
    'Acryl-Marker 120er-Set (Guangna/Vozuna)':
        'Acrylic markers, set of 120 (Guangna/Vozuna)',
    '%s - Ausschnitt %s':
        '%s - section %s',
    'Maßstab %d %%':
        'Scale %d %%',
    'Farben (%d Stifte)':
        'Colours (%d markers)',
    'Nachkaufen einzeln: %s - "Lose Stifte 600/700/800 Nummern"':
        'Single markers to buy: %s - "Lose Stifte 600/700/800 Nummern"',
    'Linie und Punkt zeigen auf die Fläche, die diese Farbe bekommt. Flächen unter %s mm² haben keine Linie (im Bild zu sehen). Kleine Kästchen rechts: Farbe im Modell.':
        'Line and dot point to the area that gets this colour. Areas below %s mm² have no line (visible in the picture). Small boxes on the right: colour in the model.',
})

# 0.150.1 - Farbplatte: PDF-Knopf in der Fusszeile
EN2.update({
    'Seiten: Übersicht mit Farbliste, dann je Ausschnitt eine Seite. Auto teilt so auf, dass die Teile mindestens in Originalgröße und die Nummern lesbar sind. Speichern: Knopf „PDF speichern …“ unten.':
        'Pages: overview with colour list, then one page per section. Auto splits so that the parts are at least at original size and the numbers stay readable. To save: button “Save PDF …” at the bottom.',
    'Mal-Anleitung gespeichert: %s (1 Seite)':
        'Painting guide saved: %s (1 page)',
})

# 0.151.0 - Import mit Textur, 3MF mit gemischten Filamenten
EN2.update({
    'Mit Textur importieren (Farben übernehmen)':
        'Import with texture (keep colours)',
    'Textur %d × %d: jedes Dreieck bekommt seine Farbe - z. B. für den CYMK Mischer (Modell).':
        'Texture %d × %d: every triangle gets its colour - e.g. for the CYMK Mixer (model).',
    'Die Datei hat Farben: jedes Dreieck bekommt seine Farbe.':
        'The file has colours: every triangle gets its colour.',
    'Objekt mit Textur importieren':
        'Import object with texture',
    'Textur wird übertragen ...':
        'Transferring the texture ...',
    'Textur konnte nicht gelesen werden:\n%s\n\nDas Modell wird ohne Textur importiert.':
        'The texture could not be read:\n%s\n\nThe model is imported without texture.',
    'Der parametrische Import geht nur ohne Textur. Bitte „Mit Textur importieren“ ausschalten oder das Objekt mit Textur importieren.':
        'Parametric import only works without texture. Please switch off “Import with texture” or import the object with its texture.',
    'Die gewählten Modelle sind für verschiedene Rollen gemischt - bitte einzeln exportieren.':
        'The selected models are mixed for different spools - please export them one by one.',
    'Dazu kommen %d gemischte Filamente. In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht importieren: Dann stehen Rollen, Farben und Mischungen schon richtig. Danach unter „Qualität“ die Schichthöhe %s mm und „Mischfarben-Subschicht“ einschalten.':
        'Plus %d mixed filaments. Open it as a project in Bambu Studio (2.9.2 or later; File > Open Project), do not import it: spools, colours and mixes are then already right. Then under “Quality” set layer height %s mm and switch on “Mixed color sublayer”.',
})

# 0.152.0 - Add-On Manager mit Info-Knopf, bemalte Modelle (Add-on Colorierer)
EN2.update({
    'Beschreibung zeigen: was das Add-on macht, wo es zu finden ist':
        'Show the description: what the add-on does and where to find it',
    'Beschreibung schließen':
        'Close the description',
    'Fehler':
        'Error',
    'Zahl der Farben und Dreiecke passt nicht zusammen.':
        'The number of colours and triangles does not match.',
    'Das Modell ist schon bemalt. In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht importieren: Dann stehen die %d Rollen mit ihren Farben da. Welches Filament in welchem Platz liegt (z. B. Silk Gold), stellst du dort wie immer ein. Das eine gemischte Filament darunter wird nicht benutzt – Bambu Studio übernimmt die Farben nur mit ihm.':
        'The model is already painted. Open it as a project in Bambu Studio (2.9.2 or later; File > Open Project), do not import it: the %d spools with their colours are then there. Which filament is in which slot (e.g. silk gold) is set there as usual. The one mixed filament below is not used – Bambu Studio only takes over the colours with it.',
})

# 0.154.0 - Negative Gussform: grosser runder Einguss statt des Trichters, Fliesskanaele
EN2.update({
    ', Einguss %s mm (+%s ml)':
        ', pour opening %s mm (+%s ml)',
    ' (oben an der Rippe liegt der Einguss)':
        ' (the pour opening is at the top of the rib)',
    ', %d Fließkanäle (+%s ml)':
        ', %d flow channels (+%s ml)',
    'Einguss oben (für das Silikon)':
        'Pour opening at the top (for the silicone)',
    'Groß, rund':
        'Large, round',
    'Langrund':
        'Oblong',
    'Eine große runde Öffnung, so breit wie das obere Ende der Figur':
        'One large round opening, as wide as the upper end of the figure',
    'Ein Langloch längs der Fuge - braucht weniger Silikon':
        'A slot along the seam - needs less silicone',
    'Die Öffnung folgt nur der Figur (bei Ohren und Spitzen sehr eng)':
        'The opening only follows the figure (very narrow at ears and tips)',
    'Durchmesser (0 = automatisch)':
        'Diameter (0 = automatic)',
    'Breite (0 = automatisch)':
        'Width (0 = automatic)',
    'Tiefe ab dem höchsten Punkt (0 = automatisch)':
        'Depth from the highest point (0 = automatic)',
    'Ein offenes Rund mit geraden Wänden, das Ohren und Spitzen weit umschließt - kein Trichter, der unten wieder eng wird. Bis zum Rand füllen; darauf steht die Form später beim Gießen des Gipses. Automatisch reicht die Öffnung so tief, dass das Silikon ringsum frei in die Haut läuft.':
        'An open round with straight walls that surrounds ears and tips with plenty of room - not a funnel that gets narrow again at the bottom. Fill it up to the rim; the mould later stands on it when the plaster is poured. Automatic: the opening reaches deep enough for the silicone to run freely into the skin all around.',
    'Fließkanäle':
        'Flow channels',
    'Immer':
        'Always',
    'Fließkanäle nur bei dünner Haut (unter 4.5 mm)':
        'Flow channels only with a thin skin (below 4.5 mm)',
    'Immer Fließkanäle':
        'Always flow channels',
    'Keine Fließkanäle':
        'No flow channels',
    'Kanal-Breite':
        'Channel width',
    'Kanal-Tiefe':
        'Channel depth',
    'Je Hälfte eine senkrechte Rinne vom Einguss bis zur Platte, am Silikon wird sie eine Rippe. Dort läuft zähes Silikon schnell nach unten, statt durch die dünne Haut zu kriechen, und die Luft steigt vor ihm her. Die Rippen halten die Haut später auch in der Schale.':
        'One vertical groove per half from the pour opening down to the plate; it becomes a rib on the silicone. Thick silicone runs down there quickly instead of creeping through the thin skin, and the air rises ahead of it. Later the ribs also hold the skin in the shell.',
    'Öffnung oben nur Ø %s mm statt %s: daneben ist kein Platz':
        'Opening at the top only Ø %s mm instead of %s: there is no room next to it',
    'Über der Figur stehen %s mm Silikon in der Öffnung - %s mm reichen und sparen etwa %s ml („Über der Figur“)':
        'There are %s mm of silicone above the figure in the opening - %s mm are enough and save about %s ml ("Above the figure")',
    'Engstelle: %s mm über der Platte sind nur %s mm² frei - dort läuft das Silikon langsam':
        'Bottleneck: %s mm above the plate only %s mm² are open - the silicone runs slowly there',
})

# Text-Großbuchstabe (0.153.0, hc.bigletter)
EN2.update({
    'Stifte':
        'Pins',
    'Gib einen Namen oder ein Wort ein.':
        'Enter a name or a word.',
    'Der Magnet passt nicht in den Großbuchstaben - wähle einen kleineren (Wand ringsum mindestens 1 mm).':
        'The magnet does not fit into the big letter - choose a smaller one (at least 1 mm of wall all around).',
    'Mit diesen Maßen bleibt von einem der beiden Teile nichts übrig.':
        'With these dimensions nothing is left of one of the two parts.',
    'Halt':
        'Grip',
    'Vorschau: Halt':
        'Preview: Grip',
    'Vorschau: Druckplatte':
        'Preview: Print plate',
    'Die Schrift „%s“ hat kein Zeichen für „%s“.':
        'The font "%s" has no character for "%s".',
    'Die Schrift „%s“ hat kein Zeichen für „%s“ - wähle eine andere Schrift.':
        'The font "%s" has no character for "%s" - choose another font.',
    'Buchstabenabstand (− zusammen, + auseinander)':
        'Letter spacing (− closer, + wider)',
    'Die Buchstaben lassen sich höchstens %s mm zusammenschieben, sonst stehen sie übereinander.':
        'The letters can be moved together by %s mm at most, otherwise they would stand on top of each other.',
    'Zusammenhang':
        'Connection',
    'die Schrift ist ein Stück':
        'the lettering is one piece',
    'die Schrift besteht aus %d einzelnen Stücken':
        'the lettering consists of %d separate pieces',
    'Einlassen auf %s mm begrenzt.':
        'Sinking limited to %s mm.',
    'Die Schrift reicht höchstens bis 0.8 mm vor die Rückseite: %s mm tief.':
        'The lettering goes down to 0.8 mm above the back at most: %s mm deep.',
    'Magnet (%s mm tief) und Schrift passen nicht hintereinander in den Großbuchstaben (%s mm dick). Mach ihn mindestens %s mm dick.':
        'Magnet (%s mm deep) and lettering do not fit behind each other in the big letter (%s mm thick). Make it at least %s mm thick.',
    'Vor dem Magneten bleiben nur %s mm - ab 0.8 mm ist es sicher dicht.':
        'Only %s mm remain in front of the magnet - from 0.8 mm on it is safely closed.',
    'Ein Steg auf der Rückseite hält ein loses Teil der Schrift.':
        'A bridge at the back holds one loose part of the lettering.',
    'Wenig Halt: %s - nur so viel der Fläche liegt auf dem großen „%s“.':
        'Little grip: %s - only this share of the area rests on the big "%s".',
    'Kein Stift für %s: der Strich ist dort zu dünn oder liegt zu knapp auf.':
        'No pin for %s: the stroke is too thin there or barely rests on the letter.',
    'Nur ein Stift hat Platz - klebe die Schrift zusätzlich fest.':
        'There is room for one pin only - glue the lettering as well.',
    'Es passt kein Stift: Schrift kräftiger oder größer machen, oder die Teile kleben.':
        'No pin fits: make the lettering bolder or larger, or glue the parts.',
    'Haarlinien unter %s mm druckt eine 0.4er Düse nicht sicher: „Striche kräftiger“ +%s mm hilft.':
        'A 0.4 mm nozzle does not reliably print hairlines below %s mm: "Bolder strokes" +%s mm helps.',
    'Großbuchstabe':
        'Big letter',
    'alle Buchstaben liegen gut auf':
        'all letters rest well',
    'Die Schrift „%s“ ist nicht installiert - ersetzt durch „%s“.':
        'The font "%s" is not installed - replaced by "%s".',
    'Nur %d von %d Magneten passen nebeneinander.':
        'Only %d of %d magnets fit side by side.',
    'Die einzelnen Teile von „%s“ sind mit Stegen verbunden.':
        'The separate parts of "%s" are joined by bridges.',
    'Die Schrift ist zu dünn für Stifte: ab %s mm Dicke passt ein Loch hinein (davor bleiben %s mm).':
        'The lettering is too thin for pins: from %s mm thickness a hole fits in (%s mm remain in front of it).',
    '%d Stege auf der Rückseite halten lose Teile der Schrift.':
        '%d bridges at the back hold loose parts of the lettering.',
    'Kante auf %s mm begrenzt (die eingelassene Schrift ist %s mm dick).':
        'Edge limited to %s mm (the inlaid lettering is %s mm thick).',
    'Kante des Großbuchstabens auf %s mm begrenzt.':
        'Edge of the big letter limited to %s mm.',
    'Kante der Schrift auf %s mm begrenzt.':
        'Edge of the lettering limited to %s mm.',
    'Kein Halt: %s liegt nicht auf dem großen „%s“ und hängt nur an den Nachbarn. Verschiebe oder vergrößere die Schrift.':
        'No grip: %s does not rest on the big "%s" and only hangs on its neighbours. Move or enlarge the lettering.',
    'Kein Halt: %s liegen nicht auf dem großen „%s“ und hängen nur an den Nachbarn. Verschiebe oder vergrößere die Schrift.':
        'No grip: %s do not rest on the big "%s" and only hang on their neighbours. Move or enlarge the lettering.',
    'Kein Stift für %s: liegt nicht auf dem großen Buchstaben.':
        'No pin for %s: not on the big letter.',
    'Die Stifte sind nur %s mm dick - mit einer kräftigeren Schrift werden sie stärker.':
        'The pins are only %s mm thick - with bolder lettering they get stronger.',
    'Striche von selbst %s mm breiter, %s':
        'strokes automatically %s mm wider, %s',
    '(bester Halt)':
        '(best grip)',
    '%d von %d Buchstaben liegen gut auf':
        '%d of %d letters rest well',
    '%d Stück, Sechskant %s mm, %s mm lang (Loch %s mm)':
        '%d pcs, hexagon %s mm, %s mm long (hole %s mm)',
    '„%s“ besteht aus einzelnen Teilen, die nichts verbindet - schalte „Lose Teile verbinden“ ein.':
        '"%s" consists of separate parts that nothing connects - switch on "Join loose parts".',
    '%d loses Teil der Schrift hat keinen Halt (Punkte, einzelne Buchstaben) - schalte „Lose Teile verbinden“ ein.':
        '%d loose part of the lettering has no grip (dots, single letters) - switch on "Join loose parts".',
    '%d lose Teile der Schrift haben keinen Halt (Punkte, einzelne Buchstaben) - schalte „Lose Teile verbinden“ ein.':
        '%d loose parts of the lettering have no grip (dots, single letters) - switch on "Join loose parts".',
    'Mit „Striche kräftiger“ +%s mm wäre Platz.':
        '"Bolder strokes" +%s mm would make room.',
    'damit die Stifte Platz haben':
        'so that the pins have room',
    'damit sie druckbar sind':
        'so that they can be printed',
    '%s mm nach unten':
        '%s mm down',
    '%s mm nach oben':
        '%s mm up',
    '%s mm nach links':
        '%s mm to the left',
    '%s mm nach rechts':
        '%s mm to the right',
    'Die Schrift liegt auf der Vorderseite. Was über den großen Buchstaben hinausragt, braucht beim Drucken Stützen.':
        'The lettering lies on the front. Whatever sticks out beyond the big letter needs supports when printing.',
    'Die Schrift sitzt im großen Buchstaben, beide Vorderseiten liegen in einer Ebene und schließen ohne Fuge aneinander. Im Slicer (oder hier mit „Vorderseite unten“) umgedreht, liegt alles flach auf der Druckplatte.':
        'The lettering sits inside the big letter, both fronts lie in one plane and meet without a gap. Turned over in the slicer (or here with "Front down"), everything lies flat on the print plate.',
    'Buchstabe und Schrift sind eigene Teile und liegen nebeneinander. Die Schrift liegt mit der Vorderseite auf der Platte (darum gespiegelt), die Löcher zeigen nach oben. Nach dem Druck die Stifte einstecken und beides zusammendrücken.':
        'Letter and lettering are separate parts and lie side by side. The lettering lies front down on the plate (therefore mirrored), the holes point up. After printing, insert the pins and press both together.',
    'Um so viel ist das Loch weiter als der Stift (Schlüsselweite) und die Vertiefung für die Schrift weiter als die Schrift. 0.15 mm passt für einen gut eingestellten Drucker; mehr, wenn sich die Stifte nicht eindrücken lassen.':
        'By this much the hole is wider than the pin (across flats) and the recess for the lettering wider than the lettering. 0.15 mm suits a well-tuned printer; more if the pins cannot be pressed in.',
    'Ein großer Anfangsbuchstabe und darüber der ganze Name in einer zweiten Schrift und Farbe - aufgesetzt, bündig eingelassen oder getrennt gedruckt und mit Sechskant-Stiften zusammengesteckt. Die Vorschau „Halt“ zeigt, welcher Buchstabe gut aufliegt.':
        'A big initial and over it the whole name in a second font and colour - placed on top, inlaid flush, or printed separately and joined with hexagonal pins. The preview "Grip" shows which letter rests well.',
    'Auf dem Buchstaben: mit Stützen drucken, wo die Schrift übersteht. Bündig: mit der Vorderseite nach unten drucken - ohne Stützen, eine Effektplatte prägt beide Farben. Getrennt: nichts braucht Stützen; alles liegt so, wie es gedruckt wird. „Export als 3MF“ gibt Großbuchstabe, Schrift und Stifte als eigene Teile mit ihrer Farbe weiter.':
        'On the letter: print with supports where the lettering sticks out. Flush: print front down - no supports, an effect plate embosses both colours. Separate: nothing needs supports; everything lies the way it is printed. "Export as 3MF" passes on big letter, lettering and pins as separate parts with their colour.',
    'Text-Großbuchstabe':
        'Text Initial',
    'Druckplatte':
        'Print plate',
    'Das Teil ließ sich nicht aufbauen.':
        'The part could not be built.',
    'Name oder Wort':
        'Name or word',
    'Großbuchstabe (leer = erster Buchstabe des Namens)':
        'Big letter (empty = first letter of the name)',
    'Größe (Höhe der Großbuchstaben)':
        'Size (height of the capitals)',
    'Striche kräftiger (je Seite)':
        'Bolder strokes (per side)',
    'Zu dünne Striche von selbst verstärken':
        'Strengthen strokes that are too thin automatically',
    'Nur so viel, wie der Druck braucht: keine Haarlinie unter 0.8 mm, und mit Stiften genug Strichbreite für jedes Loch.':
        'Only as much as printing needs: no hairline below 0.8 mm, and with pins enough stroke width for every hole.',
    'Verbindung':
        'Connection',
    'Auf dem Buchstaben':
        'On the letter',
    'Im Buchstaben, bündig':
        'In the letter, flush',
    'Getrennt, zum Zusammenstecken':
        'Separate, to plug together',
    'Schrift einlassen (0 = liegt nur auf)':
        'Sink the lettering (0 = just lies on top)',
    'Vorderseite oben':
        'Front up',
    'Vorderseite unten':
        'Front down',
    'Ablage auf der Druckplatte':
        'Layout on the print plate',
    'Zusammengesteckt':
        'Plugged together',
    'Schrift: Vorderseite unten':
        'Lettering: front down',
    'Schrift: Vorderseite oben':
        'Lettering: front up',
    'Sechskant-Stifte':
        'Hexagonal pins',
    'Löcher und lose Stifte':
        'Holes and loose pins',
    'Größe von selbst':
        'Automatic size',
    'Eigene Größe':
        'Own size',
    'Höchstens je Buchstabe':
        'At most per letter',
    'Wand um das Loch (0.8 = 2 Linien)':
        'Wall around the hole (0.8 = 2 lines)',
    'Lochtiefe im Großbuchstaben':
        'Hole depth in the big letter',
    'Bester Halt (von selbst)':
        'Best grip (automatic)',
    'Von Hand':
        'By hand',
    'Nach rechts / links':
        'Right / left',
    'Nach oben / unten':
        'Up / down',
    'Größe am Großbuchstaben':
        'Size on the big letter',
    'Größe (gemeinsame Außenkante)':
        'Size (shared outer edge)',
    'Größe an der Schrift':
        'Size on the lettering',
    'Schmale Striche werden oben voll rund, breite bekommen eine runde Kante. Liegt die Vorderseite auf der Druckplatte, druckt eine Fase sauberer als eine Rundung.':
        'Narrow strokes become fully round on top, wide ones get a round edge. If the front lies on the print plate, a chamfer prints cleaner than a rounding.',
    'Lose Teile':
        'Loose parts',
    'Lose Teile verbinden (i-Punkt, Umlaute, einzelne Buchstaben)':
        'Join loose parts (i-dot, umlauts, single letters)',
    'Breite der Stege':
        'Width of the bridges',
    'Magnete (Rückseite)':
        'Magnets (back)',
    'Magnet wählen …':
        'Choose magnet …',
    'Länge / Durchmesser':
        'Length / diameter',
    'Höhe des Magneten':
        'Height of the magnet',
    'Toleranz der Aussparung (je Seite)':
        'Tolerance of the pocket (per side)',
    # 0.155.0: Über HoneyCAD (Lizenzhinweis nach GPL 3 § 5 d)
    'Über HoneyCAD …': 'About HoneyCAD …',
    'Über HoneyCAD': 'About HoneyCAD',
    'Fragen, Fehler, Ideen:': 'Questions, bugs, ideas:',
    'Projektseite:': 'Project page:',
    'HoneyCAD %s\nCopyright (C) 2026 Die HoneyCAD-Autoren\n\n'
    'HoneyCAD ist freie Software: Du kannst es unter der GNU General Public License, Version 3 oder (nach deiner '
    'Wahl) jeder späteren Version, weitergeben und verändern; für Add-ons gilt eine zusätzliche Ausnahme. HoneyCAD '
    'wird OHNE JEDE GEWÄHRLEISTUNG verbreitet.\n\nDie Lizenztexte liegen im Programmordner: LICENSE, '
    'ADDON-EXCEPTION.md und THIRD_PARTY_LICENSES.md (fremde Bausteine). HoneyCAD nutzt Open CASCADE Technology.\n\n%s':
        'HoneyCAD %s\nCopyright (C) 2026 The HoneyCAD Authors\n\n'
        'HoneyCAD is free software: you can redistribute it and/or modify it under the GNU General Public License, version 3 or '
        '(at your option) any later version; an additional exception applies to add-ons. HoneyCAD is distributed WITHOUT ANY '
        'WARRANTY.\n\nThe license texts are in the program folder: LICENSE, ADDON-EXCEPTION.md and THIRD_PARTY_LICENSES.md '
        '(third-party components). HoneyCAD uses Open CASCADE Technology.\n\n%s',
    # Werkzeug-Fenster 0.165.0
    'Klemmen und Klammern': 'Clamps and clips',
    'Klemmen (blau) und Klammern (orange) zeigen oder ausblenden - nur in der Vorschau':
        'Show or hide the clamps (blue) and clips (orange) - in the preview only',
    'Trennebene': 'Parting plane',
    'Zeigt, wo die Form geteilt wird: violette Fläche und Linie auf der Figur, gestrichelt = Mitte':
        'Shows where the mold is split: purple plane and line on the figure, dashed = center',
    'Zeigt, wo die Form geteilt wird: violette Fläche und Linie auf dem Objekt, gestrichelt = Mitte':
        'Shows where the mold is split: purple plane and line on the object, dashed = center',
    'In „X-Ray“ ist die Trennebene violett; die Linie zeigt, wo sie die Figur teilt, gestrichelt ist die Mitte.':
        'In “X-Ray” the parting plane is purple; the line shows where it splits the figure, the dashed line is the center.',
    'In „X-Ray“ ist die Trennebene violett; die Linie zeigt, wo sie das Objekt teilt, gestrichelt ist die Mitte.':
        'In “X-Ray” the parting plane is purple; the line shows where it splits the object, the dashed line is the center.',
})

# ---------------------------------------------------------------- Kettengeflecht (0.166.0): eigene Konstruktionen, neutrale Namen
EN2.update({
    'Dünne Sechseckplatten; an jeder Ecke ein runder Bügel, der über die Kante in den Bügel des Nachbarn greift, dazu ein Pfosten. Ein Stern in der Mitte hält alle Bügel.':
        'Thin hexagonal plates; at every corner a round hoop that reaches over the edge into the neighbour\'s hoop, plus a post. A star in the centre holds all the hoops.',
    'Dreieckplatten mit runden Ecken; drei dicke, runde Bögen laufen über die Kanten zur Nabe in der Mitte und greifen in die der Nachbarn.':
        'Triangular plates with rounded corners; three thick, round arches run over the edges to the hub in the centre and hook into those of the neighbours.',
    'Sechseckplatten mit sechs dicken, runden Bögen, die wie ein Springbrunnen in der Mitte zusammenlaufen. Sehr zugfest.':
        'Hexagonal plates with six thick, round arches that meet in the centre like a fountain. Very strong in tension.',
    'So viel Luft bleibt mindestens zwischen zwei Gliedern (am gebauten Glied gemessen). Die Vorgabe passt für gut eingestellte Drucker; mehr, wenn Glieder verkleben oder das Material Fäden zieht (PETG, TPU). Mehr Toleranz macht die Glieder größer.':
        'At least this much air remains between two links (measured on the built link). The default suits well-tuned printers; more if links fuse or the material strings (PETG, TPU). More tolerance makes the links larger.',
    'Üblich sind 20°. Steiler: die Schuppen stehen weiter ab und überdecken sich deutlicher.':
        '20° is usual. Steeper: the scales stand out more and overlap more clearly.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bügel und Stern nach oben, ohne Stützen. Schichthöhe 0.2 mm oder feiner.':
        'It is printed just as it lies here: plates on the print bed, hoops and star upwards, no supports. Layer height 0.2 mm or finer.',
    'So wie es hier liegt, wird es gedruckt: Platten auf dem Druckbett, Bögen nach oben, ohne Stützen. Schichthöhe 0.2 mm oder feiner.':
        'It is printed just as it lies here: plates on the print bed, arches upwards, no supports. Layer height 0.2 mm or finer.',
    'Grob: 8 Seiten, für sehr große Stücke (eine volle Platte). Entwurf: 14 Seiten. Fein: 24 Seiten. Sehr fein: 36 Seiten. Jede Stufe hat etwa doppelt so viele Dreiecke; wird ein Stück zu groß, senkt HoneyCAD die Feinheit von selbst und sagt es.':
        'Coarse: 8 sides, for very large pieces (a full plate). Draft: 14 sides. Fine: 24 sides. Very fine: 36 sides. Each level has about twice as many triangles; if a piece gets too large, HoneyCAD lowers the smoothness by itself and says so.',
})

# ---------------------------------------------------------------- Kettengeflecht: Rastermass bleibt (0.166.1)
EN2.update({
    'Rastermaß von %s auf %s mm vergrößert, sonst passen die Glieder nicht ineinander.':
        'Pitch enlarged from %s to %s mm, otherwise the links do not fit into each other.',
    'Dickere Rohre brauchen mehr Platz: reicht das Rastermaß nicht, wächst es mit - und geht beim Zurückstellen wieder zurück.':
        'Thicker tubes need more room: if the pitch is too small, it grows along - and goes back when you set the value back.',
    'Macht nur die Platten dicker oder dünner. Raster, Bögen und Spiel bleiben gleich, das Geflecht wird nur höher oder flacher.':
        'Only makes the plates thicker or thinner. Pitch, arches and clearance stay the same, the fabric only gets taller or flatter.',
    'Bei diesem Rastermaß und dieser Neigung höchstens %s mm: dickere Schuppen stoßen an die nächste Reihe.':
        'With this pitch and tilt at most %s mm: thicker scales would hit the next row.',
})

# ---------------------------------------------------------------- Selektives Glaetten: Guetepruefung (0.168.0)
EN2.update({
    'Diese Stelle ließ sich mit %s mm nicht sauber runden - nichts geändert. Kleineren Radius wählen oder die Kanten einzeln anklicken ("Gerade Kanten")':
        'This spot could not be rounded cleanly with %s mm - nothing changed. Choose a smaller radius or click the edges one by one ("Straight edges")',
    'Diese Ecke ist schon rund - alle Kanten daran sind bereits abgerundet':
        'This corner is already round - all edges meeting there have been rounded',
})
# Update von GitHub (0.170.0)
EN2.update({
    'HoneyCAD-Update': 'HoneyCAD update', 'Aus Datei …': 'From file …', 'Später': 'Later', 'Noch einmal': 'Try again', 'Herunterladen': 'Download',
    'Seite auf GitHub öffnen': 'Open page on GitHub', '✓  Jetzt einspielen': '✓  Install now',
    'Installiert: Version %s': 'Installed: version %s', 'Neu: Version %s vom %s': 'New: version %s of %s',
    'Suche nach einer neuen Version …': 'Looking for a new version …', 'Nach einer neuen Version suchen': 'Look for a new version',
    'HoneyCAD ist auf dem neuesten Stand': 'HoneyCAD is up to date', 'Version %s ist da': 'Version %s is available',
    'Noch keine Version auf GitHub': 'No version on GitHub yet', 'Das hat nicht geklappt': 'That did not work',
    'Das Update ging nicht: %s': 'The update did not work: %s',
    'Auf GitHub ist noch keine Version zum Herunterladen veröffentlicht.': 'No version has been published for download on GitHub yet.',
    'GitHub nimmt gerade keine weiteren Anfragen an. Bitte in einer Stunde noch einmal versuchen.': 'GitHub is not accepting further requests right now. Please try again in an hour.',
    'GitHub antwortet mit einem Fehler (%s). Bitte später noch einmal versuchen.': 'GitHub answers with an error (%s). Please try again later.',
    'GitHub ist gerade nicht erreichbar. Besteht eine Internetverbindung?': 'GitHub cannot be reached right now. Is there an internet connection?',
    'Die Antwort von GitHub war nicht lesbar. Bitte später noch einmal versuchen.': 'The answer from GitHub could not be read. Please try again later.',
    'Der Download ist unvollständig. Bitte noch einmal versuchen.': 'The download is incomplete. Please try again.',
    'Die heruntergeladene Datei ist beschädigt (die Prüfsumme stimmt nicht). Bitte noch einmal versuchen.':
        'The downloaded file is damaged (the checksum does not match). Please try again.',
    'Zu dieser Version fehlt auf GitHub das Programm-ZIP oder seine Prüfsumme.': 'The program ZIP or its checksum for this version is missing on GitHub.',
    'Das Archiv auf GitHub enthält nicht die angekündigte Version.': 'The archive on GitHub does not contain the announced version.',
    'Das Archiv ist beschädigt und lässt sich nicht entpacken.': 'The archive is damaged and cannot be unpacked.',
    'Auf dem Laufwerk ist zu wenig Platz für das Update.': 'There is not enough space on the drive for the update.',
    'HoneyCAD darf in seinem Ordner nichts ändern:\n%s\nVerschiebe den Ordner zum Beispiel in „Dokumente“ oder auf ein anderes Laufwerk.':
        'HoneyCAD is not allowed to change anything in its folder:\n%s\nMove the folder to “Documents” or to another drive, for example.',
    'Projekte, Einstellungen, eigene Profile und Add-ons bleiben erhalten.': 'Projects, settings, your own profiles and add-ons are kept.',
    'Die neue Version von GitHub laden, prüfen und entpacken - eingespielt wird sie erst danach':
        'Download, check and unpack the new version from GitHub - it is only installed after that',
    'Die neue Version im Browser ansehen und dort herunterladen': 'View the new version in the browser and download it there',
    'Diese Fassung läuft aus dem Quellcode. Auf GitHub gibt es das fertige Programm, deshalb lässt sie sich nicht von selbst ersetzen.':
        'This copy runs from the source code. GitHub offers the finished program, so this copy cannot replace itself.',
    'Version %s wird heruntergeladen': 'Downloading version %s', '%s von %s MB geladen': '%s of %s MB downloaded',
    'Version %s wird vorbereitet': 'Preparing version %s', 'Prüfsumme stimmt. Die Dateien werden entpackt …': 'The checksum matches. Unpacking the files …',
    'Version %s liegt bereit': 'Version %s is ready',
    'HoneyCAD schließt sich jetzt kurz, tauscht die Programmdateien und startet neu. Ungespeichertes geht dabei nicht verloren.':
        'HoneyCAD now closes briefly, swaps the program files and restarts. Unsaved work is not lost.',
    'HoneyCAD schließen, Update einspielen und neu starten': 'Close HoneyCAD, install the update and restart',
    'echo Bitte alle offenen HoneyCAD-Fenster schließen, dann geht es weiter.': 'echo Please close all open HoneyCAD windows, then it continues.',
    'echo FEHLER: Das Update ging nicht, die bisherige Version ist unverändert.': 'echo ERROR: The update did not work, the previous version is unchanged.',
    'echo Ist HoneyCAD noch offen, oder zeigt ein anderes Programm den Ordner an?': 'echo Is HoneyCAD still open, or is another program showing the folder?',
})

# ---------------------------------------------------------------- Selektives Glaetten: freundliche Karte (hc/blase.py, 0.171.0)
EN2.update({
    'Gerundet, aber etwas kleiner': 'Rounded, but a little smaller',
    'Gefast, aber etwas kleiner': 'Chamfered, but a little smaller',
    'Diese Ecke lässt sich so leider nicht fasen': 'Sorry, this corner cannot be chamfered like this',
    'Diese Ecke lässt sich so leider nicht runden': 'Sorry, this corner cannot be rounded like this',
    'Diese Kante lässt sich so leider nicht fasen': 'Sorry, this edge cannot be chamfered like this',
    'Diese Kante lässt sich so leider nicht runden': 'Sorry, this edge cannot be rounded like this',
    'Mit %s mm wird die Fase hier nicht sauber. Am Modell ist nichts verändert.':
        'At %s mm the chamfer does not come out clean here. Your model has not been changed.',
    'Mit %s mm wird die Rundung hier nicht sauber. Am Modell ist nichts verändert.':
        'At %s mm the rounding does not come out clean here. Your model has not been changed.',
    'Eine kleinere Fase probieren, zum Beispiel %s mm': 'Try a smaller chamfer, for example %s mm',
    'Einen kleineren Radius probieren, zum Beispiel %s mm': 'Try a smaller radius, for example %s mm',
    'Im Menü „Selektives Glätten“ die „Kantenerkennung: Gerade Kanten“ wählen und die Stücke einzeln anklicken':
        'In the “Selective rounding” menu choose “Edge detection: Straight edges” and click the pieces one by one',
    'Hier ist schon alles fertig': 'This is already done',
    'Diese Stelle ist bereits mit %s mm gefast.': 'This spot is already chamfered with %s mm.',
    'Diese Stelle ist bereits mit %s mm gerundet.': 'This spot is already rounded with %s mm.',
    'Keine Kante getroffen': 'No edge hit',
    'Keine Ecke getroffen': 'No corner hit',
    'Klicke etwas näher an die Kante. Sie leuchtet auf, sobald du richtig bist.':
        'Click a little closer to the edge. It lights up as soon as you are on it.',
    'Klicke etwas näher an die Ecke. Sie leuchtet auf, sobald du richtig bist.':
        'Click a little closer to the corner. It lights up as soon as you are on it.',
    'Sie gehört zu einer Stelle, die schon gerundet ist.': 'It belongs to a spot that is already rounded.',
    'Sie gehört zu einer Stelle, die schon bearbeitet ist.': 'It belongs to a spot that has already been edited.',
    'Mit Strg+Z zurückgehen und diese Kante zuerst runden': 'Go back with Ctrl+Z and round this edge first',
    'Diese Ecke ist schon rund: Alle Kanten daran sind bereits abgerundet.': 'This corner is already round: all of its edges have been rounded.',
    'Sie grenzt an Rundungen mit verschiedenen Radien (%s mm).': 'It borders on roundings with different radii (%s mm).',
    'An allen Kanten, die sich hier treffen, den gleichen Radius nehmen': 'Use the same radius on all edges that meet here',
    'Selektives Glätten geht hier noch nicht': 'Selective rounding is not possible here yet',
    'Eine Fase mit %s mm klappt an dieser Stelle': 'A chamfer of %s mm works here',
    'Ein Radius von %s mm klappt an dieser Stelle': 'A radius of %s mm works here',
    'Diese Stelle ließ sich mit %s mm nicht sauber runden - nichts geändert. Kleineren Radius wählen':
        'This spot could not be rounded cleanly with %s mm - nothing changed. Choose a smaller radius',
})

# ---------------------------------------------------------------- Rundungen zuruecknehmen, runde Enden, Karten ueberall (0.172.0)
EN2.update({
    'Die Rundung läuft am Ende jetzt rund aus (%s mm)': 'The rounding now ends in a round shape (%s mm)',
    'Die Fase läuft am Ende jetzt rund aus (%s mm)': 'The chamfer now ends in a round shape (%s mm)',
    'Das Ende läuft jetzt rund aus': 'The end is round now',
    'Dieses kleine Stück gehört zur Rundung daneben und hat deshalb ihr Maß bekommen: %s mm.':
        'This small piece belongs to the rounding next to it, so it got the same size: %s mm.',
    'Dieses kleine Stück gehört zur Fase daneben und hat deshalb ihr Maß bekommen: %s mm.':
        'This small piece belongs to the chamfer next to it, so it got the same size: %s mm.',
    'Dieses kleine Stück ist das Ende der Rundung daneben - dort ist kein Platz für einen runden Auslauf':
        'This small piece is the end of the rounding next to it - there is no room for a round ending',
    'Dieses kleine Stück gehört zur Rundung daneben': 'This small piece belongs to the rounding next to it',
    'Dieses kleine Stück gehört zur Rundung daneben - einzeln lässt es sich nicht sauber runden':
        'This small piece belongs to the rounding next to it - it cannot be rounded cleanly on its own',
    'Einzeln lässt es sich nicht sauber runden, und für einen runden Auslauf ist hier kein Platz. Am Modell ist nichts verändert.':
        'It cannot be rounded cleanly on its own, and there is no room for a round ending here. Your model has not been changed.',
    'Einzeln lässt es sich nicht sauber runden. Am Modell ist nichts verändert.':
        'It cannot be rounded cleanly on its own. Your model has not been changed.',
    'Im Menü „Selektives Glätten“ die „Kantenerkennung: Runde Kanten“ wählen, dann wird die ganze Kante auf einmal gerundet':
        'In the “Selective rounding” menu choose “Edge detection: Round edges”, then the whole edge is rounded at once',
    'Die fertige Rundung daneben wird dafür kurz zurückgenommen ...': 'Briefly taking back the finished rounding next to it ...',
    'Das geht gerade nicht': 'That is not possible right now',
})

# ---------------------------------------------------------------- Ruehrbesen (0.173.0, hc.stircalc)
EN2.update({
    'Rührbesen': 'Mixing whisk', 'Rührwerkzeuge': 'Mixing tools', 'Rührbesen, verdreht': 'Mixing whisk, twisted', 'Becherrührer': 'Cup mixer',
    'Rührbesen, geteilt': 'Mixing whisk, split',
    'Rührbesen für Bohrmaschine und Akkuschrauber: Schaufeln als offene Bügel wie beim Schneebesen oder als volle Blätter, gerade oder '
    'verdreht, unten als Bogen oder flach für kleine Becher. In einem Stück ohne Stützen druckbar oder längs geteilt mit '
    'Sechskant-Steckern und Ring.':
        'Mixing whisk for drills and cordless screwdrivers: blades as open loops like a kitchen whisk or as solid paddles, straight or twisted, '
        'with a round bottom or a flat one for small cups. Prints in one piece without supports, or split lengthwise with hexagon pins and a ring.',
    'In einem Stück: hochkant, so wie es hier steht, ohne Stützen - am besten mit Rand (Brim). Geteilt: die Hälften liegen auf der '
    'Schnittfläche, mit Stützen; der Stab wird so viel fester, weil die Bahnen längs laufen. PETG, 4 Wände oder mehr. Erst eintauchen, '
    'dann langsam anlaufen lassen - das hält Luftblasen klein. Für Lebensmittel nur mit dafür zugelassenem Material.':
        'In one piece: upright, just as it stands here, without supports - best with a brim. Split: the halves lie on their cut face, with '
        'supports; this makes the shaft much stronger because the lines run along it. PETG, 4 walls or more. Dip it in first, then start '
        'slowly - that keeps air bubbles small. For food only with a material approved for it.',
    'So viel größer sind die Löcher der Stecker (von Fläche zu Fläche) und der Ring (im Durchmesser). Der Ring sitzt auf einem '
    'schlanken Kegel: nach unten schieben, bis er klemmt.':
        'The holes for the pins (across flats) and the ring (in diameter) are this much larger. The ring sits on a slender taper: push it down '
        'until it grips.',
    'Schaufeln': 'Blades', 'Anzahl der Schaufeln': 'Number of blades', 'Offene Bügel': 'Open loops', 'Volle Blätter': 'Solid paddles',
    'Durchmesser des Kopfs': 'Diameter of the head', 'Höhe der Schaufeln': 'Height of the blades', 'Dicke der Schaufeln': 'Thickness of the blades',
    'Breite der Bügel': 'Width of the loops', 'Steilheit der Schulter': 'Steepness of the shoulder',
    'Die Höhe zählt vom Boden bis zur Schulter; die Schulter läuft darüber schräg an den Stab.':
        'The height counts from the bottom to the shoulder; above it, the shoulder slopes up to the shaft.',
    'Boden der Schaufeln': 'Bottom of the blades', 'Bogen': 'Curved', 'Flach, abgerundet': 'Flat, rounded', 'Rundung am Rand': 'Rounding at the edge',
    'Bogen: wie beim Schneebesen, für runde Schüsseln. Flach: reicht im kleinen Becher bis an Boden und Rand - gut für Resin und '
    'Silikon.':
        'Curved: like a kitchen whisk, for round bowls. Flat: reaches the bottom and the edge of a small cup - good for resin and silicone.',
    'Form der Schaufeln': 'Shape of the blades', 'Verdreht': 'Twisted', 'Hebt nach oben': 'Lifts upwards', 'Drückt nach unten': 'Pushes downwards',
    'Bei rechts laufender Maschine: „Hebt nach oben“ zieht sich in zähe Massen hinein, „Drückt nach unten“ spritzt bei dünnen '
    'Flüssigkeiten weniger.':
        'With the drill turning clockwise: “Lifts upwards” pulls itself into thick material, “Pushes downwards” splashes less in thin liquids.',
    'Stab': 'Shaft', 'Länge des Stabs': 'Length of the shaft', 'Dicke des Stabs': 'Thickness of the shaft',
    'Stab bis zum Boden durchgehend': 'Shaft runs through to the bottom', 'Endstück für das Bohrfutter': 'End piece for the drill chuck',
    'Länge des Endstücks': 'Length of the end piece',
    'Sechskant hält im üblichen Bohrfutter mit drei Backen am besten (6.35 mm = 1/4 Zoll, 8 oder 10 mm). Rund kann durchrutschen, '
    'ein Quadrat greifen drei Backen nur schlecht - es passt besser in ein Futter mit vier Backen.':
        'A hexagon holds best in the usual three-jaw chuck (6.35 mm = 1/4 inch, 8 or 10 mm). Round may slip, and three jaws grip a square only '
        'poorly - it fits better in a four-jaw chuck.',
    'Aufteilung': 'Splitting', 'In einem Stück': 'In one piece', 'Geteilt': 'Split', 'Standscheibe unter dem Endstück': 'Standing disc under the end piece',
    'Der Bogen wird auf dem Endstück stehend gedruckt. Die dünne Scheibe hält ihn auf der Platte und wird danach abgeschnitten.':
        'The curved whisk is printed standing on its end piece. The thin disc holds it on the plate and is cut off afterwards.',
    'Zwei gleich lange Hälften, längs durch die Achse. Zusammenbauen: Stecker in die eine Hälfte, die andere daraufdrücken, dann den Ring mit '
    'der weiten Seite voran über das Endstück schieben, bis er klemmt. Der Stab geht dabei immer bis zum Boden durch.':
        'Two halves of equal length, split along the axis. Assembly: put the pins into one half, press the other one on, then slide the ring over '
        'the end piece, wide side first, until it grips. The shaft always runs through to the bottom here.',
    'Anzahl der Stecker': 'Number of pins', 'Schlüsselweite der Stecker (0 = von selbst)': 'Across flats of the pins (0 = automatic)',
    'Länge des Rings': 'Length of the ring', 'Wanddicke des Rings': 'Wall thickness of the ring', 'Zum Drucken': 'For printing',
    'Hälfte 1': 'Half 1', 'Hälfte 2': 'Half 2', 'Ring': 'Ring', 'Gesamtlänge': 'Overall length', 'Endstück': 'End piece', 'Drucklage': 'Print position',
    'Standscheibe': 'Standing disc',
    'Für die Stecker ist der Stab zu dünn: Stab dicker, Stecker schmaler oder weniger Toleranz.':
        'The shaft is too thin for the pins: make the shaft thicker, the pins narrower or the tolerance smaller.',
    'Für zwei Stecker ist der Rührbesen zu kurz: Stab oder Schaufeln länger machen.':
        'The whisk is too short for two pins: make the shaft or the blades longer.',
    'Der Rührbesen ließ sich mit diesen Maßen nicht aufbauen.': 'The whisk could not be built with these dimensions.',
    'Für eine Öffnung ist zwischen Stab und Rand kein Platz - die Schaufeln sind voll. Bügel schmaler, Schaufeln dünner oder Kopf größer machen.':
        'There is no room for an opening between shaft and edge - the blades are solid. Make the loops narrower, the blades thinner or the head larger.',
    'Der Kopf muss größer sein als der Stab: mindestens %s mm Durchmesser.': 'The head must be larger than the shaft: at least %s mm in diameter.',
    'Geteilt braucht der Stab mindestens %s mm Dicke, sonst haben die Stecker keinen Platz.':
        'When split, the shaft must be at least %s mm thick, otherwise there is no room for the pins.',
    'Die Rundung am Boden ist auf %s mm begrenzt - mehr passt bei diesen Maßen nicht.':
        'The rounding at the bottom is limited to %s mm - more does not fit with these dimensions.',
    'Ø %s mm, passt in Becher ab etwa %s mm innen': 'Ø %s mm, fits cups from about %s mm inside',
    '%s %s mm, das Bohrfutter muss %s mm fassen': '%s %s mm, the drill chuck must take %s mm',
    'Das Endstück ist dicker als der Stab - die schwächste Stelle ist der Stab (%s mm).':
        'The end piece is thicker than the shaft - the weakest spot is the shaft (%s mm).',
    'Geteilt fallen die Bügel bei dieser Verdrehung auseinander: höchstens %s° verdrehen oder volle Blätter nehmen.':
        'When split, the loops come apart at this twist: twist by %s° at most or use solid paddles.',
    'Nur %d Stecker haben Platz.': 'There is only room for %d pins.',
    'Bei dieser Verdrehung teilt der Schnitt auch Schaufeln. Bis %s° bleibt jede Schaufel ganz.':
        'At this twist the cut also goes through blades. Up to %s° every blade stays whole.',
    'innen Ø %s auf %s mm (Kegel), %s mm lang, außen Ø %s mm': 'inside Ø %s to %s mm (taper), %s mm long, outside Ø %s mm',
    'Der Stab ist zu kurz für Schulter und Ring: mindestens %s mm.': 'The shaft is too short for shoulder and ring: at least %s mm.',
    'Der Stab ist zu kurz für die Schulter der Schaufeln: mindestens %s mm.': 'The shaft is too short for the shoulder of the blades: at least %s mm.',
    'Bei %s° Verdrehung hängen die Schaufeln außen %s° über - ohne Stützen druckt es bis etwa %s°.':
        'At %s° of twist the blades overhang by %s° at the outside - without supports it prints up to about %s°.',
    'steht auf dem flachen Boden, ohne Stützen': 'stands on the flat bottom, without supports',
    'steht auf dem Endstück, Schaufeln oben, ohne Stützen': 'stands on the end piece, blades up, without supports',
    'steht auf dem flachen Boden, Stützen nötig': 'stands on the flat bottom, supports needed',
    'steht auf dem Endstück, Schaufeln oben, Stützen nötig': 'stands on the end piece, blades up, supports needed',
    'Ø %s mm, %s mm dünn - nach dem Druck abschneiden': 'Ø %s mm, %s mm thin - cut off after printing',
    # Dateien pruefen und reparieren (0.175.0)
    'Dateien prüfen': 'Check files',
    'Fehlt eine Programmdatei oder ist sie beschädigt? HoneyCAD vergleicht sich mit GitHub und holt sie neu':
        'Is a program file missing or damaged? HoneyCAD compares itself with GitHub and fetches it again',
    'Fehlende oder beschädigte Programmdateien sind danach auch wieder in Ordnung.': 'Missing or damaged program files are fine again afterwards, too.',
    'Programmdateien werden geprüft …': 'Checking program files …',
    'HoneyCAD vergleicht jede Datei mit der Fassung auf GitHub.': 'HoneyCAD compares every file with the one on GitHub.',
    'Alles in Ordnung': 'Everything is fine',
    'Alle %d Programmdateien sind da und unbeschädigt.': 'All %d program files are present and undamaged.',
    'fehlt': 'missing',
    'verändert oder beschädigt': 'changed or damaged',
    'Eine Datei fehlt oder ist beschädigt': 'One file is missing or damaged',
    '%d Dateien fehlen oder sind beschädigt': '%d files are missing or damaged',
    'Es gibt schon Version %s. HoneyCAD spielt sie vollständig ein, damit alle Dateien zusammenpassen. Projekte, Einstellungen, eigene Profile und Add-ons bleiben erhalten.':
        'Version %s is already available. HoneyCAD installs it completely so that all files match. Projects, settings, your own profiles and add-ons are kept.',
    'Update laden (%s MB)': 'Download update (%s MB)',
    'HoneyCAD holt nur diese Dateien neu von GitHub (%s MB). Eigene Änderungen daran gehen verloren, Projekte und Einstellungen bleiben, wie sie sind.':
        'HoneyCAD fetches only these files from GitHub again (%s MB). Your own changes to them are lost, projects and settings stay as they are.',
    'Reparieren': 'Repair',
    'Fehlende und beschädigte Dateien neu holen': 'Fetch missing and damaged files again',
    'Dateien werden geholt …': 'Fetching files …',
    'Ein Teil davon wird gerade benutzt und kommt erst mit „Jetzt neu starten“ an seinen Platz. Ungespeichertes geht dabei nicht verloren.':
        'Some of them are in use right now and are only put in place with “Restart now”. Unsaved work is not lost.',
    'Repariert': 'Repaired',
    'Eine Datei ist wieder in Ordnung.': 'One file is fine again.',
    '%d Dateien sind wieder in Ordnung.': '%d files are fine again.',
    'Nach einem Neustart benutzt HoneyCAD sie. Ungespeichertes geht dabei nicht verloren.': 'HoneyCAD uses them after a restart. Unsaved work is not lost.',
    '✓  Jetzt neu starten': '✓  Restart now',
    'HoneyCAD schließen und gleich wieder öffnen': 'Close HoneyCAD and open it again right away',
    # 0.177.0 Import: Einheit der Datei, parametrischer Import im Hilfsprozess
    'Datei wird gelesen ...': 'Reading the file ...', 'Einheit der Datei': 'Unit of the file', 'Millimeter': 'Millimetres',
    'Zentimeter': 'Centimetres', 'Meter': 'Metres', 'Zoll': 'Inches', 'Ohne Einheit': 'No unit', '%s: %s mm': '%s: %s mm',
    'Als Millimeter gelesen wäre das Modell nur %s mm groß.\nDie Datei hat wohl keine Einheit (oft bei KI-Seiten und Blender). HoneyCAD schlägt\ndeshalb %s mm für die längste Seite vor. Unten kannst du das ändern.':
        'Read as millimetres the model would only be %s mm in size.\nThe file probably has no unit (common with AI sites and Blender). HoneyCAD\n'
        'therefore suggests %s mm for the longest side. You can change this below.',
    'Das Modell ist %s mm groß, das passt auf keinen üblichen Drucker.\nStimmt die Einheit? Unten kannst du sie ändern.':
        'The model is %s mm in size, which does not fit on any common printer.\nIs the unit right? You can change it below.',
    'Dieses Modell ist frei geformt, zum Beispiel eine Figur: nur rund %d %% der Oberfläche sind Ebenen, Zylinder, Kegel oder Kugeln. Der parametrische Import bringt hier nichts und kann bei %s Dreiecken sehr lange rechnen.\n\nNormal importieren? (Nein = trotzdem parametrisch)':
        'This model is free-form, for example a figure: only about %d %% of the surface are planes, cylinders, cones or spheres. The parametric '
        'import does not help here and can take very long with %s triangles.\n\nImport normally? (No = parametric anyway)',
    'Import abgebrochen': 'Import cancelled',
    'Zeichnung abgebrochen': 'Drawing cancelled',
    'Parametrischer Import abgebrochen.\n\nDas Modell normal importieren?': 'Parametric import cancelled.\n\nImport the model normally?',
    'Ebenen erkennen (%d gefunden)': 'Detecting planes (%d found)',
    # 0.179.0 Export: mehrere Teile einzeln speichern
    'Mehrere Teile exportieren': 'Export several parts', 'Jedes Teil als eigene Datei speichern?': 'Save each part as its own file?',
    'Es sind %d einzelne Teile. Im Slicer lassen sie sich dann einzeln verschieben und drehen.':
        'There are %d separate parts. In the slicer you can then move and rotate each one on its own.',
    'Zielordner': 'Folder', 'Ordner wählen …': 'Choose folder …', 'Ordner für die Teile wählen': 'Choose a folder for the parts',
    '… und %d weitere': '… and %d more', 'Alles in eine Datei': 'All in one file', 'Wie bisher: alle Teile zusammen in einer Datei': 'As before: all parts together in one file',
    'Einzeln speichern': 'Save separately', 'Je Teil eine Datei mit fortlaufender Nummer': 'One numbered file per part',
    'Bitte einen Ordner wählen.': 'Please choose a folder.',
    'In diesem Ordner gibt es schon %d Dateien mit diesen Namen (%s). Überschreiben?':
        'This folder already contains %d files with these names (%s). Overwrite?',
    'Von früher liegt dort außerdem %s. Das gehört nicht zu diesem Export und bleibt liegen.':
        'It also contains %s from an earlier export. That is not part of this export and is left there.',
    'Teil %d von %d wird gespeichert ...': 'Saving part %d of %d ...',
    '%d Teile einzeln gespeichert: %s in %s': '%d parts saved separately: %s in %s',
})

# ---------------------------------------------------------------- Fehlerrunde 0.181.0: Toleranz (Block, Zurücksetzen, kleinster Wert), Klick-Schutz,
# Ausrichten, Maßfelder, Hinweis auf neue Versionen
EN2.update({
    'Nur angeklickt - die ungewollte Bewegung wurde zurückgenommen': 'Just a click - the unintended movement was undone',
    'X, Y und Z sind alle ausgenommen - so gibt es nichts zu ändern.': 'X, Y and Z are all excluded - there is nothing to change.',
    'ohne %s': 'without %s',
    'Beim Start nach neuen Versionen sehen': 'Check for new versions at startup',
    'Block:': 'Block:',
    'Block: angekreuzte Achsen bekommen beim Druck auf + oder − keine Toleranz (z. B. Z ankreuzen: nur Breite und Tiefe ändern sich, die Höhe bleibt genau gleich)':
        'Block: ticked axes get no tolerance when you press + or − (e.g. tick Z: only width and depth change, the height stays exactly the same)',
    'Breite (X) in mm eingeben - Enter bestätigt, Tab wechselt zur Tiefe (Y)': 'Enter the width (X) in mm - Enter confirms, Tab goes to the depth (Y)',
    'Tiefe (Y) in mm eingeben - Enter bestätigt, Tab wechselt zur Breite (X)': 'Enter the depth (Y) in mm - Enter confirms, Tab goes to the width (X)',
    'Höhe (Z) in mm eingeben - Enter bestätigt': 'Enter the height (Z) in mm - Enter confirms',
    'Diese Toleranz ist zu klein': 'This tolerance is too small',
    'So feine Unterschiede kann kein 3D-Drucker drucken. Möglich ist alles ab %s mm.': 'No 3D printer can print differences this fine. Anything from %s mm works.',
    'Möglich ist alles ab %s mm. Kleiner machen geht mit dem Knopf −.': 'Anything from %s mm works. To make the object smaller, use the − button.',
    'Im Feld steht jetzt wieder %s mm, am Objekt hat sich nichts geändert.': 'The field is back to %s mm, the object has not changed.',
    'Damit Teile gut ineinander passen, haben sich 0.15 mm bewährt.': '0.15 mm has proven itself for parts that should fit into each other.',
    'Erst ein Objekt wählen': 'Select an object first',
    'Gesamt: %s': 'Total: %s',
    'Gesamt: %s mm': 'Total: %s mm',
    'Gesamt: verschieden': 'Total: different',
    'Gesperrte Objekte werden nicht geändert': 'Locked objects are not changed',
    'Hier gibt es keine Toleranz zum Zurücksetzen': 'There is no tolerance to reset here',
    'Hier liegen schon alle bündig: %s (%s)': 'Everything is already aligned here: %s (%s)',
    'Klick richtet die anderen Objekte hier aus: %s (%s)': 'Click aligns the other objects here: %s (%s)',
    'Selektives Glätten: Dieses Objekt hat eine Toleranz. Klicke erst auf „Zurücksetzen“ (unter der Toleranz), glätte die Kanten und drücke danach wieder +.':
        'Selective smoothing: This object has a tolerance. Click “Reset” (below the tolerance) first, smooth the edges, then press + again.',
    'Toleranz des gewählten Objekts ganz entfernen: es bekommt genau die Maße zurück, die es ohne Toleranz hatte':
        'Remove the tolerance of the selected object completely: it gets back exactly the dimensions it had without tolerance',
    'Toleranz von %d Objekten zurückgesetzt': 'Tolerance of %d objects reset',
    'Toleranz zurückgesetzt: wieder %s mm': 'Tolerance reset: back to %s mm',
    'X, Y und Z sind alle angekreuzt - so ändert die Toleranz nichts': 'X, Y and Z are all ticked - the tolerance changes nothing this way',
    'Ansehen …': 'Take a look …',
    'Beim Start sieht HoneyCAD nach, ob es eine neuere Version gibt': 'HoneyCAD checks at startup whether there is a newer version',
    'HoneyCAD fragt nicht mehr von selbst nach neuen Versionen - „Update …“ geht weiterhin': 'HoneyCAD no longer checks for new versions by itself - “Update …” still works',
    'Es gibt eine neue Version!': 'There is a new version!',
    'HoneyCAD %s ist da, du benutzt gerade %s. Magst du sie dir ansehen? Deine Projekte und Einstellungen bleiben erhalten.':
        'HoneyCAD %s is here, you are using %s. Would you like to take a look? Your projects and settings are kept.',
    'Karte schließen - die Biene erinnert dich morgen wieder': 'Close this card - the bee will remind you again tomorrow',
    'Zeigt, was neu ist - geladen wird erst nach einem weiteren Klick': 'Shows what is new - nothing is downloaded until you click again',
})

# ---------------------------------------------------------------- Rohradapter (0.182.0, hc.pipecalc)
EN2.update({
    'Rohradapter': 'Pipe adapter',
    'Verbindet zwei Rohre oder Schläuche mit verschiedenen Maßen, auf Wunsch mit Biegung. An jedem Ende gibst du das Maß deines Rohrs '
    'ein, der Adapter sitzt außen darüber oder steckt innen darin.':
        'Connects two pipes or hoses of different sizes, with a bend if you like. For each end enter the size of your pipe; the adapter fits over it '
        'or goes inside it.',
    'Stehend drucken, Ende 1 auf der Platte. Unter der Vorschau steht, ob Stützen nötig sind. Am günstigsten ist die Biegung an Ende 2 mit '
    'höchstens 45°. Mit 4 Wänden oder mehr wird er dicht genug für Luft und Staub. Nicht für Gas oder Leitungen unter Druck.':
        'Print upright with end 1 on the plate. The text below the preview says whether supports are needed. A bend at end 2 of no more than 45° works best. '
        'With 4 walls or more it is tight enough for air and dust. Not for gas or pressurised pipes.',
    'So viel Luft bleibt rundum zwischen Adapter und Rohr, im Durchmesser also das Doppelte. Weniger sitzt fester, mehr geht '
    'leichter. Unter der Vorschau stehen die fertigen Maße des Adapters.':
        'This much air is left all around between adapter and pipe, so twice as much in diameter. Less fits tighter, more slides more easily. '
        'The finished dimensions of the adapter are shown below the preview.',
    'Außenmaß': 'Outer size', 'Innenmaß': 'Inner size', 'Außendurchmesser des Rohrs': 'Outer diameter of the pipe',
    'Innendurchmesser des Rohrs': 'Inner diameter of the pipe', 'Wanddicke des Adapters': 'Wall thickness of the adapter',
    'Ende 1 (unten)': 'End 1 (bottom)', 'Ende 2 (oben)': 'End 2 (top)',
    'Außenmaß: Der Adapter sitzt außen über dem Rohr. Innenmaß: Er steckt innen im Rohr. Einfach das Rohr messen, die Toleranz '
    'kommt von selbst dazu. HT-Abflussrohre haben außen 32, 40, 50, 75, 90 oder 110 mm.':
        'Outer size: the adapter fits over the pipe. Inner size: it goes inside the pipe. Just measure the pipe, the tolerance is added for you. '
        'German HT drain pipes measure 32, 40, 50, 75, 90 or 110 mm on the outside.',
    'Länge und Verjüngung': 'Length and taper', 'Länge ohne den Bogen': 'Length without the bend', 'Stelle der Verjüngung': 'Position of the taper',
    'Länge der Verjüngung (0 = von selbst)': 'Length of the taper (0 = automatic)',
    '0 % = ganz unten an Ende 1, 100 % = ganz oben an Ende 2. Wie tief die Rohre dann sitzen, steht unter der Vorschau. „Von selbst“ macht die '
    'Verjüngung so lang, dass ihre Schräge gerade nach oben ohne Stützen druckt.':
        '0 % = right at the bottom at end 1, 100 % = right at the top at end 2. How deep the pipes sit is shown below the preview. “Automatic” makes the '
        'taper long enough for its slope to print upright without supports.',
    'Anschlag für das Rohr': 'Stop for the pipe',
    'Ein Ring oder Absatz im Adapter, an dem das Rohr sicher anstößt. Er entsteht nur dort, wo die Verjüngung das Rohr nicht schon aufhält.':
        'A ring or shoulder in the adapter that firmly stops the pipe. It is only added where the taper does not already hold the pipe.',
    'Biegung': 'Bend', 'Stelle der Biegung': 'Position of the bend', 'Eigener Winkel': 'Own angle', 'Winkel': 'Angle', 'An Ende 1': 'At end 1', 'In der Verjüngung': 'In the taper', 'An Ende 2': 'At end 2',
    'Radius an der Innenseite der Biegung': 'Radius on the inside of the bend',
    'Der Bogen kommt zur Länge dazu, die geraden Stücke für die Rohre bleiben gleich lang.':
        'The bend is added to the length, the straight pieces for the pipes keep their length.',
    'Ende %d: Die Wand ist zu dick, innen bleibt kein Durchgang. Wand dünner oder Rohr größer machen.':
        'End %d: the wall is too thick, no opening is left inside. Make the wall thinner or the pipe larger.',
    'Die Verjüngung braucht hier mindestens %s mm.': 'The taper needs at least %s mm here.',
    'Der Adapter ist zu kurz für diese Verjüngung: mindestens %s mm.': 'The adapter is too short for this taper: at least %s mm.',
    'Die Verjüngung ist auf %s mm begrenzt - mehr passt bei dieser Länge nicht.': 'The taper is limited to %s mm - more does not fit into this length.',
    'Bei diesem Winkel stoßen die beiden Enden aneinander: Radius der Biegung größer oder Winkel kleiner machen.':
        'At this angle the two ends touch each other: make the radius of the bend larger or the angle smaller.',
    'Der Rohradapter ließ sich mit diesen Maßen nicht aufbauen.': 'The pipe adapter could not be built with these dimensions.',
    'Anschlag: Verjüngung': 'stop: taper', 'bis zum Bogen': 'up to the bend', 'Anschlag: Absatz': 'stop: shoulder', 'Anschlag: Ring': 'stop: ring', 'ohne Anschlag': 'no stop',
    'Ende %d': 'End %d', 'Adapter innen Ø %s, außen Ø %s mm, %s mm tief (%s)': 'adapter inside Ø %s, outside Ø %s mm, %s mm deep (%s)',
    'Engste Stelle': 'Narrowest point',
    '%s°, Radius in der Rohrmitte %s mm, Länge an der Rohrmitte mit Bogen %s mm': '%s°, centre line radius %s mm, centre line length including the bend %s mm',
    'steht auf Ende 1, ohne Stützen': 'stands on end 1, no supports', 'steht auf Ende 1, Stützen nötig (Überhang %s°)': 'stands on end 1, supports needed (overhang %s°)',
})

# Wuerfel (0.183.0)
EN2.update({
    'Würfel': 'Dice',
    'Spielwürfel mit Augen oder Zahlen und die Würfel für Rollenspiele: W4 bis W30 oder gleich der ganze Satz. Auf Wunsch gezinkt für Zaubertricks: dann fällt eine Zahl deiner Wahl häufiger.': 'Dice with pips or numbers and the dice for role-playing games: D4 to D30 or the whole set at once. Loaded for magic tricks if you like: a number of your choice then comes up more often.',
    'Ohne Stützen drucken, so wie er auf der Platte liegt. Gezinkte Würfel immer mit 100 % Füllung, sonst wirkt der Hohlraum nicht; dunkles Material verrät ihn weniger. Mehrere Würfel in einem Teil trennt „Objekte separieren“.': 'Print without supports, just as it lies on the plate. Always print loaded dice with 100 % infill, otherwise the cavity has no effect; dark material gives it away less. “Separate objects” splits several dice in one part.',
    'W4': 'D4', 'W6': 'D6', 'W8': 'D8', 'W10': 'D10', 'W10 (00–90)': 'D10 (00–90)', 'W12': 'D12', 'W20': 'D20', 'W14': 'D14', 'W16': 'D16',
    'W24': 'D24', 'W30': 'D30', 'Satz (7 Stück)': 'Set (7 dice)', 'Augen 1–6': 'Pips 1–6', 'Zahlen 1–6': 'Numbers 1–6',
    '1–3 doppelt (W3)': '1–3 twice (D3)', '+ / − / leer': '+ / − / blank', '2–64 (Verdoppler)': '2–64 (doubling)', 'Leer': 'Blank',
    'Runde Kanten': 'Rounded edges', 'Kugelform': 'Ball shape', 'Westlich': 'Western', 'Asiatisch': 'Asian',
    'Bündig in zweiter Farbe': 'Flush in a second colour',
    'Vier Dreiecke. Es zählt die Zahl, die an der oberen Spitze steht.': 'Four triangles. The number at the top corner counts.',
    'Der normale Spielwürfel. Gegenüberliegende Seiten ergeben zusammen 7.': 'The usual die. Opposite sides add up to 7.',
    'Acht Dreiecke. Gegenüberliegende Seiten ergeben zusammen 9.': 'Eight triangles. Opposite sides add up to 9.',
    'Zehn Drachenvierecke. Die 0 zählt meist als 10.': 'Ten kites. The 0 usually counts as 10.',
    'Zehnerwürfel für Prozent: zusammen mit einem W10 ergibt er 1 bis 100.': 'Tens die for percentages: together with a D10 it gives 1 to 100.',
    'Zwölf Fünfecke. Gegenüberliegende Seiten ergeben zusammen 13.': 'Twelve pentagons. Opposite sides add up to 13.',
    'Zwanzig Dreiecke, der bekannteste Rollenspiel-Würfel. Gegenüberliegende Seiten ergeben zusammen 21.': 'Twenty triangles, the best-known role-playing die. Opposite sides add up to 21.',
    'Vierzehn Drachenvierecke. Gegenüberliegende Seiten ergeben zusammen 15.': 'Fourteen kites. Opposite sides add up to 15.',
    'Doppelpyramide mit sechzehn Seiten. Gegenüberliegende Seiten ergeben zusammen 17.': 'Double pyramid with sixteen sides. Opposite sides add up to 17.',
    'Vierundzwanzig Drachenvierecke. Gegenüberliegende Seiten ergeben zusammen 25.': 'Twenty-four kites. Opposite sides add up to 25.',
    'Dreißig Rauten. Gegenüberliegende Seiten ergeben zusammen 31.': 'Thirty rhombi. Opposite sides add up to 31.',
    'Der übliche Satz für Rollenspiele: W4, W6, W8, W10, W10 (00–90), W12 und W20.': 'The usual set for role-playing games: D4, D6, D8, D10, D10 (00–90), D12 and D20.',
    'Größe (von Fläche zu Fläche)': 'Size (face to face)', 'Größe des W6 (die anderen passend dazu)': 'Size of the D6 (the others to match)',
    'Rundung der Kanten': 'Edge rounding',
    'Westlich: 1, 2 und 3 laufen gegen den Uhrzeigersinn um ihre gemeinsame Ecke. Asiatisch: im Uhrzeigersinn.': 'Western: 1, 2 and 3 run anticlockwise around the corner they share. Asian: clockwise.',
    'Durchmesser der Augen (0 = von selbst)': 'Pip diameter (0 = automatic)',
    'Abstand der äußeren Augen, Mitte zu Mitte (0 = von selbst)': 'Distance of the outer pips, centre to centre (0 = automatic)',
    'Größe der Zahlen': 'Size of the numbers', 'Tiefe (0 = von selbst)': 'Depth (0 = automatic)',
    'Gezinkt (für Zaubertricks)': 'Loaded (for magic tricks)', 'Eine Zahl fällt häufiger': 'One number comes up more often',
    'Diese Zahl bevorzugen': 'Favour this number',
    'Muss auf dem Würfel stehen (W10 (00-90): Zehnerschritte)': 'Must be on the die (D10 (00-90): steps of ten)',
    'Unter dieser Zahl entsteht ein Hohlraum, also ist die Seite leichter und liegt öfter oben. Er wird auf dieser Zahl gedruckt; mit „X-Ray“ siehst du hinein. Ein Trick für Freunde, nicht zum Betrügen.': 'A cavity is made under this number, so that side is lighter and ends up on top more often. The die is printed lying on this number; “X-Ray” lets you look inside. A trick for friends, not for cheating.',
    'Farbe des Würfels': 'Colour of the die', 'Farbe der Augen und Zahlen': 'Colour of the pips and numbers',
    'Der Würfel ließ sich mit diesen Maßen nicht aufbauen.': 'The die could not be built with these dimensions.',
    'Die Rundung ist auf %s mm begrenzt.': 'The rounding is limited to %s mm.',
    'Die Augen sind auf Ø %s mm begrenzt, sonst berühren sie sich.': 'The pips are limited to Ø %s mm, otherwise they touch.',
    'Der Abstand der Augen ist auf %s mm begrenzt.': 'The pip distance is limited to %s mm.', 'Zahlen': 'Numbers',
    'Ø %s mm, %s mm tief, außen %s mm auseinander': 'Ø %s mm, %s mm deep, outer ones %s mm apart',
    '%s mm hoch, Strich %s mm breit, %s mm tief': '%s mm high, stroke %s mm wide, %s mm deep',
    'Die Striche der Zahlen sind sehr fein (%s mm). Größerer Würfel oder feinere Düse.': 'The strokes of the numbers are very fine (%s mm). Use a larger die or a finer nozzle.',
    'Der Würfel ist zu klein für einen Hohlraum.': 'The die is too small for a cavity.', '%s Zahlen': '%s numbers', 'Größen': 'Sizes',
    'ohne Stützen, jeder Würfel liegt auf einer Fläche': 'no supports, every die lies on a face', 'ohne Stützen': 'no supports',
    'ohne Stützen, die unteren Schrägen langsam drucken (%s° Überhang)': 'no supports, print the lower slopes slowly (%s° overhang)',
    'über 2 mm Rundung wird die Unterkante etwas rau': 'above 2 mm of rounding the bottom edge gets a little rough',
    'Chance auf die %s': 'Chance of a %s', 'geschätzt %s statt %s, nur mit 100 %% Füllung': 'estimated %s instead of %s, only with 100 %% infill',
    'Mit üblichen 15 % Füllung': 'With the usual 15 % infill',
    'geschätzt %s, also unbedingt 100 %% einstellen': 'estimated %s, so be sure to set 100 %%', 'Hohlraum': 'Cavity',
    '%s cm³, der Schwerpunkt liegt %s mm neben der Mitte': '%s cm³, the centre of mass is %s mm off centre', 'Schwerpunkt': 'Centre of mass',
    '%s mm neben der Mitte': '%s mm off centre', 'Würfelaugen': 'Pips', 'Beschriftung': 'Markings',
    # Relief aus Bild (seit 0.184.0)
    'Relief gießen – so klappt es': 'Casting a relief – how it works',
    'Gießen: nach Angaben von Smooth-On und MatterHackers und Erfahrungen aus Bastler-Foren.':
        'Casting: based on information from Smooth-On and MatterHackers and on experience from maker forums.',
    'Ein offener Kasten: Das Bild liegt vertieft und seitenverkehrt im Boden. Gips von oben hinein, aushärten lassen, stürzen - fertig ist das erhabene Relief.':
        'An open box: the image lies sunken and mirrored in the floor. Pour plaster in from above, let it set, turn it out - and the raised relief is done.',
    'Ein Kasten mit dem erhabenen Bild. Silikon hinein und aushärten lassen: Das Silikonstück ist danach die biegsame Gussform. Der Guss löst sich leicht, und die Form hält auch heißes Wachs aus.':
        'A box with the raised image. Pour in silicone and let it cure: the silicone piece is then the flexible mold. The cast comes out easily, and the mold also withstands hot wax.',
    'Das fertige Bild zum Drucken, ohne Gussform.': 'The finished image for printing, without a mold.',
    'Eine KI erkennt, was vorn und was hinten liegt: Die Figur steht plastisch heraus, alles rundherum bleibt ein normales, flaches Relief.':
        'An AI recognises what is in front and what is behind: the figure stands out in 3D, everything around it stays a normal, flat relief.',
    'Das ganze Bild wird räumlich: Nahes steht weit heraus, Fernes liegt tief. Gut für Landschaften, Räume und Gesichter ganz nah.':
        'The whole image becomes three-dimensional: near things stand out far, distant things lie deep. Good for landscapes, rooms and close-up faces.',
    'Nur Hell und Dunkel zählen: Hell wird hoch, dunkel bleibt tief. Gut für Logos, Schrift und Zeichnungen.':
        'Only light and dark count: light becomes high, dark stays low. Good for logos, lettering and drawings.',
    'Positive Form': 'Positive mold',
    'Negative Form': 'Negative mold',
    'Nur das Relief': 'Relief only',
    'Figur räumlich': 'Figure in 3D',
    'Alles räumlich': 'Everything in 3D',
    'Flaches Relief': 'Flat relief',
    'Hintergrund flach': 'Flat background',
    'Ganzes Bild': 'Whole image',
    'Gerade Platte': 'Even plate',
    'Trapez (steht)': 'Wedge (stands)',
    'Boden schräg': 'Sloped floor',
    'Mit Keil': 'With wedge',
    'Positive Form: Gips direkt hinein': 'Positive mold: plaster straight in',
    '• Form dünn mit Spülmittel oder flüssiger Seife einpinseln, sonst klebt der Gips in den feinen Schichten fest.\n• Eine erste dünne Schicht Gips mit dem Pinsel ins Relief tupfen, dann auffüllen und leicht an den Kasten klopfen: So steigen die Blasen auf.\n• Nur bis zur Stufe innen gießen. Die Rückseite wird beim Klopfen von selbst eben. Dann eine Drahtöse hineindrücken: Sie ist Griff beim Herausziehen und Aufhänger zugleich.\n• Warten, bis der Gips fest und wieder kühl ist, dann umdrehen und vorsichtig lösen.':
        '• Brush a thin coat of dish soap or liquid soap onto the mold, otherwise the plaster sticks in the fine layers.\n• Dab a first thin layer of plaster into the relief with a brush, then fill up and tap the box lightly: this lets the bubbles rise.\n• Pour only up to the step inside. Tapping levels the back by itself. Then press in a wire loop: it is a handle for pulling the cast out and a hanger at the same time.\n• Wait until the plaster is firm and cool again, then turn it over and release it carefully.',
    'Negative Form: erst Silikon, dann gießen': 'Negative mold: silicone first, then casting',
    '• Silikon in dünnem Strahl in eine Ecke laufen lassen und warten, bis es von selbst über das Bild fließt. Bis zur Stufe innen auffüllen.\n• Nach dem Aushärten das Silikon am Rand lösen und herausziehen. Das ist deine Gussform für viele Abgüsse.\n• Zum Gießen flach hinlegen, das Trapez mit Keil auf den Keil. Gips, Wachs, Seife und Beton lösen sich ohne Trennmittel.':
        '• Pour the silicone in a thin stream into one corner and wait until it flows over the image by itself. Fill up to the step inside.\n• Once cured, loosen the silicone at the rim and pull it out. This is your mold for many casts.\n• Lay it flat for casting, or put it on the wedge if you made the version with a wedge. Plaster, wax, soap and concrete come out without a release agent.',
    'Druck und Material': 'Printing and material',
    '• 0.08 bis 0.12 mm Schichthöhe, keine Stützen. PLA und PETG gehen beide.\n• Heißes Wachs nicht in eine Form aus PLA gießen, sie wird ab etwa 60 °C weich. Nimm dafür die Silikonform.\n• Silikon nicht auf Teile aus dem Resin-Drucker gießen, dort härtet es oft nicht aus.':
        '• 0.08 to 0.12 mm layer height, no supports. PLA and PETG both work.\n• Do not pour hot wax into a PLA mold, it softens from about 60 °C. Use the silicone mold for that.\n• Do not pour silicone onto parts from a resin printer, it often does not cure there.',
    'Welche Bilder gut werden': 'Which images turn out well',
    '• Ein klares Motiv mit gleichmäßigem Licht. Freigestellte PNG-Bilder gehen besonders gut.\n• Kleine Gesichter brauchen Platz: lieber größer drucken oder auf das Wichtige zuschneiden.\n• Nimm nur Bilder, die du verwenden darfst.':
        '• A clear motif with even light. PNG images with a transparent background work especially well.\n• Small faces need room: better print larger or crop to what matters.\n• Only use images you are allowed to use.',
    'Die KI dahinter': 'The AI behind it',
    '• Das Modell „Depth Anything V2 Small“ schätzt aus einem einzigen Bild, was vorn und was hinten liegt.\n• Es rechnet nur auf diesem PC, das Bild wird nirgends hochgeladen. Eine Grafikkarte ist nicht nötig, rund 0.7 GB freier Arbeitsspeicher schon.':
        '• The model “Depth Anything V2 Small” estimates from a single image what is in front and what is behind.\n• It runs only on this PC, the image is not uploaded anywhere. A graphics card is not needed, about 0.7 GB of free memory is.',
    'Die KI rechnet auf dem Prozessor, je neuem Bild meist 1 bis 5 Sekunden.':
        'The AI runs on the processor, usually 1 to 5 seconds per new image.',
    'Eine Grafikkarte wird nicht gebraucht.': 'A graphics card is not needed.',
    'Achtung: Es sind nur %s MB Arbeitsspeicher frei, die KI braucht rund %s MB. Schließe andere Programme oder wähle „Flaches Relief“.':
        'Attention: only %s MB of memory are free, the AI needs about %s MB. Close other programs or choose “Flat relief”.',
    'Achtung: Die KI lässt sich auf diesem PC nicht starten (%s). Die Figur wird dann nur aus ihrem Umriss gewölbt.':
        'Attention: the AI cannot be started on this PC (%s). The figure is then only domed from its outline.',
    'Die KI rechnet auf dem Prozessor, zuletzt %s s für ein neues Bild.':
        'The AI runs on the processor, last time %s s for a new image.',
    'Das Relief ließ sich mit diesen Maßen nicht aufbauen.': 'The relief could not be built with these dimensions.',
    'Keine Grafikkarte mit CUDA gefunden. Das macht nichts, es wird keine gebraucht.':
        'No graphics card with CUDA found. That is fine, none is needed.',
    'Kein einfarbiger Hintergrund gefunden: Das ganze Bild wird zum Relief.':
        'No plain background found: the whole image becomes the relief.',
    'Keine einzelne Figur gefunden: Das ganze Bild ist räumlich.':
        'No single figure found: the whole image is three-dimensional.',
    '%s × %s mm, Relief %s mm tief': '%s × %s mm, relief %s mm deep',
    'Gips oder Wachs': 'Plaster or wax',
    'Gips anmischen': 'Mixing plaster',
    '%d g Silikon': '%d g silicone',
    '%d ml in der Silikonform': '%d ml in the silicone mold',
    'etwa %d g Gips und %d ml Wasser (Packung beachten)': 'about %d g plaster and %d ml water (check the package)',
    'Auf der Form steht': 'Printed on the mold',
    'Für die Füllmenge ist an der Seite kein Platz.': 'There is no room on the side for the fill amount.',
    '%s (mit etwas Reserve)': '%s (with a little extra)',
    'Markierung innen: so weit unter dem Rand': 'Mark inside: distance below the rim',
    'Innen läuft eine kleine Stufe rundherum: höchstens bis dorthin gießen, dann hat die Platte genau ihre eingestellte Dicke. 0 = ohne Stufe, bis zum Rand.':
        'A small step runs around the inside: pour no higher than that, then the plate has exactly the thickness you set. 0 = no step, up to the rim.',
    'Steht vorn auf der Seite, 0.4 mm erhaben, mit etwas Reserve für Reste im Becher.':
        'On the front side, raised 0.4 mm, with a little extra for what stays in the cup.',
    'Außen steht das Silikon in Gramm. Innen steht, wie viel später in die Silikonform kommt: Die Zahl drückt sich in ihre Seite ein.':
        'The outside shows the silicone in grams. The inside shows how much goes into the silicone mold later: the number is pressed into its side.',
    'Volumen': 'Volume',
    'Kippt erst ab': 'Tips over only from',
    'Das Bild steht wackelig: „Dicke unten“ vergrößern oder die Neigung ändern.':
        'The image stands shakily: increase “Thickness at the bottom” or change the lean.',
    'Die Grafikkarte hat nur %s GB Speicher. Das macht nichts, sie wird nicht gebraucht.':
        'The graphics card only has %s GB of memory. That is fine, it is not needed.',
    'Zu wenig freier Arbeitsspeicher für die KI: Die Figur ist nur aus ihrem Umriss gewölbt. Andere Programme schließen und eine Einstellung ändern.':
        'Not enough free memory for the AI: the figure is only domed from its outline. Close other programs and change a setting.',
    'Relief': 'Relief',
    'Silikon': 'Silicone',
    '%s° nach vorn, %s° nach hinten': '%s° forwards, %s° backwards',
    'Neigung auf %s° begrenzt, sonst klemmt der Guss in der starren Form. Mehr geht mit größerer „Dicke unten“.':
        'Lean limited to %s°, otherwise the cast jams in the rigid mold. A larger “Thickness at the bottom” allows more.',
    'Die KI lässt sich auf diesem PC nicht starten (%s): Die Figur ist nur aus ihrem Umriss gewölbt.':
        'The AI cannot be started on this PC (%s): the figure is only domed from its outline.',
    '%s ml, etwa %s g': '%s ml, about %s g',
    'Silikon unter %s mm ist lappig und reißt leicht.': 'Silicone under %s mm is floppy and tears easily.',
    '%d lose Teile des Motivs liegen außerhalb und fallen weg. Mehr „Rand um das Motiv“ holt sie herein.':
        '%d loose parts of the motif lie outside and are dropped. More “Margin around the motif” brings them in.',
    'Aus einem Bild wird ein Relief zum Gießen. Die Figur steht räumlich heraus, alles dahinter bleibt flach. „Positive Form“ gießt du direkt mit Gips aus, mit der „Negativen Form“ machst du dir zuerst eine biegsame Form aus Silikon.':
        'An image becomes a relief for casting. The figure stands out in 3D, everything behind it stays flat. You fill the “Positive mold” directly with plaster; with the “Negative mold” you first make a flexible mold from silicone.',
    'Liegend drucken, ohne Stützen, mit 0.08 bis 0.12 mm Schichthöhe: So werden die Stufen im Relief fein. Zum Gießen auf „Info“ klicken. Form und Keil trennt „Objekte separieren“.':
        'Print lying flat, without supports, at 0.08 to 0.12 mm layer height: this keeps the steps in the relief fine. Click “Info” for casting. “Separate objects” splits mold and wedge.',
    'Art der Form': 'Kind of mold',
    'Breite des Bildes': 'Width of the image',
    'Figur steht heraus um': 'Figure stands out by',
    'Höhe des Reliefs': 'Height of the relief',
    'Details herausheben': 'Bring out details',
    'Schwache Details verstärken': 'Boost faint details',
    'Wölbung': 'Doming',
    '0 % = so, wie die KI es schätzt. Mehr hebt Rundungen wie Nase, Wangen und Arme stärker heraus und macht große Stufen kleiner.':
        '0 % = exactly as the AI estimates it. More makes curves such as nose, cheeks and arms stand out further and makes large steps smaller.',
    'Kanten der Figur abrunden': 'Round the edges of the figure',
    'Flaches Relief rundherum': 'Flat relief around it',
    'Grenze der Figur (minus = mehr gehört dazu)': 'Limit of the figure (minus = more belongs to it)',
    'Motiv hebt sich ab um': 'Motif stands out by',
    'Feine Zeichnung betonen': 'Emphasise fine lines',
    'Dunkel wird hoch (statt hell)': 'Dark becomes high (instead of light)',
    'Rauschen glätten': 'Smooth noise',
    'Der einfarbige oder durchsichtige Hintergrund wird zur glatten Platte, und das Motiv steht davor. Gut für Figuren und Logos.':
        'The plain or transparent background becomes a smooth plate, and the motif stands in front of it. Good for figures and logos.',
    'Auch der Hintergrund wird zum Relief. Gut für Fotos und Landschaften.':
        'The background becomes part of the relief too. Good for photos and landscapes.',
    'Hintergrund: erlaubter Farbunterschied': 'Background: allowed colour difference',
    'Auch eingeschlossene Stellen sind Hintergrund': 'Enclosed areas are background too',
    'Kleine Flecken weglassen bis': 'Leave out small spots up to',
    'Umriss': 'Outline',
    'Platte hinter dem Relief': 'Plate behind the relief',
    'Dicke der Platte (Rand über dem Bild)': 'Plate thickness (rim above the image)',
    'Dicke oben': 'Thickness at the top',
    'Dicke unten (Standfläche)': 'Thickness at the bottom (base)',
    'Neigung nach hinten': 'Lean backwards',
    'Unten dicker als oben: So steht das fertige Bild von selbst. Ab wann es kippt, steht unter der Vorschau.':
        'Thicker at the bottom than at the top: this way the finished image stands by itself. When it tips over is shown below the preview.',
    'Boden schräg: ein Teil, das beim Gießen gerade steht. Mit Keil: Das Bild wird waagerecht gedruckt und dadurch glatter; zum Gießen kommt die Form auf den Keil, mit der flachen Seite an den Anschlag.':
        'Sloped floor: one part that stands level for casting. With wedge: the image is printed horizontally and becomes smoother; for casting, the mold goes on the wedge, with its low side against the stop.',
    'Mit Keil brauchst du deutlich weniger Silikon: Es ist dann überall gleich dick. Zum Gießen kommt die Silikonform auf den Keil, damit der Gips gerade steht.':
        'With the wedge you need much less silicone: it then has the same thickness everywhere. For casting, the silicone mold goes on the wedge so that the plaster is level.',
    'Kasten': 'Box frame',
    'Breite des Rahmens': 'Width of the frame',
    'Wand des Kastens': 'Wall of the box',
    'Boden an der dünnsten Stelle': 'Floor at its thinnest point',
    'Silikon am Rand': 'Silicone at the rim',
    'Silikon über dem Bild': 'Silicone above the image',
    'Der Hersteller Smooth-On rät zu rund 1 cm. 8 mm sparen Silikon und reichen, wenn die Form flach aufliegt.':
        'The manufacturer Smooth-On recommends about 1 cm. 8 mm save silicone and are enough if the mold lies flat.',
    'Aus der Form lösen': 'Release from the mold',
    'Schräge der Seiten': 'Draft of the sides',
    'Steilste Flanke im Relief': 'Steepest flank in the relief',
    'Aus einer starren Form kommt der Guss nur heraus, wenn sich alles nach oben öffnet: 3 bis 5° an den Seiten. Weniger steile Flanken lösen sich leichter, das Bild wird dafür weicher.':
        'A cast only comes out of a rigid mold if everything opens upwards: 3 to 5° at the sides. Less steep flanks release more easily, but the image becomes softer.',
    'Leeren Rand abschneiden': 'Crop empty margin',
    'Noch kein Bild gewählt, darum zeigt das Beispiel die HoneyCAD-Biene.':
        'No image chosen yet, so the example shows the HoneyCAD bee.',
    'Relief aus Bild': 'Relief from image',
    'Relief aus Bild …': 'Relief from image …',
    'Bild für das Relief wählen': 'Choose an image for the relief',
    'Rund um das Motiv ist kein leerer Rand.': 'There is no empty margin around the motif.',
    'Zuschneiden, drehen, heller oder dunkler - die Vorschau zeigt das Bild':
        'Crop, rotate, lighter or darker - the preview shows the image',
    'Ausschnitt %d × %d Punkte, wird %s × %s mm groß': 'Section %d × %d pixels, will be %s × %s mm',
    'Fertiger Guss': 'Finished cast',
    'Silikonform': 'Silicone mold',
    'Generator: nicht eingefügt': 'Generator: not inserted',
    'Die KI bekommt immer den Ausschnitt, der hier zu sehen ist. Helligkeit und Kontrast ändern nur die Details und das flache Relief.':
        'The AI always gets the section shown here. Brightness and contrast only change the details and the flat relief.',
    'Gussform: erst ein Objekt wählen - positiv: geteilter Block mit Rand, Steckern und Gießlöchern zum Ausgießen; negativ: Silikonhaut um eine Figur mit zwei Formhälften, Grundplatte, Klemmen und Klammern (Fenster mit Vorschau und X-Ray); Relief aus Bild: Gussform für ein Wandbild, dafür muss nichts gewählt sein':
        'Mold: select an object first - positive: split block with rim, pins and pour holes for casting; negative: silicone skin around a figure with two mold halves, base plate, clips and clamps (window with preview and X-ray); Relief from image: mold for a wall image, nothing needs to be selected for this',
    '%s fehlt': '%s is missing',
    'Das Bild ist zugeschnitten. Ändern kannst du das unter „Bild bearbeiten“.': 'The image is cropped. You can change this under “Edit image”.',
    'Viele kleine Einzelheiten im Bild? 8 bis 10 mm Höhe und 1.5 bis 2.5 mm Details zeigen dann mehr als eine hohe Figur.':
        'Many small details in the image? Then 8 to 10 mm of height and 1.5 to 2.5 mm of details show more than a tall figure.',
    'Bei den Details und im flachen Relief wird Helles hoch, Dunkles bleibt tief. Mit „Mitteltöne“ bekommen dunkle oder helle Bereiche mehr Tiefe.':
        'In the details and in the flat relief, light becomes high and dark stays low. “Midtones” gives dark or light areas more depth.',
    'Stufen machen aus dem Bild wenige klare Ebenen.': 'Steps turn the image into a few clear levels.',
})

# 0.185.0: Duplikation (hc/duplmode.py)
EN2.update({
    'Duplikation': 'Duplication',
    'Duplikation (O)': 'Duplication (O)',
    'Duplikation ausgeschaltet': 'Duplication switched off',
    'Duplikation (O): Pfeil ziehen = Kopien in einer Reihe, Ring ziehen = Kopien im Kreis um den Drehpunkt, mit Shift = Teil durchgehend erweitern': 'Duplication (O): drag an arrow = copies in a row, drag a ring = copies in a circle around the pivot, with Shift = extend the part seamlessly',
    'Duplikation AN: Pfeil ziehen = Kopien in einer Reihe · Ring ziehen = Kopien im Kreis · Punkt ziehen = Drehpunkt verschieben · Shift = erweitern · O / Esc = aus': 'Duplication ON: drag an arrow = copies in a row · drag a ring = copies in a circle · drag the dot = move the pivot · Shift = extend · O / Esc = off',
    'Funktionen: Gruppieren, Zusammenfügen, Trennen, Ausrichten, Spiegeln, Auf Plane, Andocken, Duplikation': 'Functions: group, merge, ungroup, align, mirror, to plane, snap to object, duplication',
    'Duplikation · Shift = erweitern': 'Duplication · Shift = extend',
    'Duplikation: erst ein Objekt auswählen, dann O drücken': 'Duplication: select an object first, then press O',
    'Duplikation: ein gewähltes Objekt ist gesperrt (Strg+L zum Entsperren)': 'Duplication: a selected object is locked (Ctrl+L to unlock)',
    'Mehr Kopien auf einmal würden die Ansicht bremsen. Tipp: erst gruppieren oder zusammenfügen, dann weiter duplizieren': 'More copies at once would slow down the view. Tip: group or merge first, then keep duplicating',
    'Duplikation: mehr Kopien auf einmal würden die Ansicht bremsen. Tipp: erst gruppieren, dann weiter duplizieren': 'Duplication: more copies at once would slow down the view. Tip: group first, then keep duplicating',
    'Erweitert. Das Maß lässt sich neben dem Icon noch ändern · Strg+Z nimmt es zurück': 'Extended. You can still change the size next to the icon · Ctrl+Z undoes it',
    '%d Stück. Anzahl und Abstand lassen sich neben dem Icon noch ändern · Strg+G macht ein Teil daraus': '%d pieces. You can still change number and spacing next to the icon · Ctrl+G turns them into one part',
    'Stück': 'Pieces',
    '%d Stück': '%d pieces',
    'voller Kreis': 'full circle',
    'Voller Kreis': 'Full circle',
    'Einmal ganz herum: der Kreis wird geschlossen': 'All the way round: closes the circle',
    'Duplikation: der Winkel muss zwischen 0.01° und 360° liegen': 'Duplication: the angle must be between 0.01° and 360°',
    'Einen Moment, das große Netz wird aufgetrennt …': 'One moment, the large mesh is being split …',
    'Bilder lassen sich nicht erweitern': 'Images cannot be extended',
    'Drehpunkt: ziehen verschiebt ihn entlang X oder Y auf dem Raster (mit Strg an die Kanten des Teils)': 'Pivot: drag moves it along X or Y on the grid (with Ctrl to the edges of the part)',
    'Duplikation: mindestens 1 Stück': 'Duplication: at least 1 piece',
    'Duplikation: so weit lassen sich die Kopien nicht ineinander schieben': 'Duplication: the copies cannot overlap that far',
    'Duplikation: die Länge muss mindestens 0.01 mm sein': 'Duplication: the length must be at least 0.01 mm',
    'Pfeil ziehen': 'Drag an arrow',
    'Kopien in einer Reihe': 'copies in a row',
    'Ring ziehen': 'Drag a ring',
    'Kopien im Kreis': 'copies in a circle',
    'Punkt ziehen': 'Drag the dot',
    'Drehpunkt verschieben': 'move the pivot',
    'Winkel je Stück': 'Angle per piece',
    'Drehpunkt zur Mitte': 'Pivot to centre',
    'Drehpunkt wieder in die Mitte der Auswahl setzen': 'Put the pivot back into the centre of the selection',
    'Duplikation: bitte eine Zahl eingeben': 'Duplication: please enter a number',
    'Pfeil: ziehen = Kopien in einer Reihe · mit Shift = das Teil durchgehend verlängern': 'Arrow: drag = copies in a row · with Shift = lengthen the part seamlessly',
    'Ring: ziehen = Kopien im Kreis um den Drehpunkt · mit Shift = das Teil durchgehend im Kreis erweitern': 'Ring: drag = copies in a circle around the pivot · with Shift = extend the part seamlessly in a circle',
    '%d × Muster': '%d × pattern',
    'Duplikation: das hat nicht geklappt': 'Duplication: that did not work',
    'Ein Stück weniger': 'One piece less',
    'Ein Stück mehr': 'One piece more',
    'Wiederholungen': 'Repeats',
    'Länge dazu': 'Added length',
    'gedrückt halten: erweitern statt kopieren': 'hold: extend instead of copying',
    'Reihe entlang %s': 'Row along %s',
    'Kreis um %s': 'Circle around %s',
    'Verlängert entlang %s': 'Lengthened along %s',
    'Im Kreis erweitert um %s': 'Extended in a circle around %s',
    'Kreis füllen': 'Fill the circle',
    'So viele Stücke, bis der Kreis voll ist - der Winkel je Stück bleibt': 'As many pieces as it takes to fill the circle - the angle per piece stays',
    'Gleichmäßig verteilen': 'Spread evenly',
    'Die Stücke gleichmäßig auf den ganzen Kreis verteilen - die Anzahl bleibt': 'Spread the pieces evenly over the whole circle - the number stays',
    'Zwischen beiden wechseln: das Muster (Löcher, Zähne, Gewinde) ganz fortsetzen oder ein glattes Stück einsetzen': 'Switch between the two: continue the pattern (holes, teeth, threads) or insert a smooth piece',
    'Glatt verlängern': 'Lengthen smoothly',
    'Muster fortsetzen': 'Continue the pattern',
    'Der Winkel muss größer als 0 sein': 'The angle must be greater than 0',
    'Das Muster ließ sich nicht fortsetzen': 'The pattern could not be continued',
    'Die Länge muss größer als 0 sein': 'The length must be greater than 0',
    'Lücke dazwischen': 'Gap between',
    'Um diese Achse ist das Teil schon rundum gleich': 'The part already looks the same all around this axis',
    'Das Teil ließ sich so nicht drehen': 'The part could not be turned like this',
    '„%s“ ist kein geschlossener Körper': '“%s” is not a closed solid',
    'Zu viele Dreiecke - weniger Stücke nehmen': 'Too many triangles - use fewer pieces',
    'gap ist zu klein: die Stücke lägen aufeinander': 'gap is too small: the pieces would lie on top of each other',
    'angle_step muss zwischen 0.01 und 360 Grad liegen': 'angle_step must be between 0.01 and 360 degrees',
    'Genau eins von length, repeats oder angle angeben': 'Give exactly one of length, repeats or angle',
    'Kein Muster gefunden, das sich entlang dieser Achse mindestens dreimal wiederholt': 'No pattern found that repeats at least three times along this axis',
    'Durchgehend erweitern': 'Extend seamlessly',
    # 0.185.1: Kantenabrundung - Karte der Biene, wenn ein Mass nicht passt
    'Hier gibt es nichts zu runden': 'There is nothing to round here',
    'Dieses Objekt hat keine scharfen Kanten.': 'This object has no sharp edges.',
    'Alle Kanten auf einmal klappt hier leider nicht': 'All edges at once does not work here, sorry',
    'Das Objekt hat dafür zu viele Flächen. Ich habe es unverändert gelassen.': 'The object has too many faces for this. I left it unchanged.',
    'Die Schrift ist zu fein: Die Striche sind dünner als die kleinste Rundung. Mach den Text größer, dann klappt es.': 'The lettering is too fine: the strokes are thinner than the smallest rounding. Make the text larger, then it works.',
    '%s würde dieses Objekt beschädigen, auch kleinere Maße wurden nicht sauber. Ich habe es unverändert gelassen.': '%s would damage this object, and smaller sizes did not come out clean either. I left it unchanged.',
    'Etwas kleiner gerundet': 'Rounded a little smaller',
    'Etwas kleiner gefast': 'Chamfered a little smaller',
    'Einen Moment bitte, ich rechne noch': 'One moment please, I am still working',
    'Das hier dauert etwas länger. Es ist alles in Ordnung, HoneyCAD ist nicht abgestürzt.': 'This takes a little longer. Everything is fine, HoneyCAD has not crashed.',
    'Das hier dauert etwas länger. Sobald ich fertig bin, geht es von selbst weiter.': 'This takes a little longer. As soon as I am done, you can carry on.',
    'Zu lange? Unten links auf „Abbrechen“ klicken oder Esc drücken: Dann bleibt alles, wie es war': 'Too long? Click “Cancel” at the bottom left or press Esc: then everything stays as it was',
    'Läuft seit %d s': 'Running for %d s',
    '%s passt bei diesem Objekt leider nicht. Damit es sauber wird, habe ich %s genommen.': '%s does not fit this object, sorry. To get a clean result I used %s.',
    'Gerundet, an engen Stellen kleiner': 'Rounded, smaller in narrow spots',
    'Gefast, an engen Stellen kleiner': 'Chamfered, smaller in narrow spots',
    'Für %s ist nicht überall Platz. An den engen Stellen habe ich weniger genommen (bis hinunter zu %s mm).': 'There is not enough room for %s everywhere. In the narrow spots I used less (down to %s mm).',
    'Fast alle Kanten sind fertig': 'Almost all edges are done',
    'Nicht alle Kanten ließen sich runden': 'Not all edges could be rounded',
    'An einer Stelle blieb die Kante scharf, dort ging es nicht sauber.': 'In one spot the edge stayed sharp, it would not come out clean there.',
    'An %d Stellen blieben die Kanten scharf, dort ging es nicht sauber.': 'In %d spots the edges stayed sharp, they would not come out clean there.',
    'Radius auf %s mm verkleinert, damit es sauber wird': 'Radius reduced to %s mm so that it comes out clean',
    'Fase auf %s mm verkleinert, damit es sauber wird': 'Chamfer reduced to %s mm so that it comes out clean',
    'An vielen Stellen war keine Rundung möglich': 'In many spots no rounding was possible',
    'An vielen Stellen blieben die Kanten scharf, dort ging es nicht sauber.': 'In many spots the edges stayed sharp, they would not come out clean there.',
    'Nur die einzelnen Teile sind gerundet': 'Only the individual parts are rounded',
    'Nicht alles ließ sich runden': 'Not everything could be rounded',
    'Ein Teil hätte dabei Schaden genommen, es ist unverändert geblieben.': 'One part would have been damaged, it was left unchanged.',
    'Für einzelne Kanten gibt es „Selektives Glätten“ (Taste R): einschalten und die Kante anklicken': 'For single edges there is “Selective rounding” (key R): switch it on and click the edge',
    'Nicht möglich, ohne das Objekt zu beschädigen - es bleibt, wie es war': 'Not possible without damaging the object - it stays as it was',
})

# 0.185.3: Luecken in der englischen Oberflaeche (Seite „Unten“, Wand in der Vorschau, seltene Meldungen)
EN2.update({
    'Unten': 'Bottom', 'Wand %s mm': 'Wall %s mm', '%s Deckel': '%s lid', 'Ohne Boden': 'Without bottom', 'Boden': 'Floor',
    'Verdrehung (°)': 'Twist (°)', 'Breitenversatz (Y, mm)': 'Width offset (Y, mm)', 'Abstand (mm)': 'Spacing (mm)', 'Tiefe (mm)': 'Depth (mm)',
    '%d von %d Passstiften haben Platz.': '%d of %d dowel pins fit.',
    '„%s“ ist kein HoneyCAD-Profil.': '“%s” is not a HoneyCAD profile.',
    'Netz wird vorbereitet ...': 'Preparing the mesh ...',
    'Ventilkappe: %s': 'Valve cap: %s',
    # Eigenschaften, Abschnitt Oberflaeche, Menues
    'Drehung um X, Y, Z (°)': 'Rotation around X, Y, Z (°)', 'Aufgebracht': 'Mapping', 'Beides': 'Both', 'Nur Seiten': 'Sides only',
    'Rillen': 'Grooves', 'Noppen': 'Bumps', 'Zellen': 'Cells', 'Fachwerk': 'Timber frame', 'Dreiecke': 'Triangles', 'Geflecht': 'Weave',
    'Ringe': 'Rings', 'Schuppen': 'Scales', 'Bild (Datei)': 'Picture (file)', 'Risse (Kintsugi)': 'Cracks (kintsugi)', 'Keine (glatt)': 'None (smooth)',
    '90° um %s': '90° around %s', '-90° um %s': '-90° around %s', 'X  Mitte': 'X  Centre', 'Y  Mitte': 'Y  Centre', 'Z  Mitte': 'Z  Centre',
    'grob': 'coarse', 'mittel': 'medium', 'fein': 'fine',
    'Gerade Kanten': 'Straight edges', 'Gebogene Kanten': 'Curved edges', 'Breiter um\n(mm)': 'Wider by\n(mm)',
    # Verlauf
    'Langsam': 'Slow', 'Schnell': 'Fast', '   (jetzt)': '   (now)',
    # Aushoehlen, Deckel, Teilen
    'Frei': 'Custom', 'Laborflaschen (DIN 168-1)': 'Laboratory bottles (DIN 168-1)',
    '%s Gussform Passstift %d': '%s mold dowel pin %d', 'Dieser Stand hat keine Objekte': 'This state has no objects',
    '%s Verschluss-Clip %d': '%s latch clip %d', '%s Halteband': '%s tether', '%s Passstift %d': '%s dowel pin %d',
    'Innendurchmesser der Zähne': 'Inside diameter of the teeth', 'Lage der Schrift': 'Position of the text',
    # Zeichnung, Start, parametrischer Import
    'Welt-': 'World ', 'Grafik (GPU) starten ...': 'Starting graphics (GPU) ...', 'Parametrischer Import: %s': 'Parametric import: %s',
})
# 0.187.0 Steckverbinder (hc.snapcalc)
EN2.update({
    'rund %s N': 'about %s N',
    'Längerer Bolzen, breiterer Schlitz oder kleinerer Überstand helfen.':
        'A longer pin, a wider slot or a smaller overhang helps.',
    'Längerer oder dünnerer Arm oder kleinerer Überstand helfen.': 'A longer or thinner arm or a smaller overhang helps.',
    'Längere oder dünnere Arme oder eine kleinere Raste helfen.': 'Longer or thinner arms or a smaller catch help.',
    'Dünnere Lamellen oder weniger Übermaß helfen.': 'Thinner fins or less oversize help.',
    'Dünnere oder längere Flügel oder weniger Überstand helfen.': 'Thinner or longer wings or less overhang help.',
    'Tieferer Stecker, dünnerer Hebel oder kleinere Raste helfen.': 'A deeper plug, a thinner lever or a smaller catch helps.',
    'Größere Scheibe, dünnere Stege oder kleinerer Überstand helfen.': 'A larger disc, thinner bars or a smaller overhang help.',
    'Dehnung beim Einrasten': 'Strain when snapping in',
    ', Lösen rund %s N': ', release about %s N',
    'Kraft beim Einstecken': 'Insertion force',
    'Die Raste steht nicht weit genug über: Sie muss mindestens 0.1 mm größer sein als die Toleranz.':
        'The catch does not stick out far enough: it must be at least 0.1 mm larger than the tolerance.',
    'Steckteil': 'Plug',
    'Das ist ein Loch-Objekt: mit der Oberseite bündig an die Fläche deines Teils setzen und beides gruppieren. Die Toleranz ist schon drin.':
        'This is a hole object: place its top flush with the surface of your part and group both. The tolerance is already included.',
    'Der Schlitz ist zu schmal: Die Finger stoßen aneinander, bevor der Bolzen durchpasst.':
        'The slot is too narrow: the fingers touch each other before the pin fits through.',
    'Loch im Gegenstück': 'Hole in the counterpart',
    'Stehend gedruckt brechen die Finger leicht zwischen den Schichten ab. Besser liegend drucken.':
        'Printed upright, the fingers easily break off between the layers. Better print it lying down.',
    'Rastbolzen': 'Snap pin',
    'Hülse': 'Sleeve',
    'Öffnung im Gegenstück': 'Opening in the counterpart',
    'Federarm': 'Spring arm',
    'Haken liegt flach, ohne Stützen': 'hook lies flat, no supports',
    'Unter 0.8 mm druckt der Arm mit nur einer Linie und bricht leicht.':
        'Below 0.8 mm the arm prints with a single line and breaks easily.',
    'Doppelclip': 'Double clip',
    'Rasthaken': 'Snap hook',
    'Für dieses schmale Band sind die Arme zu lang oder die Raste ist zu groß. Beides kleiner machen oder ein breiteres Band wählen.':
        'For this narrow strap the arms are too long or the catch is too large. Make both smaller or choose a wider strap.',
    'Größe zusammengesteckt': 'Size when closed',
    'Schlitz für das Band': 'Slot for the strap',
    'Federarme': 'Spring arms',
    'Schnalle, Stecker': 'Buckle, plug',
    'Schnalle, Gegenstück': 'Buckle, socket',
    'Lamellen': 'Fins',
    'Länge ab der Kopfscheibe': 'Length from the head',
    'liegt auf der flachen Seite, ohne Stützen': 'lies on its flat side, no supports',
    'Unter 0.8 mm drucken die Lamellen mit nur einer Linie und brechen leicht.':
        'Below 0.8 mm the fins print with a single line and break easily.',
    'Zu wenige Lamellen für diesen Klemmbereich.': 'Too few fins for this thickness range.',
    'Tannenbaumclip': 'Fir tree clip',
    'Probeplatte': 'Test plate',
    'Der Überstand muss mindestens 0.2 mm größer sein als die doppelte Toleranz, sonst hält der Niet nicht.':
        'The overhang must be at least 0.2 mm larger than twice the tolerance, otherwise the rivet does not hold.',
    'Für dieses Loch ist kein Platz: dünnere Flügel, kleinerer Überstand oder ein größeres Loch.':
        'This hole leaves no room: use thinner wings, a smaller overhang or a larger hole.',
    'Die Flügel sind zu kurz für den Stift.': 'The wings are too short for the pin.',
    'Flügel': 'Wings',
    'Hülse und Stift liegen auf der flachen Seite, ohne Stützen': 'sleeve and pin lie on their flat side, no supports',
    'Die Löcher für die Kontakte liegen zu dicht: Lochdurchmesser kleiner oder Abstand und Höhe größer.':
        'The contact holes are too close together: make the holes smaller or the spacing and height larger.',
    'Der Hebel ist für diesen schmalen Stecker zu lang.': 'The lever is too long for this narrow plug.',
    'Schacht in der Buchse': 'Cavity in the socket',
    'Kontakte': 'Contacts',
    'Rasthebel': 'Latch lever',
    'Stecker liegt flach, Buchse steht mit der Öffnung nach oben, ohne Stützen':
        'plug lies flat, socket stands with its opening up, no supports',
    'Buchse': 'Socket',
    'Der Hals des Knopfs wird zu dünn: Knopf größer oder Überstand kleiner.':
        'The neck of the button gets too thin: make the button larger or the overhang smaller.',
    'Die Scheibe ist zu klein für diesen Knopf.': 'The disc is too small for this button.',
    'Höhe geschlossen': 'Height when closed',
    'Federstege': 'Spring bars',
    'beide Teile liegen flach, ohne Stützen': 'both parts lie flat, no supports',
    'Knopf': 'Button',
    'Scheibe mit Federn': 'Disc with springs',
    'Die Nocken stehen nicht weit genug über: mindestens 0.5 mm mehr als die Toleranz.':
        'The lugs do not stick out far enough: at least 0.5 mm more than the tolerance.',
    'So viele breite Nocken passen nicht auf den Umfang: weniger oder schmalere wählen.':
        'That many wide lugs do not fit around the circumference: choose fewer or narrower ones.',
    'Durchgang': 'Passage',
    'Drehen': 'Turning',
    'Tragende Fläche': 'Load-bearing area',
    'Eine kleinere Raste hilft.': 'A smaller catch helps.',
    'Stecker steht auf dem Rand, Gegenstück mit der Öffnung nach oben, ohne Stützen':
        'plug stands on its rim, counterpart with its opening up, no supports',
    'Der Keil ist begrenzt, sonst bliebe vorn nichts übrig.':
        'The taper is limited, otherwise nothing would be left at the front.',
    'Schieben': 'Sliding',
    'Eine kleinere Raste oder eine dünnere Decke hilft.': 'A smaller catch or a thinner cover helps.',
    '%s %% (Richtwert %s: %s %% für oft, %s %% für einmal)':
        '%s %% (guide value %s: %s %% for frequent use, %s %% for one-time use)',
    'Ø %s mm, rastet %s mm ein': 'Ø %s mm, engages %s mm',
    '%s mm breit, %s mm tief': '%s mm wide, %s mm deep',
    'Lösen': 'Release',
    'nur durch Zusammendrücken der Finger': 'only by squeezing the fingers together',
    'Bolzen liegt auf der abgeflachten Seite, ohne Stützen': 'pin lies on its flattened side, no supports',
    'Bolzen steht, die Schichten liegen quer zu den Fingern': 'pin stands upright, the layers run across the fingers',
    '%s mm dick am Fuß, %s mm am Ende, rastet %s mm ein': '%s mm thick at the root, %s mm at the end, engages %s mm',
    'nur durch Zurückdrücken der Haken': 'only by pushing the hooks back',
    'Die Raste ist auf %s mm begrenzt, mehr verdeckt die Seitenwand nicht.':
        'The catch is limited to %s mm, the side wall does not cover more.',
    '%s mm lang, %s mm dick am Fuß, rasten %s mm ein': '%s mm long, %s mm thick at the root, engage %s mm',
    'beide Hälften liegen flach, ohne Stützen (Decke überbrückt %s mm)':
        'both halves lie flat, no supports (the top bridges %s mm)',
    'Der Kopf ist auf %s mm vergrößert, sonst rutscht er durchs Loch.':
        'The head has been enlarged to %s mm, otherwise it slips through the hole.',
    'Ø %s mm, für %s bis %s mm Materialdicke': 'Ø %s mm, for %s to %s mm material thickness',
    '%d je Seite, alle %s mm eine Raststufe': '%d per side, one step every %s mm',
    'Ø %s mm, für %s mm Materialdicke': 'Ø %s mm, for %s mm material thickness',
    '%s mm dick, %s mm lang': '%s mm thick, %s mm long',
    'steht auf jeder Seite %s mm hinter dem Material über, der Stift sperrt die Flügel':
        'sticks out %s mm on each side behind the material, the pin locks the wings',
    'Der Stecker ist zu kurz für den Rasthebel: mindestens %s mm Stecktiefe.':
        'The plug is too short for the latch lever: at least %s mm insertion depth.',
    '%d Löcher Ø %s mm, Abstand %s mm': '%d holes Ø %s mm, spacing %s mm',
    '%s mm dick, rastet %s mm ein': '%s mm thick, engages %s mm',
    'Für Nählöcher ist neben den Stegen kein Platz: Scheibe größer machen.':
        'There is no room for sewing holes next to the bars: make the disc larger.',
    '%s mm lang, %s mm dick, geben %s mm nach': '%s mm long, %s mm thick, give way by %s mm',
    'Der Knopf schaut hinten %s mm heraus. Die Scheibe mit den Stegen dicker machen, dann verschwindet er.':
        'The button sticks out %s mm at the back. Make the disc with the bars thicker to hide it.',
    'Der Stecker ist zu kurz für diese Nocken: mindestens %s mm Stecktiefe.':
        'The plug is too short for these lugs: at least %s mm insertion depth.',
    'Der Drehwinkel ist auf %s° angepasst, damit Nocken und Raste Platz haben.':
        'The turning angle has been adjusted to %s° so that the lugs and the catch have room.',
    'keiner': 'none',
    '%s° bis zum Anschlag, %d Nocken': '%s° to the stop, %d lugs',
    '%s mm² je Nocke': '%s mm² per lug',
    'Der Abstand der Profile ist auf %s mm vergrößert.': 'The spacing of the profiles has been increased to %s mm.',
    'Dieses Profil ließ sich nicht aufbauen.': 'This profile could not be built.',
    '%s × %s mm, Nut %s mm breit': '%s × %s mm, groove %s mm wide',
    'beide Teile stehen auf der Stirnseite, ohne Stützen': 'both parts stand on their end face, no supports',
    'Zu stark gebogen, das bricht wahrscheinlich beim ersten Stecken.':
        'Bent too far, this will probably break the first time you plug it in.',
    'Aussparung': 'Cutout',
    'Der Schlitz ist auf %s mm Breite begrenzt, sonst bleibt von den Fingern nichts übrig.':
        'The slot width is limited to %s mm, otherwise nothing is left of the fingers.',
    'Der Schlitz ist auf %s mm begrenzt.': 'The slot is limited to %s mm.',
    'Der Abstand der Lamellen ist auf %s mm vergrößert, sonst wachsen sie zusammen.':
        'The fin spacing has been increased to %s mm, otherwise the fins would merge.',
    'Der Hals wird zu dünn: Profil breiter, flacher oder steiler machen.':
        'The neck gets too thin: make the profile wider, flatter or steeper.',
    '%s mm bis zum Anschlag': '%s mm to the stop',
    '%s mm, nach beiden Seiten offen': '%s mm, open at both ends',
    'vorn %s mm schmaler, lässt sich leicht ansetzen': '%s mm narrower at the front, easy to start',
    'Hält nur wenige Male Stecken aus.': 'Only survives being plugged in a few times.',
    'Steckschnalle': 'Side-release buckle',
    'Spreizniet': 'Push rivet',
    'Gehäusestecker': 'Connector housing',
    'Druckknopf': 'Snap button',
    'Bajonettverschluss': 'Bayonet lock',
    'Schiebeverbinder': 'Sliding joint',
    'Auseinander': 'Apart',
    'Beide Teile': 'Both parts',
    'Nur Stecker': 'Plug only',
    'Nur Gegenstück': 'Counterpart only',
    'Aussparung (Loch)': 'Cutout (hole)',
    'Nur der Clip': 'Clip only',
    'Mit Probeplatte': 'With test plate',
    'Loch geht durch': 'Hole goes through',
    'Im Teil versteckt': 'Hidden in the part',
    'Zwei Finger': 'Two fingers',
    'Vier Finger': 'Four fingers',
    'Einer federt': 'One flexes',
    'Beide federn': 'Both flex',
    'Mit Fußplatte': 'With base plate',
    'Nach beiden Seiten': 'To both sides',
    'Verstellbar': 'Adjustable',
    'Fest vernäht': 'Sewn on',
    'Schwalbenschwanz': 'Dovetail',
    'T-Profil': 'T-profile',
    'Puzzle (rund)': 'Puzzle (round)',
    'Ein geschlitzter Bolzen, der in einem runden Loch einrastet. Die Finger federn beim Einstecken zusammen und schnappen dahinter wieder auf.':
        'A slotted pin that snaps into a round hole. The fingers squeeze together when you push it in and spring open again behind it.',
    'So drucken, wie es liegt, ohne Stützen. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print it as it lies, no supports. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    '„Aussparung“ legt ein fertiges Loch für den Stecker ab. So baust du die Verbindung in eigene Teile ein.':
        '“Cutout” places a finished hole for the plug. That way you can build the connection into your own parts.',
    'Bolzen': 'Pin',
    'Länge im Gegenstück': 'Length inside the counterpart',
    'Breite des Schlitzes (0 = von selbst)': 'Slot width (0 = automatic)',
    'Tiefe des Schlitzes (0 = von selbst)': 'Slot depth (0 = automatic)',
    'Liegend drucken (Seite abgeflacht)': 'Print lying down (one side flattened)',
    'Überstand der Raste': 'Overhang of the catch',
    'Einführschräge': 'Lead-in angle',
    'Winkel der Raste': 'Angle of the catch',
    '45° lässt sich wieder herausziehen. Ab etwa 60° hält die Raste fest, bis du die Finger zusammendrückst.':
        '45° can be pulled out again. From about 60° the catch holds until you squeeze the fingers together.',
    'Fuß und Gegenstück': 'Base and counterpart',
    'Fußscheibe': 'Base disc',
    'Durchmesser der Scheibe': 'Disc diameter',
    'Dicke der Scheibe': 'Disc thickness',
    'Versteckt: Die Raste liegt unsichtbar im Gegenstück und lässt sich nur herausziehen, nicht zusammendrücken.':
        'Hidden: the catch sits invisibly inside the counterpart and can only be pulled out, not squeezed.',
    'Wand der Hülse': 'Sleeve wall',
    'Danach richtet sich, wie weit sich die Arme biegen dürfen. Unter der Vorschau steht, ob es hält.':
        'This decides how far the arms may bend. The text below the preview tells you whether it will hold.',
    'Federnde Haken, wie sie Gehäuse und Deckel zusammenhalten. Mit Fußplatte zum Anbauen an ein Teil oder als Doppelclip, der zwei Teile verbindet.':
        'Springy hooks like those that hold housings and lids together. With a base plate to add to a part, or as a double clip that joins two parts.',
    'Dicke am Fuß (0 = von selbst)': 'Thickness at the root (0 = automatic)',
    '0 = von selbst: so dick, wie es der Werkstoff verträgt und die Hand noch schafft.':
        '0 = automatic: as thick as the material can take and your hand can still manage.',
    '45° lässt sich wieder herausziehen. Ab etwa 60° hält der Haken fest, bis du ihn zurückdrückst.':
        '45° can be pulled out again. From about 60° the hook holds until you push it back.',
    'Dicke der Fußplatte': 'Base plate thickness',
    'Rand der Fußplatte': 'Base plate margin',
    'Wand des Gegenstücks': 'Counterpart wall',
    'Die Schnalle vom Rucksack: zusammenstecken, bis es klickt, und zum Öffnen beide Seiten drücken. Wähle einfach die Breite deines Gurtbands.':
        'The buckle from your backpack: push it together until it clicks, and squeeze both sides to open it. Simply choose the width of your strap.',
    'Beide Hälften flach drucken, ohne Stützen. Nicht für Klettern, Sicherung von Personen oder schwere Lasten. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print both halves flat, no supports. Not for climbing, securing people or heavy loads. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    'Gurtband': 'Strap',
    'Breite des Gurtbands': 'Strap width',
    'Üblich sind 15, 20, 25, 30, 38, 40 und 50 mm.': 'Common widths are 15, 20, 25, 30, 38, 40 and 50 mm.',
    'Dicke des Gurtbands': 'Strap thickness',
    'Gurt am Stecker': 'Strap on the plug',
    'Gurt am Gegenstück': 'Strap on the socket',
    'Schnalle': 'Buckle',
    'Dicke des Steckers': 'Plug thickness',
    'Dicke der Seitenwand': 'Side wall thickness',
    'Raste (Überstand)': 'Catch (overhang)',
    'Länge der Federarme (0 = von selbst)': 'Length of the spring arms (0 = automatic)',
    'Der Befestigungsclip aus der Autoverkleidung: Einfach ins Loch drücken, die schrägen Lamellen halten ihn darin fest. Passt für verschiedene Materialdicken.':
        'The fastener from car trim panels: just push it into the hole, the slanted fins hold it there. Fits a range of material thicknesses.',
    'Liegend drucken, ohne Stützen. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print it lying down, no supports. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    'Loch und Material': 'Hole and material',
    'Durchmesser des Lochs': 'Hole diameter',
    'Im Auto üblich sind 6 bis 10 mm. Am besten das Loch mit dem Messschieber messen.':
        '6 to 10 mm are common in cars. It is best to measure the hole with calipers.',
    'Dünnste Materialdicke': 'Smallest material thickness',
    'Größte Materialdicke': 'Largest material thickness',
    'Übermaß gegenüber dem Loch': 'Oversize relative to the hole',
    'Dicke der Lamellen': 'Fin thickness',
    'Winkel zur Achse': 'Angle to the axis',
    'Anzahl je Seite (0 = von selbst)': 'Number per side (0 = automatic)',
    'Abstand der Lamellen (0 = von selbst)': 'Fin spacing (0 = automatic)',
    'Links und rechts versetzt': 'Left and right staggered',
    'Kopfscheibe': 'Head disc',
    'Dicke des Kopfs': 'Head thickness',
    'Zweiteiliger Niet wie an Stoßstange und Radhaus: Hülse ins Loch stecken, Stift eindrücken. Der Stift sperrt die Flügel hinter dem Material. Mit herausgezogenem Stift geht er wieder ab.':
        'Two-part rivet like on bumpers and wheel arches: put the sleeve into the hole, push in the pin. The pin locks the wings behind the material. With the pin pulled out it comes off again.',
    'Hülse und Stift liegend drucken, ohne Stützen. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print sleeve and pin lying down, no supports. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    'Dicke aller Teile zusammen': 'Thickness of all parts together',
    'Alles messen, was zusammengehalten werden soll, zum Beispiel Verkleidung und Blech.':
        'Measure everything that is to be held together, for example trim panel and sheet metal.',
    'Überstand hinter dem Material': 'Overhang behind the material',
    'Dicke der Flügel (0 = von selbst)': 'Wing thickness (0 = automatic)',
    'Länge der Flügel (0 = von selbst)': 'Wing length (0 = automatic)',
    'Gehäuse für einen Kabelstecker mit Rasthebel, wie am Kabelbaum im Auto. Er passt nur in einer Richtung hinein und geht erst wieder ab, wenn du den Hebel drückst.':
        'Housing for a cable connector with a latch lever, like on a car wiring harness. It only fits one way round and only comes off when you press the lever.',
    'Stecker liegend, Buchse mit der Öffnung nach oben drucken, ohne Stützen. Nur für kleine Spannungen (bis 24 V), nie für Netzstrom. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print the plug lying down and the socket with its opening up, no supports. Only for low voltages (up to 24 V), never for mains power. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    'Kontakte je Reihe': 'Contacts per row',
    'Abstand': 'Spacing',
    'Gedruckt wird nur das Gehäuse. Die Metallkontakte steckst oder klebst du ein.':
        'Only the housing is printed. You push or glue in the metal contacts.',
    'Höhe des Steckers': 'Plug height',
    'Stecktiefe': 'Insertion depth',
    'Griff hinter der Buchse': 'Grip behind the socket',
    'Wand der Buchse': 'Socket wall',
    'Dicke des Hebels (0 = von selbst)': 'Lever thickness (0 = automatic)',
    'Druckknopf zum Annähen für Taschen, Hüllen und Kostüme. Zwei Stege in der Scheibe halten den Knopf fest.':
        'Sew-on snap button for bags, covers and costumes. Two bars in the disc hold the button.',
    'Beide Scheiben flach drucken, ohne Stützen. Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.':
        'Print both discs flat, no supports. The springy parts lie within the layers and do not break off so easily. PETG, ABS or nylon last longer than PLA. Print a test piece first, every printer is a little different.',
    'Durchmesser der Scheiben': 'Disc diameter',
    'Durchmesser des Knopfs': 'Button diameter',
    'Dicke der Knopfscheibe': 'Thickness of the button disc',
    'Dicke der Scheibe mit Federn': 'Thickness of the disc with springs',
    'Dicke der Stege (0 = von selbst)': 'Bar thickness (0 = automatic)',
    'Höhe der Federstege': 'Spring bar height',
    'Nählöcher': 'Sewing holes',
    'Durchmesser der Nählöcher': 'Sewing hole diameter',
    'Einstecken, drehen, fest: wie beim Objektiv einer Kamera. Als Deckel, Rohrkupplung oder Halter, der sich ohne Schrauben lösen lässt.':
        'Insert, turn, done: like a camera lens. Use it as a lid, a pipe coupling or a mount that comes off without screws.',
    'So drucken, wie es steht, ohne Stützen. PLA geht hier gut, weil kaum etwas federt.':
        'Print it as it stands, no supports. PLA works well here because hardly anything flexes.',
    'Außendurchmesser des Steckers': 'Outside diameter of the plug',
    'Dicke von Rand und Boden': 'Thickness of rim and floor',
    'Stecker offen (Rohr)': 'Plug open (pipe)',
    'Gegenstück offen (Rohr)': 'Counterpart open (pipe)',
    'Überstand': 'Overhang',
    'Drehwinkel': 'Turning angle',
    'Raste am Ende (0 = keine)': 'Catch at the end (0 = none)',
    'Beim Einrasten gibt der Ring ein wenig nach. Unter der Vorschau steht, ob es hält.':
        'The ring gives way a little when it snaps in. The text below the preview tells you whether it will hold.',
    'Zwei Teile, die ineinandergeschoben werden: Schwalbenschwanz, T-Profil oder rund wie ein Puzzleteil. Gut für Schienen, Halter und große Teile, die nicht auf die Druckplatte passen.':
        'Two parts that slide into each other: dovetail, T-profile or round like a puzzle piece. Good for rails, mounts and large parts that do not fit on the print bed.',
    'So drucken, wie es liegt, ohne Stützen. PLA geht hier gut, weil kaum etwas federt.':
        'Print it as it lies, no supports. PLA works well here because hardly anything flexes.',
    'Winkel der Flanken': 'Flank angle',
    'Anzahl nebeneinander': 'Number side by side',
    'Abstand (0 = so eng wie möglich)': 'Spacing (0 = as close as possible)',
    'Anschlag am Ende': 'Stop at the end',
    'Dicke des Anschlags': 'Stop thickness',
    'Keil (läuft leichter ein)': 'Taper (slides in more easily)',
    'Raste (0 = keine)': 'Catch (0 = none)',
    'Grundkörper': 'Base body',
    'Dicke an der Feder': 'Thickness at the tongue',
    'Dicke über der Nut': 'Thickness above the groove',
    'Rand an den Seiten': 'Margin at the sides',
    'Zählt nur für die Raste. Ohne Raste ist jeder Werkstoff recht.':
        'Only matters for the catch. Without a catch any material will do.',
    'So viel Luft bleibt rundum zwischen Stecker und Gegenstück. 0.15 mm passt für gut eingestellte Drucker. Klemmt es, nimm 0.2 bis 0.3 mm. Wackelt es, nimm weniger.':
        'This much clearance remains all around between plug and counterpart. 0.15 mm suits well-tuned printers. If it jams, use 0.2 to 0.3 mm. If it wobbles, use less.',
    'Steckverbinder': 'Connectors',
    'Puzzle-Verbinder': 'Puzzle connector',
    'Teil mit Feder': 'Part with tongue',
    'Teil mit Nut': 'Part with groove',
    'Dicke von Boden und Deckel': 'Thickness of floor and top',
})
# ... Nachtrag
EN2.update({
    'So weite Decken hängen beim Drucken durch: schmaler machen oder „Loch geht durch“ wählen.':
        'Ceilings this wide sag when printed: make it narrower or choose “Hole goes through”.',
    'Die Vorderseite der Nut muss am Rand deines Teils liegen, sonst lässt sich nichts einschieben.':
        'The front of the groove must lie at the edge of your part, otherwise nothing can slide in.',
    'Nur %d Nählöcher haben Platz: Scheibe größer oder Löcher kleiner machen.': 'Only %d sewing holes fit: make the disc larger or the holes smaller.',
    'mit der Öffnung nach unten drucken, die Decke überbrückt %s mm': 'print with the opening down, the ceiling bridges %s mm',
})
for _e in ('Kanten gefast (%s mm)|edges chamfered (%s mm)', 'Toleranz %s mm|tolerance %s mm', 'Toleranz entfernt|tolerance removed'):
    _d, _n = _e.split('|')
    EN2['%s ' + _d] = '%s ' + _n
    EN2['%d Objekte ' + _d.split(' (')[0]] = '%d objects ' + _n.split(' (')[0]

# 0.187.1 Steckverbinder: Luft und Kraefte
EN2.update({
    '%s mm rundum, davon %s mm, weil stehend gedruckte Teile etwas dicker werden':
        '%s mm all around, %s mm of it because parts printed upright come out slightly thicker',
    'Für eine federnde Raste ist hier kein Platz, sie ist auf %s mm begrenzt.':
        'There is no room for a springy detent here, it is limited to %s mm.',
    'Kraft beim Drehen': 'Force when turning',
    'Kraft beim Lösen': 'Force to release',
    'Luft': 'Clearance',
    'Lässt sich nur schwer drehen.': 'Hard to turn.',
    'Stecker Ø %s mm, Bohrung Ø %s mm': 'Plug Ø %s mm, bore Ø %s mm',
    'rund %s N am Rand': 'about %s N at the rim',
})

# 0.188.0 Flache Gussform (Hochrelief), feinere KI-Tiefe
EN2.update({
    'Vorn': 'Front',
    'Gießwanne': 'Casting tray',
    'Nur die Figuren': 'Figures only',
    'Wie im Entwurf': 'As in the design',
    'Alle gleich groß': 'All the same size',
    'Folgt den Figuren': 'Follows the figures',
    'Einstecken': 'Plug in',
    'Was ist ein Hochrelief?': 'What is a high relief?',
    'Drucken': 'Printing',
    '• Die Figur steht mit ihrer echten Tiefe heraus und ist nur hinten flach. Ein Flachrelief aus einem Bild ist dagegen stark zusammengedrückt.\n• Teile, die weit hinten liegen (Schweif, Flügel), holt das Programm nach vorn, damit sie dick genug werden.\n• Die Feinheiten kommen direkt aus deiner 3D-Figur. Je feiner die Figur modelliert ist, desto feiner wird der Guss.':
        '• The figure stands out with its real depth and is only flat at the back. A low relief made from a picture is strongly compressed instead.\n• Parts far at the back (tail, wings) are brought forward so that they become thick enough.\n• The fine details come straight from your 3D figure. The finer the figure is modelled, the finer the cast.',
    '• Liegend, wie es im Entwurf liegt, mit 0.08 bis 0.12 mm Schichthöhe. Stützen sind mit „Überhänge auffüllen“ nicht nötig.\n• Eine feinere Düse (0.2 mm) bringt bei kleinen Figuren sichtbar mehr als eine dünnere Schicht.\n• PLA und PETG gehen beide.':
        '• Lying flat as placed in the design, with a layer height of 0.08 to 0.12 mm. With “Fill overhangs” no supports are needed.\n• For small figures a finer nozzle (0.2 mm) visibly helps more than a thinner layer.\n• PLA and PETG both work.',
    'Figuren einstecken': 'Plugging in the figures',
    '• Die Figuren druckst du fein, die Wanne schnell und grob. Hinten in jeder Figur ist eine quadratische Tasche, am Boden der Wanne der passende Zapfen.\n• Eine Ecke ist abgeschrägt: So passt jede Figur nur richtig herum.\n• Klebe die Figuren beim Einstecken fest, zum Beispiel mit Heißkleber, und der Rand soll dicht aufliegen. Sonst läuft Silikon darunter.':
        '• Print the figures finely and the tray quickly and coarsely. The back of every figure has a square pocket, the floor of the tray has the matching peg.\n• One corner is cut off, so each figure only fits the right way round.\n• Glue the figures while plugging them in, for example with hot glue, and make sure the edge sits tight. Otherwise silicone runs underneath.',
    'Silikon gießen': 'Pouring the silicone',
    '• Wanne waagerecht stellen. Silikon in dünnem Strahl in eine Ecke laufen lassen, bis es von selbst über die Figuren fließt.\n• Bis zur Stufe innen auffüllen und aushärten lassen, dann am Rand lösen und herausziehen.\n• Silikon nicht auf Teile aus dem Resin-Drucker gießen, dort härtet es oft nicht aus.':
        '• Place the tray level. Let the silicone run into one corner in a thin stream until it flows over the figures by itself.\n• Fill up to the step inside and let it cure, then loosen it at the rim and pull it out.\n• Do not pour silicone onto resin-printed parts, it often does not cure there.',
    'In die Silikonform gießen': 'Casting into the silicone mold',
    '• Gips, Wachs, Seife, Beton oder Gießharz. Erst eine dünne Schicht einpinseln, dann auffüllen: So bleiben keine Blasen an den Feinheiten.\n• Für Schokolade und andere Lebensmittel nur Silikon nehmen, das dafür zugelassen ist.':
        '• Plaster, wax, soap, concrete or casting resin. Brush in a thin layer first, then fill up: that keeps bubbles away from the details.\n• For chocolate and other food only use silicone that is approved for it.',
    'Von der Figur bleibt mit diesen Einstellungen nichts übrig.': 'Nothing is left of the figure with these settings.',
    'Es ist keine Figur gewählt.': 'No figure is selected.',
    'Wanne': 'Tray',
    'Blick': 'View',
    'Die Figur ist mit %s mm zu klein. Stelle „Alle gleich groß“ ein und wähle die Größe.':
        'At %s mm the figure is too small. Choose “All the same size” and set the size.',
    'Die Figur ist mit %s mm zu groß. Stelle „Alle gleich groß“ ein und wähle die Größe.':
        'At %s mm the figure is too large. Choose “All the same size” and set the size.',
    '%d Figuren sind zu schmal für einen Steckzapfen, sie werden nur aufgeklebt.':
        '%d figures are too narrow for a peg, they are only glued on.',
    '%s ml für alle Figuren': '%s ml for all figures',
    'Aus einem Stück': 'One piece',
    'Mit %s × %s mm passt das nicht auf die Druckplatte (%s × %s mm). Kleinere Figuren oder weniger davon wählen.':
        'At %s × %s mm this does not fit on the print bed (%s × %s mm). Choose smaller figures or fewer of them.',
    '%s × %s mm, %s mm hoch, %s ml': '%s × %s mm, %s mm high, %s ml',
    '„%s“ zerfällt in %d Stücke. Mehr „Dahinter Liegendes nach vorn holen“ oder ein anderer Schnitt verbindet sie.':
        '“%s” falls into %d pieces. More “Bring parts behind forward” or a different cut joins them.',
    '%d g außen, %d ml innen': '%d g outside, %d ml inside',
    'In der Wanne': 'In the tray',
    'Rückseite': 'Back side',
    'Was entstehen soll': 'What to make',
    'Eine Wanne für Silikon, darin eine oder mehrere Figuren. Das fertige Silikonstück ist dann die Form für Gips, Wachs oder Schokolade.':
        'A tray for silicone with one or more figures in it. The finished piece of silicone is then the mold for plaster, wax or chocolate.',
    'Nur die Figuren mit flacher Rückseite, zum Beispiel als Wandbild oder für einen Magneten.':
        'Only the figures with a flat back, for example as wall art or for a magnet.',
    'Schauseite': 'Side to show',
    'Diese Seite der Figur zeigt später nach oben, die Seite dahinter wird flach. „Aktuellen Blick übernehmen“ zeigt sie so, wie du sie gerade im Entwurf siehst.':
        'This side of the figure will face up, the side behind it becomes flat. “Use current view” shows it the way you see it in the design right now.',
    'Im Bild drehen': 'Turn in the picture',
    'Längste Seite jeder Figur': 'Longest side of each figure',
    'Tiefe der Vorderseite höchstens (von der Größe)': 'Depth of the front at most (of the size)',
    'Weniger Tiefe spart Silikon. Die Figur wird dann gleichmäßig flacher, ihre Feinheiten bleiben.':
        'Less depth saves silicone. The figure then becomes evenly flatter, its fine details stay.',
    'Automatisch an der breitesten Stelle': 'Automatically at the widest point',
    'So viel bleibt von vorn gesehen': 'This much stays, seen from the front',
    'Dahinter Liegendes nach vorn holen (von der Größe)': 'Bring parts behind forward (of the size)',
    'Schweif, Flügel oder Füße hinter dem Schnitt rücken nach vorn und bekommen so viel Platz. Mehr macht sie dicker, 0 schneidet sie weg.':
        'Tail, wings or feet behind the cut move forward and get this much room. More makes them thicker, 0 cuts them off.',
    'Mindestdicke überall': 'Minimum thickness everywhere',
    'Überhänge auffüllen (druckt ohne Stützen)': 'Fill overhangs (prints without supports)',
    'Ohne Auffüllen bleiben echte Hinterschneidungen. Der Druck braucht dann Stützen, und das Silikon sitzt fester.':
        'Without filling, real undercuts remain. The print then needs supports and the silicone grips more tightly.',
    'Jede Figur so oft': 'Copies of each figure',
    'Abstand der Figuren (Silikon dazwischen)': 'Distance between figures (silicone in between)',
    'Jede Figur hat hinten eine quadratische Tasche, in der Wanne steht der passende Zapfen. Figuren einstecken und festkleben, dann läuft kein Silikon darunter.':
        'Every figure has a square pocket at the back, the tray has the matching peg. Plug the figures in and glue them, then no silicone runs underneath.',
    'Figuren und Wanne werden zusammen gedruckt. Nichts muss geklebt werden, dafür druckt auch die Wanne so fein wie die Figuren.':
        'Figures and tray are printed together. Nothing has to be glued, but the tray is then printed as finely as the figures.',
    'Toleranz am Zapfen': 'Tolerance at the peg',
    'Silikon über der höchsten Stelle': 'Silicone above the highest point',
    'Wand der Wanne': 'Tray wall',
    'Boden der Wanne': 'Tray floor',
    'Griff an der Seite': 'Handle at the side',
    'Füllmenge aufdrucken': 'Print the fill amount',
    'Aktuellen Blick übernehmen': 'Use current view',
    'Flache Gussform': 'Flat mold',
    'Flache Gussform – so klappt es': 'Flat mold – how to do it',
    'Flache Gussform (Hochrelief)': 'Flat mold (high relief)',
    'Figuren mit flacher Rückseite in einer Wanne für Silikon': 'Figures with a flat back in a tray for silicone',
    'Flache Gussform: zuerst eine oder mehrere 3D-Figuren wählen': 'Flat mold: first select one or more 3D figures',
    'Flache Gussform: höchstens 24 Figuren auf einmal': 'Flat mold: at most 24 figures at once',
    'Die Figur wird an der breitesten Stelle geteilt: Vorn bleibt ihre echte Tiefe mit allen Feinheiten, hinten wird sie flach. So ein Bild heißt Hochrelief.':
        'The figure is cut at its widest point: the front keeps its real depth with all details, the back becomes flat. This kind of image is called a high relief.',
    'Flache Gussform: %d Teile liegen druckfertig rechts neben den Figuren':
        'Flat mold: %d parts lie ready to print to the right of the figures',
    'Flache Gussform: die Figuren dieser Form gibt es nicht mehr - wähle Figuren für eine neue Form':
        'Flat mold: the figures of this mold no longer exist - select figures for a new mold',
    'Flache Gussform entsteht …': 'Making the flat mold …',
    '%s Hochrelief': '%s high relief',
    '„%s“ ist nicht geschlossen. Schließe oder repariere die Figur zuerst.':
        '“%s” is not closed. Close or repair the figure first.',
    'Gussform: erst ein Objekt wählen - positiv: geteilter Block mit Rand, Steckern und Gießlöchern zum Ausgießen; negativ: Silikonhaut um eine Figur mit zwei Formhälften, Grundplatte, Klemmen und Klammern (Fenster mit Vorschau und X-Ray); flach: eine oder mehrere Figuren mit flacher Rückseite in einer Wanne für Silikon; Relief aus Bild: Gussform für ein Wandbild, dafür muss nichts gewählt sein':
        'Mold: select an object first - positive: split block with rim, pins and pouring holes for casting; negative: silicone skin around a figure with two mold halves, base plate, clamps and clips (window with preview and X-ray); flat: one or more figures with a flat back in a tray for silicone; relief from picture: mold for wall art, nothing has to be selected for it',
    'Die KI sieht genauer hin (mehr echte Einzelheiten)': 'The AI looks more closely (more real details)',
    'Die KI schätzt die Tiefe dann zusätzlich in vergrößerten Ausschnitten. Gesicht, Haare und Falten werden echte Formen. Das dauert einmal je neuem Bild etwa 5 bis 20 Sekunden.':
        'The AI then also estimates the depth in enlarged sections. Face, hair and folds become real shapes. This takes about 5 to 20 seconds once per new picture.',
    'Details an die Breite anpassen': 'Match details to the width',
    'Feine Formen herausheben': 'Emphasize fine shapes',
    'Einzelheiten wachsen nicht mit der Breite mit. Zu %s mm Breite passen rund %s mm feine Formen und Details.':
        'Details do not grow with the width. A width of %s mm suits about %s mm of fine shapes and details.',
    # 0.191.0: große Gruppen rechnet ein Hilfsprozess (hc/vorab.py)
    'Das Projekt wird zum ersten Mal vorbereitet ...': 'Preparing this project for the first time ...',
    'Teile werden verschnitten ...': 'Joining the parts ...',
    'Öffnen abgebrochen': 'Opening cancelled',
    'Gruppieren abgebrochen - alles wie vorher': 'Grouping cancelled - everything as before',
    'Schreiben abgebrochen (%s). Der neue Stand liegt vollständig in %s': 'Writing was interrupted (%s). The complete new version is in %s',
    # 0.193.0: Generatoren aus Add-ons, benoetigte Add-ons
    'Braucht: %s (geht von selbst mit an)': 'Needs: %s (switched on along with it)', 'dazu: %s': 'also: %s',
    'braucht das Add-on „%s“, und das ließ sich nicht einschalten': 'needs the add-on “%s”, which could not be switched on',
    'braucht das Add-on „%s“, und das fehlt im Ordner „AddOn“': 'needs the add-on “%s”, which is missing from the folder “AddOn”',
    'Dieses Teil stammt aus dem Add-on „%s“. Das fehlt im Ordner „AddOn“. Das Teil bleibt, wie es ist, nur seine Einstellungen lassen sich ohne das Add-on nicht ändern.':
        'This part comes from the add-on “%s”, which is missing from the folder “AddOn”. The part stays as it is, only its settings cannot be changed without the add-on.',
    'Dieses Teil stammt aus dem Add-on „%s“, und das ist gerade aus.': 'This part comes from the add-on “%s”, which is switched off at the moment.',
    'Jetzt einschalten und das Teil öffnen?': 'Switch it on now and open the part?', 'Beispielbild': 'Sample picture', 'Ausschnitt %d × %d Punkte': 'Crop %d × %d pixels',
    'Wirkt auf das Leuchtbild: Helles lässt später Licht durch, Dunkles bleibt dunkel.': 'Affects the glowing picture: bright areas will let light through, dark ones stay dark.',
})
