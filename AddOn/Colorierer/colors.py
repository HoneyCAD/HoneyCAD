# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Farben: benannte Vorschlaege (auch fuer die KI) und, wenn das Add-on "CYMK Mischer" an ist, die Druckfarben aus fuenf
Rollen (Cyan, Magenta, Gelb, Weiss, Schwarz): welche Farbe laesst sich mischen, wie sieht sie gedruckt aus, wie weit weicht sie ab.

Ohne CYMK Mischer gibt es hier nur freie Farben (eine Rolle je Farbe)."""
import numpy as np

# (deutsch, englisch, Farbe)
NAMED = (
    ('Weiß', 'White', '#f4f4f2'), ('Hellgrau', 'Light grey', '#c4c8cc'), ('Grau', 'Grey', '#8a9096'), ('Dunkelgrau', 'Dark grey', '#4c5156'),
    ('Schwarz', 'Black', '#16181a'), ('Silber', 'Silver', '#b4bbc2'),
    ('Rot', 'Red', '#c8322d'), ('Dunkelrot', 'Dark red', '#7e2522'), ('Orange', 'Orange', '#e27a2b'), ('Gelb', 'Yellow', '#ecc72a'),
    ('Gold', 'Gold', '#d7a12c'), ('Altgold', 'Old gold', '#a97b27'), ('Bronze', 'Bronze', '#8c5f33'), ('Kupfer', 'Copper', '#b06a42'),
    ('Beige', 'Beige', '#e8dcb4'), ('Wüstensand', 'Desert sand', '#e3cf96'), ('Haut hell', 'Skin light', '#e6b795'),
    ('Haut dunkel', 'Skin dark', '#8d5b3f'), ('Hellbraun', 'Light brown', '#a5744a'), ('Braun', 'Brown', '#6f452b'),
    ('Dunkelbraun', 'Dark brown', '#46301f'), ('Hellgrün', 'Light green', '#8bbf4d'), ('Grün', 'Green', '#3f8f45'),
    ('Dunkelgrün', 'Dark green', '#245a34'), ('Türkis', 'Turquoise', '#2fa3a0'), ('Hellblau', 'Light blue', '#7db7de'),
    ('Blau', 'Blue', '#2765b5'), ('Lapisblau', 'Lapis blue', '#1f4c9c'), ('Dunkelblau', 'Dark blue', '#1d2f5e'),
    ('Violett', 'Violet', '#6b4a9c'), ('Rosa', 'Pink', '#e59ab0'), ('Magenta', 'Magenta', '#c0417e'),
)
BLACK = '#16181a'
ADDON = 'CYMKMischer'


def lookup(text):
    """Farbe aus hex ('#d7a12c') oder Namen (deutsch/englisch, Gross/Klein egal) -> hex oder None"""
    from .session import hex_ok
    t = str(text or '').strip()
    h = hex_ok(t)
    if h and (t.startswith('#') or any(ch.isdigit() for ch in t) or len(t) == 6):
        return h
    k = t.lower().replace('ss', 'ß') if t.lower() in ('weiss',) else t.lower()
    alias = {'gray': 'grey', 'light gray': 'light grey', 'dark gray': 'dark grey', 'lapis': 'lapis blue', 'sand': 'wüstensand', 'sandstein': 'wüstensand',
             'sandstone': 'desert sand', 'grey-blue': 'blue', 'purple': 'violet', 'navy': 'dark blue'}
    k = alias.get(k, k)
    for de, en, c in NAMED:
        if k in (de.lower(), en.lower()):
            return c
    return None


def name_of(c):
    """Name der naechsten benannten Farbe, wenn sie (fast) gleich ist, sonst None"""
    from hc import i18n
    for de, en, h in NAMED:
        if h == c:
            return de if i18n.LANG == 'de' else en
    return None


def lum(c):
    return (0.3 * int(c[1:3], 16) + 0.59 * int(c[3:5], 16) + 0.11 * int(c[5:7], 16)) / 255.0


def mixer_state(api):
    """'on' = CYMK Mischer laeuft, 'off' = vorhanden, aber aus, 'error' = laesst sich nicht laden, 'missing' = Ordner fehlt"""
    m = api._manager
    if m.is_on(ADDON):
        return 'on'
    info = m.infos.get(ADDON)
    if info is None:
        m.rescan()
        info = m.infos.get(ADDON)
    if info is None:
        return 'missing'
    return 'error' if not info.usable or ADDON in m.errors else 'off'


class Printer:
    """Druckfarben aus den fuenf Rollen des CYMK Mischers (mit den eigenen Filamenten aus "mischen (Modell)", sonst seine Vorgaben)"""

    def __init__(self, api):
        import importlib
        mod = api._manager.loaded[ADDON][0]
        self.mx = importlib.import_module(mod.__name__ + '.mixer')
        self.mm = importlib.import_module(mod.__name__ + '.modelmix')
        mx, mm = self.mx, self.mm
        st = dict(nozzle=0.4, lh=0.20, set='bambu_palette', order=mm.ORDER, K=16, share=15, edits={}, brands={}, picks={})
        st.update({k: v for k, v in (api.app.settings.get('addon_settings', {}).get(ADDON, {}).get('model') or {}).items() if k in ('set', 'brands', 'picks', 'edits')})
        s, b, p = mx.migrate(st['set'], st['brands'], st['picks'])
        self.fils = mx.filaments(s, 'W', st['order'], st['edits'], b, p, True)
        self.lh, self.share, self.K = float(st['lh']), int(st['share']), int(st['K'])
        self.R = mm.Recipes(self.fils, self.share)
        self.hexes = [mx.rgb_hex(mx.srgb_of(v)) for v in self.R.lin]
        self.roles = [f['role'] for f in self.fils]
        self._near = {}

    def nearest(self, c):
        """Beste Mischung fuer die Farbe -> dict(hex=Druckfarbe, text=Rezept, de=Abweichung, parts=[(Rollenfarbe, %)])"""
        e = self._near.get(c)
        if e is not None:
            return e
        mx, mm = self.mx, self.mm
        L = mx.lab_of_lin(mx.lin_of(np.array([mx.hex_rgb(c)], dtype=float)))
        de = mx.de2000(self.R.lab[None], L[:, None, :])[0]
        cost = de + np.array([mm.EXTRA_DE[int(k)] for k in self.R.n])
        if L[0, 0] < mx.BLACK_L and np.hypot(L[0, 1], L[0, 2]) < mx.BLACK_C:
            j = self.roles.index('K')
        else:
            j = int(np.argmin(cost))
        e = self._near[c] = self._info(j, float(de[j]))
        return e

    def alternatives(self, c, n=3):
        """Weitere druckbare Farben nahe c, untereinander sichtbar verschieden (fuer Farben, die sich schlecht treffen lassen)"""
        mx = self.mx
        L = mx.lab_of_lin(mx.lin_of(np.array([mx.hex_rgb(c)], dtype=float)))
        de = mx.de2000(self.R.lab[None], L[:, None, :])[0]
        out = [self.nearest(c)['j']]
        for j in np.argsort(de)[:400].tolist():
            if len(out) > n:
                break
            if mx.de2000(self.R.lab[None, out], self.R.lab[[j]][:, None, :])[0].min() >= 6.0:
                out.append(j)
        return [self._info(j, float(de[j])) for j in out[1:]]

    def _info(self, j, de=0.0):
        from hc.i18n import T
        mx = self.mx
        w = [(int(v), k) for k, v in enumerate(self.R.pct[j]) if v]
        names = [T(mx.ROLE_DE[self.fils[k]['role']]) for _v, k in w]
        text = names[0] if len(w) == 1 else ' + '.join('%d %% %s' % (v, n) for (v, _k), n in zip(w, names))
        return dict(hex=self.hexes[j], text=text, de=de, parts=[(self.fils[k]['hex'], v) for v, k in w], j=j)

    def base(self):
        """Die fuenf Rollen einzeln"""
        return [self._info(k) for k in range(len(self.fils))]

    def chart(self, cols=12, rows=6):
        """Farbtafel: cols Farbtoene (letzte Spalte Grau) x rows Stufen, jede Farbe ist genau so mischbar -> [[Info oder None]]"""
        import colorsys
        mx, mm = self.mx, self.mm
        lab, out = self.R.lab, []
        pen = np.array([mm.EXTRA_DE[int(k)] for k in self.R.n])
        tones = [(0.30, 0.97), (0.55, 0.95), (0.85, 0.92), (0.90, 0.72), (0.88, 0.50), (0.80, 0.32)][:rows]
        # fast schwarze Mischungen weglassen: so dunkle, graue Toene druckt der Mischer immer mit der schwarzen Rolle allein
        dark = (lab[:, 0] < mx.BLACK_L) & (np.hypot(lab[:, 1], lab[:, 2]) < mx.BLACK_C)
        dark[self.roles.index('K')] = False
        pen = pen + 100.0 * dark
        used = set()
        for s, v in tones:
            row = []
            for c in range(cols):
                if c == cols - 1:
                    g = 0.95 - 0.85 * len(out) / max(1, rows - 1)
                    t = (g, g, g)
                else:
                    t = colorsys.hsv_to_rgb(c / (cols - 1.0), s, v)
                L = mx.lab_of_lin(mx.lin_of(np.array([[255.0 * x for x in t]])))
                cost = mx.de2000(lab[None], L[:, None, :])[0] + pen
                for j in np.argsort(cost)[:12].tolist():
                    if j not in used:
                        break
                used.add(j)
                row.append(self._info(j))
            out.append(row)
        return out

    def plan(self, usage, progress=None):
        """Mischplan fuer benutzte Farben [(hex, mm2)] -> modelmix.ModelPlan"""
        return self.mm.plan([c for c, _a in usage], [a for _c, a in usage], self.fils, self.lh, max(1, self.K), progress, self.share)

    def mix_text(self, usage):
        """Text fuer params['cymk_mix'] samt Zuordnung Malfarbe -> Filament-Nummer; -> (Text, Plan)"""
        from hc import threemf
        p = self.plan(usage)
        f = [(x['hex'], x['mat'], self.mx.ROLE_DE[x['role']]) for x in p.fils]
        paint = {c: int(p.label[i]) + 1 for i, (c, _a) in enumerate(usage)}
        return threemf.mix_text(f, [list(w) for w in p.pct[len(p.fils):]], list(p.pred), p.lh, paint), p
