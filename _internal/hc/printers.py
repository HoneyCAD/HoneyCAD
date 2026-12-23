# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""3D-Drucker und ihre Bauraeume (seit 0.80.0) - fuer die Groesse der Arbeitsplatte im Startmenue.

Wer die Masse seines Druckers nicht im Kopf hat, waehlt ihn aus der Liste; HoneyCAD traegt dann die Plattengroesse ein -
je Seite 1 mm kleiner als der Bauraum (MARGIN), damit nichts versehentlich ueber den Rand gebaut wird. Die Werte lassen sich
danach frei aendern.

Angaben: Bauraum X x Y x Z in mm laut Hersteller (Stand November 2026), auf ganze mm gerundet, ohne Gewaehr.
Fuer die Arbeitsplatte zaehlen nur X und Y (Nutzer: "die Hoehe ist irrelevant"); Z steht nur der Vollstaendigkeit halber in der Liste.
Bei Druckern mit zwei Duesen gilt der Bauraum mit EINER Duese (H2C: beide Duesen einzeln). Runde Druckbetten (Delta-Drucker,
Prusa Pro HT90) und Bandrucker (Creality CR-30) sind nicht aufgefuehrt. Jedes Modell steht in einer eigenen Zeile, auch wenn es
dieselben Masse hat wie ein anderes (Nutzer: "der vollstaendigkeit halber").

