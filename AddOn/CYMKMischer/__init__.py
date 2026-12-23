# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - HoneyCAD-Add-on (experimentell). Seit 0.5.0: fuenfte Rolle und Modelle mit Textur (modelmix.py, modeldialog.py).

Mischt die Farben eines flachen mehrfarbigen Objekts (z. B. einer Gruppe aus dem SVG Generator) aus vier Filamenten: Cyan,
Magenta, Gelb und Weiss (oder Schwarz) - jeder Farbbereich bekommt einen eigenen Stapel duenner Schichten, von oben gesehen
mischen sie sich (subtraktiv, wie beim Malen mit Lasurfarben). Fuer Drucker mit 4 AMS-Plaetzen (z. B. Bambu Lab P1S).

Menueleiste oben: "CYMK Mischer ▾" (api.add_bar_button). Rechenteil: mixer.py, Fenster: dialog.py, Druckplan-PDF: pdfplan.py.
Recherche und Verfahren: Claude-Context/WISSEN/CYMK_Mischer.md.
"""

TEXTS = {
    # Menue und Hinweise
    'CYMK Mischer': 'CYMK Mixer',
    'CYMK Mischer (Add-on, experimentell): Farben aus Cyan, Magenta, Gelb und Weiß oder Schwarz mischen':
        'CYMK Mixer (add-on, experimental): mix colours from cyan, magenta, yellow and white or black',
    'Ausgewähltes Objekt mischen (SVG flach) …': 'Mix the selected object (flat SVG) …',
    'Ausgewähltes Objekt mischen (Modell) …': 'Mix the selected object (model) …',
    'Über den CYMK Mischer …': 'About the CYMK Mixer …',
    'Bitte zuerst ein farbiges Objekt auswählen, z. B. eine Gruppe aus dem SVG Generator.':
        'Please select a coloured object first, e.g. a group from the SVG Generator.',
    'ABOUT': None,       # Platzhalter (unten gefuellt)
    # Fenster
    'CYMK Mischer (experimentell)': 'CYMK Mixer (experimental)',
    'Vorlage': 'Template',
    'Druckbild': 'Print',
    'Schicht': 'Layer',
    'Farben des Objekts. Mausrad: zoomen, rechte Taste: verschieben.':
        'Colours of the object. Mouse wheel: zoom, right button: pan.',
    'So soll der Druck von oben aussehen (Vorhersage). Mausrad: zoomen, rechte Taste: verschieben.':
        'How the print should look from above (prediction). Mouse wheel: zoom, right button: pan.',
    'Welches Filament in der gewählten Druckschicht wo liegt. Schicht mit dem Zahlenfeld wählen.':
        'Which filament lies where in the chosen print layer. Choose the layer with the number field.',
    'Linke Taste: drehen, Mausrad: zoomen. Oberseiten in der vorhergesagten Farbe, Seiten in Filamentfarbe.':
        'Left button: rotate, mouse wheel: zoom. Tops in the predicted colour, sides in filament colour.',
    'Bereite vor …': 'Preparing …',
    'Drucker': 'Printer',
    'Düse (mm)': 'Nozzle (mm)',
    'Schichthöhe (mm)': 'Layer height (mm)',
    'Erste Schicht (mm)': 'First layer (mm)',
    'Filament': 'Filament',
    'Hersteller / Material': 'Brand / material',
    '4. Filament': '4th filament',
    'Cyan': 'Cyan',
    'Magenta': 'Magenta',
    'Gelb': 'Yellow',
    'Weiß': 'White',
    'Schwarz': 'Black',
    'AMS-Reihenfolge (wie im Drucker eingelegt)': 'AMS order (as loaded in the printer)',
    'Farbe aus dem Sortiment des Herstellers wählen – Farbe und TD stellen sich passend ein. TD = Lichtdurchlass: '
    'größer = durchscheinender.':
        'Pick the colour from the maker\'s range – colour and TD are set to match. TD = transmission distance: '
        'larger = more translucent.',
    'Mischung': 'Mixing',
    'Rechne …': 'Calculating …',
    'Farbschichten': 'Colour layers',
    'Wechsel sparen': 'Fewer changes',
    '0 = Farbe so genau wie möglich, 10 = möglichst wenige Filamentwechsel':
        '0 = colours as exact as possible, 10 = as few filament changes as possible',
    'Oberseite eben (weniger Wechsel, Höhen gehen verloren)': 'Flat top (fewer changes, heights are lost)',
    'Unterlage mind. (mm)': 'Base at least (mm)',
    'Ergebnis': 'Result',
    'Farben: Vorlage → Druck (Stapel von oben)': 'Colours: template → print (stack from the top)',
    'Standard': 'Default',
    'Ins Projekt übernehmen': 'Add to project',
    'PDF speichern …': 'Save PDF …',
    'Abbrechen': 'Cancel',
    'Linie %s mm (%s)': 'line %s mm (%s)',
    'Bambu Studio': 'Bambu Studio',
    'Faustregel': 'rule of thumb',
    '%s–%s, Vorschlag %s': '%s–%s, suggested %s',
    'Platz %d': 'Slot %d',
    'TD bitte zwischen 0,05 und 100 eingeben.': 'Please enter a TD between 0.05 and 100.',
    'Das Objekt lässt sich nicht verwenden: %s': 'This object cannot be used: %s',
    'Objekt': 'Object',
    '%d Farbbereiche · %s × %s × %s mm': '%d colour areas · %s × %s × %s mm',
    'Bitte gültige Werte eingeben.': 'Please enter valid values.',
    'Berechnung fehlgeschlagen: %s': 'Calculation failed: %s',
    'Berechnung fehlgeschlagen:\n%s': 'Calculation failed:\n%s',
    '= %s mm': '= %s mm',
    'Filamentwechsel (Schätzung): %d – vorher %d mit %d Filamenten':
        'Filament changes (estimate): %d – before %d with %d filaments',
    'Spülabfall etwa %s–%s g': 'Purge waste about %s–%s g',
    'Höhe %s mm · %d Schichten · Farbe ab Schicht %d': 'Height %s mm · %d layers · colour from layer %d',
    'Farbabweichung dE: im Mittel %s, höchstens %s': 'Colour difference dE: mean %s, at most %s',
    '%s–%s mm: %s': '%s–%s mm: %s',
    'Druckplan als PDF speichern': 'Save print plan as PDF',
    'PDF-Dokument': 'PDF document',
    'PDF konnte nicht gespeichert werden:\n%s': 'The PDF could not be saved:\n%s',
    'Gespeichert: %s (%d Seiten)': 'Saved: %s (%d pages)',
    'Es bleibt kein Körper übrig.': 'No body is left.',
    'CYMK': 'CYMK',
    'CYMK Mischer: %d Filamentwechsel (Schätzung) – Export: Datei > Export als 3MF':
        'CYMK Mixer: %d filament changes (estimate) – export: File > Export as 3MF',
    # Rechenteil
    'Nichts Sichtbares ausgewählt.': 'Nothing visible is selected.',
    'Ohne schwarzes Filament wird Schwarz nur als dunkles Grau gemischt (etwa L* 30): %s':
        'Without black filament, black is only mixed as a dark grey (about L* 30): %s',
    'Ohne weißes Filament sind Weiß und helle Farben nicht erreichbar: %s':
        'Without white filament, white and light colours cannot be reached: %s',
    'Schwer erreichbar (Abweichung über 15): %s': 'Hard to reach (difference above 15): %s',
    'Für die Farbschichten wurde das Objekt um %s mm erhöht.': 'The object was raised by %s mm for the colour layers.',
    'Geschätzte Werte (bitte prüfen): %s': 'Estimated values (please check): %s',
    'Verschiedene Materialien (%s): PLA und PETG haften schlecht aneinander – möglichst ein Material.':
        'Different materials (%s): PLA and PETG bond poorly – use one material if possible.',
    'Sehr durchscheinend (TD über 12), Farben mit viel davon werden blass: %s':
        'Very translucent (TD above 12), colours with a lot of it come out pale: %s',
    'gemischt – siehe rechts': 'mixed – see right',
    # Druckplan (PDF)
    'CYMK Mischer – Druckplan': 'CYMK Mixer – print plan',
    'experimentell': 'experimental',
    'Vorlage (Farben des Objekts)': 'Template (colours of the object)',
    'Vorhersage (so soll es gedruckt aussehen)': 'Prediction (how the print should look)',
    'Drucker und Einstellungen': 'Printer and settings',
    'Düse': 'Nozzle',
    'Schichthöhe': 'Layer height',
    'Erste Schicht': 'First layer',
    'Farbschichten je Bereich': 'Colour layers per area',
    'Unterlage': 'Base',
    'Oberseite': 'Top',
    'eben': 'flat',
    'Höhen wie das Objekt': 'heights as in the object',
    'Gesamthöhe': 'Total height',
    'Schichten': 'layers',
    'Erhöht um': 'Raised by',
    'AMS-Belegung': 'AMS slots',
    'Steckplatz = Filament-Nr. in Bambu Studio': 'slot = filament no. in Bambu Studio',
    'Schätzwert': 'estimate',
    'Filamentwechsel (Schätzung): %d': 'Filament changes (estimate): %d',
    'vorher mit einem Filament je Farbe: %d Wechsel, %d Filamente (bei Standard-Schichthöhe)':
        'before, with one filament per colour: %d changes, %d filaments (at standard layer height)',
    'Spülabfall etwa %s–%s g  ·  mittlere Farbabweichung dE %s (größte %s)':
        'Purge waste about %s–%s g  ·  mean colour difference dE %s (largest %s)',
    'So druckst du es mit Bambu Studio': 'How to print it with Bambu Studio',
    '1. AMS bestücken wie oben (Steckplatz 1–%d). In Bambu Studio „Filamentliste vom AMS synchronisieren“ wählen und '
    '„Überschreiben“ – dann ist Filament 1–%d genau Steckplatz 1–%d.':
        '1. Load the AMS as above (slot 1–%d). In Bambu Studio choose “Synchronize filament list from AMS” and “Overwrite” – '
        'then filament 1–%d is exactly slot 1–%d.',
    '2. In HoneyCAD das Ergebnis auswählen, „Datei > Export als 3MF“, in Bambu Studio importieren. Die Teile tragen schon '
    'die Filamentnummer ihres Steckplatzes.':
        '2. Select the result in HoneyCAD, “File > Export as 3MF”, import it into Bambu Studio. The parts already carry the '
        'filament number of their slot.',
    '3. Schichthöhe %s mm und erste Schicht %s mm einstellen – genau diese Werte, sonst verrutschen die Farbschichten. '
    'Keine variable Schichthöhe.':
        '3. Set layer height %s mm and first layer %s mm – exactly these values, otherwise the colour layers shift. No '
        'variable layer height.',
    '4. Fülldichte 100 % einstellen – sonst liegt unter den Farbschichten Gitter statt massivem Weiß. '
    'Am Objekt nichts bemalen: „Obere/Untere Farbschichten“ färben bemalte Flächen bis zu 9 Schichten tief durch.':
        '4. Set infill density to 100 % – otherwise a grid instead of solid white lies under the colour layers. '
        'Do not paint the object: “Top/Bottom paint penetration layers” colour painted areas up to 9 layers deep.',
    '5. Nach dem Slicen in der Vorschau „Filament“ die Stapel prüfen; die Zahl der Wechsel steht in der Übersicht.':
        '5. After slicing, check the stacks in the “Filament” preview; the number of changes is shown in the summary.',
    'Hinweise': 'Notes',
    'Seite %d': 'Page %d',
    'Farben und Schichtstapel': 'Colours and layer stacks',
    'Je Bereich: Farbe der Vorlage, vorhergesagte Druckfarbe, Abweichung dE (CIEDE2000; unter 3 kaum sichtbar, über 10 '
    'deutlich) und der Stapel der Farbschichten von oben nach unten (darunter %s).':
        'Per area: colour of the template, predicted print colour, difference dE (CIEDE2000; below 3 hardly visible, above 10 '
        'clearly) and the stack of colour layers from top to bottom (below it %s).',
    'Nr.': 'No.',
    'Bereich': 'Area',
    'Druck': 'Print',
    'Stapel (oben > unten)': 'Stack (top > bottom)',
    'Oberkante': 'Top',
    'Wechselplan je Druckschicht': 'Change plan per print layer',
    'Schicht 1–%d: nur %s (Unterlage). Ab Schicht %d: welches Filament wo liegt (Bild von oben) und in welcher Reihenfolge '
    'gedruckt wird; der Drucker wechselt selbst (AMS).':
        'Layer 1–%d: only %s (base). From layer %d: which filament lies where (view from above) and in which order it is '
        'printed; the printer changes by itself (AMS).',
    'Ebenfalls nur %s: Schicht %s.': 'Also only %s: layer %s.',
    'Schicht %d': 'Layer %d',
    '%d Wechsel': '%d changes',
    # 0.5.0: fuenfte Rolle, Modelle
    '5. Rolle hinzufügen: Platz 5 = %s (Drucker mit 5 und mehr Plätzen)': 'Add 5th spool: slot 5 = %s (printers with 5 or more slots)',
    'Schwarz durchgehend drucken (auch Seiten und Unterbau, etwas mehr Wechsel)':
        'Print black all the way down (sides and base too, a few more changes)',
    ', darunter %s': ', below it %s',
    'CYMK Mischer – Modell (experimentell)': 'CYMK Mixer – model (experimental)',
    'Farben des Modells. Linke Taste: drehen, Mausrad: zoomen, rechte Taste: verschieben.':
        'Colours of the model. Left button: rotate, mouse wheel: zoom, right button: pan.',
    'So soll der Druck aussehen (Vorhersage der Mischungen). Linke Taste: drehen, Mausrad: zoomen, rechte Taste: verschieben.':
        'How the print should look (prediction of the mixes). Left button: rotate, mouse wheel: zoom, right button: pan.',
    'Mischungen (Nummer wie in Bambu Studio)': 'Mixes (number as in Bambu Studio)',
    'Gedacht für Drucker mit Werkzeugwechsler oder Wechselkopf (z. B. Bambu Lab H3C, Prusa XL): Gemischte Farben brauchen in fast jeder '
    'Schicht mehrere Filamente. Mit nur einer Düse wird bei jedem Wechsel gespült – das kostet sehr viel Zeit und Filament.':
        'Meant for printers with a tool changer or swappable hotends (e.g. Bambu Lab H3C, Prusa XL): mixed colours need several filaments '
        'in almost every layer. With a single nozzle every change is purged – that costs a lot of time and filament.',
    'Für Modelle sind 5 Rollen nötig: Cyan, Magenta, Gelb, Weiß und Schwarz.':
        'Models need 5 spools: cyan, magenta, yellow, white and black.',
    'Mischfarben höchstens': 'Mixed colours at most',
    'Kleinster Anteil (%)': 'Smallest share (%)',
    '= %s mm je Unterschicht, Vorschlag %d': '= %s mm per sublayer, suggested %d',
    'Kleiner = hellere Töne (Haut, Pastell) möglich, aber sehr dünne Unterschichten.':
        'Smaller = lighter tones (skin, pastel) possible, but very thin sublayers.',
    'Kleinste Farbfläche (mm²)': 'Smallest colour area (mm²)',
    '3MF speichern …': 'Save 3MF …',
    '%s Dreiecke · %d Farben · %s × %s × %s mm': '%s triangles · %d colours · %s × %s × %s mm',
    '%d Mischungen aus 5 Rollen · %d Schichten, im Mittel %s Rollen je Schicht':
        '%d mixes from 5 spools · %d layers, %s spools per layer on average',
    'Filamentwechsel (Schätzung): %s': 'Filament changes (estimate): %s',
    'Mit einer Düse und AMS: etwa %s bis %s Spülabfall und grob %d Stunden nur für die Wechsel. Mit Werkzeugwechsler oder Wechselkopf '
    'entfällt das Spülen fast ganz.':
        'With one nozzle and AMS: about %s to %s of purge waste and roughly %d hours just for the changes. With a tool changer or '
        'swappable hotends the purging is almost gone.',
    'Das Modell hat nur eine Farbe. Beim Import einer GLB-Datei „Mit Textur importieren“ einschalten.':
        'The model has only one colour. When importing a GLB file, switch on “Import with texture”.',
    '%d %% der Oberfläche liegen flach oben: Dort sieht man nur die oberste Unterschicht, die Farbe weicht ab.':
        '%d %% of the surface faces straight up: only the topmost sublayer is visible there, the colour differs.',
    'Für diese Rollen gibt es keine gemessenen Mischungen: Die Vorhersage ist aus Farbe und TD geschätzt.':
        'There are no measured mixes for these spools: the prediction is estimated from colour and TD.',
    'Die 3D-Vorschau braucht die Grafikkarte (OpenGL 3.3).': 'The 3D preview needs the graphics card (OpenGL 3.3).',
    '3MF für Bambu Studio speichern': 'Save 3MF for Bambu Studio',
    '3MF wird geschrieben …': 'Writing 3MF …',
    '3MF konnte nicht gespeichert werden:\n%s': 'The 3MF could not be saved:\n%s',
    'Gespeichert: %s': 'Saved: %s',
    'In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht importieren. Dann unter „Qualität“ die Schichthöhe '
    '%s mm und „Mischfarben-Subschicht“ einschalten.':
        'Open it as a project in Bambu Studio (2.9.2 or later; File > Open Project), do not import it. Then under “Quality” set layer '
        'height %s mm and switch on “Mixed color sublayer”.',
    'CYMK Mischer: Modell mit %d Mischungen – Export: Datei > Export als 3MF':
        'CYMK Mixer: model with %d mixes – export: File > Export as 3MF',
    'Bitte zuerst ein farbiges Modell auswählen, z. B. eine mit Textur importierte GLB-Datei.':
        'Please select a coloured model first, e.g. a GLB file imported with its texture.',
    # Farbtest-Platte (0.3.0)
    'Farbtest-Platte erstellen …': 'Create colour test plate …',
    'Farbtest-Platte': 'Colour test plate',
    'CYMK Mischer – Farbtest-Platte': 'CYMK Mixer – colour test plate',
    '%d Felder · %s × %s mm (Regenbogen, Treppen je Filament, Grau, Alltagsfarben)':
        '%d fields · %s × %s mm (rainbow, steps per filament, greys, everyday colours)',
    'Filamentwechsel (Schätzung): %d': 'Filament changes (estimate): %d',
    'Farbtafel: Vorhersage mit Feldnamen': 'Colour chart: prediction with field names',
    'Farbtafel': 'Colour chart',
    'So prüfst du die Platte: bei Tageslicht auf weißes Papier legen, die abgeschrägte Ecke oben links, und Feld für Feld '
    'mit diesem Bild vergleichen.':
        'How to check the plate: put it on white paper in daylight, bevelled corner top left, and compare field by field '
        'with this picture.',
    'A–F Regenbogen (12 Farbtöne in 6 Stufen), K Grautreppe, L Alltagsfarben: der Mischer wählt die Stapel. G–J feste Stapel '
    'je AMS-Platz: Spalte 1–8 = 1–8 Schichten über Weiß (Weiß über Cyan), 9–12 Paare, Mischungen, Schichten im Wechsel und die '
    'Unterlage (Name = Stapel von oben).':
        'A–F rainbow (12 hues in 6 steps), K grey steps, L everyday colours: the mixer chooses the stacks. G–J fixed stacks per '
        'AMS slot: columns 1–8 = 1–8 layers over white (white over cyan), 9–12 pairs, mixtures, alternating layers and the base '
        '(name = stack from the top).',
    'Weicht ein Filament deutlich ab (vor allem in seiner Treppe G–J), im Mischer seine Farbe oder TD anpassen.':
        'If a filament differs clearly (above all in its steps G–J), adjust its colour or TD in the mixer.',
    'Gelbgrün': 'Yellow-green', 'Türkisgrün': 'Spring green', 'Himmelblau': 'Sky blue', 'pastell': 'pastel', 'hell': 'light',
    'kräftig': 'strong', 'mittel': 'medium', 'dunkel': 'dark', 'sehr dunkel': 'very dark', 'Haut hell': 'Skin light',
    'Haut': 'Skin', 'Haut dunkel': 'Skin dark', 'Gold': 'Gold', 'Marineblau': 'Navy', 'Weißer Grund': 'White ground',
}

ABOUT_DE = ('CYMK Mischer (Add-on, experimentell)\n\n'
            'Mischt die Farben eines flachen mehrfarbigen Objekts aus vier Filamenten: Cyan, Magenta, Gelb und Weiß (oder '
            'Schwarz) – oder aus fünf, dann mit echtem Schwarz. Jeder Farbbereich bekommt einen eigenen Stapel dünner Schichten; von oben gesehen mischen sie sich wie '
            'Lasurfarben. So reicht ein Drucker mit 4 AMS-Plätzen für viele Farben.\n\n'
            'Modelle mit Textur (GLB beim Import „Mit Textur importieren“): „Ausgewähltes Objekt mischen (Modell) …“ färbt die Figur mit '
            'Mischfarben aus fünf Rollen und schreibt eine 3MF-Datei für Bambu Studio ab 2.9.2. Am besten mit Werkzeugwechsler oder '
            'Wechselkopf drucken – mit einer Düse kostet das Spülen sehr viel Filament.\n\n'
            'So geht es: Objekt auswählen (z. B. eine Gruppe aus dem SVG Generator) > „CYMK Mischer ▾“ > „Ausgewähltes Objekt '
            'mischen (SVG flach) …“. Düse, Schichthöhe, Filament und AMS-Reihenfolge einstellen, Vorschau ansehen, „Ins Projekt '
            'übernehmen“, dann „Datei > Export als 3MF“. Der Druckplan als PDF zeigt, welches Filament in welcher Schicht wo '
            'liegt.\n\n'
            'Grenzen: Ohne schwarzes Filament wird Schwarz nur dunkelgrau, ohne weißes gibt es kein Weiß. Die Vorhersage beruht '
            'auf den TD-Werten der Filamente und einem Lichtmodell – bitte mit einem Probedruck vergleichen. Je AMS-Platz wählst du '
            'Hersteller und Farbe aus seinem Sortiment, Farbe und TD stellen sich passend ein (TD änderbar). „Farbtest-Platte erstellen …“ macht dafür eine Tafel 120 × 120 mm mit den Filamenten im AMS '
            '(Regenbogen, Treppe je Filament, Grau, Alltagsfarben).')
ABOUT_EN = ('CYMK Mixer (add-on, experimental)\n\n'
            'Mixes the colours of a flat multi-colour object from four filaments: cyan, magenta, yellow and white (or black) – or '
            'from five, then with real black. '
            'Every colour area gets its own stack of thin layers; seen from above they mix like glazes. So a printer with 4 AMS '
            'slots is enough for many colours.\n\n'
            'Models with a texture (GLB, “Import with texture”): “Mix the selected object (model) …” colours the figure with mixes of '
            'five spools and writes a 3MF file for Bambu Studio 2.9.2 or later. Best printed with a tool changer or swappable hotends – '
            'with one nozzle the purging costs a lot of filament.\n\n'
            'How: select the object (e.g. a group from the SVG Generator) > “CYMK Mixer ▾” > “Mix the selected object (flat SVG) …”. Set '
            'nozzle, layer height, filament and AMS order, check the preview, “Add to project”, then “File > Export as 3MF”. '
            'The print plan PDF shows which filament lies where in which layer.\n\n'
            'Limits: without black filament, black only becomes dark grey; without white there is no white. The prediction is '
            'based on the filaments\' TD values and a light model – please compare with a test print. For each AMS slot you pick '
            'the maker and a colour from its range; colour and TD are set to match (TD editable). “Create colour test plate …” makes a 120 × 120 mm chart with the filaments in the AMS for that '
            '(rainbow, steps per filament, greys, everyday colours).')
TEXTS.pop('ABOUT')
TEXTS[ABOUT_DE] = ABOUT_EN

_api = None
_dialog = None          # das offene Fenster (fuer Tests)


def register(api):
    global _api
    _api = api
    api.add_translations(TEXTS)
    api.add_bar_button('CYMK Mischer', hint='CYMK Mischer (Add-on, experimentell): Farben aus Cyan, Magenta, Gelb und Weiß '
                                            'oder Schwarz mischen',
                       menu=[('Ausgewähltes Objekt mischen (SVG flach) …', open_mixer),
                             ('Ausgewähltes Objekt mischen (Modell) …', open_model), ('Farbtest-Platte erstellen …', open_plate), None,
                             ('Über den CYMK Mischer …', about)])


def unregister(api):
    global _dialog
    if _dialog is not None:
        try:
            _dialog.close()
        except Exception:   # noqa
            pass
        _dialog = None


def open_mixer():
    global _dialog
    from tkinter import messagebox
    api = _api
    sel = [o for o in api.selected() if not o.hidden and o.kind != 'image']
    if not sel:
        messagebox.showinfo(api.tr('CYMK Mischer'), api.tr('Bitte zuerst ein farbiges Objekt auswählen, z. B. eine Gruppe aus dem '
                                                           'SVG Generator.'), parent=api.app)
        return None
    from . import dialog
    if _dialog is not None:
        try:
            _dialog.close()
        except Exception:   # noqa
            pass
    _dialog = dialog.open_dialog(api, sel)
    return _dialog


def open_model():
    """Figur oder Modell mit Farben (Textur) aus fuenf Rollen mischen (0.5.0) - gemischt wird im Slicer (Bambu Studio)"""
    global _dialog
    from tkinter import messagebox
    api = _api
    sel = [o for o in api.selected() if not o.hidden and o.kind != 'image']
    if not sel:
        messagebox.showinfo(api.tr('CYMK Mischer'), api.tr('Bitte zuerst ein farbiges Modell auswählen, z. B. eine mit Textur importierte '
                                                           'GLB-Datei.'), parent=api.app)
        return None
    from . import modeldialog
    if _dialog is not None:
        try:
            _dialog.close()
        except Exception:   # noqa
            pass
    _dialog = modeldialog.open_dialog(api, sel)
    return _dialog


def open_plate():
    """Farbtest-Platte (0.3.0) - kein Objekt nötig (Nutzer: „Dann wird nicht das ausgewählte objekt farblich gedruckt, sondern
    wir erstellen passend zu den herstellern und farben die wir im ams haben, eine farbtest platte im regenbogen stil“)."""
    global _dialog
    from . import dialog
    if _dialog is not None:
        try:
            _dialog.close()
        except Exception:   # noqa
            pass
    _dialog = dialog.open_dialog(_api, [], plate=True)
    return _dialog


def about():
    from tkinter import messagebox
    messagebox.showinfo(_api.tr('CYMK Mischer'), _api.tr(ABOUT_DE), parent=_api.app)
