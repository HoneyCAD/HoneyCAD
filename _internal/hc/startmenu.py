# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Projekte (seit 0.78.0): Startmenue, Projektname unten rechts in der Ansicht, automatisches Speichern, Fensterzustand.

Vorbild Tinkercad: ein neues Projekt bekommt sofort einen zufaelligen Namen und wird gleich gespeichert; jede Aenderung wird
kurz danach von selbst gespeichert (Schutz vor Absturz und Stromausfall). Beim Start zeigt ein Menue die Projekte aus dem Ordner
"Modelle" als Kacheln mit Vorschaubild (3 x 3 je Seite), dazu "Neues Modell"; eine gewaehlte Kachel laesst sich oeffnen oder
loeschen (Rueckfrage, "Ja" erst nach 2 Sekunden).

Einstellungen: autosave (an), win_zoomed / win_geometry (Fenster). Jedes Projekt liegt in seinem eigenen Ordner
Modelle/<Name>/ mit <Name>.honeycad, preview.png (Vorschaubild) und verlauf.dat (Verlauf) - siehe unten "Projektordner"."""
import math
import os
import random
import time

LOGO_GRAY = '#1d222b'            # das dunkle Grau der Logo-Tafel
LOGO_GRAY2 = '#262c37'           # Kacheln
LOGO_GRAY3 = '#323a48'           # Kachel unter der Maus
HONEY = '#fcb101'                # Honig des Logos
HONEY_DARK = '#c77f00'
HONEY_LIGHT = '#ffd65c'
TEXT = '#f4f5f8'
CHIP_FONT = ('Segoe UI', 15, 'bold')   # Projektname in der Ansicht
CHIP_EDGE_LIGHT = '#000000'      # Projektname im hellen Design: schwarze Umrandung
CHIP_EDGE_AERO = '#ffffff'       # Projektname im Aero-Design: weisser Saum (wie das Gluehen hinter Schrift auf Glas bei Vista/7) ...
CHIP_AERO = '#0c3a66'            # ... um dunkelblaue Schrift
CHIP_AERO_HOT = '#1f74c4'        # ... unter der Maus
TEXT_MUTED = '#9aa3b5'
AUTOSAVE_MS = 2000               # so oft wird nachgesehen, ob etwas zu speichern ist
LIVE_REST_S = 3.0                # offenes Generator-Fenster: erst sichern, wenn so lange nichts mehr verstellt wurde (0.184.3)
LIVE_MAX_S = 20.0                # ... spaetestens aber nach dieser Zeit
THUMB_SIZE = (420, 280)
THUMB_EVERY_S = 20.0             # Vorschaubild hoechstens so oft neu
THUMB_MAX_BYTES = 40 * 1024 * 1024       # groessere Dateien bekommen im Startmenue kein nachtraegliches Vorschaubild
COLS, ROWS = 3, 3
DELETE_WAIT = 2                  # Sekunden, bis "Ja" beim Loeschen gedrueckt werden kann
BAD_CHARS = '\\/:*?"<>|'

# Zufallsnamen: Eigenschaft + Hauptwort (+ manchmal ein Zusatz). Rund um Biene, Honig, Blumen, Garten, Werkstatt, Modellieren.
# Deutsch: NUR weibliche Hauptwoerter - dann stimmt die Endung der Eigenschaft immer ("Fleißige Wabe").
NAMES_DE = ((
    'Fleißige', 'Goldene', 'Flinke', 'Süße', 'Summende', 'Sonnige', 'Kleine', 'Muntere', 'Fröhliche', 'Schlaue', 'Tapfere', 'Wilde',
    'Sanfte', 'Bunte', 'Kecke', 'Runde', 'Starke', 'Leise', 'Helle', 'Lustige', 'Brummende', 'Duftende', 'Blühende', 'Klebrige',
    'Honigsüße', 'Bernsteinfarbene', 'Zuckrige', 'Samtige', 'Flauschige', 'Pelzige', 'Gestreifte', 'Schwirrende', 'Tanzende',
    'Schwebende', 'Fliegende', 'Emsige', 'Eifrige', 'Geschickte', 'Pfiffige', 'Clevere', 'Findige', 'Mutige', 'Kühne', 'Freche',
    'Verspielte', 'Neugierige', 'Verträumte', 'Stille', 'Zarte', 'Feine', 'Edle', 'Prächtige', 'Stolze', 'Königliche', 'Glänzende',
    'Funkelnde', 'Leuchtende', 'Strahlende', 'Schimmernde', 'Warme', 'Milde', 'Frische', 'Knusprige', 'Cremige', 'Würzige',
    'Blumige', 'Luftige', 'Leichte', 'Schnelle', 'Rasante', 'Wendige', 'Gemütliche', 'Behagliche', 'Lauschige', 'Sommerliche',
    'Frühlingshafte', 'Herbstliche', 'Taufrische', 'Morgendliche', 'Goldgelbe', 'Sonnengelbe', 'Honiggelbe', 'Zitronengelbe',
    'Kupferne', 'Silberne', 'Gläserne', 'Hölzerne', 'Eckige', 'Sechseckige', 'Kantige', 'Glatte', 'Gerundete', 'Gebogene',
    'Verdrehte', 'Gestapelte', 'Hohle', 'Massive', 'Winzige', 'Riesige', 'Schlanke', 'Dicke', 'Knuffige', 'Putzige', 'Drollige',
    'Quirlige', 'Zappelige', 'Vergnügte', 'Heitere', 'Kluge', 'Weise', 'Wachsame', 'Treue', 'Zähe', 'Robuste', 'Präzise',
    'Saubere', 'Glückliche', 'Zufriedene', 'Erste', 'Neue', 'Geheime', 'Verrückte', 'Geniale', 'Tolle', 'Feurige', 'Stürmische'), (
    'Biene', 'Wabe', 'Blüte', 'Hummel', 'Wiese', 'Königin', 'Honigkelle', 'Blume', 'Zelle', 'Drohne', 'Werkstatt', 'Idee',
    'Schraube', 'Kiste', 'Rolle', 'Brücke', 'Kugel', 'Form', 'Skizze', 'Tüftelei', 'Honigbiene', 'Arbeiterin', 'Bienenkönigin',
    'Honigwabe', 'Wachswabe', 'Brutwabe', 'Wabenzelle', 'Blumenwiese', 'Sommerwiese', 'Sonnenblume', 'Ringelblume', 'Kornblume',
    'Glockenblume', 'Butterblume', 'Pusteblume', 'Schlüsselblume', 'Mohnblume', 'Rose', 'Tulpe', 'Lilie', 'Nelke', 'Dahlie',
    'Margerite', 'Kamille', 'Malve', 'Aster', 'Orchidee', 'Primel', 'Narzisse', 'Hyazinthe', 'Distel', 'Linde', 'Akazie',
    'Kastanie', 'Weide', 'Heide', 'Minze', 'Melisse', 'Salbeiblüte', 'Kleeblüte', 'Lindenblüte', 'Apfelblüte', 'Kirschblüte',
    'Rapsblüte', 'Knospe', 'Blütenpracht', 'Blütenpolle', 'Polle', 'Nektarquelle', 'Tracht', 'Ernte', 'Honigernte', 'Honigschleuder',
    'Honigwaage', 'Honigdose', 'Honigkerze', 'Wachskerze', 'Kerze', 'Imkerei', 'Bienenweide', 'Beute', 'Flugschneise', 'Flugbahn',
    'Landebahn', 'Schwarmtraube', 'Kolonie', 'Hummelkönigin', 'Wildbiene', 'Mauerbiene', 'Holzbiene', 'Libelle', 'Raupe', 'Grille',
    'Ameise', 'Schnecke', 'Lerche', 'Meise', 'Schwalbe', 'Laube', 'Hecke', 'Lichtung', 'Aue', 'Quelle', 'Sonne', 'Wolke', 'Brise',
    'Morgenröte', 'Werkbank', 'Drehbank', 'Feile', 'Zange', 'Säge', 'Schablone', 'Lehre', 'Mutter', 'Scheibe', 'Feder', 'Welle',
    'Achse', 'Nabe', 'Buchse', 'Hülse', 'Muffe', 'Düse', 'Spule', 'Kurbel', 'Klammer', 'Schelle', 'Halterung', 'Platte', 'Leiste',
    'Schiene', 'Kante', 'Ecke', 'Fläche', 'Rundung', 'Fase', 'Bohrung', 'Nut', 'Rille', 'Röhre', 'Dose', 'Schale', 'Schachtel',
    'Truhe', 'Vase', 'Kanne', 'Tasse', 'Schüssel', 'Pyramide', 'Spirale', 'Kuppel', 'Säule', 'Stütze', 'Strebe',
    'Zinne', 'Mauer', 'Treppe', 'Leiter', 'Rampe', 'Figur', 'Skulptur', 'Statue', 'Maske', 'Krone', 'Kette', 'Brosche',
    'Erfindung', 'Konstruktion', 'Schöpfung', 'Bastelei', 'Spielerei', 'Knobelei', 'Vision', 'Mission', 'Zeichnung', 'Vorlage',
    'Studie', 'Probe', 'Mustervorlage', 'Maschine', 'Rakete', 'Lok', 'Kutsche', 'Mühle', 'Windmühle', 'Uhr', 'Glocke', 'Laterne',
    'Lampe', 'Schatzkiste', 'Wundertüte', 'Überraschung', 'Sternschnuppe'), (
    'Royal', 'Deluxe', 'Extra', 'Spezial', 'Mini', 'Maxi', 'Plus', 'Prototyp', 'Eins', 'Zwei', 'Drei', 'Sieben', 'Neu', 'Gold',
    'Bernstein', 'Sonnenschein', 'Sommertraum', 'Frühlingsgruß', 'Honigtau', 'Blütenzauber', 'Wabenwerk', 'Summsumm', 'Brummbrumm',
    'Nektar', 'Wachs', 'Klee', 'Lavendel', 'Morgentau', 'Abendrot', 'Meisterstück', 'Entwurf', 'Versuch', 'Klassik', 'Turbo'))
NAMES_EN = ((
    'Busy', 'Golden', 'Swift', 'Sweet', 'Humming', 'Sunny', 'Little', 'Jolly', 'Happy', 'Clever', 'Brave', 'Wild', 'Gentle', 'Bright',
    'Cheeky', 'Round', 'Strong', 'Quiet', 'Shiny', 'Funny', 'Buzzing', 'Fragrant', 'Blooming', 'Sticky', 'Honeyed', 'Amber', 'Sugary',
    'Velvet', 'Fluffy', 'Fuzzy', 'Striped', 'Whirring', 'Dancing', 'Floating', 'Flying', 'Diligent', 'Eager', 'Skilful', 'Smart',
    'Crafty', 'Bold', 'Daring', 'Playful', 'Curious', 'Dreamy', 'Silent', 'Tender', 'Fine', 'Noble', 'Splendid', 'Proud', 'Royal',
    'Gleaming', 'Sparkling', 'Glowing', 'Radiant', 'Shimmering', 'Warm', 'Mild', 'Fresh', 'Crispy', 'Creamy', 'Spicy', 'Flowery',
    'Airy', 'Light', 'Quick', 'Speedy', 'Nimble', 'Cosy', 'Snug', 'Summery', 'Springlike', 'Autumnal', 'Dewy', 'Early', 'Yellow',
    'Lemon', 'Copper', 'Silver', 'Glassy', 'Wooden', 'Square', 'Hexagonal', 'Edgy', 'Smooth', 'Rounded', 'Curved', 'Twisted',
    'Stacked', 'Hollow', 'Solid', 'Tiny', 'Giant', 'Slender', 'Chubby', 'Cuddly', 'Cute', 'Quirky', 'Lively', 'Wiggly', 'Cheerful',
    'Merry', 'Wise', 'Watchful', 'Loyal', 'Tough', 'Sturdy', 'Precise', 'Tidy', 'Lucky', 'Content', 'First', 'New', 'Secret',
    'Crazy', 'Brilliant', 'Great', 'Fiery', 'Stormy', 'Mighty', 'Humble', 'Peppy', 'Zippy', 'Snappy', 'Breezy', 'Mellow'), (
    'Bee', 'Comb', 'Blossom', 'Bumblebee', 'Meadow', 'Queen', 'Dipper', 'Flower', 'Cell', 'Drone', 'Workshop', 'Idea', 'Screw', 'Box',
    'Roller', 'Bridge', 'Sphere', 'Shape', 'Sketch', 'Gadget', 'Honeybee', 'Worker', 'Honeycomb', 'Beeswax', 'Hive', 'Beehive',
    'Swarm', 'Colony', 'Nectar', 'Pollen', 'Honeypot', 'Honeyjar', 'Candle', 'Apiary', 'Orchard', 'Garden', 'Clover', 'Lavender',
    'Sunflower', 'Marigold', 'Cornflower', 'Bluebell', 'Buttercup', 'Dandelion', 'Cowslip', 'Poppy', 'Rose', 'Tulip', 'Lily',
    'Daisy', 'Dahlia', 'Aster', 'Orchid', 'Primrose', 'Daffodil', 'Hyacinth', 'Thistle', 'Linden', 'Acacia', 'Chestnut', 'Willow',
    'Heather', 'Mint', 'Balm', 'Sage', 'Bud', 'Petal', 'Bloom', 'Harvest', 'Dragonfly', 'Caterpillar', 'Cricket', 'Ant', 'Snail',
    'Lark', 'Robin', 'Swallow', 'Arbour', 'Hedge', 'Glade', 'Spring', 'Sun', 'Cloud', 'Breeze', 'Sunrise', 'Workbench', 'Lathe',
    'File', 'Pliers', 'Saw', 'Stencil', 'Gauge', 'Nut', 'Washer', 'Feather', 'Shaft', 'Axle', 'Hub', 'Bushing', 'Sleeve', 'Nozzle',
    'Spool', 'Crank', 'Clamp', 'Bracket', 'Plate', 'Rail', 'Edge', 'Corner', 'Face', 'Fillet', 'Chamfer', 'Bore', 'Groove', 'Tube',
    'Tin', 'Bowl', 'Casket', 'Chest', 'Vase', 'Jug', 'Cup', 'Pyramid', 'Spiral', 'Dome', 'Column', 'Strut', 'Tower', 'Wall',
    'Stairs', 'Ladder', 'Ramp', 'Figure', 'Sculpture', 'Statue', 'Mask', 'Crown', 'Chain', 'Brooch', 'Invention', 'Construction',
    'Creation', 'Tinkering', 'Puzzle', 'Vision', 'Mission', 'Drawing', 'Template', 'Study', 'Sample', 'Machine', 'Rocket', 'Engine',
    'Carriage', 'Mill', 'Windmill', 'Clock', 'Bell', 'Lantern', 'Lamp', 'Treasure', 'Surprise', 'Comet', 'Widget', 'Gizmo',
    'Doodad', 'Whatsit', 'Contraption', 'Prototype', 'Model', 'Part', 'Piece'), (
    'Royal', 'Deluxe', 'Extra', 'Special', 'Mini', 'Maxi', 'Plus', 'Prototype', 'One', 'Two', 'Three', 'Seven', 'Gold', 'Amber',
    'Sunshine', 'Daydream', 'Honeydew', 'Buzz', 'Nectar', 'Wax', 'Clover', 'Lavender', 'Dawn', 'Dusk', 'Masterpiece', 'Draft',
    'Classic', 'Turbo', 'Remix', 'Edition'))
EXTRA_OF_10 = 3                  # so viele von zehn Namen bekommen einen Zusatz ("Goldene Wabe Royal")


BACKGROUND = {'dark': 'background_quer.png', 'light': 'background_quer_hell.png',     # Hintergrund des Startmenues je Design (assets)
              'aero': 'styles/frutiger_aero/background_01.png'}                      # seit 0.140.0 (Nutzer: „für den startbildschirm“)
SM_CANVAS_BG = {'dark': '#1a0f08', 'light': '#f6d58c', 'aero': '#bfe4f8'}           # Grund der Leinwand, bis das Bild steht
LOGO_RATIO = 3.05                # Breite/Hoehe des breiten Logos (2170 x 725 Bildpunkte, etwas Rand)
THEME_BTN = {'light': 'Design: Hell ▾', 'dark': 'Design: Dunkel ▾', 'aero': 'Design: Honigglas ▾'}    # Knopf oben links (Dropdown)
# Farben des Startmenues je Design. box = (Farbe, Anteil): damit wird der Hintergrund im Kasten ueberlegt (dunkel: stark
# abgedunkelt, hell: stark aufgehellt), damit die Kacheln herausstechen; out = dasselbe fuer die Flaeche um den Kasten.
SM_COLORS = {
    'dark': dict(box=((14, 12, 12), 0.80), out=((0, 0, 0), 0.12), tile='#262c37', tile_hot='#323a48', tile_edge='#465064',
                 text='#f4f5f8', muted='#b9bfcc', name_sel=HONEY, btn='#262c37', btn_hot='#323a48', btn_edge='#56607a', btn_text='#f4f5f8',
                 off='#1b1f27', off_text='#5c6578', off_edge='#343b49', empty='#56607a', empty_text='#8590a8', page='#f4f5f8',
                 danger_text='#ff8f84', line='#3a4252'),
    'light': dict(box=((255, 252, 244), 0.72), out=((255, 255, 255), 0.0), tile='#ffffff', tile_hot='#fff4d6', tile_edge='#d6c9a8',
                  text='#1f2430', muted='#5a6170', name_sel='#a85d00', btn='#ffffff', btn_hot='#fff4d6', btn_edge='#bfb08a', btn_text='#1f2430',
                  off='#f1ece0', off_text='#a9a595', off_edge='#ddd5c0', empty='#c9bd9c', empty_text='#8a8470', page='#1f2430',
                  danger_text='#b3261e', line='#e2d7ba'),
    # Frutiger Aero (seit 0.140.0): box = Schleier des Milchglases (Farbe, Deckkraft); Knoepfe und Kacheln sind Glanzbilder (unten)
    'aero': dict(box=((238, 248, 255), 0.56), out=((255, 255, 255), 0.0), tile='#f8fcff', tile_hot='#e6f5fe', tile_edge='#a9d2ef',
                 text='#0c2b4b', muted='#3e6385', name_sel='#a65c00', btn='#f9fdff', btn_hot='#e6f5fe', btn_edge='#8ec4e6',
                 btn_text='#0c2b4b', off='#e5eff7', off_text='#86a0b7', off_edge='#c3d9ea', empty='#93c2e3', empty_text='#557a9c',
                 page='#0c2b4b', danger_text='#c0281c', line='#b9dcf2'),
}
# Loesch-Dialog: Farben in Hell/Dunkel (wie bisher) und im Aero-Design
DLG_COLORS = dict(bg=LOGO_GRAY, edge=HONEY, head=HONEY, text=TEXT)
DLG_AERO = dict(bg='#eef8fe', edge='#5aa9e0', head='#0c3a66', text='#0c2b4b', off_text='#7f97ad')
DLG_FOCUS = ('#1f7fe0', '#bfe9ff')   # Aero-Loesch-Dialog: Knopf mit Tastatur-Fokus - blauer Rand, helles Leuchten innen (wie Windows 7)
HONEY_RAMP = ((150, 78, 0), (226, 138, 0), (252, 177, 1), (255, 208, 70))     # Honig vom duennen Rand zur dicken Mitte
SS = 3                           # Ueberabtastung beim Zeichnen des Honigs
END_NECK = 15.0                  # Breite, mit der das Band an der Seite in seinen grossen Tropfen uebergeht


def cover(im, W, H):
    """Bild so verkleinern / vergroessern und mittig beschneiden, dass es W x H ganz fuellt."""
    from PIL import Image
    f = max(W / im.width, H / im.height)
    im = im.resize((max(W, int(round(im.width * f))), max(H, int(round(im.height * f)))), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def drip_outline(x, y, w, length, rl=0.0, rr=0.0, steps=56):
    """Umriss eines Honigtropfens, der von (x, y) nach unten haengt - wie echter Honig: oben laeuft er mit einer Hohlkehle
    (Radius rl links, rr rechts) breit aus dem Saum heraus, der Faden wird nach unten etwas duenner und geht dann weich in
    einen laenglichen Tropfen ueber (unten rund, oben spitz zulaufend). w = groesste Breite des Tropfens. -> Punkte"""
    import math
    w = float(w)
    bulb = min(1.9 * w, 0.62 * length)                           # Laenge des Tropfens (laenglich, nicht kugelig)
    cap = 0.5 * w                                                # unten: Halbkreis
    grow = max(1e-6, bulb - cap)                                 # davor: der Faden weitet sich weich
    neck0, neck1 = 0.36 * w, 0.27 * w                            # Faden oben / vor dem Tropfen
    stem = max(1e-6, length - bulb)
    left, right = [], []
    for k in range(steps + 1):
        d = length * k / float(steps)                            # Tiefe unter dem Saum
        if d <= stem:
            hw = neck0 + (neck1 - neck0) * (d / stem)
        elif d <= length - cap:
            u = (d - stem) / grow
            u = u * u * (3.0 - 2.0 * u)                          # weich
            hw = neck1 + (0.5 * w - neck1) * u
        else:
            v = min(1.0, (d - (length - cap)) / cap)
            hw = 0.5 * w * math.sqrt(max(0.0, 1.0 - v * v))
        fl = fr = 0.0
        if rl > 0 and d < rl:                                    # Hohlkehle: Viertelkreis zwischen Saum und Faden
            fl = rl - math.sqrt(max(0.0, rl * rl - (rl - d) ** 2))
        if rr > 0 and d < rr:
            fr = rr - math.sqrt(max(0.0, rr * rr - (rr - d) ** 2))
        left.append((x - hw - fl, y + d))
        right.append((x + hw + fr, y + d))
    return left + right[::-1]


def honey_layer(W, H, shapes, shines):
    """Honig zeichnen: shapes = Vielecke (Papierpunkte), shines = Glanzlichter (x0, y0, x1, y1, Deckkraft). Die Farbe folgt der
    Dicke (duenner Rand dunkel, Mitte hell), dazu weiche Glanzlichter - wie echter, klarer Honig. -> PIL-Bild RGBA (W x H)"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    big = (W * SS, H * SS)
    mask = Image.new('L', big, 0)
    d = ImageDraw.Draw(mask)
    for pts in shapes:
        d.polygon([(px * SS, py * SS) for px, py in pts], fill=255)
    M = np.asarray(mask)
    wo = np.flatnonzero(M)                                       # nur dort ist Honig (ein schmaler Rand): der Rest bleibt durchsichtig
    m = M.ravel()[wo].astype(np.float32) / 255.0
    thick = np.asarray(mask.filter(ImageFilter.GaussianBlur(4.2 * SS))).ravel()[wo].astype(np.float32) / 255.0
    t = np.clip((thick * m - 0.42) / 0.5, 0.0, 1.0)              # 0 am Rand, 1 in der dicken Mitte
    ramp = np.array(HONEY_RAMP, dtype=np.float32)
    pos = t * (len(ramp) - 1)
    i0 = np.clip(pos.astype(np.int32), 0, len(ramp) - 2)
    fr = (pos - i0)[..., None]
    rgb = ramp[i0] * (1 - fr) + ramp[i0 + 1] * fr
    glow = Image.new('L', big, 0)
    g = ImageDraw.Draw(glow)
    for (x0, y0, x1, y1, a) in shines:
        g.ellipse((x0 * SS, y0 * SS, x1 * SS, y1 * SS), fill=int(255 * a))
    gl = np.asarray(glow.filter(ImageFilter.GaussianBlur(0.9 * SS))).ravel()[wo].astype(np.float32)[..., None] / 255.0
    rgb = rgb + (255.0 - rgb) * gl * m[..., None]
    out = np.zeros((big[0] * big[1], 4), dtype=np.uint8)
    out[wo] = np.column_stack([np.clip(rgb, 0, 255), m * 255.0]).astype(np.uint8)
    return Image.fromarray(out.reshape(big[1], big[0], 4), 'RGBA').resize((W, H), Image.LANCZOS)