Gepruefte Erweiterung 0.117.1 (2026-11-29): jeder neue Wert von der Herstellerseite (Datenblatt, Vergleichstabelle oder Shop) und mit
einer zweiten Quelle abgeglichen - fuer FDM die Druckerprofile im Quellcode von OrcaSlicer bzw. Bambu Studio (weicht der Druckbereich dort
ab, gilt die Herstellerangabe), sonst Testberichte bzw. eine weitere Herstellerseite. Was sich nicht belegen
liess (z. B. Voron Switchwire: Quellen widersprechen sich), steht nicht in der Liste. Einzelheiten: Claude-Context/WISSEN/Druckerliste.md."""

MARGIN = 1                       # mm, um die die Arbeitsplatte an JEDER Seite kleiner ist als der Bauraum

# (Hersteller, Farbe der Kopfzeile, [(Modell, X, Y, Z), ...])
FDM = (
    ('Bambu Lab', '#00ae42', (
        ('A1 mini', 180, 180, 180), ('A1', 256, 256, 256), ('A2L', 330, 320, 325), ('P1P', 256, 256, 256), ('P1S', 256, 256, 256),
        ('P2S', 256, 256, 256), ('P3C', 256, 256, 260), ('X1', 256, 256, 256), ('X1 Carbon', 256, 256, 256), ('X1E', 256, 256, 256),
        ('X2D (Hauptdüse)', 256, 256, 260), ('H2D (eine Düse)', 325, 320, 325), ('H2D Pro (eine Düse)', 325, 320, 325),
        ('H2C (linke Düse)', 325, 320, 320), ('H2C (rechte Düse)', 305, 320, 325), ('H2S', 340, 320, 340), ('H3C', 330, 320, 325))),
    ('Prusa', '#fa6831', (
        ('MINI+', 180, 180, 180), ('MK3S+', 250, 210, 210), ('MK4', 250, 210, 220), ('MK4S', 250, 210, 220), ('CORE One', 250, 220, 270),
        ('CORE One+', 250, 220, 270), ('CORE One L', 300, 300, 330), ('CORE One L+', 300, 300, 330), ('XL', 360, 360, 360))),
    ('Creality', '#2c8ef8', (
        ('Ender-2 Pro', 165, 165, 180), ('Ender-3', 220, 220, 250), ('Ender-3 Pro', 220, 220, 250), ('Ender-3 V2', 220, 220, 250),
        ('Ender-3 Neo', 220, 220, 250), ('Ender-3 V2 Neo', 220, 220, 250), ('Ender-3 Max', 300, 300, 340), ('Ender-3 Max Neo', 300, 300, 320),
        ('Ender-3 S1', 220, 220, 270), ('Ender-3 S1 Pro', 220, 220, 270), ('Ender-3 S1 Plus', 300, 300, 300), ('Ender-3 V3 SE', 220, 220, 250),
        ('Ender-3 V3 KE', 220, 220, 240), ('Ender-3 V3', 220, 220, 250), ('Ender-3 V3 Plus', 300, 300, 330), ('Ender-3 V4', 220, 220, 235),
        ('Ender-5', 220, 220, 300), ('Ender-5 Pro', 220, 220, 300), ('Ender-5 S1', 220, 220, 280), ('Ender-5 Plus', 350, 350, 400),
        ('Ender-5 Max', 400, 400, 400), ('Ender-6', 250, 250, 400), ('Ender-7', 250, 250, 300),
        ('CR-6 SE', 235, 235, 250), ('CR-6 Max', 400, 400, 400), ('CR-10', 300, 300, 400), ('CR-10 V2', 300, 300, 400), ('CR-10 V3', 300, 300, 400),
        ('CR-10S Pro V2', 300, 300, 400), ('CR-10 Smart', 300, 300, 400), ('CR-10 Smart Pro', 300, 300, 400), ('CR-10 SE', 220, 220, 265),
        ('CR-10 S5', 500, 500, 500), ('CR-10 Max', 450, 450, 470), ('CR-X Pro', 300, 300, 400), ('CR-M4', 450, 450, 470), ('CP-01', 200, 200, 200),
        ('K1', 220, 220, 250), ('K1C', 220, 220, 250), ('K1 SE', 220, 220, 250), ('K1 Max', 300, 300, 300), ('K2 SE', 220, 215, 245),
        ('K2', 260, 260, 260), ('K2 Pro', 300, 300, 300), ('K2 Plus', 350, 350, 350), ('Hi', 260, 260, 300), ('SPARKX i7', 260, 260, 255),
        ('Sermoon V1', 175, 175, 165), ('Sermoon V1 Pro', 175, 175, 165), ('Sermoon D3', 300, 250, 300), ('Sermoon D3 Pro', 290, 220, 300))),
    ('Anycubic', '#1565c0', (
        ('i3 Mega S', 210, 210, 205), ('Vyper', 245, 245, 260), ('Kobra', 220, 220, 250), ('Kobra Go', 220, 220, 250), ('Kobra Neo', 220, 220, 250),
        ('Kobra Plus', 300, 300, 350), ('Kobra Max', 400, 400, 450), ('Kobra 2', 220, 220, 250), ('Kobra 2 Neo', 220, 220, 250),
        ('Kobra 2 Pro', 220, 220, 250), ('Kobra 2 Plus', 320, 320, 400), ('Kobra 2 Max', 420, 420, 500), ('Kobra 3', 250, 250, 260),
        ('Kobra 3 V2', 255, 255, 260), ('Kobra 3 Max', 420, 420, 500), ('Kobra 3 Max V2', 420, 420, 500), ('Kobra S1', 250, 250, 250),
        ('Kobra S1 Max', 350, 350, 350), ('Kobra X', 260, 260, 260))),
    ('Elegoo', '#e53935', (
        ('Neptune 2', 220, 220, 250), ('Neptune 2S', 220, 220, 250), ('Neptune 2D', 220, 220, 250), ('Neptune X', 220, 220, 300),
        ('Neptune 3', 220, 220, 280), ('Neptune 3 Pro', 225, 225, 280), ('Neptune 3 Plus', 320, 320, 400), ('Neptune 3 Max', 420, 420, 500),
        ('Neptune 4', 225, 225, 265), ('Neptune 4 Pro', 225, 225, 265), ('Neptune 4 Plus', 320, 320, 385), ('Neptune 4 Max', 420, 420, 480),
        ('Centauri Carbon', 256, 256, 256), ('Centauri 2', 256, 256, 256), ('Centauri Carbon 2', 256, 256, 256),
        ('OrangeStorm Giga', 800, 800, 1000))),
    ('Qidi', '#7b1fa2', (
        ('X-Smart 3', 175, 180, 170), ('X-Plus 3', 280, 280, 270), ('X-Max 3', 325, 325, 315), ('Q1 Pro', 245, 245, 240), ('Plus4', 305, 305, 280),
        ('Q2', 270, 270, 256), ('Q2C', 270, 270, 256), ('Plus 5', 320, 320, 300), ('Max4', 390, 390, 340))),
    ('Sovol', '#00897b', (
        ('Zero', 152, 152, 152), ('SV06', 220, 220, 250), ('SV06 ACE', 220, 220, 250), ('SV06 Plus', 300, 300, 340), ('SV06 Plus ACE', 300, 300, 350),
        ('SV07', 220, 220, 250), ('SV07 Plus', 300, 300, 350), ('SV08', 350, 350, 345), ('SV08 MAX', 500, 500, 500), ('M1D', 300, 300, 350))),
    ('Flashforge', '#f9a825', (
        ('Creator Pro 2', 200, 148, 150), ('Adventurer 4', 220, 200, 250), ('Adventurer 5M', 220, 220, 220), ('Adventurer 5M Pro', 220, 220, 220),
        ('AD5X', 220, 220, 220), ('Creator 5', 256, 256, 256), ('Creator 5 Pro', 256, 256, 256), ('Guider 3 Ultra (eine Düse)', 330, 330, 600),
        ('Guider 4', 300, 300, 300), ('Guider 4 Pro', 300, 300, 300))),
    ('AnkerMake', '#00a7e1', (
        ('M5', 235, 235, 250), ('M5C', 220, 220, 250))),
    ('Artillery', '#546e7a', (
        ('Genius Pro', 220, 220, 250), ('Sidewinder X2', 300, 300, 400), ('Sidewinder X3 Pro', 240, 240, 260), ('Sidewinder X3 Plus', 300, 300, 400),
        ('Sidewinder X4 Pro', 240, 240, 260), ('Sidewinder X4 Plus', 300, 300, 400), ('M1 Pro', 260, 260, 260), ('M1 Pro S1', 260, 260, 260))),
    ('Voron (Bausatz)', '#c62828', (
        ('V0.2', 120, 120, 120), ('Trident 250', 250, 250, 250), ('Trident 300', 300, 300, 250), ('Trident 350', 350, 350, 250),
        ('V2.4 250', 250, 250, 250), ('V2.4 300', 300, 300, 300), ('V2.4 350', 350, 350, 350))),
    ('Ultimaker', '#3949ab', (
        ('2+ Connect', 223, 220, 205), ('S3', 230, 190, 200), ('S5', 330, 240, 300), ('S7', 330, 240, 300), ('Factor 4', 330, 240, 300),
        ('Method XL (eine Düse)', 305, 340, 320))),
    ('Raise3D', '#0097a7', (
        ('E2', 330, 240, 240), ('E2CF', 330, 240, 240), ('Pro3', 300, 300, 300), ('Pro3 Plus', 300, 300, 605), ('Pro3 HS', 300, 300, 300),
        ('Pro3 Plus HS', 300, 300, 605), ('RMF500', 500, 500, 500))),
    ('Snapmaker', '#455a64', (
        ('2.0 A250T', 230, 250, 235), ('2.0 A350T', 320, 350, 330), ('Artisan', 400, 400, 400), ('J1', 300, 200, 200), ('J1s', 300, 200, 200),
        ('U1', 270, 270, 270))),
    ('Phrozen', '#8e24aa', (
        ('Arco', 300, 300, 300),)),
)
RESIN = (
    ('Elegoo', '#e53935', (
        ('Mars', 120, 68, 155), ('Mars 2 Pro', 129, 80, 160), ('Mars 3', 143, 90, 175), ('Mars 3 Pro', 143, 90, 175), ('Mars 4', 153, 78, 175),
        ('Mars 4 Max', 196, 122, 150), ('Mars 4 DLP', 133, 75, 150), ('Mars 4 Ultra', 153, 78, 165), ('Mars 5', 143, 90, 150),
        ('Mars 5 Ultra', 153, 78, 165), ('Saturn (4K)', 192, 120, 200), ('Saturn 8K', 219, 123, 210), ('Saturn 2', 219, 123, 250),
        ('Saturn 3', 219, 123, 250), ('Saturn 3 Ultra', 219, 123, 260), ('Saturn 4', 219, 123, 220), ('Saturn 4 Ultra', 219, 123, 220),
        ('Saturn 4 Ultra 16K', 212, 118, 220), ('Jupiter', 278, 156, 300), ('Jupiter SE', 278, 156, 300), ('Jupiter 2', 302, 162, 300))),
    ('Anycubic', '#1565c0', (
        ('Photon Mono', 130, 80, 165), ('Photon Mono 4K', 132, 80, 165), ('Photon Mono 2', 143, 89, 165), ('Photon Mono 4', 153, 87, 165),
        ('Photon Mono 4 Ultra', 153, 87, 165), ('Photon Mono X', 192, 120, 245), ('Photon Mono X 6K', 197, 122, 245),
        ('Photon Mono X2', 196, 122, 200), ('Photon M3', 163, 102, 180), ('Photon M3 Plus', 197, 122, 245), ('Photon M3 Premium', 219, 123, 250),
        ('Photon M3 Max', 298, 164, 300), ('Photon Mono M5', 218, 123, 200), ('Photon Mono M5s', 218, 123, 200), ('Photon Mono M7', 223, 126, 230),
        ('Photon Mono M7 Pro', 223, 126, 230), ('Photon Mono M7 Max', 298, 164, 300), ('Photon P1', 223, 126, 230),
        ('Photon P1 Max', 286, 214, 300))),
    ('Phrozen', '#8e24aa', (
        ('Sonic Mini 4K', 134, 75, 130), ('Sonic Mini 8K', 165, 72, 180), ('Sonic Mini 8K S', 165, 72, 170), ('Sonic Mighty 4K', 200, 125, 220),
        ('Sonic Mighty 8K', 218, 123, 235), ('Sonic Mighty 12K', 218, 123, 235), ('Sonic Mighty Revo (14K)', 223, 126, 235),
        ('Sonic Mighty Revo 16K', 212, 118, 235), ('Sonic Mighty Revo 16K MAX', 302, 162, 300), ('Sonic Mega 8K', 330, 185, 400),
        ('Sonic Mega 8K V2', 330, 185, 400), ('Sonic Mega 8K S', 330, 185, 300))),
    ('Formlabs', '#5d6d7e', (
        ('Form 2', 145, 145, 175), ('Form 3', 145, 145, 185), ('Form 3+', 145, 145, 185), ('Form 3B', 145, 145, 185), ('Form 3L', 335, 200, 300),
        ('Form 3BL', 335, 200, 300), ('Form 4', 200, 125, 210), ('Form 4B', 200, 125, 210), ('Form 4L', 353, 196, 350), ('Form 4BL', 353, 196, 350))),
    ('Creality', '#2c8ef8', (
        ('LD-002R', 119, 65, 160), ('Halot-One', 127, 80, 160), ('Halot-One Pro', 130, 122, 160), ('Halot-One Plus', 172, 102, 160),
        ('Halot-Lite', 192, 120, 200), ('Halot-Sky', 192, 120, 200), ('Halot-Sky 2022', 198, 123, 200), ('Halot-Ray', 198, 123, 210),
        ('Halot-Max', 293, 165, 300), ('Halot-Mage', 228, 128, 230), ('Halot-Mage Pro', 228, 128, 230), ('Halot-X1', 212, 118, 200))),
    ('Prusa', '#fa6831', (
        ('SL1', 120, 68, 150), ('SL1S Speed', 127, 80, 150))),
    ('Uniformation', '#00838f', (
        ('GKtwo', 228, 128, 245), ('GK3 Ultra', 300, 160, 300))),
    ('HeyGears', '#ef6c00', (
        ('UltraCraft Reflex', 222, 122, 230), ('UltraCraft Reflex RS', 222, 122, 230))),
)
GROUPS = (('fdm', 'FDM-Drucker (Filament)', '#f5a623', FDM), ('resin', 'Resin-Drucker (Harz)', '#9b59b6', RESIN))


def plate(x, y):
    """Bauraum -> Groesse der Arbeitsplatte in HoneyCAD (je Seite MARGIN kleiner)"""
    return max(10, int(x) - 2 * MARGIN), max(10, int(y) - 2 * MARGIN)


def all_models():
    """-> [(Technik, Hersteller, Modell, X, Y, Z)]"""
    return [(key, maker, m[0], m[1], m[2], m[3]) for key, _lab, _col, makers in GROUPS for maker, _c, models in makers for m in models]


def _ink(hexcol):
    """dunkle oder helle Schrift auf dieser Farbe?"""
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return '#1b1d23' if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else '#ffffff'


def choose(app, on_pick=None):
    """Fenster "Drucker-Modell waehlen": Hersteller zum Aufklappen, getrennt nach FDM und Resin, mit Suche. Ein Klick auf ein
    Modell waehlt es: on_pick(Hersteller, Modell, X, Y, Z). -> Fenster (fuer Tests: win.pick(...), win.rows, win.toggle(...))"""
    import tkinter as tk
    from . import i18n, ui
    T = i18n.T
    win = tk.Toplevel(app)
    win.title('Drucker-Modell wählen')
    win.configure(bg=ui.PANEL)
    win.transient(app)
    win.geometry('720x700')
    win.minsize(600, 420)
    tk.Label(win, text='Drucker-Modell wählen', bg=ui.PANEL, fg=ui.ACCTXT, font=('Segoe UI', 14, 'bold')).pack(anchor='w', padx=16, pady=(14, 2))
    tk.Label(win, text=T('Die Arbeitsplatte wird je Seite %d mm kleiner als das Druckbett eingetragen - so baust du nie über den Rand. '
                         'Die Größe lässt sich danach frei ändern.') % MARGIN,
             bg=ui.PANEL, fg=ui.MUTED, font=('Segoe UI', 9), wraplength=ui.px(app, 680), justify='left').pack(anchor='w', padx=16)
    bar = tk.Frame(win, bg=ui.PANEL)
    bar.pack(fill='x', padx=16, pady=(10, 6))
    tk.Label(bar, text='Suchen:', bg=ui.PANEL, fg=ui.FG, font=('Segoe UI', 10)).pack(side='left')
    q = tk.StringVar()
    ent = tk.Entry(bar, textvariable=q, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat', font=('Segoe UI', 11), width=26)
    ent.pack(side='left', padx=8, ipady=3)
    info = tk.Label(bar, text='', bg=ui.PANEL, fg=ui.MUTED, font=('Segoe UI', 9))
    info.pack(side='right')
    wrap = tk.Frame(win, bg=ui.PANEL)
    wrap.pack(fill='both', expand=True, padx=16, pady=(0, 6))
    cv = tk.Canvas(wrap, bg=ui.PANEL, highlightthickness=0)
    from .hollowmode import aero_sb, aero_sb_follow, theme_follow
    sb = aero_sb(wrap, [(cv, 'y')], orient='vertical', command=cv.yview)     # Aero: ttk (hell), sonst wie bisher
    sb.pack(side='right', fill='y')
    theme_follow(app, cv, lambda: aero_sb_follow(wrap))                     # Designwechsel bei offenem Fenster
    cv.pack(side='left', fill='both', expand=True)
    body = tk.Frame(cv, bg=ui.PANEL)
    wid = cv.create_window(0, 0, anchor='nw', window=body)
    body.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
    cv.bind('<Configure>', lambda e: cv.itemconfigure(wid, width=e.width))
    from . import aero
    win.bind('<MouseWheel>', lambda e: (aero.scroll_units(cv, -1 if e.delta > 0 else 1), 'break')[1])
    foot = tk.Frame(win, bg=ui.PANEL)
    foot.pack(fill='x', padx=16, pady=(0, 12))
    tk.Label(foot, text=T('Angaben der Hersteller, ohne Gewähr. Zwei Düsen: Druckbett mit einer Düse.'), bg=ui.PANEL, fg=ui.MUTED,
             font=('Segoe UI', 8)).pack(side='left')
    ui.Btn(foot, 'Schließen', win.destroy, 'Fenster schließen', app, bg=ui.PANEL2, pady=3).pack(side='right')
    win.open = set()                 # aufgeklappte Hersteller: (Technik, Hersteller)
    win.rows = []                    # sichtbare Modell-Zeilen: (Technik, Hersteller, Modell, X, Y, Z)
    win.heads = []                   # gezeigte Hersteller-Zeilen: (Technik, Hersteller, Anzahl)

    def pick(maker, model, x, y, z):
        if on_pick:
            on_pick(maker, model, x, y, z)
        win.destroy()

    def toggle(key):
        if key in win.open:
            win.open.discard(key)
        else:
            win.open.add(key)
        build()

    def build(*_):
        for w in body.winfo_children():
            w.destroy()
        win.rows, win.heads = [], []
        needle = q.get().strip().lower()
        shown = 0
        for gkey, glab, gcol, makers in GROUPS:
            block = []
            for maker, col, models in makers:
                hit = [m for m in models if not needle or needle in (maker + ' ' + m[0]).lower()]
                if hit:
                    block.append((maker, col, hit))
            if not block:
                continue
            g = tk.Frame(body, bg=gcol)
            g.pack(fill='x', pady=(8, 3))
            tk.Label(g, text=T(glab), bg=gcol, fg=_ink(gcol), font=('Segoe UI', 11, 'bold'), padx=10, pady=4).pack(side='left')
            tk.Label(g, text=T('%d Modelle') % sum(len(h) for _m, _c, h in block), bg=gcol, fg=_ink(gcol), font=('Segoe UI', 9), padx=10).pack(side='right')
            for maker, col, hit in block:
                key = (gkey, maker)
                is_open = bool(needle) or key in win.open
                win.heads.append((gkey, maker, len(hit)))
                h = tk.Frame(body, bg=ui.PANEL2, cursor='hand2')
                h.pack(fill='x', pady=1)
                tk.Frame(h, bg=col, width=8).pack(side='left', fill='y')
                l1 = tk.Label(h, text=('▾  ' if is_open else '▸  ') + maker, bg=ui.PANEL2, fg=ui.FG, font=('Segoe UI', 10, 'bold'), padx=8, pady=5)
                l1.pack(side='left')
                l2 = tk.Label(h, text=T('%d Modelle') % len(hit), bg=ui.PANEL2, fg=ui.MUTED, font=('Segoe UI', 9), padx=10)
                l2.pack(side='right')
                for w in (h, l1, l2):
                    w.bind('<Button-1>', lambda e, k=key: toggle(k))
                if not is_open:
                    continue
                for i, (model, x, y, z) in enumerate(hit):
                    px, py = plate(x, y)
                    bg = ui.PANEL if i % 2 else ui.PANEL3
                    r = tk.Frame(body, bg=bg, cursor='hand2')
                    r.pack(fill='x')
                    tk.Frame(r, bg=col, width=3).pack(side='left', fill='y', padx=(5, 0))
                    a = tk.Label(r, text=model, bg=bg, fg=ui.FG, font=('Segoe UI', 10), padx=10, pady=3, anchor='w')
                    a.pack(side='left')
                    c = tk.Label(r, text=T('Platte %d × %d mm') % (px, py), bg=bg, fg=ui.ACCTXT, font=('Segoe UI', 10, 'bold'), padx=10)
                    c.pack(side='right')
                    b = tk.Label(r, text=T('Druckbett %d × %d mm') % (x, y), bg=bg, fg=ui.MUTED, font=('Segoe UI', 9), padx=6)
                    b.pack(side='right')
                    for w in (r, a, b, c):
                        w.bind('<Button-1>', lambda e, mk=maker, m=model, x=x, y=y, z=z: pick(mk, m, x, y, z))
                    win.rows.append((gkey, maker, model, x, y, z))
                    shown += 1
        if not win.heads:
            tk.Label(body, text=T('Kein Drucker gefunden - die Größe lässt sich auch von Hand eintragen.'), bg=ui.PANEL, fg=ui.MUTED,
                     font=('Segoe UI', 10), pady=20).pack()
        info.configure(text=T('%d Drucker in der Liste') % len(all_models()))
        cv.yview_moveto(0.0)

    q.trace_add('write', build)
    win.pick, win.toggle, win.build, win.search = pick, toggle, build, q
    build()
    ent.focus_set()
    ui.fit_window(win, 720, 700)                                  # 0.161.1: waechst mit DPI und UI-Groesse
    return win
