# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Wandloecher - HoneyCAD-Add-on: Lochmuster durch die Waende eines Objekts.

Menueleiste oben: "Wandlöcher ▾" (api.add_bar_button). Im Fenster ist alles einstellbar (Vorschau); "Übernehmen" rechnet die
Loecher seit 0.139.1 FEST ins Objekt ein (api.set_mesh - es wird ein Netz; Nutzer: das Neu-Rechnen bei jeder
Groessenaenderung "ruckelt wie sau"): beim Strecken werden die Loecher mitgestreckt, ihre Zahl bleibt. Alte Projekte (0.139.0)
haben noch das Merkmal params['x_wl'] (api.add_feature) - es wird gezeigt und gleich danach fest eingerechnet (_apply_old).
Rechenteil: holes.py (Flaechen, Waende, Schneidkoerper), Muster: patterns.py, Fenster: window.py. Recherche und Verfahren:
Claude-Context/WISSEN/Wandloecher.md.
"""

TEXTS = {
    # Menue
    'Wandlöcher': 'Wall holes',
    'Wandlöcher (Add-on): Lochmuster durch die Wände – Waben, Kreise, Dreiecke …':
        'Wall holes (add-on): hole pattern through the walls – honeycomb, circles, triangles …',
    'Wandlöcher am ausgewählten Objekt …': 'Wall holes on the selected object …',
    'Über Wandlöcher …': 'About wall holes …',
    'Bitte zuerst ein Objekt auswählen.': 'Please select an object first.',
    'Wandlöcher: %d Objekt(e) aus HoneyCAD 0.139.0 fest eingerechnet – die Löcher werden jetzt beim Strecken mitgestreckt.':
        'Wall holes: %d object(s) from HoneyCAD 0.139.0 built in permanently – the holes now stretch along when the object is '
        'stretched.',
    # Fenster
    'Lochmuster durch die Wände – „Übernehmen“ rechnet die Löcher fest ein, beim Strecken bleibt ihre Zahl':
        'Hole pattern through the walls – “Apply” builds the holes in permanently, stretching keeps their number',
    'Übernehmen': 'Apply',
    'Wählt Muster, Lochgröße und Stege. Der Steg innen darf anders sein als außen – dann werden die Löcher konisch (wie Kegel). '
    'Flächen lassen sich in der Vorschau anklicken; die gewählten leuchten auf. „Übernehmen“ macht das Objekt zu einem festen '
    'Netz mit Löchern (Rückgängig: Strg+Z).':
        'Choose pattern, hole size and struts. The inner strut may differ from the outer one – then the holes become tapered '
        '(like cones). Faces can be clicked in the preview; the chosen ones light up. “Apply” turns the object into a fixed '
        'mesh with holes (undo: Ctrl+Z).',
    'Keine Löcher – mit diesen Einstellungen gibt es nichts zu übernehmen.':
        'No holes – with these settings there is nothing to apply.',
    'Dieses Objekt hat schon fest eingerechnete Wandlöcher – neue kämen dazu. Zum Ändern erst Rückgängig (Strg+Z).':
        'This object already has wall holes built in – new ones would be added. To change them, undo first (Ctrl+Z).',
    'Schräg': 'Angled', 'Vorne': 'Front', 'Seite': 'Side', 'Oben': 'Top', 'X-Ray': 'X-ray',
    'Muster': 'Pattern', 'Maße': 'Dimensions', 'Anordnung': 'Layout', 'Rand': 'Edge', 'Flächen': 'Faces', 'Tiefe': 'Depth',
    'Druckprüfung': 'Print check',
    'Abschnitt auf- oder zuklappen': 'Open or close this section',
    'Lochgröße': 'Hole size',
    'Weite eines Lochs: Durchmesser, Schlüsselweite der Wabe, Breite des Quadrats …':
        'Width of one hole: diameter, across-flats of the hexagon, width of the square …',
    'Steg außen': 'Outer strut',
    'Steg innen wie außen': 'Inner strut same as outer',
    'Steg innen': 'Inner strut',
    'Innen breiter als außen: die Löcher werden nach innen enger (konisch). Bei vollen Körpern und Platten ist „innen“ die Mitte '
    '– beide Seiten sehen dann gleich aus.':
        'Wider inside than outside: the holes get narrower towards the inside (tapered). For solid bodies and plates “inside” '
        'is the middle – both sides then look the same.',
    'Länge (× Lochgröße)': 'Length (× hole size)',
    'Drehung': 'Rotation',
    'Am Zylinder rundum gilt der nächste Winkel, bei dem das Muster ohne Naht aufgeht (Waben: 30°-Schritte).':
        'All around a cylinder the nearest angle is used at which the pattern closes without a seam (honeycomb: 30° steps).',
    'Verschieben waagerecht': 'Shift horizontally',
    'Verschieben senkrecht': 'Shift vertically',
    'Bei 0 sucht das Programm selbst die Lage, in der die meisten ganzen Löcher passen.':
        'At 0 the program finds the position where the most whole holes fit.',
    'Verlauf zum Rand': 'Gradient to the edge',
    'Positiv: Löcher werden zum Rand hin kleiner, negativ: zur Mitte hin.':
        'Positive: holes get smaller towards the edge, negative: towards the middle.',
    'Zufall (Muster Nr.)': 'Random (pattern no.)',
    'Randabstand': 'Edge margin',
    'Geschlossener Streifen an jeder Kante – trägt Kanten und Ecken (mindestens so breit wie ein Steg).':
        'Closed strip at every edge – carries edges and corners (at least as wide as a strut).',
    'Nur ganze Löcher': 'Whole holes only',
    'Aus: Löcher am Rand werden angeschnitten – das Muster läuft bis an den Rand.':
        'Off: holes at the edge are cut off – the pattern runs up to the edge.',
    'Alle Wände': 'All walls', 'Nur Seitenwände': 'Side walls only', 'Flächen anklicken': 'Click faces',
    'Bereich zeichnen': 'Draw area',
    'Jede Wand bekommt Löcher (Innen- und Außenseite derselben Wand zählen einmal).':
        'Every wall gets holes (inside and outside of the same wall count once).',
    'Nur stehende Wände – Boden und Deckel bleiben zu.': 'Upright walls only – bottom and top stay closed.',
    'In der Vorschau auf eine Fläche klicken: sie leuchtet auf und bekommt Löcher. Nochmal klicken wählt sie ab. Ziehen dreht '
    'die Ansicht.':
        'Click a face in the preview: it lights up and gets holes. Click again to deselect it. Dragging rotates the view.',
    'In der Vorschau mit gedrückter linker Maustaste einen Bereich auf einer ebenen Fläche umfahren – nur dort kommen Löcher '
    'hin. Rechte Maustaste dreht.':
        'In the preview, outline an area on a flat face with the left mouse button held down – only there holes are made. '
        'The right mouse button rotates.',
    '%d Fläche(n) gewählt.': '%d face(s) chosen.',
    'Noch keine Fläche gewählt – in der Vorschau anklicken.': 'No face chosen yet – click one in the preview.',
    'Auswahl leeren': 'Clear selection',
    '%d Bereich(e) gezeichnet.': '%d area(s) drawn.',
    'Noch kein Bereich – in der Vorschau zeichnen.': 'No area yet – draw one in the preview.',
    'Letzten Bereich löschen': 'Delete last area',
    'Durch die Wand': 'Through the wall', 'Nur Vertiefung': 'Recess only',
    'Vertiefungen statt Löchern – z. B. als Muster auf einer dicken Wand.': 'Recesses instead of holes – e.g. as a pattern on a '
                                                                             'thick wall.',
    'Düse': 'Nozzle',
    'kein Muster gefunden': 'no pattern found',
    'Keine Löcher.': 'No holes.',
    '%d Löcher auf %d Fläche(n)': '%d holes on %d face(s)',
    ' · Wand %s mm': ' · wall %s mm',
    ' · offen %d %%': ' · open %d %%',
    '   (links drehen, Rad zoomt, rechts verschieben; Ansicht-Knopf: alles zeigen)':
        '   (left: rotate, wheel: zoom, right: pan; view button: show all)',
    'Das Objekt ist nicht mehr da.': 'The object is gone.',
    'Das Objekt hat keine Form.': 'The object has no shape.',
    'Diese Stelle gehört zu keiner ebenen oder runden Fläche – bitte eine Wand anklicken.':
        'This spot does not belong to a flat or round face – please click a wall.',
    'Der Bereich muss auf dem Objekt beginnen.': 'The area must start on the object.',
    'Bereiche gehen bisher nur auf ebenen Flächen – am Zylinder bitte „Flächen anklicken“.':
        'Areas only work on flat faces so far – on a cylinder please use “Click faces”.',
    'Mittenabstand %s mm': 'Centre distance %s mm',
    ' · Lochwand %s° schräg': ' · hole wall %s° slanted',
    # Druckpruefung
    'Keine Bedenken für den Druck gefunden.': 'No concerns for printing found.',
    'Steg %s mm ist schmaler als eine Druckspur (%s mm) – wird nicht gedruckt.':
        'Strut %s mm is narrower than one extrusion line (%s mm) – it will not be printed.',
    'Steg %s mm ist nur eine Druckspur breit – zerbrechlich; ab %s mm (zwei Spuren) stabil.':
        'Strut %s mm is only one extrusion line wide – fragile; from %s mm (two lines) it is sturdy.',
    'Löcher unter 2 mm gehen beim Druck oft zu.': 'Holes below 2 mm often close up when printing.',
    'Runde Löcher über 8 mm hängen in stehenden Wänden oben durch – „Tropfen“ oder „Rauten“ drucken ohne Stütze.':
        'Round holes above 8 mm sag at the top in upright walls – “Teardrops” or “Diamonds” print without support.',
    'Waben mit Spitze oben haben oben 60°-Überhänge – Drehung 0° (flach oben) druckt sauberer.':
        'Pointy-top hexagons have 60° overhangs at the top – rotation 0° (flat top) prints cleaner.',
    'Die Oberkante der Löcher ist eine Brücke über %s mm – bis etwa 10 mm geht das ohne Stütze.':
        'The top edge of the holes is a bridge over %s mm – up to about 10 mm this works without support.',
    'Die Lochwände in Boden/Deckel sind %d° schräg – über 45° hängen sie beim Druck über.':
        'The hole walls in bottom/top are slanted by %d° – above 45° they overhang when printing.',
    'Wand %s mm: die Stege bestehen aus einzelnen Druckspuren.': 'Wall %s mm: the struts consist of single extrusion lines.',
    # Rechenteil
    'Keine passenden Flächen gefunden.': 'No suitable faces found.',
    'Am Zylinder (Ø %s mm) rundum %d Löcher ohne Naht: Lochgröße dort %s statt %s mm, die Stege bleiben genau.':
        'On the cylinder (Ø %s mm) %d holes all around without a seam: hole size there %s instead of %s mm, the struts stay '
        'exact.',
    'Löcher zu groß für die Rundung (Radius %s mm).': 'Holes too big for the curvature (radius %s mm).',
    'Wandstärke ungleich (%s–%s mm) – die Löcher gehen evtl. nicht überall durch.':
        'Uneven wall thickness (%s–%s mm) – the holes may not go through everywhere.',
    'Sehr viele Löcher – nur die ersten %d geschnitten.': 'Very many holes – only the first %d were cut.',
    'Steg innen so breit, dass die Löcher innen zugehen.': 'Inner strut so wide that the holes close up inside.',
    'Auf den gewählten Flächen ist kein Platz für ein ganzes Loch (Loch kleiner, Rand kleiner oder „nur ganze Löcher“ aus).':
        'There is no room for a whole hole on the chosen faces (smaller hole, smaller margin or “whole holes only” off).',
    'Es bliebe nichts übrig.': 'Nothing would be left.',
    'Der Körper ist nicht geschlossen - Wandlöcher gehen nur an geschlossenen Körpern.':
        'The body is not closed – wall holes only work on closed bodies.',
    'Wandlöcher nicht möglich (%s).': 'Wall holes not possible (%s).',
    # Muster (Name, Beschreibung)
    'Waben': 'Honeycomb', 'Sechsecke im Wabengitter - überall gleich breite Stege, sehr stabil':
        'Hexagons in a honeycomb grid – struts equally wide everywhere, very sturdy',
    'Kreise versetzt': 'Circles, staggered', 'runde Löcher, jede zweite Reihe versetzt (dichteste Packung)':
        'round holes, every second row offset (densest packing)',
    'Kreise in Reihen': 'Circles in rows', 'runde Löcher in geraden Reihen und Spalten': 'round holes in straight rows and columns',
    'Tropfen': 'Teardrops', 'rund mit Spitze oben - druckt an senkrechten Wänden ohne Stütze':
        'round with a point on top – prints on upright walls without support',
    'Quadrate': 'Squares', 'quadratische Löcher in geraden Reihen': 'square holes in straight rows',
    'Rauten': 'Diamonds', 'Quadrate über Eck - nur 45°-Kanten, druckt ohne Stütze':
        'squares on their corner – only 45° edges, prints without support',
    'Dreiecke': 'Triangles', 'Dreiecke abwechselnd mit Spitze oben und unten': 'triangles alternately pointing up and down',
    'Langlöcher': 'Slots', 'waagerechte Langlöcher, Reihen versetzt': 'horizontal slots, rows offset',
    'Schlitze senkrecht': 'Vertical slots', 'senkrechte Langlöcher nebeneinander': 'upright slots side by side',
    'Ziegel': 'Bricks', 'Rechtecke im Ziegelverband': 'rectangles in a brick bond',
    'Kreuze': 'Crosses', 'Plus-Zeichen, versetzt': 'plus signs, offset',
    'Sterne': 'Stars', 'fünfzackige Sterne': 'five-pointed stars',
    'Vierpass': 'Quatrefoil', 'vier Bögen wie ein Kleeblatt': 'four arcs like a clover leaf',
    'Achteck und Quadrat': 'Octagon and square', 'Achtecke, in den Lücken kleine Rauten': 'octagons, small diamonds in the gaps',
    'Kreise groß und klein': 'Circles large and small', 'große Kreise, kleine in den Lücken': 'large circles, small ones in the gaps',
    'Wellen': 'Waves', 'wellenförmige Schlitze': 'wavy slots',
    'Voronoi (organisch)': 'Voronoi (organic)', 'unregelmäßige Zellen wie Schaum oder Knochen':
        'irregular cells like foam or bone',
    'Kagome': 'Kagome', 'Sechsecke mit kleinen Dreiecken dazwischen (Korbflecht-Muster)':
        'hexagons with small triangles in between (basket-weave pattern)',
    'Geteilte Quadrate': 'Divided squares', 'Quadrate mit Diagonalkreuz – je vier Dreiecke':
        'squares with a diagonal cross – four triangles each',
    'Sonnenblume': 'Sunflower', 'Kreise auf einer Spirale wie Sonnenblumenkerne – schön auf runden Deckeln':
        'circles on a spiral like sunflower seeds – nice on round lids',
    'ABOUT': '',
}

ABOUT_DE = ('Wandlöcher (Add-on)\n\n'
            'Schneidet ein Lochmuster durch die Wände eines Objekts: Waben, Kreise, Tropfen, Rauten, Dreiecke, Langlöcher, '
            'Ziegel, Sterne, Voronoi und mehr. Lochgröße, Steg außen und Steg innen werden in mm eingestellt – ist der Steg '
            'innen anders als außen, werden die Löcher konisch.\n\n'
            'So geht es: Objekt auswählen > „Wandlöcher ▾“ > „Wandlöcher am ausgewählten Objekt …“. Muster wählen, Maße '
            'einstellen, in der Vorschau ansehen (auch als X-Ray), „Übernehmen“. Wahlweise alle Wände, nur Seitenwände, '
            'angeklickte Flächen (sie leuchten auf) oder ein gezeichneter Bereich.\n\n'
            '„Übernehmen“ rechnet die Löcher fest in das Objekt ein (es wird ein Netz). Wird es danach größer oder kleiner, '
            'werden die Löcher mitgestreckt – ihre Zahl bleibt, die Löcher werden nicht neu gerechnet (nur eine eingestellte '
            'Toleranz wird wie bei jedem Netz für die neue Größe neu gerechnet). Ändern: Rückgängig (Strg+Z) und das Fenster '
            'neu öffnen – beim selben Objekt stehen dann die zuletzt übernommenen Einstellungen darin.\n\n'
            'Grenzen: erkannt werden ebene Flächen und Zylindermäntel (auch an STL-Dateien); freie, gewölbte Flächen bekommen '
            'keine Löcher. Der Körper muss geschlossen sein.')
ABOUT_EN = ('Wall holes (add-on)\n\n'
            'Cuts a hole pattern through the walls of an object: honeycomb, circles, teardrops, diamonds, triangles, slots, '
            'bricks, stars, Voronoi and more. Hole size, outer strut and inner strut are set in mm – if the inner strut differs '
            'from the outer one, the holes become tapered.\n\n'
            'How: select the object > “Wall holes ▾” > “Wall holes on the selected object …”. Choose a pattern, set the '
            'dimensions, check the preview (also as X-ray), “Apply”. Either all walls, side walls only, clicked faces (they '
            'light up) or a drawn area.\n\n'
            '“Apply” builds the holes permanently into the object (it becomes a mesh). If it gets bigger or smaller afterwards, '
            'the holes stretch along – their number stays, the holes are not recalculated (only a tolerance that has been set '
            'is recalculated for the new size, as with every mesh). To change: undo (Ctrl+Z) and open the window again – for '
            'the same object it then holds the settings applied last.\n\n'
            'Limits: flat faces and cylinder surfaces are recognised (also on STL files); free curved surfaces get no holes. '
            'The body must be closed.')
TEXTS.pop('ABOUT')
TEXTS[ABOUT_DE] = ABOUT_EN

_api = None
_win = None             # das offene Fenster (fuer Tests)
_old = {}               # id(Objekt) -> Objekt: alte Wandloecher (0.139.0, Merkmal x_wl), gleich fest einzurechnen
_old_job = None


def register(api):
    global _api
    _api = api
    from . import holes
    api.add_translations(TEXTS)
    api.add_feature(holes.KEY, _apply_old, 'Wandlöcher', norm=holes.norm)
    api.add_bar_button('Wandlöcher', hint='Wandlöcher (Add-on): Lochmuster durch die Wände – Waben, Kreise, Dreiecke …',
                       menu=[('Wandlöcher am ausgewählten Objekt …', open_window), None, ('Über Wandlöcher …', about)])


def unregister(api):
    global _win, _old_job
    if _win is not None:
        try:
            _win.close()
        except Exception:   # noqa
            pass
        _win = None
    if _old_job is not None:
        try:
            api.app.after_cancel(_old_job)
        except Exception:   # noqa
            pass
        _old_job = None
    _old.clear()


# ------------------------------------------------------------------ alte Projekte (0.139.0): Merkmal x_wl fest einrechnen
def _apply_old(o, base):
    """Merkmal x_wl (0.139.0 rechnete die Loecher bei jeder Groesse neu): wie damals zeigen - und, sobald das Programm ruht,
    fest ins Objekt einrechnen (gleiches Bild, danach wird nur noch gestreckt)."""
    from . import holes
    out = holes.apply(o, base)
    if out is not None and (holes.LAST.get('info') or {}).get('holes'):
        _old_later(o)                                                  # ohne ein einziges Loch bleibt das Merkmal, wie es ist
    return out


def _old_later(o):
    global _old_job
    import threading
    _old[id(o)] = o
    if threading.current_thread() is not threading.main_thread():
        return                                                     # Tk nur aus dem Hauptfaden; das naechste Zeichnen plant es ein
    if _old_job is None and _api is not None:
        try:
            _old_job = _api.app.after_idle(_old_fix)
        except Exception:   # noqa - ohne Programmfenster (z. B. beim Rechnen im Hintergrund): bleibt wie es ist
            _old_job = None


def _old_fix():
    """Alte Wandloecher fest einrechnen - nur an Objekten, die gerade wirklich im Entwurf stehen (nicht im Verlauf-Rueckblick,
    nicht in Gruppen oder Rueckgaengig-Staenden) und deren Fenster nicht offen ist."""
    global _old_job
    _old_job = None
    from . import holes
    from hc import npmesh
    todo = list(_old.values())
    _old.clear()
    app = getattr(_api, 'app', None)
    if app is None or getattr(app, '_hist_win', None) is not None:
        return
    live = {id(x): x for x in getattr(app, 'objs', [])}
    n = 0
    for o in todo:
        if live.get(id(o)) is not o or holes.KEY not in (o.params or {}):
            continue
        if _win is not None and getattr(_win, 'oid', None) == o.id:
            continue
        try:
            out = holes.apply(o, o._base_unoffset(stop=holes.KEY))      # gemerkt: rechnet nicht noch einmal
            if out is None or not (holes.LAST.get('info') or {}).get('holes'):
                continue                                               # kein einziges Loch: nichts einzurechnen
            _api.set_mesh(o, npmesh.tri_array(out), color=npmesh.first_color(out), undo=False)
            n += 1
        except Exception:   # noqa - dann bleibt das alte Merkmal (wird weiter gezeigt)
            continue
    if n:
        try:
            _api.message(_api.tr('Wandlöcher: %d Objekt(e) aus HoneyCAD 0.139.0 fest eingerechnet – die Löcher werden jetzt '
                                 'beim Strecken mitgestreckt.') % n)
        except Exception:   # noqa
            pass


def _closed(w):
    global _win
    if _win is w:
        _win = None


def _target():
    sel = [o for o in _api.selected() if not o.hidden and o.kind != 'image']
    return sel[0] if len(sel) == 1 else None


def open_window():
    global _win
    from tkinter import messagebox
    o = _target()
    if o is None:
        messagebox.showinfo(_api.tr('Wandlöcher'), _api.tr('Bitte zuerst ein Objekt auswählen.'), parent=_api.app)
        return None
    from . import window
    if _win is not None:
        try:
            _win.close()
        except Exception:   # noqa
            pass
    _win = window.open_window(_api, o)
    return _win


def about():
    from tkinter import messagebox
    messagebox.showinfo(_api.tr('Wandlöcher'), _api.tr(ABOUT_DE), parent=_api.app)