_SRC_SIG = {}


def honey_shapes(L, seed=7):
    """Honig am Kasten, nach der Vorlage des Nutzers: oben ein Saum, aus dem Tropfen verschiedener Laenge haengen - zwischen
    zwei Tropfen woelbt sich der Saum als Bogen nach oben; an beiden Seiten laeuft ein Band die Wand hinunter (es klebt an der
    Wand, sein innerer Rand ist wellig), aus seinen Ausbuchtungen haengen kleine Tropfen, am Ende ein grosser.
    -> (Vielecke, Glanzlichter)"""
    import math
    rnd = random.Random(seed)
    x0, y0, x1, y1 = L['box']
    top = y0 + 2.0
    room = max(24.0, L['head'] - y0 - 4.0)                       # so lang darf ein Tropfen oben werden
    mid = L['W'] / 2.0
    shapes, shines = [], []
    band = 6.0                                                   # Dicke des Saums zwischen den Tropfen

    def shine(x, w, y_top, ln):
        """Glanzlichter eines Tropfens: langes links im Tropfen, kleiner Punkt rechts, feiner Strich am Faden"""
        r = 0.5 * w
        by = y_top + ln - 1.25 * r
        shines.append((x - 0.34 * w, by - 0.9 * r, x - 0.14 * w, by + 0.55 * r, 0.9))
        shines.append((x + 0.14 * w, by + 0.1 * r, x + 0.27 * w, by + 0.5 * r, 0.45))
        if ln > 3.4 * w:
            shines.append((x - 0.13 * w, y_top + 0.22 * ln, x - 0.05 * w, y_top + 0.5 * ln, 0.42))

    # ---- oben: Stellen der Tropfen, dann Hohlkehlen bis zur halben Luecke zum Nachbarn (so entstehen die Boegen)
    xs = []
    xa = x0 + 60.0
    while xa < x1 - 60.0:
        w = rnd.uniform(17.0, 27.0)
        if abs(xa - mid) > L['logo_h'] * 1.5:                    # unter dem Logo kein Tropfen
            ln = rnd.choice((rnd.uniform(0.34, 0.5), rnd.uniform(0.55, 0.8), rnd.uniform(0.85, 1.0), rnd.uniform(0.9, 1.0))) * room
            xs.append([xa, w, max(ln, 2.3 * w)])
        xa += w + rnd.uniform(34.0, 86.0)
    shapes.append([(x0 + 8, top - 4), (x1 - 8, top - 4), (x1 - 8, top + band), (x0 + 8, top + band)])
    shines.append((x0 + 50, top + 1.0, x1 - 50, top + 2.6, 0.34))
    for i, (xa, w, ln) in enumerate(xs):
        gl = (xa - xs[i - 1][0]) if i > 0 and xa - xs[i - 1][0] < 150 else 70.0
        gr = (xs[i + 1][0] - xa) if i + 1 < len(xs) and xs[i + 1][0] - xa < 150 else 70.0
        rl = max(4.0, min(gl / 2.0 - 0.36 * w, 0.42 * ln, 30.0))
        rr = max(4.0, min(gr / 2.0 - 0.36 * w, 0.42 * ln, 30.0))
        shapes.append(drip_outline(xa, top + band - 1.0, w, ln, rl, rr))
        shine(xa, w, top + band - 1.0, ln)
    # ---- Seiten: Band an der Wand mit welligem Innenrand, Tropfen aus den Ausbuchtungen
    hgt = y1 - y0
    for wall, inward, frac in ((x0 + 2.0, 1.0, rnd.uniform(0.40, 0.56)), (x1 - 2.0, -1.0, rnd.uniform(0.50, 0.66))):
        yend = top + frac * hgt
        bumps = [(top + f_ * (yend - top), rnd.uniform(11.0, 15.0)) for f_ in (rnd.uniform(0.22, 0.32), rnd.uniform(0.52, 0.64))]
        ph = rnd.uniform(0.0, 6.0)

        def width(yy, bumps=bumps, ph=ph, yend=yend):
            t = (yy - top) / max(1e-6, yend - top)
            bw = 15.0 + 3.0 * math.sin(yy * 0.045 + ph) + 2.0 * math.sin(yy * 0.11 + 2.0 * ph) - 3.0 * t
            for by, amp in bumps:                                # Ausbuchtung: oben sanft, unten steiler (dort haengt der Tropfen)
                dz = yy - by
                bw += amp * math.exp(-(dz / (16.0 if dz < 0 else 7.0)) ** 2)
            bw = max(7.0, bw)
            e = (yy - (yend - 46.0)) / 46.0                      # zum Ende hin laeuft das Band weich in den Faden des grossen Tropfens
            if e > 0:
                e = min(1.0, e)
                e = e * e * (3.0 - 2.0 * e)
                bw = bw + (END_NECK - bw) * e
            return bw
        pts = [(wall - inward * 6.0, top - 4.0)]
        yy = top - 4.0
        while yy <= yend:
            pts.append((wall + inward * width(yy), yy))
            yy += 2.5
        pts += [(wall + inward * END_NECK, yend), (wall - inward * 6.0, yend)]
        shapes.append(pts)
        shines.append((wall + inward * 3.5 - 1.2, top + 14, wall + inward * 3.5 + 1.2, yend - 10, 0.36))
        # am Ende des Bands: der grosse Tropfen (so breit wie das Band, haengt an der Wand)
        wd = END_NECK / 0.72                                     # Faden des Tropfens = Ende des Bands (kein Absatz)
        cx = wall + inward * END_NECK * 0.5
        ln = rnd.uniform(52.0, 70.0)
        shapes.append(drip_outline(cx, yend - 2.0, wd, ln))
        shine(cx, wd, yend - 2.0, ln)
        # kleine Tropfen: haengen unten an den Ausbuchtungen, ihr Ansatz liegt IM Band
        for by, amp in bumps:
            wd = rnd.uniform(12.0, 15.0)
            cx = wall + inward * (width(by) - wd * 0.5 + 0.5)    # unter der Spitze der Ausbuchtung: haengt frei, klebt oben am Band
            ln = rnd.uniform(34.0, 50.0)
            shapes.append(drip_outline(cx, by - 1.0, wd, ln, 7.0 if inward > 0 else 0.0, 0.0 if inward > 0 else 7.0))
            shine(cx, wd, by - 1.0, ln)
    return shapes, shines


# ================================================================== Frutiger Aero (seit 0.140.0)
# Milchglas-Kasten, Glanzknoepfe, Glaskarten und Logo sind fertige Bilder (PIL) - einmal je Groesse und Zustand gezeichnet und
# zwischengespeichert; beim Neuzeichnen (jeder Hover-Wechsel zeichnet das ganze Menue neu) wird nichts gerechnet. Auf die Leinwand
# kommen sie DECKEND, das Stueck Hintergrund darunter ist eingerechnet: durchscheinende Bilder mischt Tk sonst bei jedem Neuzeichnen
# selbst (gemessen: neun Karten ~2,7 ms mehr je Neuzeichnen).
AERO_CARD_PAD = 8                # Rand um eine Karte (Schatten, Leuchten, Honigrand) - hoechstens der halbe Abstand der Kacheln
AERO_BTN_PAD = 4                 # Rand um einen Knopf (Schatten)
_AERO_TPL = {}                   # Vorlagen (PIL-RGBA) je (Art, Groesse, Zustand); zuletzt benutzte am Ende
_AERO_TPL_MAX = 80
_AERO_PH_MAX = 96                # deckende Bilder je Startmenue (je Vorlage, Lage und Hintergrund)


def _th():
    """Design des Startmenues: 'dark', 'light' oder 'aero' (andere Namen wie bisher: 'light')."""
    from . import ui
    return ui.THEME_NAME if ui.THEME_NAME in SM_COLORS else 'light'


def _aero_sig():
    """Pruefsumme von hc/aero.py (Farben und Formen des Glases) - gehoert in den Schluessel des Startmenue-Bilds."""
    s = _SRC_SIG.get('aero')
    if s is None:
        import hashlib
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'aero.py'), 'rb') as f:
                s = hashlib.sha1(f.read().replace(b'\r\n', b'\n')).hexdigest()[:16]
        except OSError:
            s = '-'
        _SRC_SIG['aero'] = s
    return s


def _tpl(tkey, build):
    """Vorlage aus dem Zwischenspeicher (zuletzt benutzte ans Ende), sonst build() -> PIL-RGBA"""
    im = _AERO_TPL.pop(tkey, None)
    if im is None:
        im = build()
    _AERO_TPL[tkey] = im
    while len(_AERO_TPL) > _AERO_TPL_MAX:
        _AERO_TPL.pop(next(iter(_AERO_TPL)))
    return im


