# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Filamente und Farben: was die Hersteller an Cyan, Magenta, Gelb, Weiß und Schwarz verkaufen (Hex, TD), und die Farbräume zum Rechnen.

Bis 0.192.0 stand das im Add-on CYMK Mischer. Seit 0.193.0 gehört es zum Programm, weil auch die Lithophane damit rechnen: So braucht keines
der beiden Add-ons das andere."""
import numpy as np

ROLES = ('C', 'M', 'Y', 'W', 'K')
ROLE_DE = {'C': 'Cyan', 'M': 'Magenta', 'Y': 'Gelb', 'W': 'Weiß', 'K': 'Schwarz'}

# Filament-Sätze je Hersteller und Linie: fil = Vorgabe je Rolle, alts = weitere Farben, die der Hersteller für diese Rolle wirklich
# verkauft (0.4.0; Nutzer: „nur die auswahl der vorhandenen farben die der hersteller wirklich anbietet, magenta/pink, wasser
# blau/cyan“ – „dazu die jeweils korrekten werte hinterlegen“). Einträge (Name, Hex, TD, Quelle, Schätzwert?). Stand 2026-12-15 nach
# Recherche und Gegenprüfung (Workflow wf_afa59536-c62, Rohdaten build/t60/recherche_farben.json, Regeln WISSEN/CYMK_Mischer.md):
# nur kaufbare, deckende Farben; Hex gemessen > Hersteller > Community (Geeetechs Shop-Farbfelder sind allgemein, nicht je Farbe);
# TD gemessen (filamentcolors.xyz) > HueForge-Bibliothek > 3dfilamentprofiles (Mehrheit); ohne belegten TD ein Schätzwert aus der
# ähnlichsten belegten Farbe (Schätzwert? = True, im Fenster „≈ Schätzwert“). Was der Testdruck des Nutzers bestätigt hat, bleibt.
SETS = [
    dict(key='bambu_pla', label='Bambu Lab PLA Basic', short='PLA Basic', mat='PLA', fil=dict(
        C=('PLA Basic Cyan (10603)', '#0086d6', 3.5, 'Hex Bambu; TD HueForge-Bibliothek', False),
        M=('PLA Basic Magenta (10202)', '#cd007b', 3.0, 'Hex und TD HueForge-Bibliothek (Bambu selbst: #ec008c)', False),
        Y=('PLA Basic Yellow (10400)', '#f4ee2a', 6.0, 'Hex Bambu; TD HueForge-Bibliothek (Community 6 bei 33 Stimmen; TD1S-Messung 5.0)', False),
        W=('PLA Basic Jade White (10100)', '#ffffff', 5.0, 'Hex Bambu; TD HueForge-Bibliothek', False),
        K=('PLA Basic Black (10101)', '#000000', 0.6, 'Hex Bambu; TD HueForge-Bibliothek', False)),
        alts=dict(
            C=[('PLA Basic Turquoise (10605)', '#00b1b7', 1.4, 'Hex Bambu; TD HueForge-Bibliothek', False)],
            M=[('PLA Basic Hot Pink (10204)', '#f5547c', 3.9, 'Hex Bambu; TD HueForge-Bibliothek', False),
               ('PLA Basic Pink (10203)', '#f55a74', 8.0, 'Hex Bambu; TD HueForge-Bibliothek', False)],
            Y=[('PLA Basic Sunflower Yellow (10402)', '#fec600', 4.4, 'Hex Bambu; TD HueForge-Bibliothek', False)])),
    # Bambu PLA Palette (0.5.0): die CMYK-Reihe zum Mischen. Hex aus dem Rezept-Katalog von Bambu Studio 2.9.2; TD nirgends belegt
    dict(key='bambu_palette', label='Bambu Lab PLA Palette', short='PLA Palette', mat='PLA', fil=dict(
        C=('PLA Palette Cyan', '#0090da', 3.5, 'Hex Bambu Studio; TD unbekannt – Schätzwert nach PLA Basic Cyan', True),
        M=('PLA Palette Magenta', '#e24585', 3.0, 'Hex Bambu Studio; TD unbekannt – Schätzwert nach PLA Basic Magenta', True),
        Y=('PLA Palette Yellow', '#fce300', 6.0, 'Hex Bambu Studio; TD unbekannt – Schätzwert nach PLA Basic Yellow', True),
        W=('PLA Palette White', '#ffffff', 5.0, 'Hex Bambu Studio; TD unbekannt – Schätzwert nach PLA Basic Jade White', True),
        K=('PLA Palette Black', '#000000', 0.6, 'Hex Bambu Studio; TD unbekannt – Schätzwert nach PLA Basic Black', True))),
    # Bambu PETG: PETG HF ist eingestellt (nur Restbestände) - kaufbar ist PETG Basic; für keine ihrer Farben gibt es einen
    # belegten TD (Recherche 2026-12-15): alle TD geschätzt
    dict(key='bambu_petg', label='Bambu Lab PETG Basic', short='PETG Basic', mat='PETG', fil=dict(
        C=('PETG Basic Navy Blue (30604)', '#0086d6', 2.9, 'Hex Bambu; TD unbekannt – Schätzwert nach PETG HF Lake Blue', True),
        M=('PETG Basic Hot Pink (30702)', '#f277c6', 3.9, 'Hex Bambu; TD unbekannt – Schätzwert nach PLA Basic Hot Pink', True),
        Y=('PETG Basic Yellow (30402)', '#fce300', 6.0, 'Hex Bambu; TD unbekannt – Schätzwert nach der früheren PETG Basic Yellow (HueForge)', True),
        W=('PETG Basic White (30106)', '#ffffff', 3.5, 'Hex Bambu; TD unbekannt – Schätzwert nach der früheren PETG Basic White (HueForge)', True),
        K=('PETG Basic Black (30105)', '#000000', 0.8, 'Hex Bambu; TD unbekannt – Schätzwert nach PETG HF Black (HueForge)', True)),
        alts=dict(
            Y=[('PETG Basic Sunflower Yellow (30404)', '#ffb81c', 4.4, 'Hex Bambu; TD unbekannt – Schätzwert nach PLA Basic Sunflower Yellow', True)])),
    dict(key='sunlu_pla', label='SUNLU PLA', mat='PLA', fil=dict(
        C=('SUNLU PLA Cyan', '#00a3e0', 0.6, 'Hex SUNLU; TD 3dfilamentprofiles: 0.6 und 1.6 je 2 Stimmen', True),
        M=('SUNLU PLA Magenta', '#c52e79', 3.4, 'Hex SUNLU; TD 3dfilamentprofiles (5 Stimmen)', False),
        Y=('SUNLU PLA Yellow', '#fff13f', 11.0, 'Hex SUNLU; TD 3dfilamentprofiles (8 Stimmen)', False),
        W=('SUNLU PLA White', '#ffffff', 7.1, 'Hex SUNLU; TD gemessen (filamentcolors.xyz)', False),
        K=('SUNLU PLA Black', '#000000', 0.1, 'Hex SUNLU; TD gemessen (filamentcolors.xyz; Community 1)', False)),
        alts=dict(
            C=[('SUNLU PLA Sky Blue', '#0cb7cc', 4.0, 'Hex und TD gemessen (filamentcolors.xyz)', False)],
            M=[('SUNLU PLA Fuchsia', '#f20dc4', 1.3, 'Hex und TD 3dfilamentprofiles (5 Stimmen); Verkauf unklar', True),
               ('SUNLU PLA Sakura Pink', '#fabbce', 7.6, 'Hex SUNLU; TD 3dfilamentprofiles (3 Stimmen)', True)],
            Y=[('SUNLU PLA Lemon Yellow', '#fbf9af', 5.0, 'Hex SUNLU; TD 3dfilamentprofiles (3 Stimmen)', True),
               ('SUNLU PLA Vivid Yellow', '#eac642', 3.0, 'Hex SUNLU; TD 3dfilamentprofiles (2 Stimmen)', True)],
            W=[('SUNLU PLA Bone White', '#eee7d4', 1.7, 'Hex SUNLU; TD 3dfilamentprofiles (11 Stimmen)', False),
               ('SUNLU PLA Ceramic White', '#f4f9ff', 2.1, 'Hex SUNLU; TD unsicher (3dfilamentprofiles „Ceramic/Porcelain White“)', True)])),
    # SUNLU PETG (normale Linie, nicht PETG 2.0 = matt). PINK (Nutzer 2026-12-15: „Die Sunlu farbe ist pink, sieht aber aus wie
    # magenta“; bei Amazon, nicht im SUNLU-Shop) ist kein Prozess-Magenta: im Testdruck (Frieren) blass und durchscheinend - aus dem
    # Foto zurückgerechnet #e49dc0 / TD 17 (mittleres dE 5,5; Katalog-Hex #ee68ca ungemessen, TD nirgends belegt)
    dict(key='sunlu_petg', label='SUNLU PETG', mat='PETG', fil=dict(
        C=('SUNLU PETG Cyan', '#00a3e0', 1.2, 'Hex SUNLU; TD 3dfilamentprofiles: 1.2 (3 Stimmen), 6.1 (1)', True),
        M=('SUNLU PETG Magenta', '#c52e79', 3.8, 'Hex SUNLU; TD 3dfilamentprofiles (4 Stimmen)', True),
        Y=('SUNLU PETG Yellow', '#fff13f', 6.0, 'Hex SUNLU; TD 3dfilamentprofiles (7 Stimmen)', False),
        W=('SUNLU PETG White', '#ffffff', 7.6, 'Hex SUNLU; TD gemessen (filamentcolors.xyz; HueForge 10, Community 8)', False),
        K=('SUNLU PETG Black', '#000000', 0.1, 'Hex SUNLU; TD 3dfilamentprofiles (33 Stimmen)', False)),
        alts=dict(
            C=[('SUNLU PETG Sky Blue', '#3ad6ef', 4.0, 'Hex 3dfilamentprofiles (unsicher); TD unbekannt – Schätzwert nach SUNLU PLA Sky Blue', True)],
            M=[('SUNLU PETG Pink', '#e49dc0', 17.0, 'am Testdruck des Nutzers zurückgerechnet (Foto, 2026-12-15): blass, durchscheinend', True),
               ('SUNLU PETG Sakura Pink', '#ffbac3', 8.0, 'Hex 3dfilamentprofiles; TD 3dfilamentprofiles (5 Stimmen)', False)],
            Y=[('SUNLU PETG Lemon Yellow', '#ffff80', 6.0, 'Hex 3dfilamentprofiles; TD unbekannt – Schätzwert nach PETG Yellow', True),
               ('SUNLU PETG Vivid Yellow', '#eac642', 3.0, 'Hex SUNLU; TD unbekannt – Schätzwert nach SUNLU PLA Vivid Yellow', True)],
            W=[('SUNLU PETG Bone White', '#eee7d4', 1.7, 'Hex SUNLU; TD unbekannt – Schätzwert nach SUNLU PLA Bone White', True)])),
    # Geeetech (Nutzer: „Generic PETG cyan und weiß sind von geeetech … Die sind viel kräftiger!“). Kein Magenta im Sortiment, nur
    # Pink. Water Blue und Weiß wie im Testdruck bestätigt (Foto-Abgleich dE 5,5)
    dict(key='geeetech_petg', label='Geeetech PETG', mat='PETG', fil=dict(
        C=('Geeetech PETG Water Blue', '#04aacb', 4.4, 'Hex Katalog; TD unbekannt – Schätzwert nach Geeetech PLA Water Blue (6 Stimmen)', True),
        M=('Geeetech PETG Pink', '#b645a9', 4.0, 'kein Magenta bei Geeetech; Hex Open Filament Database (unsicher); TD unbekannt – Schätzwert', True),
        Y=('Geeetech PETG Yellow', '#fbe000', 10.0, 'Hex Katalog; TD 3dfilamentprofiles (3 Stimmen)', True),
        W=('Geeetech PETG White', '#e6e8e3', 5.0, 'Hex und TD gemessen (filamentcolors.xyz Nr. 2941; Community 9)', False),
        K=('Geeetech PETG Black', '#000000', 1.7, 'TD 3dfilamentprofiles (20 Stimmen)', False))),
    dict(key='geeetech_pla', label='Geeetech PLA', mat='PLA', fil=dict(
        C=('Geeetech PLA Water Blue', '#0caaca', 4.4, 'Hex gemessen (filamentcolors.xyz); TD 3dfilamentprofiles (6 Stimmen)', False),
        M=('Geeetech PLA Pink', '#e598b9', 2.4, 'kein Magenta bei Geeetech; Hex und TD 3dfilamentprofiles (1 Stimme)', True),
        Y=('Geeetech PLA Yellow', '#fff454', 8.8, 'Hex Katalog; TD 3dfilamentprofiles (4 Stimmen)', True),
        W=('Geeetech PLA White', '#dee2e5', 2.9, 'Hex gemessen (filamentcolors.xyz); TD 3dfilamentprofiles (7 Stimmen)', False),
        K=('Geeetech PLA Black', '#3c3c3b', 0.5, 'Hex gemessen (filamentcolors.xyz); TD 3dfilamentprofiles (5 Stimmen)', False)),
        alts=dict(
            W=[('Geeetech PLA Bone White', '#decfab', 2.0, 'Hex Geeetech; TD 3dfilamentprofiles (5 Stimmen)', True)])),
]


# bis 0.3.0 eigene Sätze, seit 0.4.0 eine Farbe im Sortiment: alter Schlüssel -> (Satz, {Rolle: Farbe})
OLD_SETS = {'sunlu_petg_pink': ('sunlu_petg', {'M': 'SUNLU PETG Pink'})}


def set_by_key(key):
    key = OLD_SETS.get(key, (key, None))[0]
    return next((s for s in SETS if s['key'] == key), SETS[0])


def choices(set_key, role):
    """Farben, die der Hersteller für diesen Platz wirklich anbietet - Vorgabe zuerst (0.4.0; Nutzer: „So hat man nur die auswahl
    der vorhandenen farben die der hersteller wirklich anbietet, magenta/pink, wasser blau/cyan“ - „dazu die jeweils korrekten werte
    hinterlegen damit sich das automatisch einstellt“). Einträge (Name, Hex, TD, Quelle, Schätzwert?)."""
    s = set_by_key(set_key)
    return [s['fil'][role]] + list((s.get('alts') or {}).get(role, ()))


def short_name(set_key, name):
    """Name ohne Hersteller und Linie davor (Auswahlliste): 'SUNLU PETG Pink' -> 'Pink'"""
    s = set_by_key(set_key)
    w = s['label'].split()
    for pre in [' '.join(w[k:]) for k in range(len(w))] + [s['mat']]:          # längster Vorsatz zuerst ('PLA Basic' vor 'PLA')
        if name.startswith(pre + ' ') and len(name) > len(pre) + 1:
            return name[len(pre) + 1:]
    return name


def migrate(set_key, brands=None, picks=None):
    """Gespeicherte Auswahl auf den Stand 0.4.0: alter Satz -> Satz + Farbe; unbekannte Hersteller und Farben fallen weg.
    -> (set_key, brands, picks)"""
    keys = [s['key'] for s in SETS]
    picks = {r: str(n) for r, n in dict(picks or {}).items() if r in ROLES}
    if set_key in OLD_SETS:
        set_key, extra = OLD_SETS[set_key]
        for r, n in extra.items():
            picks.setdefault(r, n)
    if set_key not in keys:
        set_key = SETS[0]['key']
    out = {}
    for r, k in dict(brands or {}).items():
        if r not in ROLES:
            continue
        if k in OLD_SETS:
            k, extra = OLD_SETS[k]
            if r in extra:
                picks.setdefault(r, extra[r])
        if k in keys and k != set_key:
            out[r] = k
    picks = {r: n for r, n in picks.items() if n in [c[0] for c in choices(out.get(r, set_key), r)]}
    return set_key, out, picks


def roles_of(fourth='W', fifth=False):
    """Rollen in der Vorgabe-Reihenfolge; fifth (0.5.0, Nutzer: „die option 5. rolle hinzufügen“): Platz 5 bekommt das andere von
    Schwarz und Weiß"""
    return ['C', 'M', 'Y', fourth] + (['K' if fourth == 'W' else 'W'] if fifth else [])


def filaments(set_key, fourth='W', order=None, edits=None, brands=None, picks=None, fifth=False):
    """Filamente in AMS-Reihenfolge: [dict(role, name, hex, td, src, est, slot, set, mat)]. fourth 'W' oder 'K'; order = Rollen
    je Steckplatz (z. B. 'CMYW'); edits = {Rolle: dict(hex=?, td=?)} eigene Werte; brands = {Rolle: Satz} eigener Hersteller je
    Steckplatz (0.2.0 - Nutzer: Cyan und Weiß von Geeetech, Magenta und Gelb von SUNLU); picks = {Rolle: Farbname} Farbe aus dem
    Sortiment des Herstellers (0.4.0, sonst die Vorgabe)."""
    roles = list(order) if order else roles_of(fourth, fifth)
    if sorted(roles) != sorted(roles_of(fourth, fifth)):
        roles = roles_of(fourth, fifth)
    set_key, brands, picks = migrate(set_key, brands, picks)
    out = []
    for i, r in enumerate(roles):
        s = set_by_key(brands.get(r) or set_key)
        opts = choices(s['key'], r)
        name, hx, td, src, est = next((c for c in opts if c[0] == picks.get(r)), opts[0])
        e = (edits or {}).get(r) or {}
        if e.get('hex'):
            hx, src, est = e['hex'], 'eigener Wert', False
        if e.get('td'):
            td, src, est = float(e['td']), 'eigener Wert', False
        out.append(dict(role=r, name=name, hex=hx.lower(), td=float(td), src=src, est=bool(est), slot=i + 1, set=s['key'],
                        mat=s['mat']))
    return out


# ------------------------------------------------------------------ Farben
M_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
WP = np.array([0.95047, 1.0, 1.08883])
LUM = M_XYZ[1]


def hex_rgb(h):
    h = str(h).strip().lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(rgb):
    return '#%02x%02x%02x' % tuple(int(max(0, min(255, round(float(v))))) for v in rgb)


def lin_of(rgb255):
    c = np.asarray(rgb255, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_of(lin):
    lin = np.clip(np.asarray(lin, dtype=np.float64), 0, 1)
    c = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return c * 255.0


def lin_hex(h):
    return lin_of(hex_rgb(h))


def lab_of_lin(lin):
    xyz = np.asarray(lin, dtype=np.float64) @ M_XYZ.T / WP
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def lab_hex(h):
    return lab_of_lin(lin_hex(h))


def de2000(a, b):
    """CIEDE2000 zwischen Lab-Feldern (gleiche Form oder Rundsendung)"""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    L1, a1, b1 = a[..., 0], a[..., 1], a[..., 2]
    L2, a2, b2 = b[..., 0], b[..., 1], b[..., 2]
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cm ** 7 / (Cm ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    zero = C1p * C2p == 0
    dh = np.where(zero, 0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh) / 2)
    Lpm, Cpm = (L1 + L2) / 2, (C1p + C2p) / 2
    hs = h1p + h2p
    hpm = np.where(zero, hs, np.where(np.abs(h1p - h2p) <= 180, hs / 2, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hpm - 30)) + 0.24 * np.cos(np.radians(2 * hpm)) + 0.32 * np.cos(np.radians(3 * hpm + 6))
         - 0.20 * np.cos(np.radians(4 * hpm - 63)))
    dth = 30 * np.exp(-(((hpm - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cpm ** 7 / (Cpm ** 7 + 25.0 ** 7))
    Sl = 1 + 0.015 * (Lpm - 50) ** 2 / np.sqrt(20 + (Lpm - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cpm, 1 + 0.015 * Cpm * T
    Rt = -np.sin(np.radians(2 * dth)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))