def _rr(w, h, box, r, ss=3, width=0):
    """Weiche Maske (L, w x h) eines abgerundeten Rechtecks box = (x0, y0, x1, y1), ss-fach ueberabgetastet; width > 0: nur sein
    Rand (Breite in Pixeln)."""
    from PIL import Image, ImageDraw
    m = Image.new('L', (int(w) * ss, int(h) * ss), 0)
    x0, y0, x1, y1 = box
    if x1 - x0 > 1 and y1 - y0 > 1:
        r = max(0.0, min(float(r), (x1 - x0) / 2.0, (y1 - y0) / 2.0)) * ss
        b = (x0 * ss, y0 * ss, x1 * ss - 1, y1 * ss - 1)
        if width:
            ImageDraw.Draw(m).rounded_rectangle(b, radius=r, outline=255, width=max(1, int(round(width * ss))))
        else:
            ImageDraw.Draw(m).rounded_rectangle(b, radius=r, fill=255)
    return m.reduce(ss)


def _vfade(w, h, f):
    """Senkrechte Maske (L, w x h): Zeile y bekommt die Deckkraft f(y) (0..1)."""
    from PIL import Image
    col = Image.new('L', (1, h))
    col.putdata([int(255 * max(0.0, min(1.0, f(y)))) for y in range(h)])
    return col.resize((w, h), Image.NEAREST)


def aero_glass(base, L, C):
    """Kasten des Startmenues als Milchglas ueber dem Hintergrundbild base (PIL-RGB, ganzes Fenster): das Bild darunter weich-
    gezeichnet, weisser Schleier (C['box']), oben ein Glanz und schraege Lichtstreifen, innen 1 px heller Rand (oben kraeftig),
    aussen 1 px dunkleres Blau, darunter ein weicher Schatten (Recherche Frutiger Aero, Glas-Panel). Gerechnet wird nur im
    Ausschnitt um den Kasten. -> PIL-RGB"""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    W, H = base.size
    x0, y0, x1, y1 = L['box']
    pad = 32
    ax0, ay0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
    ax1, ay1 = min(W, int(math.ceil(x1)) + pad), min(H, int(math.ceil(y1)) + pad)
    rw, rh = ax1 - ax0, ay1 - ay0
    if rw < 64 or rh < 64:
        return base
    reg = base.crop((ax0, ay0, ax1, ay1))
    b = (x0 - ax0 + 3, y0 - ay0 + 3, x1 - ax0 - 3, y1 - ay0 - 3)      # wie der Kasten in Hell/Dunkel: 3 px eingerueckt, Radius 22
    r = 22.0
    bw, bh = b[2] - b[0], b[3] - b[1]
    M = _rr(rw, rh, b, r, ss=2)
    # Milchglas: auf 1/4 verkleinert weichgezeichnet (wirkt wie ~20 px Unschaerfe, kostet einen Bruchteil), weisser Schleier
    glass = reg.reduce(4).filter(ImageFilter.GaussianBlur(5)).resize((rw, rh), Image.BICUBIC)
    vc, va = C['box']
    glass = Image.blend(glass, Image.new('RGB', (rw, rh), tuple(vc)), va)
    # Glanz: oben ein weisser Verlauf (34 % -> 0 % bis 42 % der Hoehe) und schraege Lichtstreifen (5-9 %)
    light = _vfade(rw, rh, lambda y: 0.34 * (1.0 - (y - b[1]) / (bh * 0.42)) if y >= b[1] else 0.0)
    bands = Image.new('L', (rw, rh), 0)
    d = ImageDraw.Draw(bands)
    k = bh * 0.55                                                 # Neigung der Streifen
    for fx, fw, a in ((0.06, 0.15, 0.09), (0.25, 0.045, 0.08), (0.64, 0.09, 0.05)):
        xa = b[0] + bw * fx
        d.polygon([(xa + k, b[1]), (xa + k + bw * fw, b[1]), (xa + bw * fw, b[3]), (xa, b[3])], fill=int(255 * a))
    light = ImageChops.add(light, bands.filter(ImageFilter.GaussianBlur(10)))
    glass.paste((255, 255, 255), (0, 0, rw, rh), light)
    # weicher Schatten (nur ausserhalb des Kastens), dann das Glas
    sh = Image.new('L', (rw, rh), 0)
    sh.paste(M, (0, 5))
    sh = ImageChops.multiply(sh.filter(ImageFilter.GaussianBlur(10)), ImageChops.invert(M)).point(lambda v: v * 34 // 100)
    reg.paste((14, 52, 96), (0, 0, rw, rh), sh)
    reg.paste(glass, (0, 0), M)
    # Raender: aussen dunkleres Blau, innen Weiss (oben kraeftig, nach unten schwaecher)
    reg.paste((50, 110, 168), (0, 0, rw, rh), _rr(rw, rh, b, r, ss=2, width=1).point(lambda v: v * 62 // 100))
    inner = _rr(rw, rh, (b[0] + 1, b[1] + 1, b[2] - 1, b[3] - 1), r - 1, ss=2, width=1.5)
    reg.paste((255, 255, 255), (0, 0, rw, rh),
              ImageChops.multiply(inner, _vfade(rw, rh, lambda y: 0.95 - 0.6 * (y - b[1]) / max(1.0, bh))))
    out = base.copy()
    out.paste(reg, (ax0, ay0))
    return out


def aero_card(w, h, state='n'):
    """Glaskarte einer Projekt-Kachel w x h: Verlauf Weiss -> Hellblau, rund, Glanzbogen oben, heller Innenrand, weicher Schatten;
    state 'hot' = unter der Maus (blauer Rand, blaues Leuchten), 'sel' = gewaehlt (Honigrand 4 px um die Kachel wie in
    Hell/Dunkel). -> PIL-RGBA mit AERO_CARD_PAD Rand rundum"""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    from . import aero
    P = AERO_CARD_PAD
    w, h = max(32, int(w)), max(32, int(h))
    W, H = w + 2 * P, h + 2 * P
    r = 12.0
    out = Image.new('RGBA', (W, H), (0, 0, 0, 0))

    def put(color, mask):
        lay = Image.new('RGBA', (W, H), tuple(color) + (0,))
        lay.putalpha(mask)
        out.alpha_composite(lay)
    m = _rr(W, H, (P, P, P + w, P + h), r)
    sh = Image.new('L', (W, H), 0)
    sh.paste(m, (0, 2))
    put((16, 48, 88), sh.filter(ImageFilter.GaussianBlur(3)).point(lambda v: v * (22 if state == 'n' else 30) // 100))
    if state != 'n':                                              # Leuchten um die Karte
        g = _rr(W, H, (P - 4, P - 4, P + w + 4, P + h + 4), r + 4).filter(ImageFilter.GaussianBlur(2.2))
        put((93, 196, 240) if state == 'hot' else (255, 190, 30), g.point(lambda v: v * 60 // 100))
    if state == 'sel':                                            # Honigrand als Gel (hell oben, satt unten)
        ring = aero.rows_img(W, aero.vgrad(H, ((0, '#ffe27a'), (0.5, '#fcb101'), (1, '#e39400')))).convert('RGBA')
        ring.putalpha(_rr(W, H, (P - 4, P - 4, P + w + 4, P + h + 4), r + 4))
        out.alpha_composite(ring)
    put(aero.hx({'n': '#a9d2ef', 'hot': '#3f9be0', 'sel': '#c98a00'}[state]), m)
    e = 2 if state == 'hot' else 1
    inner = _rr(W, H, (P + e, P + e, P + w - e, P + h - e), r - e)
    stops = (((0, '#ffffff'), (0.5, '#edf7ff'), (1, '#d4eafb')) if state == 'hot' else
             ((0, '#ffffff'), (0.5, '#f3f9fe'), (1, '#ddeefa')))
    body = aero.rows_img(W, [(255, 255, 255)] * P + aero.vgrad(h, stops) + [(221, 238, 250)] * P).convert('RGBA')
    body.putalpha(inner)
    out.alpha_composite(body)
    gh = h * 0.40                                                 # Glanzbogen: oben, Unterkante als flache Ellipse
    gl = Image.new('L', (W * 3, H * 3), 0)
    ImageDraw.Draw(gl).ellipse(((P - 0.3 * w) * 3, (P - 1.3 * gh) * 3, (P + 1.3 * w) * 3, (P + gh) * 3), fill=255)
    gl = ImageChops.multiply(gl.reduce(3), inner)
    put((255, 255, 255), ImageChops.multiply(gl, _vfade(W, H, lambda y: 0.45 - 0.4 * (y - P) / gh if P <= y < P + gh else 0.0)))
    ring = ImageChops.subtract(inner, _rr(W, H, (P + e + 1, P + e + 1, P + w - e - 1, P + h - e - 1), r - e - 1))
    put((255, 255, 255), ImageChops.multiply(ring, _vfade(W, H, lambda y: 0.9 - 0.9 * (y - P) / (h * 0.6))))
    return out


def aero_button(w, h, style='normal', state=''):
    """Glanzknopf des Startmenues w x h: style 'normal' (Glas), 'honey' (gelbes Gel), 'danger' (Glas, unter der Maus rotes Gel);
    state '' / 'hot' (unter der Maus) / 'off' (gesperrt: blasses Glas). -> PIL-RGBA, AERO_BTN_PAD Rand rundum (weicher Schatten)"""
    from . import aero
    w, h = max(8, int(w)), max(8, int(h))
    if state == 'off':
        st = 'normal'
    elif style == 'danger':
        st = ('color', '#d9453a', True) if state == 'hot' else 'normal'
    elif style == 'honey':
        st = 'honey_hot' if state == 'hot' else 'honey'
    elif style == 'green':                                       # dezentes gruenes Gel („Zurück zum Modell“, 0.161.1)
        st = ('color', '#a8dcb3', state == 'hot')
    else:
        st = 'hover' if state == 'hot' else 'normal'
    edge = aero.hx(aero.STYLES[st][1]) if isinstance(st, str) else tuple(int(v) for v in aero.color_style(st[1], True)[1])
    r = min(h / 2.0 - 0.5, max(3.0, h * 0.3))
    im = aero.button_img(w, h, st, edge, r=r).convert('RGBA')      # Grund = Randfarbe: keine dunklen Saeume an der Kante
    a = aero.rmask(w, h, r)
    im.putalpha(a.point(lambda v: v // 2) if state == 'off' else a)
    return aero.shadowed(im, alpha=0.10 if state == 'off' else 0.30, blur=1.6, off=1, pad=AERO_BTN_PAD)[0]


def aero_logo(height):
    """Logo des Aero-Designs (assets/styles/frutiger_aero/honeycad_logo_breit.png) in der Hoehe height mit weichem Schatten.
    -> PIL-RGBA (Rand rundum gleich: mittig gesetzt steht das Logo wie in Hell/Dunkel)"""
    from PIL import Image
    from . import aero
    src = aero.source(aero.LOGO, box=1024)
    f = height / float(src.height)
    im = src.resize((max(1, int(round(src.width * f))), max(1, int(height))), Image.LANCZOS)
    blur = max(1.5, height / 45.0)
    return aero.shadowed(im, alpha=0.32, blur=blur, off=2, pad=int(blur * 2.5) + 3)[0]


def clean_name(name):
    """Projektname als Dateiname: verbotene Zeichen weg, Leerraum gestutzt, hoechstens 60 Zeichen."""
    s = ''.join(' ' if ch in BAD_CHARS or ord(ch) < 32 else ch for ch in str(name))
    s = ' '.join(s.split()).strip(' .')
    return s[:60].rstrip(' .')


def roman(n):
    """Roemische Zahl (1 -> I, 4 -> IV, 14 -> XIV ...)"""
    out = ''
    for v, t in ((1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'),
                 (5, 'V'), (4, 'IV'), (1, 'I')):
        while n >= v:
            out += t
            n -= v
    return out


def random_name(folder, lang='de', rnd=None, tries=20):
    """Zufaelliger Projektname, den es im Ordner noch nicht gibt (wie bei Tinkercad). Gibt es einen gewuerfelten Namen schon,
    wird neu gewuerfelt; nur zur Absicherung (alle Versuche vergeben) bekommt der letzte eine roemische Zahl: "... II", "... III"."""
    rnd = rnd or random
    adj, noun, extra = NAMES_EN if lang == 'en' else NAMES_DE
    name = ''
    for _k in range(max(1, tries)):
        name = '%s %s' % (rnd.choice(adj), rnd.choice(noun))
        if rnd.randint(1, 10) <= EXTRA_OF_10:
            name += ' ' + rnd.choice(extra)
        if not name_taken(folder, name):
            return name
    for n in range(2, 4000):
        cand = '%s %s' % (name, roman(n))
        if not name_taken(folder, cand):
            return cand
    return 'Projekt %d' % int(time.time())


# ---------------------------------------------------------------- Projektordner (seit 0.98.0)
# Jedes Projekt hat seinen eigenen Ordner:  Modelle/<Name>/<Name>.honeycad, daneben preview.png (Vorschaubild) und verlauf.dat
# (Verlauf, hc.histstore). Bis 0.97.0 lagen alle Projekte lose in Modelle, die Vorschaubilder in Modelle/.vorschau.
PREVIEW = 'preview.png'


def project_path(folder, name):
    """Pfad der Projektdatei eines Projekts mit diesem Namen"""
    return os.path.join(folder, name, name + '.honeycad')


def name_taken(folder, name):
    return os.path.exists(os.path.join(folder, name)) or os.path.exists(os.path.join(folder, name + '.honeycad'))


def own_folder(path):
    """Liegt die Projektdatei in ihrem eigenen Ordner (Ordner heisst wie die Datei)?"""
    if not path:
        return False
    stem = os.path.splitext(os.path.basename(path))[0]
    return os.path.normcase(os.path.basename(os.path.dirname(os.path.abspath(path)))) == os.path.normcase(stem)


def thumb_path(path):
    """Vorschaubild eines Projekts: preview.png in seinem Ordner. Fuer eine lose Datei (nicht im eigenen Ordner): None."""
    return os.path.join(os.path.dirname(os.path.abspath(path)), PREVIEW) if own_folder(path) else None


def hist_path(path):
    """Verlaufsdatei eines Projekts (verlauf.dat in seinem Ordner) oder None fuer eine lose Datei"""
    from . import histstore
    return os.path.join(os.path.dirname(os.path.abspath(path)), histstore.NAME) if own_folder(path) else None


def migrate_projects(folder):
    """Lose Projektdateien (Stand bis 0.97.0) in eigene Ordner umziehen: <Name>.honeycad -> <Name>/<Name>.honeycad, ihr Bild aus
    .vorschau -> <Name>/preview.png. Danach verschwindet .vorschau (dort lagen nur Vorschaubilder, sie entstehen von selbst neu).
    Es wird nur verschoben, keine Projektdatei wird geloescht oder ueberschrieben. -> {alter Pfad: neuer Pfad}"""
    moved = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return moved
    old_thumbs = os.path.join(folder, '.vorschau')
    for f in names:
        src = os.path.join(folder, f)
        if not (f.lower().endswith('.honeycad') and os.path.isfile(src)):
            continue
        stem = os.path.splitext(f)[0]
        name, n = stem, 1
        while os.path.exists(os.path.join(folder, name)):        # ein Ordner (oder eine Datei) dieses Namens ist schon da
            n += 1
            name = '%s (%d)' % (stem, n)
        try:
            os.makedirs(os.path.join(folder, name))
            dst = project_path(folder, name)
            os.replace(src, dst)
            moved[src] = dst
            t0 = os.path.join(old_thumbs, stem + '.png')
            if os.path.isfile(t0):
                os.replace(t0, os.path.join(folder, name, PREVIEW))
        except OSError:
            continue
    if os.path.isdir(old_thumbs):                                # uebrig gebliebene Vorschaubilder (Projekt laengst weg) und der Ordner selbst
        try:
            for f in os.listdir(old_thumbs):
                if f.lower().endswith(('.png', '.tmp')):
                    os.remove(os.path.join(old_thumbs, f))
            os.rmdir(old_thumbs)
        except OSError:
            pass
    return moved


def list_projects(folder):
    """Projekte im Ordner (je eines in seinem eigenen Unterordner), neueste zuerst -> [dict(path, name, mtime, size)].
    Lose .honeycad-Dateien direkt im Ordner zaehlen mit, bis migrate_projects sie umgezogen hat."""
    out = []
    try:
        for f in os.listdir(folder):
            p = os.path.join(folder, f)
            if f.startswith(('.', '_')):
                continue
            if os.path.isdir(p):
                p = os.path.join(p, f + '.honeycad')
                if not os.path.isfile(p):
                    continue
                name = f
            elif f.lower().endswith('.honeycad') and os.path.isfile(p):
                name = os.path.splitext(f)[0]
            else:
                continue
            st = os.stat(p)
            out.append(dict(path=p, name=name, mtime=st.st_mtime, size=st.st_size))
    except OSError:
        pass
    out.sort(key=lambda d: -d['mtime'])
    return out


class ProjectMixin:
    """Projekte in der App: Fensterzustand, Name, automatisches Speichern, Startmenue."""

    def _proj_init(self, projects=False):
        self._projects = bool(projects)          # True beim normalen Programmstart; Tests legen die App ohne an
        self._auto_job = None
        self._auto_last = 0.0                    # Dauer des letzten Speicherns
        self._auto_next = 0.0
        self._auto_bg = None                    # laeuft gerade ein Speichern nebenher?
        self._thumb_time = 0.0
        self._thumb_dirty = False
        self._sm = None
        self._chip = None
        self._chip_editing = False
        from . import i18n as _i18n
        self._lang_built = _i18n.LANG            # in dieser Sprache ist die Oberflaeche aufgebaut
        self._chip_build()
        self._auto_schedule()

    # ------------------------------------------------------------------ Fensterzustand
    def _win_restore(self):
        st = self.settings
        try:
            g = st.get('win_geometry')
            if isinstance(g, str) and 'x' in g:
                self.geometry(g)
            if st.get('win_zoomed'):
                self.state('zoomed')
        except Exception:   # noqa
            pass

    def _win_remember(self):
        """Merken, ob das Fenster maximiert ist (und sonst seine Groesse und Lage)."""
        try:
            from . import ui
            z = self.state() == 'zoomed'
            self.settings['win_zoomed'] = bool(z)
            if not z and self.state() == 'normal':
                self.settings['win_geometry'] = self.geometry()
            ui.save_settings(self.settings)
        except Exception:   # noqa
            pass

    # ------------------------------------------------------------------ Name
    def project_name(self):
        from . import i18n
        return os.path.splitext(os.path.basename(self.path))[0] if self.path else i18n.T('Unbenannt')

    def _proj_dir(self):
        return self._dir()

    def project_new(self):
        """Neues, leeres Projekt mit zufaelligem Namen - wird sofort gespeichert. -> Pfad oder None"""
        from . import i18n
        if not self._wechsel_ok():
            return None
        folder = self._proj_dir()
        p = project_path(folder, random_name(folder, i18n.LANG))
        self._hist_reset()
        self.objs, self.sel, self.path = [], [], None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._selection_changed()
        self.set_plane(self.plane_default(), save=False)         # neue Modelle bekommen die gespeicherte Arbeitsplatte
        if not self._write(p):
            self._set_dirty(False)
            return None
        self.path = p
        self._set_dirty(False)
        self._thumb_dirty = True
        self._hist_flush()
        self.view_home() if hasattr(self, 'view_home') else None
        self.hint('Neues Projekt „%s“ angelegt und gespeichert - jede Änderung wird automatisch gesichert' % self.project_name())
        return p

    def _wechsel_ok(self):
        """Vor dem Wechsel in ein anderes Projekt: Offenes sichern. Ist das automatische Speichern aus oder ging es nicht, wird der Nutzer gefragt
        (bis 0.190.1 war die Arbeit dann ohne Rueckfrage weg). -> False: hier bleiben"""
        self._live_finish()
        return self._auto_flush() or not self._projects or self._confirm_discard()

    def project_open(self, p):
        """Projekt laden. -> True / False"""
        from . import busy
        from tkinter import messagebox
        if not self._wechsel_ok():
            return False
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            objs, plane = self._szene_lesen(p)
        except busy.Cancelled:
            self.hint('Öffnen abgebrochen')
            return False
        except Exception as ex:  # noqa
            messagebox.showerror('Öffnen', 'Datei konnte nicht gelesen werden:\n%s' % ex)
            return False
        finally:
            self.configure(cursor='')
        self._hist_reset()
        self.objs, self.sel, self.path = objs, [], p
        self._hist_load()                                        # Verlauf aus dem Projektordner (verlauf.dat)
        self.set_plane(plane, save=False)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._set_dirty(False)
        self._selection_changed()
        self.view_fit()
        return True

    def project_rename(self, new):
        """Projekt umbenennen: sein Ordner und die Projektdatei darin bekommen den neuen Namen (Vorschaubild und Verlauf liegen im
        Ordner und ziehen mit). -> True / False (Hinweis in der Statuszeile)"""
        name = clean_name(new)
        if not name:
            self.hint('Der Name darf nicht leer sein')
            return False
        old = self.path
        if not old or not os.path.isfile(old):                   # noch nie gespeichert: als neues Projekt anlegen
            p = project_path(self._proj_dir(), name)
            if name_taken(self._proj_dir(), name):
                self.hint('Ein Projekt mit dem Namen „%s“ gibt es schon' % name)
                return False
            if not self._write(p):
                return False
            self.path = p
            self._set_dirty(False)
            self._thumb_dirty = True
            self._hist_flush()
            self.hint('Projekt heißt jetzt „%s“' % name)
            return True
        if os.path.splitext(os.path.basename(old))[0] == name:
            return True
        own = own_folder(old)
        d_old = os.path.dirname(os.path.abspath(old))
        root = os.path.dirname(d_old) if own else d_old
        d_new = os.path.join(root, name) if own else d_old
        p = os.path.join(d_new, name + '.honeycad')
        only_case = os.path.normcase(os.path.abspath(old)) == os.path.normcase(os.path.abspath(p))
        if not only_case and (os.path.exists(d_new) if own else os.path.exists(p)):
            self.hint('Ein Projekt mit dem Namen „%s“ gibt es schon' % name)
            return False
        try:
            self._auto_flush()
            if own:
                os.replace(old, os.path.join(d_old, name + '.honeycad'))     # erst die Datei im Ordner, dann der Ordner
                try:
                    os.replace(d_old, d_new)
                except OSError:
                    os.replace(os.path.join(d_old, name + '.honeycad'), old)
                    raise
            else:
                os.replace(old, p)
            self.path = p
            if self._hist_loaded:
                self._hist_loaded = hist_path(p)
            if self._hist_store is not None:                     # die Verlaufsdatei ist mit umgezogen (Staende werden von dort nachgeladen)
                self._hist_store.path = hist_path(p) or self._hist_store.path
            self._update_title()
        except OSError as ex:
            self.hint('Umbenennen ging nicht: %s' % ex)
            return False
        self.hint('Projekt heißt jetzt „%s“' % name)
        return True

    # ------------------------------------------------------------------ automatisch speichern
    def autosave_on(self):
        return bool(self.settings.get('autosave', True))

    def _write(self, p):
        """Szene sicher schreiben: erst in eine Nachbardatei, dann ersetzen (bei Stromausfall bleibt die alte Datei ganz)."""
        self._auto_wait()
        ex = self._write_file(p, self.objs, self.plane)
        if ex:
            self.hint('Speichern ging nicht: %s' % ex)
        return not ex

    @staticmethod
    def _write_file(p, objs, plane):
        """-> None oder was schiefging (jeder Faden)"""
        from . import scene as sc
        tmp = p + '.tmp'
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            sc.save_scene(tmp, objs, plane)
            os.replace(tmp, p)
        except Exception as ex:   # noqa
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            return str(ex) or repr(ex)

    # Grosse Entwuerfe werden nebenher gesichert (0.190.0): Bis 0.189.1 stand das Programm nach jeder Aenderung an einem Netz mit
    # 2.5 Millionen Dreiecken 2.8 s still. Der Stand wird als Kopie festgehalten (die Netze selbst werden nie veraendert, nur ersetzt).
    def _auto_big(self):
        """Dauert das Speichern so lange, dass man es merkt? (Jedes Teil zaehlt wie 100 Dreiecke: auch 1500 kleine brauchen 0.16 s.
        Auf langsamen Festplatten merkt man auch kleine Entwuerfe: save_scene wartet, bis die Datei wirklich auf der Platte steht)"""
        n, todo = 0, list(self.objs)
        while todo:
            o = todo.pop()
            n += 100 + (len(o.base) if o.base else 0)
            todo += o.children or ()
        return n > 50000 or self._auto_last > 0.05

    def _auto_start(self):
        import sys
        import threading
        plan = None if self._live_open() else self._hist_plan()  # offenes Generator-Fenster: siehe _auto_flush
        job = dict(p=self.path, objs=[o.clone() for o in self.objs], plane=self.plane, sig=self._state_sig(), n=self._dirty_n, t=time.perf_counter(),
                   plan=plan if isinstance(plan, dict) else None, why='abgebrochen', hist=False)

        def run():
            try:
                job['why'] = self._write_file(job['p'], job['objs'], job['plane'])
                if not job['why'] and job['plan'] is not None:
                    job['hist'] = self._hist_write(job['plan'])
            except Exception as ex:   # noqa - der Verlauf wird beim naechsten Mal nachgeholt
                print('Verlauf:', repr(ex), file=sys.stderr)
            job['t'] = time.perf_counter() - job['t']
        job['thread'] = threading.Thread(target=run, name='speichern')
        self._auto_bg = job
        job['thread'].start()
        self.after(40, self._auto_poll)

    def _auto_poll(self):
        job = self._auto_bg
        if job is not None:
            if job['thread'].is_alive():
                self.after(40, self._auto_poll)
            else:
                self._auto_wait()

    def _auto_wait(self):
        """Laeuft ein Speichern nebenher: zu Ende bringen (vor allem, was dieselben Dateien anfasst)"""
        job, self._auto_bg = getattr(self, '_auto_bg', None), None
        if job is None:
            return
        job['thread'].join()
        self._auto_last = job['t']
        # niemand wartet darauf: nur bei grossen Dateien eine Pause, damit nicht dauernd geschrieben wird
        self._auto_next = time.perf_counter() + (min(60.0, 10.0 * job['t']) if job['t'] > 0.5 or job['why'] else 0.0)
        if job['why']:
            self.hint('Speichern ging nicht: %s' % job['why'])
            return
        if job['plan'] is not None:
            self._hist_done(job['plan'], job['hist'])
        self._thumb_dirty = True
        if self._dirty_n == job['n'] and self._state_sig() == job['sig']:
            self._set_dirty(False)
        else:
            self._saved_sig = job['sig']                         # inzwischen weitergearbeitet: bleibt offen

    def _auto_flush(self):
        """Jetzt speichern, falls etwas offen ist (vor Wechsel des Projekts, vor dem Beenden). -> True, wenn nichts mehr offen ist"""
        self._auto_wait()
        if not self.dirty and self._projects and self.path and getattr(self, '_hist_win', None) is None \
                and getattr(self, '_saved_sig', None) not in (None, self._state_sig()):
            self._set_dirty(True)                                # Netz (0.184.3): geaendert, ohne dass es jemand gemeldet hat
        if not (self.autosave_on() and self.path and self.dirty):
            return not self.dirty
        if getattr(self, '_hist_win', None) is not None:         # Verlauf-Rueckblick offen: erst den Entwurf zurueck - sonst
            self._hist_close()                                   # landete der angesehene alte Stand in der Datei (seit 0.139.1)
        t0 = time.perf_counter()
        if not self._write(self.path):
            return False
        if not self._live_open():                                # offenes Generator-Fenster: der Verlauf bekommt das Ergebnis, nicht
            self._hist_flush()                                   # jeden Zwischenschritt. Sonst: neue Staende in die Datei daneben
        self._auto_last = time.perf_counter() - t0
        self._set_dirty(False)
        self._thumb_dirty = True
        return True

    # Was sich aendert, OHNE dass push_undo gerufen wird (weitere Schritte im selben Rueckgaengig-Schritt), muss selbst "ungespeichert"
    # melden: das Autosichern laeuft mittendrin und setzt "gespeichert" - bis 0.184.2 ging alles danach beim Schliessen verloren.
    def _live_changed(self):
        """Ein offenes Generator-Fenster hat das Teil im Entwurf neu gebaut (oder zurueckgenommen): ungespeichert, gleich sichern"""
        now = time.perf_counter()
        if not self.dirty:
            self._live_t0 = now                                  # seit wann steht etwas nicht in der Datei?
        self._set_dirty(True)
        self._auto_next = max(self._auto_next, min(now + LIVE_REST_S, getattr(self, '_live_t0', now) + LIVE_MAX_S))

    def _live_open(self):
        """Ist ein Generator-Fenster offen, in dem schon etwas verstellt wurde? (nur ansehen haelt den Verlauf nicht auf)"""
        return any(getattr(self, w + '_win', None) is not None and getattr(self, w + '_changed', False) for w in ('_mech', '_sign', '_chain'))

    def _gen_zu(self, teile=None):
        """Offene Generator-Fenster (teile: nur das eines dieser Teile) wie mit „Fertig“ schliessen: eine wartende Aenderung oder eine laufende
        Rechnung kommt noch in den Entwurf"""
        for g in ('_mech', '_sign', '_chain'):
            if getattr(self, g + '_win', None) is not None and (teile is None or getattr(self, g + '_id') in [o.id for o in teile]):
                getattr(self, g + '_close')(keep=True)

    def _gen_spaeter(self, job, uebernehmen):
        """Zeitgeber eines Generator-Fensters (seine Nummer steht in self.<job>): das neue Teil kommt in den Entwurf. Mitten in einer Rechnung
        laufen Zeitgeber weiter; dann erst danach - sonst steckte beim Gruppieren das alte Teil in der Gruppe und das neue lag daneben"""
        from . import busy
        if busy.active():
            setattr(self, job, self.after(100, lambda: self._gen_spaeter(job, uebernehmen)))
        else:
            setattr(self, job, None)
            uebernehmen()

    def _live_finish(self):
        """Vor Beenden, neuem oder anderem Projekt: offene Generator-Fenster schliessen, ein noch nicht abgelegtes Teil zuruecknehmen"""
        self._gen_zu()
        if getattr(self, 'place', None):
            self._place_cancel()
        if getattr(self, 'dupl', None) is not None:
            self._dupl_off()                                     # Duplikation: eine getippte Zahl zaehlt noch

    def _state_sig(self):
        """Kennung des Entwurfs (Objekte und ihre Fassung) fuer das Netz in _auto_flush"""
        return tuple((o.id, o.version) for o in self.objs)

    def _auto_schedule(self):
        try:
            self._auto_job = self.after(AUTOSAVE_MS, self._auto_tick)
        except Exception:   # noqa
            self._auto_job = None

    def _auto_tick(self):
        self._auto_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:   # noqa
            return
        from . import tkdel
        tkdel.clear()
        try:
            now = time.perf_counter()
            from . import busy                                   # nicht mitten im Ziehen, Platzieren oder Rechnen: danach ist es noch offen
            if self._projects and self.autosave_on() and self.path and not getattr(self, 'drag', None) and now >= self._auto_next \
                    and not getattr(self, 'place', None) and not busy.active() \
                    and getattr(self, '_hist_win', None) is None and self._auto_bg is None:    # nicht waehrend des Verlauf-Rueckblicks (seit 0.139.1)
                if self.dirty:
                    if self._auto_big():
                        self._auto_start()
                    else:
                        self._auto_flush()
                        # nicht oefter speichern, als es das Arbeiten vertraegt (Pause = 10 x Dauer des Speicherns)
                        self._auto_next = time.perf_counter() + min(60.0, 10.0 * self._auto_last)
                elif self._thumb_dirty and now - self._thumb_time > THUMB_EVERY_S:
                    self.thumb_update()
        except Exception:   # noqa
            pass
        self._auto_schedule()

    def autosave_set(self, on):
        from . import ui
        self.settings['autosave'] = bool(on)
        ui.save_settings(self.settings)
        self.hint('Automatisches Speichern eingeschaltet' if on else 'Automatisches Speichern ausgeschaltet - Speichern mit Strg+S')

    # ------------------------------------------------------------------ Vorschaubild
    def thumb_render(self, objs, plane=None, size=THUMB_SIZE):
        """Vorschaubild einer Szene: Objekte mittig, schraeg von vorn, ohne Raster, mit DURCHSICHTIGEM Grund (passt auf helle
        und dunkle Kacheln): einmal vor Schwarz, einmal vor Weiss gezeichnet, daraus Farbe und Deckkraft. -> PIL-Bild RGBA oder None"""
        import numpy as np
        from PIL import Image
        from . import render
        vis = [o for o in objs if not o.hidden]
        if not vis:
            return None
        cam = render.Camera()
        cam.yaw, cam.pitch = -50.0, 30.0
        cam.set_size(size[0], size[1])
        los, his = zip(*(o.aabb() for o in vis))
        cam.fit([min(l[i] for l in los) for i in range(3)], [max(h[i] for h in his) for i in range(3)])
        cam.dist *= 0.74                                         # das Objekt soll die Kachel gut fuellen
        cam.set_size(size[0], size[1])
        X = np.array([[(l, h)[i >> k & 1][k] for k in range(3)] for l, h in zip(los, his) for i in range(8)], float)
        for _i in range(20):                                     # volle Druckplatte: nichts darf aus dem Bild ragen (bis 0.191.0 fehlte unten ein Stueck)
            v = (X - cam.eye) @ np.array([cam.r, cam.u, cam.f]).T
            q = v[:, :2] / np.maximum(v[:, 2:], 1.0)
            lo, hi, half = q.min(0), q.max(0), 0.5 * np.array(size) / cam.k
            if max(hi.max(initial=-1, where=hi > 0.98 * half), (-lo).max(initial=-1, where=-lo > 0.98 * half)) < 0:
                break
            m = 0.5 * (lo + hi) * cam.dist
            cam.target = [cam.target[i] + m[0] * cam.r[i] + m[1] * cam.u[i] for i in range(3)]
            cam.dist *= max(1.0, float((0.5 * (hi - lo) / (0.96 * half)).max()))
            cam.update()
        plane = plane if plane is not None else self.plane
        g = getattr(self, 'gpu', None)
        try:
            if g is not None:
                keep = {k: getattr(g, k) for k in ('wire', 'vmode', 'xray', 'draw_edges', 'interacting', 'decals', 'hole_alpha') if hasattr(g, k)}
                try:
                    g.wire, g.vmode, g.xray, g.draw_edges, g.interacting, g.decals, g.hole_alpha = False, 0, False, True, False, [], 255
                    pair = [np.asarray(g.render(cam, vis, set(), plane, 10, grid=False, gizmo=False, bg=c).convert('RGB'), dtype=np.float32)
                            for c in ('#000000', '#ffffff')]
                finally:
                    for k, v in keep.items():
                        setattr(g, k, v)
                    try:
                        self.request_redraw()
                    except Exception:   # noqa
                        pass
            else:
                return self.renderer.render_pil(cam, vis, set(), plane, 10, ss=1, lod=False, gizmo=False, regions=None).convert('RGBA')
        except Exception:   # noqa
            return None
        B, Wt = pair
        alpha = np.clip(1.0 - (Wt - B).mean(axis=2) / 255.0, 0.0, 1.0)
        rgb = np.where(alpha[..., None] > 0.02, np.clip(B / np.maximum(alpha[..., None], 0.02), 0, 255), 0.0)
        return Image.fromarray(np.dstack([rgb, alpha[..., None] * 255.0]).astype(np.uint8), 'RGBA')

    def thumb_update(self):
        """Vorschaubild des offenen Projekts neu schreiben."""
        self._thumb_time = time.perf_counter()
        self._thumb_dirty = False
        if not self.path:
            return False
        tp = thumb_path(self.path)
        if tp is None:                                           # lose Datei ausserhalb eines Projektordners: kein Vorschaubild
            return False
        try:
            img = self.thumb_render(self.objs)
            if img is None:
                if os.path.isfile(tp):
                    os.remove(tp)
                return False
            os.makedirs(os.path.dirname(tp), exist_ok=True)
            img.save(tp + '.tmp', 'PNG')
            os.replace(tp + '.tmp', tp)
            return True
        except Exception:   # noqa
            return False

    # ------------------------------------------------------------------ Projektname unten rechts in der Ansicht
    # Der Name steht frei in der Ansicht (kein Kasten, kein Hintergrund): Schrift mit Umrandung, daneben ein Stift.
    def _chip_build(self):
        import tkinter as tk
        c = getattr(self, 'canvas', None)
        if c is None:
            return
        self._chip_ent = tk.Entry(c, bg=LOGO_GRAY2, fg=TEXT, insertbackground=HONEY, relief='flat', font=CHIP_FONT, width=24,
                                  highlightthickness=2, highlightbackground=HONEY, highlightcolor=HONEY)
        self._chip_ent.bind('<Return>', lambda e: self.chip_commit())
        self._chip_ent.bind('<KP_Enter>', lambda e: self.chip_commit())
        self._chip_ent.bind('<Escape>', lambda e: self.chip_cancel())
        self._chip_ent.bind('<FocusOut>', lambda e: self.chip_cancel())
        self._chip = c
        self._chip_box = None
        self._chip_hot = False
        self._chip_draw()

    def chip_colors(self):
        """Farben des Namens je Design (Nutzer): hell = schwarze Umrandung, gelbe Schrift; dunkel (seit 0.78.1) = aussen das
        helle Gelb, innen schwarz; Frutiger Aero (seit 0.140.0) = weisser Saum um dunkelblaue Schrift - gut lesbar auf dem
        Hintergrundbild der Ansicht. -> (Umrandung, Schrift)"""
        from . import ui
        if _th() == 'aero':
            return (CHIP_EDGE_AERO, CHIP_AERO)
        return (HONEY_LIGHT, '#000000') if ui.THEME_NAME == 'dark' else (CHIP_EDGE_LIGHT, HONEY)

    def chip_text(self):
        return self.project_name()

    def _chip_draw(self):
        """Name auf die Ansicht zeichnen (nach jedem Neuzeichnen der Szene und wenn sich der Name aendert)."""
        c = self._chip
        if c is None:
            return
        c.delete('projname')
        self._chip_box = None
        if self._chip_editing:
            return
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60 or h < 60:
            return
        edge, fg = self.chip_colors()
        x, y = w - 16, h - 14
        pen = '  \u270e'
        txt = self.chip_text()
        ids = []
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1.5, -1.5), (1.5, -1.5), (-1.5, 1.5), (1.5, 1.5)):
            ids.append(c.create_text(x + dx, y + dy, anchor='se', text=txt + pen, font=CHIP_FONT, fill=edge, tags='projname'))
        hot = {HONEY: HONEY_LIGHT, '#000000': '#5a4300', CHIP_AERO: CHIP_AERO_HOT}.get(fg, fg)      # unter der Maus: etwas heller
        ids.append(c.create_text(x, y, anchor='se', text=txt + pen, font=CHIP_FONT, fill=hot if self._chip_hot else fg, tags='projname'))
        bb = c.bbox(ids[-1])
        if bb:
            self._chip_box = (bb[0] - 6, bb[1] - 4, bb[2] + 6, bb[3] + 4)

    def _chip_refresh(self):
        if self._chip is not None:
            try:
                self._chip_draw()
            except Exception:   # noqa
                pass

    def chip_hit(self, x, y):
        b = self._chip_box
        return b is not None and b[0] <= x <= b[2] and b[1] <= y <= b[3]

    def chip_hover(self, x, y):
        """Maus ueber dem Namen? (hebt ihn hervor) -> True / False"""
        hot = self.chip_hit(x, y)
        if hot != self._chip_hot:
            self._chip_hot = hot
            self._chip_draw()
            try:
                self.canvas.configure(cursor='hand2' if hot else '')
            except Exception:   # noqa
                pass
            if hot:
                self.hint('Projektname ändern (anklicken, Enter bestätigt, Esc bricht ab)')
        return hot

    def chip_edit(self):
        if self._chip is None or self._chip_editing:
            return
        self._chip_editing = True
        self._chip_hot = False
        self._chip.delete('projname')
        if _th() == 'aero':                                      # Eingabefeld passend zum Design (Hell/Dunkel: wie bisher)
            self._chip_ent.configure(bg='#f9fdff', fg='#0c2b4b', insertbackground='#0b5cad', highlightbackground='#3f9be0',
                                     highlightcolor='#3f9be0')
        else:
            self._chip_ent.configure(bg=LOGO_GRAY2, fg=TEXT, insertbackground=HONEY, highlightbackground=HONEY, highlightcolor=HONEY)
        self._chip_ent.delete(0, 'end')
        self._chip_ent.insert(0, self.project_name() if self.path else '')
        self._chip_ent.place(relx=1.0, rely=1.0, anchor='se', x=-14, y=-12)
        self._chip_ent.focus_set()
        self._chip_ent.select_range(0, 'end')

    def _chip_show(self):
        self._chip_editing = False
        self._chip_ent.place_forget()
        self._chip_draw()
        try:
            self.canvas.focus_set()
        except Exception:   # noqa
            pass

    def chip_commit(self):
        from . import busy
        if self._chip is None or not self._chip_editing:
            return
        if busy.active():                                        # mitten in einer Rechnung (Gruppieren ...): Umbenennen speichert, also erst danach
            self.after(200, self.chip_commit)
            return
        new = self._chip_ent.get()
        self._chip_show()
        if clean_name(new):
            self.project_rename(new)
        self._chip_refresh()

    def chip_cancel(self):
        if self._chip is not None and self._chip_editing:
            self._chip_show()

    # ------------------------------------------------------------------ Startmenue
    def start_menu_show(self):
        """Startmenue ueber das ganze Fenster legen (offenes Projekt wird vorher gesichert)."""
        import tkinter as tk
        if self._sm is not None:
            return
        self._auto_flush()
        moved = migrate_projects(self._proj_dir())                # lose Projekte (bis 0.97.0) in eigene Ordner umziehen
        if self.path and self.path in moved:
            self.path = moved[self.path]
            self._update_title()
        if self.path and thumb_path(self.path) and (self._thumb_dirty or not os.path.isfile(thumb_path(self.path))):
            self.thumb_update()
        cv = tk.Canvas(self, bg=SM_CANVAS_BG[_th()], highlightthickness=0)
        cv.place(x=0, y=0, relwidth=1.0, relheight=1.0)
        tk.Misc.lift(cv)
        self._sm = dict(cv=cv, page=0, sel=None, items=list_projects(self._proj_dir()), photos={}, logo=None, hover=None, queue=[], job=None,
                        size=(0, 0))
        cv.bind('<Configure>', self._sm_resize)
        cv.bind('<Button-1>', self._sm_click)
        cv.bind('<Double-Button-1>', self._sm_double)
        cv.bind('<Motion>', self._sm_motion)
        cv.bind('<MouseWheel>', lambda e: self._sm_page(-1 if e.delta > 0 else 1))
        cv.bind('<Escape>', lambda e: self.start_menu_hide())
        cv.bind('<Return>', lambda e: self._sm_open())
        cv.bind('<Delete>', lambda e: self._sm_delete())
        for k in ('ex', 'ey'):                                   # Groesse der Arbeitsplatte fuer neue Modelle (frei aenderbar)
            e = tk.Entry(cv, justify='center', relief='flat', font=self._sm_f(11, True), highlightthickness=2,
                         highlightbackground=HONEY_DARK, highlightcolor=HONEY)
            e.bind('<Return>', lambda ev: (self._sm_plane_commit(), cv.focus_set()))
            e.bind('<KP_Enter>', lambda ev: (self._sm_plane_commit(), cv.focus_set()))
            e.bind('<FocusOut>', lambda ev: self._sm_plane_commit())
            e.bind('<Escape>', lambda ev: (self._sm_plane_show(), cv.focus_set()))
            self._sm[k] = e
        self._sm_plane_show()
        cv.focus_set()
        from . import updatehinweis
        updatehinweis.oben(self)                                 # Karte "neue Version" bleibt vor dem Startmenue
        self.update_idletasks()                                  # die Leinwand hat jetzt ihre richtige Groesse
        if self.winfo_viewable():
            self._sm_draw()
        # sonst (Programmstart, Fenster noch unsichtbar): gezeichnet wird, sobald das Fenster seine Groesse hat (_sm_resize)

    def _sm_resize(self, e=None):
        """Fenstergroesse geaendert: erst zeichnen, wenn sie kurz stillsteht (der Hintergrund wird je Groesse gerechnet)."""
        sm = self._sm
        if sm is None:
            return
        if e is not None and (e.width, e.height) == sm.get('size'):
            return
        if sm.get('rs'):
            try:
                self.after_cancel(sm['rs'])
            except Exception:   # noqa
                pass
        first = min(sm.get('size') or (0, 0)) < 200              # bisher nur unsichtbar gezeichnet (Programmstart): sofort richtig
        if sm.get('back_img') is None or first:
            sm['rs'] = None
            self._sm_draw()
        else:
            sm['rs'] = self.after(90, lambda: (sm.__setitem__('rs', None), self._sm_draw()))

    def start_menu_hide(self, force=False):
        """Startmenue schliessen. Ohne offenes Projekt bleibt es stehen (force: trotzdem)."""
        sm = self._sm
        if sm is None:
            return True
        if not force and not self.path:
            self.hint('Bitte ein Projekt öffnen oder ein neues Modell anlegen')
            return False
        for j in ('job', 'warm_job'):
            if sm.get(j):
                try:
                    self.after_cancel(sm[j])
                except Exception:   # noqa
                    pass
        self._sm = None
        if sm.get('vorab') is not None:
            sm['vorab'].zu()
        if sm.get('theme_menu') is not None:
            try:
                sm['theme_menu'].destroy()
            except Exception:   # noqa
                pass
        sm['cv'].destroy()
        try:
            self.canvas.focus_set()
            self.request_redraw()
        except Exception:   # noqa
            pass
        return True

    def start_menu_theme(self, name=None):
        """Design waehlen (dasselbe wie Optionen > Design) - das Startmenue folgt sofort. Ohne name (Klick auf den Knopf): das
        Dropdown Hell / Dunkel / Frutiger Aero oeffnen (seit 0.140.0; bis dahin schaltete der Knopf zwischen Hell und Dunkel um)."""
        if name is None:
            return self._sm_theme_menu()
        self.apply_theme(name)
        if self._sm is not None:
            self._sm['cv'].configure(bg=SM_CANVAS_BG[_th()])
            self._sm_draw()
        return None

    def _sm_theme_menu(self):
        """Dropdown unter dem Knopf "Design": Hell / Dunkel / Frutiger Aero (Punkt beim aktuellen Design, dieselbe Variable wie
        Optionen > Design). -> tk.Menu"""
        import tkinter as tk
        from . import ui
        sm = self._sm
        if sm is None:
            return None
        if sm.get('theme_menu') is not None:
            try:
                sm['theme_menu'].destroy()
            except Exception:   # noqa
                pass
        self.theme_var.set(ui.THEME_NAME)
        m = tk.Menu(self, tearoff=0)
        for val, lab in getattr(ui, 'THEME_LABELS', (('light', 'Hell'), ('dark', 'Dunkel'), ('aero', 'Honigglas'))):
            if val in ui.THEMES:
                m.add_radiobutton(label=lab, variable=self.theme_var, value=val, command=lambda v=val: self.start_menu_theme(v))
        sm['theme_menu'] = m
        cv = sm['cv']
        r = next((r_ for k_, r_ in sm.get('hit', []) if k_ == 'theme'), None)
        x, y = (cv.winfo_rootx() + int(r[0]), cv.winfo_rooty() + int(r[3]) + 2) if r else (self.winfo_pointerx(), self.winfo_pointery())
        try:
            m.tk_popup(x, y)
        finally:
            try:
                m.grab_release()
            except Exception:   # noqa
                pass
        return m

    def start_menu_lang(self, code=None):
        """Sprache waehlen (ohne code: die naechste). Das Startmenue wechselt sofort; der Editor ist beim Programmstart schon in
        der alten Sprache aufgebaut und uebernimmt die neue nach einem Neustart (Knopf "Neu starten" erscheint)."""
        from . import i18n, ui
        codes = list(i18n.LANGS)
        if code not in codes:
            code = codes[(codes.index(i18n.LANG) + 1) % len(codes)] if i18n.LANG in codes else codes[0]
        self.settings['lang'] = code
        ui.save_settings(self.settings)
        i18n.init(code)
        try:
            self.lang_var.set(code)
        except Exception:   # noqa
            pass
        if self._sm is not None:
            self._sm_draw()
        if code != getattr(self, '_lang_built', code):
            self.hint('Sprache gewählt - das Startmenü zeigt sie sofort, der Editor nach „Neu starten“')
        return code

    def restart_command(self):
        """Befehl, mit dem HoneyCAD sich selbst neu startet -> (Liste, Arbeitsordner)"""
        import sys
        from . import ui
        if getattr(sys, 'frozen', False):
            return [sys.executable], os.path.dirname(sys.executable)
        return [sys.executable, os.path.join(ui.APP_DIR, 'honeycad.py')], ui.APP_DIR

    def app_restart(self):
        """HoneyCAD neu starten (offenes Projekt wird vorher gesichert) - z. B. damit eine neu gewaehlte Sprache ueberall gilt."""
        import subprocess
        self._auto_flush()
        if self.dirty and not self._confirm_discard():
            return False
        self._win_remember()
        cmd, cwd = self.restart_command()
        try:
            subprocess.Popen(cmd, cwd=cwd)
        except Exception as ex:   # noqa
            self.hint('Neustart ging nicht: %s' % ex)
            return False
        try:
            self._mcp_cleanup()
        except Exception:   # noqa
            pass
        self.destroy()
        return True

    def plane_default(self):
        """Gespeicherte Groesse der Arbeitsplatte (gilt fuer neue Modelle) -> (Breite X, Laenge Y)"""
        try:
            p = self._norm_plane(self.settings.get('plane', 200))
            return (p[0], p[1]) if isinstance(p, (tuple, list)) else (p, p)
        except Exception:   # noqa
            return (200, 200)

    def _sm_plane_show(self):
        sm = self._sm
        if sm is None or 'ex' not in sm:
            return
        from . import ui
        for k, v in zip(('ex', 'ey'), self.plane_default()):
            sm[k].delete(0, 'end')
            sm[k].insert(0, ui.fmt(v))

    def _sm_plane_commit(self):
        """Eingetragene Groesse uebernehmen und speichern (das Programm begrenzt auf 10 bis 2000 mm); Unsinn wird verworfen. -> True / False"""
        sm = self._sm
        if sm is None or 'ex' not in sm:
            return False
        w, d = self._parse_plane(sm['ex'].get()), self._parse_plane(sm['ey'].get())
        if w is None or d is None:
            self._sm_plane_show()
            self.hint('Arbeitsplatte: bitte zwei Maße zwischen 10 und 2000 mm eintragen')
            return False
        return self.plane_set_default(w, d)

    def plane_set_default(self, w, d, why=''):
        """Groesse der Arbeitsplatte fuer neue Modelle speichern. Ist kein Projekt offen (oder das offene leer), gilt sie sofort."""
        from . import ui
        cl = lambda v: int(v) if float(v) == int(float(v)) else round(float(v), 2)   # noqa
        new = [cl(w), cl(d)]
        changed = list(self.plane_default()) != new
        self.settings['plane'] = new
        ui.save_settings(self.settings)
        if not self.path or not self.objs:
            self.set_plane(tuple(new), save=False)
        self._sm_plane_show()
        if changed or why:
            self.hint('Arbeitsplatte für neue Modelle: %s × %s mm%s' % (ui.fmt(new[0]), ui.fmt(new[1]), why))
        return True

    def start_menu_printers(self):
        """Drucker-Auswahl oeffnen: das gewaehlte Modell traegt seine Plattengroesse ein (je Seite 1 mm kleiner als das Druckbett)."""
        from . import printers

        def picked(maker, model, x, y, z):
            px, py = printers.plate(x, y)
            self.plane_set_default(px, py, ' (%s %s, Druckbett %d × %d mm)' % (maker, model, x, y))
        self._printer_win = printers.choose(self, picked)
        return self._printer_win

    def _sm_pages(self):
        return max(1, -(-len(self._sm['items']) // (COLS * ROWS)))

    def _sm_page(self, d):
        sm = self._sm
        if sm is None:
            return
        p = min(self._sm_pages() - 1, max(0, sm['page'] + d))
        if p != sm['page']:
            sm['page'], sm['sel'] = p, None
            self._sm_draw()

    def _sm_layout(self):
        """Lage aller Teile aus der Fenstergroesse -> dict"""
        cv = self._sm['cv']
        W, H = max(cv.winfo_width(), 640), max(cv.winfo_height(), 480)
        k = self._sm_k()
        bw, bh = min(W - 60, 1120 * k), min(H - 40, 860 * k)
        x0, x1 = (W - bw) / 2.0, (W + bw) / 2.0
        # Logo (0.161.0, Nutzer: „das logo im startmenü ... wirkt klein und unscheinbar“): bis 185 px (mal k), aber nur so breit, wie
        # zwischen die Knoepfe links (Design, Sprache) und rechts (Zurück zum Modell, Über HoneyCAD) passt; es ragt nach oben heraus
        side = max(self._sm_text_w(t) for t in self._sm_side_texts()) + 28 * k
        logo_h = int(max(70 * k, min(185 * k, bh * 0.22, (bw - 2 * (34 * k + side + 18 * k)) / LOGO_RATIO)))
        y0 = max((H - bh) / 2.0 + 59 * k, 4 + logo_h * 0.45)
        y1 = (H + bh) / 2.0
        head = max(y0 + logo_h * 0.55 + 16 * k, y0 + (30 + 39 + 17 + 8) * k)   # unter dem Logo UND unter den zwei Knoepfen links
        foot = 56.0 * k
        gx0, gx1, gy0, gy1 = x0 + 34 * k, x1 - 34 * k, head + 56 * k, y1 - foot - 14 * k
        gap = 16.0 * k
        tw, th = (gx1 - gx0 - gap * (COLS - 1)) / COLS, (gy1 - gy0 - gap * (ROWS - 1)) / ROWS
        tiles = [(gx0 + c * (tw + gap), gy0 + r * (th + gap), gx0 + c * (tw + gap) + tw, gy0 + r * (th + gap) + th)
                 for r in range(ROWS) for c in range(COLS)]
        return dict(W=W, H=H, box=(x0, y0, x1, y1), logo_h=logo_h, logo_y=y0 - logo_h * 0.45, head=head, tiles=tiles,
                    foot_y=y1 - foot / 2.0 - 6, k=k)

    def _sm_side_texts(self):
        """Beschriftungen der Knoepfe links und rechts neben dem Logo (rechts oben ggf. mit „Neu starten“ davor)"""
        from . import i18n
        T = i18n.T
        right = T('Zurück zum Modell  ✕') if self.path else ''
        if i18n.LANG != getattr(self, '_lang_built', i18n.LANG):
            right = T('Neu starten') + '      ' + right
        return [T(THEME_BTN[_th()]), T('Sprache: %s') % i18n.LANGS.get(i18n.LANG, i18n.LANG), right, T('Über HoneyCAD')]

    def _sm_text_w(self, t):
        f = self._sm.get('font_b') if self._sm else None
        if f is None:
            import tkinter.font as tkf
            f = tkf.Font(font=self._sm_f(10, True))
            if self._sm:
                self._sm['font_b'] = f
        return f.measure(t)

    def _sm_k(self):
        """Faktor fuer Fenster, Logo, Abstaende und Knoepfe des Startmenues: UI-Groesse UND Bildschirm-DPI (0.161.1, ui.ui_factor;
        abgestimmt bei 144 dpi und 100 %)"""
        from .ui import ui_factor
        return ui_factor(self)

    def _sm_f(self, size, bold=False):
        """Schrift im Startmenue: waechst mit der Bildschirm-DPI voll, mit der UI-Groesse nur gedaempft (Wurzel) - Nutzer: „die dicken
        texte bei vergrößerter ui etwas riesig ... Dezenter anpassen bitte“ (0.161.1). Groesse in Pixeln (negativ), damit nichts rundet."""
        try:
            sc = float(self.tk.call('tk', 'scaling'))
        except Exception:   # noqa
            sc = 1.3333
        pct = max(0.5, min(2.0, float(getattr(self, '_ui_pct', 100) or 100) / 100.0))
        px = max(7, int(round(size * sc / math.sqrt(pct))))
        return ('Segoe UI', -px, 'bold') if bold else ('Segoe UI', -px)

    @staticmethod
    def _sm_round(cv, x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return cv.create_polygon(pts, smooth=True, **kw)

    def _sm_colors(self):
        return SM_COLORS[_th()]

    def _sm_button(self, key, x, y, text, kind='plain', anchor='center', enabled=True, w=None):
        """Gezeichneter Knopf (Rechteck + Text) -> Rechteck fuer die Trefferpruefung"""
        from . import i18n
        sm = self._sm
        cv = sm['cv']
        C = self._sm_colors()
        text = i18n.T(text)
        font = self._sm_f(12, True) if kind == 'big' else self._sm_f(10, True)
        tid = cv.create_text(0, 0, text=text, font=font, anchor='nw')
        bb = cv.bbox(tid)
        cv.delete(tid)
        k = self._sm_k()
        bw = (w or (bb[2] - bb[0] + (44 if kind == 'big' else 28) * k))
        bh = (44 if kind == 'big' else 34) * k
        xa = x - bw / 2.0 if anchor == 'center' else (x if anchor == 'w' else x - bw)
        hot = sm['hover'] == key and enabled
        if _th() == 'aero' and self._sm_aero_btn(key, xa, y, bw, bh, text, font, kind, hot, enabled, C):
            return
        if kind in ('big', 'honey'):
            fill, fg, out = (HONEY_LIGHT if hot else HONEY), '#1b1d23', HONEY_DARK
        elif kind == 'danger':
            fill, fg, out = ('#c0392b' if hot else C['btn']), ('#ffffff' if hot else C['danger_text']), '#c0392b'
        elif kind == 'green':                                    # „Zurück zum Modell“: dezent gruen, hebt sich ab
            if _th() == 'dark':
                fill, fg, out = ('#3b5e44' if hot else '#2f4b37'), '#d3ecd9', '#5d8f69'
            else:
                fill, fg, out = ('#c9e8cf' if hot else '#dcf0df'), '#1f5a2c', '#82bd8f'
        else:
            fill, fg, out = (C['btn_hot'] if hot else C['btn']), C['btn_text'], C['btn_edge']
        if not enabled:
            fill, fg, out = C['off'], C['off_text'], C['off_edge']
        self._sm_round(cv, xa, y - bh / 2.0, xa + bw, y + bh / 2.0, 9, fill=fill, outline=out, width=2)
        cv.create_text(xa + bw / 2.0, y, text=text, font=font, fill=fg)
        if enabled:
            sm['hit'].append((key, (xa, y - bh / 2.0, xa + bw, y + bh / 2.0)))

    # ---- Frutiger Aero: Glanzbilder auf der Leinwand (Vorlagen und deckende Bilder aus Zwischenspeichern)
    def _sm_aero_put(self, tkey, build, cx, cy):
        """Glanzbild (Vorlage tkey, PIL-RGBA aus build()) mittig bei (cx, cy) zeichnen - deckend: das Stueck Hintergrund darunter
        ist eingerechnet (je Vorlage, Lage und Hintergrund zwischengespeichert). -> PhotoImage"""
        from PIL import ImageTk
        sm = self._sm
        cv = sm['cv']
        tpl = _tpl(tkey, build)
        x, y = int(round(cx - tpl.width / 2.0)), int(round(cy - tpl.height / 2.0))
        x1, y1 = x + tpl.width, y + tpl.height
        # Bilder, die in diesem Neuzeichnen schon liegen und in dieses Stueck ragen (Design- und Sprache-Knopf liegen 39 px
        # auseinander - ihre Raender mit dem weichen Schatten ueberlappen um 3 Zeilen): ihr Rand kommt mit in den Grund, sonst
        # schnitte das spaetere, deckende Bild den Schatten des frueheren hart ab
        drawn = sm.setdefault('aero_drawn', [])
        under = [d for d in drawn if d[1] < x1 and x < d[1] + d[3].width and d[2] < y1 and y < d[2] + d[3].height]
        k = (tkey, x, y, sm.get('back_key')) + tuple((d[0], d[1], d[2]) for d in under)
        cache = sm.setdefault('aero_ph', {})
        ph = cache.pop(k, None)
        if ph is None:
            img, back = tpl, sm.get('back_pil')
            if back is not None and x >= 0 and y >= 0 and x1 <= back.width and y1 <= back.height:
                img = back.crop((x, y, x1, y1)).convert('RGBA')
                for _uk, ux, uy, ut in under:
                    ax, ay = max(x, ux), max(y, uy)
                    bx, by = min(x1, ux + ut.width), min(y1, uy + ut.height)
                    img.alpha_composite(ut, (ax - x, ay - y), (ax - ux, ay - uy, bx - ux, by - uy))
                img.alpha_composite(tpl)
                img = img.convert('RGB')
            ph = ImageTk.PhotoImage(img, master=cv)
        cache[k] = ph
        while len(cache) > _AERO_PH_MAX:
            cache.pop(next(iter(cache)))
        cv.create_image(x, y, anchor='nw', image=ph)
        drawn.append((tkey, x, y, tpl))
        return ph

    def _sm_aero_want(self, tkey, build):
        """Vorlage, die gleich gebraucht werden koennte (Maus, Auswahl): im Leerlauf vorab zeichnen (_sm_aero_warm)."""
        if tkey not in _AERO_TPL:
            self._sm.setdefault('warm', {})[tkey] = build

    def _sm_aero_warm(self):
        """Eine vorgemerkte Vorlage zeichnen - eine je Aufruf, das Menue bleibt bedienbar."""
        sm = self._sm
        if sm is None:
            return
        sm['warm_job'] = None
        todo = sm.get('warm') or {}
        while todo:
            tkey, build = todo.popitem()
            if tkey not in _AERO_TPL:
                try:
                    _tpl(tkey, build)
                except Exception:   # noqa
                    pass
                break
        if todo:
            sm['warm_job'] = self.after(15, self._sm_aero_warm)

    def _sm_aero_btn(self, key, xa, y, bw, bh, text, font, kind, hot, enabled, C):
        """Knopf im Aero-Design: Glanzbild (Glas, gelbes Gel; "Loeschen" unter der Maus rotes Gel) und Text, gleiche Lage und
        Groesse wie in Hell/Dunkel. -> True (gezeichnet) / False (dann wie Hell/Dunkel)"""
        sm = self._sm
        cv = sm['cv']
        style = 'honey' if kind in ('big', 'honey') else (kind if kind in ('danger', 'green') else 'normal')
        state = 'off' if not enabled else ('hot' if hot else '')
        w, h = int(round(bw)), int(round(bh))
        try:
            self._sm_aero_put(('btn', w, h, style, state), lambda: aero_button(w, h, style, state), xa + bw / 2.0, y)
        except Exception:   # noqa
            return False
        if not enabled:
            fg = C['off_text']
        elif style == 'honey':
            fg = '#1b1d23'
        elif style == 'danger':
            fg = '#ffffff' if hot else C['danger_text']
        elif style == 'green':
            fg = '#1a4d25'
        else:
            fg = C['btn_text']
        if style == 'danger' and hot:                            # weisse Schrift auf rotem Gel: 1 px dunkler Schatten
            cv.create_text(xa + bw / 2.0, y + 1, text=text, font=font, fill='#7a1d14')
        cv.create_text(xa + bw / 2.0, y, text=text, font=font, fill=fg)
        if enabled:
            sm['hit'].append((key, (xa, y - bh / 2.0, xa + bw, y + bh / 2.0)))
            if not hot:
                self._sm_aero_want(('btn', w, h, style, 'hot'), lambda: aero_button(w, h, style, 'hot'))
        return True

    def _sm_aero_card(self, i, tx0, ty0, tx1, ty1, sel, hot):
        """Kachel im Aero-Design als Glaskarte (gewaehlt: Honigrand, unter der Maus: blauer Rand). -> True (gezeichnet)"""
        w, h = int(round(tx1 - tx0)), int(round(ty1 - ty0))
        st = 'sel' if sel else ('hot' if hot else 'n')
        try:
            self._sm_aero_put(('card', w, h, st), lambda: aero_card(w, h, st), (tx0 + tx1) / 2.0, (ty0 + ty1) / 2.0)
        except Exception:   # noqa
            return False
        if i == 0:
            for s in ('hot', 'sel'):
                self._sm_aero_want(('card', w, h, s), lambda s=s: aero_card(w, h, s))
        return True

    def _sm_backdrop(self, L):
        """Hintergrund des Startmenues als EIN Bild: das Hintergrundbild ueber das ganze Fenster, im Kasten stark abgedunkelt
        (helles Design: aufgehellt), darauf der gezeichnete Honig. Gemerkt je Fenstergroesse und Design. -> PhotoImage"""
        import numpy as np
        from PIL import Image, ImageDraw, ImageTk
        from . import ui
        sm = self._sm
        W, H = int(L['W']), int(L['H'])
        key = (W, H, ui.THEME_NAME, bool(self.path), tuple(int(v) for v in L['box']))
        if sm.get('back_key') == key and sm.get('back_img') is not None:
            return sm['back_img']
        C = self._sm_colors()
        ck, cache = self._sm_back_key(L, C, key)
        if cache is not None:                           # fertiges Bild vom letzten Start (seit 0.112.6: spart ~1,2 s je Start)
            png = cache.get(ck)
            if png is not None:
                try:
                    import io as _io
                    img = Image.open(_io.BytesIO(png))
                    img.load()
                    if _th() == 'aero':                 # Aero: ohne Honig; das Bild bleibt fuer die deckenden Glanzbilder
                        sm['honey'], sm['back_pil'] = 0, img.convert('RGB')
                    else:
                        sm['back_pil'] = None
                        try:
                            sm['honey'] = len(honey_shapes(dict(L, back=bool(self.path)))[0])
                        except Exception:   # noqa
                            sm['honey'] = 0
                    sm['back_key'], sm['back_img'] = key, ImageTk.PhotoImage(img)
                    return sm['back_img']
                except Exception:   # noqa - kaputt: neu zeichnen
                    pass
        th = _th()
        try:
            src = sm.setdefault('bg_src', {}).get(th)
            if src is None:
                name = BACKGROUND[th] if os.path.isfile(ui.asset_source(BACKGROUND[th])) else BACKGROUND['light' if th == 'aero' else 'dark']
                src = sm['bg_src'][th] = Image.open(ui.asset_source(name)).convert('RGB')
            base = cover(src, W, H)
        except Exception:   # noqa - ohne Bild: einfarbig
            base = Image.new('RGB', (W, H), (191, 228, 248) if th == 'aero' else (38, 22, 8))
        if th == 'aero':                                # Milchglas statt Abdunkeln/Aufhellen, kein Honig (das Bild hat Waben)
            try:
                img = aero_glass(base, L, C)
            except Exception:   # noqa
                img = base
            sm['honey'], sm['back_pil'] = 0, img
            sm['back_key'], sm['back_img'] = key, ImageTk.PhotoImage(img)
            if cache is not None:
                self.after(1500, lambda im=img, k=ck, c=cache: self._sm_back_store(c, k, im))
            return sm['back_img']
        sm['back_pil'] = None
        A = np.asarray(base, dtype=np.float32)
        oc, oa = C['out']
        A = A * (1 - oa) + np.array(oc, dtype=np.float32) * oa
        x0, y0, x1, y1 = L['box']
        m = Image.new('L', (W * 2, H * 2), 0)
        ImageDraw.Draw(m).rounded_rectangle((x0 * 2 + 6, y0 * 2 + 6, x1 * 2 - 6, y1 * 2 - 6), radius=44, fill=255)
        M = np.asarray(m.resize((W, H), Image.LANCZOS), dtype=np.float32)[..., None] / 255.0
        bc, ba = C['box']
        inner = np.asarray(base, dtype=np.float32) * (1 - ba) + np.array(bc, dtype=np.float32) * ba
        A = A * (1 - M) + inner * M
        img = Image.fromarray(np.clip(A, 0, 255).astype(np.uint8), 'RGB')
        try:
            shapes, shines = honey_shapes(dict(L, back=bool(self.path)))
            hy0, hy1 = max(0, int(y0) - 8), min(H, int(y1))
            hx0, hx1 = max(0, int(x0) - 4), min(W, int(x1) + 4)
            lay = honey_layer(hx1 - hx0, hy1 - hy0, [[(px - hx0, py - hy0) for px, py in sh] for sh in shapes],
                              [(a - hx0, b - hy0, c - hx0, d - hy0, e) for a, b, c, d, e in shines])
            img.paste(lay, (hx0, hy0), lay)
            sm['honey'] = len(shapes)
        except Exception:   # noqa - Honig ist Schmuck: ohne geht es auch
            sm['honey'] = 0
        sm['back_key'], sm['back_img'] = key, ImageTk.PhotoImage(img)
        if cache is not None:
            self.after(1500, lambda im=img, k=ck, c=cache: self._sm_back_store(c, k, im))
        return sm['back_img']

    def _sm_back_key(self, L, C, key):
        """Schluessel des Startmenue-Hintergrunds im Kachel-Zwischenspeicher: Groesse, Design, Kasten, Farben, Hintergrundbild
        (Datei, Groesse, Zeit) und der Zeichen-Code (startmenu.py). -> (Schluessel, Zwischenspeicher) oder (None, None)"""
        try:
            import hashlib
            from . import thumbcache, ui
            th = _th()
            name = BACKGROUND[th] if os.path.isfile(ui.asset_source(BACKGROUND[th])) else BACKGROUND['light' if th == 'aero' else 'dark']
            fp = ui.asset_source(name)
            st = os.stat(fp)
            src = _SRC_SIG.get('sm')
            if src is None:
                with open(os.path.abspath(__file__), 'rb') as f:
                    src = _SRC_SIG['sm'] = hashlib.sha1(f.read().replace(b'\r\n', b'\n')).hexdigest()[:16]
            extra = ('aero', _aero_sig()) if th == 'aero' else ()      # Aero: auch der Stand von hc/aero.py (Glas, Farben)
            k = thumbcache.key('startmenu-backdrop', key, sorted((a, repr(b)) for a, b in C.items()), L.get('head'), L.get('logo_h'),
                               name, st.st_size, int(st.st_mtime), src, thumbcache.THUMB_VERSION, *extra)
            return k, thumbcache.shared(os.path.join(os.path.dirname(ui.SETTINGS_FILE), thumbcache.NAME))
        except Exception:   # noqa - ohne Zwischenspeicher: wie frueher
            return None, None

    def _sm_back_store(self, cache, k, img):
        """Startmenue-Bild (nach dem Zeigen, nicht im Startweg) im Zwischenspeicher ablegen."""
        try:
            import io as _io
            buf = _io.BytesIO()
            img.save(buf, 'PNG', compress_level=1)
            cache.put(k, buf.getvalue())
            cache.save()
        except Exception:   # noqa
            pass

    def _sm_photo(self, it, tw, th):
        """Vorschaubild einer Kachel (aus der abgelegten PNG-Datei) oder None; fehlende werden nach und nach erzeugt."""
        from PIL import Image, ImageTk
        sm = self._sm
        tp = thumb_path(it['path'])
        if tp is None:
            return None
        key = (it['path'], int(tw), int(th), os.path.getmtime(tp) if os.path.isfile(tp) else None)
        if key in sm['photos']:
            return sm['photos'][key]
        ph = None
        if key[3] is not None:
            try:
                im = Image.open(tp)
                if im.mode != 'RGBA':                            # altes Vorschaubild mit festem Grund: neu erzeugen lassen
                    im.close()
                    os.remove(tp)
                    raise OSError('altes Vorschaubild')
                im = im.convert('RGBA')
                f = min(tw / im.width, th / im.height)
                im = im.resize((max(1, int(im.width * f)), max(1, int(im.height * f))), Image.LANCZOS)
                ph = ImageTk.PhotoImage(im)
            except Exception:   # noqa
                ph = None
        if ph is None and not os.path.isfile(tp) and it['path'] not in sm['queue'] and it['size'] <= THUMB_MAX_BYTES and not it.get('tried'):
            sm['queue'].append(it['path'])
            if not sm['job']:
                sm['job'] = self.after(60, self._sm_make_thumb)
        sm['photos'][key] = ph
        return ph

    def _sm_make_thumb(self):
        """Ein fehlendes Vorschaubild erzeugen (eines je Aufruf, damit das Menue bedienbar bleibt). Muss dafuer erst viel verschnitten werden,
        rechnet das ein Hilfsprozess vor (hc.vorab, seit 0.191.0)"""
        from . import scene as sc, vorab
        sm = self._sm
        if sm is None:
            return
        sm['job'] = None
        a = sm.get('vorab')
        if a is not None:
            if a.laeuft():
                sm['job'] = self.after(150, self._sm_make_thumb)
                return
            a.zu()
            sm['vorab'] = None
        if not sm['queue']:
            return
        p = sm['queue'].pop(0)
        zweimal = p == sm.get('vorab_p')
        for it in sm['items']:
            if it['path'] == p:
                it['tried'] = True

        def vorher(daten):
            sm['vorab'], sm['vorab_p'] = None if zweimal else vorab.projekt(p, daten, vorab.AB_STILL), p
            if sm['vorab'] is not None:
                raise vorab.Spaeter()
        try:
            objs, plane = sc.load_scene(p, vorher)
            img = self.thumb_render(objs, plane)
            if img is not None and thumb_path(p) is not None:
                tp = thumb_path(p)
                os.makedirs(os.path.dirname(tp), exist_ok=True)
                img.save(tp + '.tmp', 'PNG')
                os.replace(tp + '.tmp', tp)
        except vorab.Spaeter:
            sm['queue'].insert(0, p)
            sm['job'] = self.after(150, self._sm_make_thumb)
            return
        except Exception:   # noqa
            pass
        if self._sm is not None:
            self._sm_draw()
            if sm['queue'] and not sm['job']:
                sm['job'] = self.after(40, self._sm_make_thumb)

    def _sm_draw(self):
        from . import i18n, ui
        sm = self._sm
        if sm is None:
            return
        T = i18n.T
        cv = sm['cv']
        cv.delete('all')
        sm['hit'] = []
        sm['aero_drawn'] = []                                    # Aero: in diesem Neuzeichnen gesetzte Glanzbilder (_sm_aero_put)
        L = self._sm_layout()
        sm['size'] = (cv.winfo_width(), cv.winfo_height())
        x0, y0, x1, y1 = L['box']
        k = L['k']
        C = self._sm_colors()
        A = _th() == 'aero'
        sm['warm'] = {}
        # ---- Hintergrundbild (im Kasten abgedunkelt bzw. aufgehellt) mit dem gezeichneten Honig; Rand des Kastens in Honig
        #      (Aero: Milchglas-Kasten, sein Rand ist im Bild)
        try:
            cv.create_image(0, 0, anchor='nw', image=self._sm_backdrop(L))
        except Exception:   # noqa
            pass
        if not A:
            self._sm_round(cv, x0 - 4, y0 - 4, x1 + 4, y1 + 4, 30, fill='', outline=HONEY_DARK, width=3)
            self._sm_round(cv, x0, y0, x1, y1, 27, fill='', outline=HONEY, width=5)
            self._sm_round(cv, x0 + 3, y0 + 3, x1 - 3, y1 - 3, 24, fill='', outline=HONEY_LIGHT, width=1)
        # ---- Logo als Ueberschrift (liegt ueber dem Rand; Aero: das Aero-Logo mit weichem Schatten)
        ph = None
        if A:
            try:
                ph = self._sm_aero_put(('logo', L['logo_h']), lambda: aero_logo(L['logo_h']), L['W'] / 2.0, L['logo_y'] + L['logo_h'] / 2.0)
            except Exception:   # noqa - ohne Aero-Logo: das gewohnte
                ph = None
            if ph is not None:
                sm['logo'] = (('aero', L['logo_h']), ph)
        if ph is None:
            if sm['logo'] is None or sm['logo'][0] != L['logo_h']:
                try:
                    sm['logo'] = (L['logo_h'], ui.asset_image('honeycad_logo_breit.png', height=L['logo_h']))
                except Exception:   # noqa
                    sm['logo'] = (L['logo_h'], None)
            if sm['logo'][1] is not None:
                cv.create_image(L['W'] / 2.0, L['logo_y'], anchor='n', image=sm['logo'][1])
            else:
                cv.create_text(L['W'] / 2.0, L['logo_y'] + 30, text='HoneyCAD', font=self._sm_f(30, True), fill=HONEY)
        # ---- Kopfzeile: neues Modell; Design als Dropdown (seit 0.140.0)
        self._sm_button('theme', x0 + 34 * k, y0 + 30 * k, THEME_BTN[_th()], 'plain', anchor='w')
        # Sprache direkt darunter (daneben koennte sie bei schmalem Fenster ins Logo wandern)
        self._sm_button('lang', x0 + 34 * k, y0 + (30 + 39) * k, 'Sprache: %s' % i18n.LANGS.get(i18n.LANG, i18n.LANG), 'plain', anchor='w')
        self._sm_button('new', x0 + 34 * k, L['head'] + 22 * k, '+  Neues Modell', 'big', anchor='w')
        # Arbeitsplatte fuer neue Modelle: zwei Felder (frei aenderbar) und die Drucker-Auswahl
        nb = next(r for k_, r in sm['hit'] if k_ == 'new')
        xx, yy = nb[2] + 24 * k, L['head'] + 22 * k
        tid = cv.create_text(xx, yy, anchor='w', text=T('Arbeitsplatte:'), fill=C['text'], font=self._sm_f(10, True))
        xx = cv.bbox(tid)[2] + 8
        eb, ef = ('#7fb6dc', '#3f9be0') if A else (HONEY_DARK, HONEY)
        for k_ in ('ex', 'ey'):
            sm[k_].configure(bg=C['btn'], fg=C['btn_text'], insertbackground=C['btn_text'], highlightbackground=eb, highlightcolor=ef)
            sm[k_].place(x=xx, y=yy - 15 * k, width=62 * k, height=30 * k)
            xx += 66 * k
            if k_ == 'ex':
                cv.create_text(xx + 5, yy, text='\u00d7', fill=C['text'], font=self._sm_f(11, True))
                xx += 14 * k
        tid = cv.create_text(xx + 2, yy, anchor='w', text='mm', fill=C['text'], font=self._sm_f(10, True))
        self._sm_button('printer', cv.bbox(tid)[2] + 16, yy, 'Drucker-Modell wählen', 'plain', anchor='w')
        pr = next(r for k_, r in sm['hit'] if k_ == 'printer')
        n = len(sm['items'])
        # rechts daneben die Zahl der Projekte - bei niedrigem Fenster ragt „Update …“ in diese Zeile, dann steht sie links davon
        xz = x1 - 34 * k
        if y0 + (30 + 78 + 17 + 3) * k > L['head'] + 13 * k:
            xz -= self._sm_text_w(T('Update …')) + (28 + 14) * k
        tid = cv.create_text(xz, L['head'] + 22 * k, anchor='e', fill=C['muted'], font=self._sm_f(10),
                             text=(T('%d Projekte im Ordner „Modelle“') % n) if n != 1 else T('1 Projekt im Ordner „Modelle“'))
        if cv.bbox(tid)[0] < pr[2] + 14:                         # kein Platz mehr daneben: weglassen
            cv.delete(tid)
        xr = x1 - 34 * k
        if self.path:
            self._sm_button('back', x1 - 34 * k, y0 + 30 * k, 'Zurück zum Modell  ✕', 'green', anchor='e')   # dezent gruen (0.161.1)
            xr = next(r for k_, r in sm['hit'] if k_ == 'back')[0] - 10
        if i18n.LANG != getattr(self, '_lang_built', i18n.LANG):     # oben rechts (links vom Logo ist kein Platz mehr)
            self._sm_button('restart', xr, y0 + 30 * k, 'Neu starten', 'honey', anchor='e')
        self._sm_button('about', x1 - 34 * k, y0 + (30 + 39) * k, 'Über HoneyCAD', 'plain', anchor='e')    # 0.161.0
        self._sm_button('update', x1 - 34 * k, y0 + (30 + 78) * k, 'Update …', 'plain', anchor='e')         # 0.170.0 (Nutzer: „unter den button“)
        # ---- Kacheln
        per = COLS * ROWS
        page = sm['items'][sm['page'] * per:(sm['page'] + 1) * per]
        if not sm['items']:
            cv.create_text(L['W'] / 2.0, (L['tiles'][0][1] + L['tiles'][-1][3]) / 2.0, fill=C['muted'], font=self._sm_f(13),
                           text=T('Noch keine Projekte - mit „Neues Modell“ legst du das erste an.'))
        for i, it in enumerate(page):
            tx0, ty0, tx1, ty1 = L['tiles'][i]
            sel, hot = sm['sel'] == it['path'], sm['hover'] == ('tile', it['path'])
            cur = bool(self.path) and os.path.normcase(os.path.abspath(self.path)) == os.path.normcase(os.path.abspath(it['path']))
            if not (A and self._sm_aero_card(i, tx0, ty0, tx1, ty1, sel, hot)):
                if sel:
                    self._sm_round(cv, tx0 - 4, ty0 - 4, tx1 + 4, ty1 + 4, 16, fill=HONEY, outline='')
                self._sm_round(cv, tx0, ty0, tx1, ty1, 13, fill=C['tile_hot'] if hot and not sel else C['tile'], outline=C['tile_edge'] if not sel else '', width=1)
            lab_h = 62 * k
            ph = self._sm_photo(it, tx1 - tx0 - 16, ty1 - ty0 - lab_h - 14)
            if ph is not None:
                cv.create_image((tx0 + tx1) / 2.0, ty0 + 8 + (ty1 - ty0 - lab_h - 14) / 2.0, image=ph)
            else:
                cx, cy = (tx0 + tx1) / 2.0, ty0 + 8 + (ty1 - ty0 - lab_h - 14) / 2.0
                cv.create_polygon([c_ for a in range(6) for c_ in (cx + 26 * k * math.cos(math.radians(60 * a + 30)), cy + 26 * k * math.sin(math.radians(60 * a + 30)))],
                                  fill='', outline=C['empty'], width=3)
                cv.create_text(cx, cy + 44 * k, fill=C['empty_text'], font=self._sm_f(9),
                               text=T('Vorschau entsteht …') if it['path'] in sm['queue'] else T('leer oder ohne Vorschau'))
            name = it['name']
            tid = cv.create_text(tx0 + 14, ty1 - lab_h + 2, anchor='nw', text=name, fill=C['name_sel'] if (sel or cur) else C['text'], font=self._sm_f(12, True))
            while cv.bbox(tid)[2] > tx1 - 12 and len(name) > 4:
                name = name[:-2]
                cv.itemconfigure(tid, text=name + '…')
            cv.create_text(tx0 + 14, ty1 - 26 * k, anchor='nw', fill=C['muted'], font=self._sm_f(9),
                           text=time.strftime('%d.%m.%Y %H:%M', time.localtime(it['mtime'])) + ('   ·   ' + T('gerade geöffnet') if cur else ''))
            sm['hit'].append((('tile', it['path']), (tx0, ty0, tx1, ty1)))
        # ---- Fusszeile: Seiten, Aktionen
        fy = L['foot_y']
        pages = self._sm_pages()
        self._sm_button('prev', L['W'] / 2.0 - 96 * k, fy, '◀  Zurück', 'plain', anchor='e', enabled=sm['page'] > 0)
        cv.create_text(L['W'] / 2.0, fy, fill=C['page'], font=self._sm_f(11, True), text=T('Seite %d von %d') % (sm['page'] + 1, pages))
        self._sm_button('next', L['W'] / 2.0 + 96 * k, fy, 'Weiter  ▶', 'plain', anchor='w', enabled=sm['page'] < pages - 1)
        has = sm['sel'] is not None
        room_l = max(80, int(L['W'] / 2.0 - (96 + 130) * k - (x0 + 34 * k)))       # Platz links neben "Zurueck": der Text bricht dort um
        self._sm_button('delete', x1 - 34 * k, fy, 'Löschen', 'danger', anchor='e', enabled=has)
        self._sm_button('open', x1 - (34 + 112) * k, fy, 'Bearbeiten', 'honey', anchor='e', enabled=has)
        if has:
            cv.create_text(x0 + 34 * k, fy, anchor='w', fill=C['muted'], font=self._sm_f(10), width=room_l,
                           text=T('Gewählt: %s') % os.path.splitext(os.path.basename(sm['sel']))[0])
        else:
            cv.create_text(x0 + 34 * k, fy, anchor='w', fill=C['muted'], font=self._sm_f(10), width=room_l, text=T('Kachel anklicken = wählen, Doppelklick = öffnen'))
        if A and sm['warm'] and not sm.get('warm_job'):           # Aero: Bilder fuer Maus und Auswahl im Leerlauf vorab zeichnen
            sm['warm_job'] = self.after(80, self._sm_aero_warm)

    def _sm_at(self, x, y):
        sm = self._sm
        for key, (a, b, c, d) in reversed(sm.get('hit', [])):
            if a <= x <= c and b <= y <= d:
                return key
        return None

    def _sm_motion(self, e):
        sm = self._sm
        if sm is None:
            return
        k = self._sm_at(e.x, e.y)
        if k != sm['hover']:
            sm['hover'] = k
            sm['cv'].configure(cursor='hand2' if k else '')
            self._sm_draw()

    def _sm_click(self, e):
        sm = self._sm
        if sm is None:
            return
        sm['cv'].focus_set()
        k = self._sm_at(e.x, e.y)
        if k is None:
            if sm['sel'] is not None:
                sm['sel'] = None
                self._sm_draw()
            return
        if isinstance(k, tuple):
            sm['sel'] = k[1]
            self._sm_draw()
        elif k == 'new':
            if self.project_new():
                self.start_menu_hide(force=True)
        elif k == 'back':
            self.start_menu_hide()
        elif k == 'about':
            self.cmd_about()
        elif k == 'update':
            self.cmd_update()
        elif k == 'theme':
            self.start_menu_theme()
        elif k == 'lang':
            self.start_menu_lang()
        elif k == 'restart':
            self.app_restart()
        elif k == 'printer':
            self.start_menu_printers()
        elif k == 'prev':
            self._sm_page(-1)
        elif k == 'next':
            self._sm_page(1)
        elif k == 'open':
            self._sm_open()
        elif k == 'delete':
            self._sm_delete()

    def _sm_double(self, e):
        sm = self._sm
        if sm is None:
            return
        k = self._sm_at(e.x, e.y)
        if isinstance(k, tuple):
            sm['sel'] = k[1]
            self._sm_open()

    def _sm_open(self):
        sm = self._sm
        if sm is None or sm['sel'] is None:
            return False
        p = sm['sel']
        same = bool(self.path) and os.path.normcase(os.path.abspath(self.path)) == os.path.normcase(os.path.abspath(p))
        if same or self.project_open(p):
            self.start_menu_hide(force=True)
            self.hint('Projekt „%s“ geöffnet - jede Änderung wird automatisch gesichert' % self.project_name())
            return True
        return False

    def _sm_delete(self):
        sm = self._sm
        if sm is None or sm['sel'] is None:
            return
        p = sm['sel']
        if self.confirm_delete(os.path.splitext(os.path.basename(p))[0]):
            self.project_delete(p)
            if self._sm is not None:
                sm['items'] = list_projects(self._proj_dir())
                sm['sel'] = None
                sm['page'] = min(sm['page'], self._sm_pages() - 1)
                self._sm_draw()

    def project_delete(self, p):
        """Projekt loeschen: Projektdatei, Vorschaubild und Verlauf; der Ordner verschwindet, wenn er danach leer ist (liegen
        dort noch andere Dateien, z. B. exportierte STL, bleiben sie und der Ordner stehen). War es das offene Projekt, ist
        danach keines offen."""
        own = own_folder(p)
        d = os.path.dirname(os.path.abspath(p))
        try:
            os.remove(p)
        except OSError as ex:
            self.hint('Löschen ging nicht: %s' % ex)
            return False
        left = False
        if own:
            for f in (PREVIEW, PREVIEW + '.tmp', os.path.basename(hist_path(p)), os.path.basename(hist_path(p)) + '.neu',
                      os.path.basename(p) + '.tmp', os.path.basename(p) + '.tmp.tmp'):
                try:
                    if os.path.isfile(os.path.join(d, f)):
                        os.remove(os.path.join(d, f))
                except OSError:
                    pass
            try:
                os.rmdir(d)
            except OSError:
                left = True
        if self.path and os.path.normcase(os.path.abspath(self.path)) == os.path.normcase(os.path.abspath(p)):
            self._hist_reset()
            self.objs, self.sel, self.path = [], [], None
            self.undo_stack.clear()
            self.redo_stack.clear()
            self._set_dirty(False)
            self._selection_changed()
        name = os.path.splitext(os.path.basename(p))[0]
        self.hint(('Projekt „%s“ gelöscht - sein Ordner bleibt, weil noch andere Dateien darin liegen' if left else 'Projekt „%s“ gelöscht') % name)
        return True

    def confirm_delete(self, name, wait=DELETE_WAIT):
        """Rueckfrage vor dem Loeschen: "Ja" laesst sich erst nach wait Sekunden druecken. -> True / False"""
        import tkinter as tk
        from . import i18n
        T = i18n.T
        A = _th() == 'aero'
        P = DLG_AERO if A else DLG_COLORS
        win = tk.Toplevel(self)
        win.title('Projekt löschen')
        win.configure(bg=P['bg'], highlightthickness=2, highlightbackground=P['edge'])
        if A:                                                    # Aero: blauer Rand auch, wenn das Fenster den Fokus hat
            win.configure(highlightcolor=P['edge'])
        win.transient(self)
        win.resizable(False, False)
        res = {'ok': False, 'left': int(wait)}
        tk.Label(win, text=T('Projekt „%s“ wirklich löschen?') % name, bg=P['bg'], fg=P['head'], font=('Segoe UI', 13, 'bold')).pack(padx=26, pady=(20, 6))
        tk.Label(win, text='Die Datei wird endgültig entfernt und lässt sich nicht zurückholen.', bg=P['bg'], fg=P['text'],
                 font=('Segoe UI', 10)).pack(padx=26, pady=(0, 16))
        row = tk.Frame(win, bg=P['bg'])
        row.pack(pady=(0, 20))
        yes = tk.Button(row, text='', width=12, state='disabled', relief='flat', bg='#c0392b', fg='#ffffff', disabledforeground='#b9bfcc',
                        activebackground='#e04a3a', activeforeground='#ffffff', font=('Segoe UI', 10, 'bold'), cursor='hand2')
        no = tk.Button(row, text='Nein', width=12, relief='flat', bg=HONEY, fg='#1b1d23', activebackground=HONEY_LIGHT, font=('Segoe UI', 10, 'bold'),
                       cursor='hand2', command=win.destroy)
        cover = self._sm_dlg_aero(win, row, yes, no, P) if A else None

        def do_yes():
            if res['left'] <= 0:
                res['ok'] = True
                win.destroy()

        def tick():
            if not win.winfo_exists():
                return
            if res['left'] > 0:
                yes.configure(text=T('Ja (%d)') % res['left'], state='disabled', bg=P['bg'] if cover is not None else '#5a3a38')
                if cover is not None:
                    cover.configure(text=T('Ja (%d)') % res['left'])
                res['left'] -= 1
                win.after(1000, tick)
            else:
                yes.configure(text=T('Ja'), state='normal', bg=P['bg'] if cover is not None else '#c0392b')
                if cover is not None:
                    cover.place_forget()
        yes.configure(command=do_yes)
        yes.pack(side='left', padx=8)
        no.pack(side='left', padx=8)
        win.bind('<Escape>', lambda e: win.destroy())
        self._del_win, self._del_yes, self._del_res = win, yes, res
        tick()
        win.update_idletasks()
        try:
            x = self.winfo_rootx() + (self.winfo_width() - win.winfo_width()) // 2
            y = self.winfo_rooty() + (self.winfo_height() - win.winfo_height()) // 2
            win.geometry('+%d+%d' % (max(0, x), max(0, y)))
            win.grab_set()
            no.focus_set()
        except Exception:   # noqa
            pass
        self.wait_window(win)
        return bool(res['ok'])

    def _sm_dlg_aero(self, win, row, yes, no, P):
        """Knoepfe des Loesch-Dialogs im Aero-Design als Glanzknoepfe: Ja = rotes Gel, Nein = gelbes Gel, unter der Maus heller.
        Einen gesperrten tk.Button mit Bild rastert Tk - solange "Ja" gesperrt ist, liegt darum ein Bild (blasses Glas mit
        Restzeit) ueber ihm. Der Knopf mit dem Tastatur-Fokus hat einen blauen Leuchtrand (DLG_FOCUS); jeder Fokuswechsel setzt
        sein Bild neu. Ohne Fokusring (highlightthickness=0) zeichnet Tk einen Knopf beim Fokuswechsel sonst nicht neu: der
        gepunktete Fokusrahmen blieb auf "Nein" stehen, waehrend Tab schon auf "Ja" stand - Tab + Leertaste haette unbemerkt
        geloescht. -> dieses Bild (tk.Label) oder None (dann wie bisher)"""
        import tkinter as tk
        from . import aero
        if not (aero.HAVE_PIL and aero.ImageTk):
            return None
        W, H = 124, 34
        back = aero.hx(P['bg'])

        def img(st, focus=False):
            def build():
                im = aero.button_img(W, H, 'normal' if st == 'off' else st, back)
                if st == 'off':
                    from PIL import Image
                    im = Image.blend(im, Image.new('RGB', (W, H), back), 0.45)
                if focus:                                        # blauer Rand (2 px) statt der Gel-Kante, innen hell leuchtend
                    from PIL import ImageChops
                    r = min(H / 2.0 - 0.5, max(3.0, H * 0.3))
                    mid = aero.rmask(W, H, r, 2.0)
                    im.paste(aero.hx(DLG_FOCUS[0]), (0, 0, W, H), ImageChops.subtract(aero.rmask(W, H, r), mid))
                    glow = ImageChops.subtract(mid, aero.rmask(W, H, r, 3.2)).point(lambda v: v * 85 // 100)
                    im.paste(aero.hx(DLG_FOCUS[1]), (0, 0, W, H), glow)
                return im
            return aero.photo(win, ('sm_dlg', W, H, st, P['bg']) + (('focus',) if focus else ()), build)
        styles = {'yes': ('color', '#d9453a'), 'yes_hot': ('color', '#d9453a', True), 'no': 'honey', 'no_hot': 'honey_hot'}
        try:
            ims = {k: img(s) for k, s in styles.items()}
            ims.update({k + '_f': img(s, True) for k, s in styles.items()})
            ims['off'] = img('off')
        except Exception:   # noqa
            return None
        kw = dict(compound='center', width=W, height=H, bd=0, highlightthickness=0, relief='flat', overrelief='flat', padx=0, pady=0,
                  bg=P['bg'], activebackground=P['bg'])
        yes.configure(image=ims['yes'], fg='#ffffff', activeforeground='#ffffff', disabledforeground=P['off_text'], **kw)
        no.configure(image=ims['no'], fg='#1b1d23', activeforeground='#1b1d23', **kw)
        yes._aero_ims = no._aero_ims = ims

        def look(b, base):
            st = {'hot': False, 'focus': False}

            def set_(key, on):
                st[key] = on
                hot = st['hot'] and str(b.cget('state')) != 'disabled'      # gesperrt: kein Wechsel unter der Maus (wie bisher)
                try:
                    b.configure(image=ims[base + ('_hot' if hot else '') + ('_f' if st['focus'] else '')])
                except tk.TclError:
                    pass
            b.bind('<Enter>', lambda e: set_('hot', True))
            b.bind('<Leave>', lambda e: set_('hot', False))
            b.bind('<FocusIn>', lambda e: set_('focus', True))
            b.bind('<FocusOut>', lambda e: set_('focus', False))
        look(yes, 'yes')
        look(no, 'no')
        cover = tk.Label(row, image=ims['off'], text='', compound='center', bd=0, highlightthickness=0, padx=0, pady=0, width=W,
                         height=H, bg=P['bg'], fg=P['off_text'], font=('Segoe UI', 10, 'bold'))
        cover.place(in_=yes, x=0, y=0, relwidth=1, relheight=1)
        return cover
