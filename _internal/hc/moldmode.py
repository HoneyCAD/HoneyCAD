# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Gussform" (seit 0.113.0): Einstellungen links, Vorschau rechts - "X-Ray" (die Form durchsichtig: Objekt, Rand,
Stecker und Giessloecher sichtbar; gruen = Stecker passt, blau = Giessloch, rot = Problem), "Schnitt" (die echte Form) und
"Haelften" (wie sie zum Drucken liegen). Rechnung: hc.moldgen.

Ergebnis: zwei Netz-Objekte rechts neben dem Objekt (das Objekt selbst bleibt) - seit 0.132.0 auch vier Teile, lose
Passstifte und die Aussenwand. Seit 0.121.0 beginnt jede neue Form mit
den Vorgaben (Einstellungen werden nicht mehr gespeichert). Die Haelften merken sich Einstellungen und Ausgangsobjekt
(params['mold']): mit einer gewaehlten Haelfte oeffnet "Gussform" das Fenster wieder, "Gussform machen" ersetzt dann beide
Haelften an ihrer Stelle."""
import json
import time
import uuid

import numpy as np

from . import hollow as hw
from . import preview3d as p3
from . import i18n
from . import moldgen as mg
from . import profiles as pr
from . import scene as sc
from .hollowmode import _ToolWin, _num

HOLE_SIDES = ('front', 'back', 'left', 'right', 'top', 'bottom')
AX_NAMES = 'XYZ'

# Knopf "Info" in beiden Gussform-Fenstern (seit 0.130.3). Nutzer: "wie genau löst man 2k silikon ... Gibt es ein humaneres
# mittel ... Ein kleines fenster darf dann aufploppen, wo es beschrieben ist was hilft und was nicht." Seine Versuche: Aceton,
# Spuelmittel, 99,9 % Isopropanol ohne Wirkung, Terpentinersatz loest, aber aggressiv. Belege (Recherche 2026-12-10):
# Smooth-On FAQ 118 und 104 (Loesemittel, Latex hemmt Platin-Silikon, Vinylhandschuhe), Dow (Benzin-Loesemittel, Waessrige
# Reiniger nur industriell), Handschuh-Bestaendigkeitstabellen (Nitril gegen Terpentinersatz/Benzin), Silikon unpolar.
SILICONE_TITLE = 'Silikon entfernen – was hilft, was nicht'
SILICONE_INFO = (
    ('Was nicht hilft',
     'Aceton, Isopropanol (auch 99.9 %), Spülmittel und Wasser lösen Silikon kaum: Es ist unpolar und löst sich vor allem in '
     'Benzin-artigen Lösemitteln.'),
    ('Flüssig, bevor es aushärtet',
     'Nicht verschmieren: mit Spatel oder Küchenpapier aufnehmen, Reste trocken abwischen (fusselfreies Werkstatt-Papier). '
     'Kleine Mengen auf glatten Flächen einfach aushärten lassen und am Stück abziehen. Auf Glas und rauen, saugenden Flächen '
     '(Holz, Beton, Stoff) dagegen sofort entfernen - dort hält es nach dem Aushärten fest.'),
    ('Lösen, wenn es sein muss',
     'Terpentinersatz oder Waschbenzin lösen Silikon. Sparsam auf ein Tuch geben statt schütten, gut lüften (brennbar). Dazu '
     'Nitrilhandschuhe - sie halten diese Lösemittel am besten aus. Erst an einer verdeckten Stelle testen: Lösemittel greifen '
     'manche Werkstoffe an (z. B. Wachs, Modelliermasse, manche Kunststoffe). Vor neuem Silikon ganz ablüften lassen - Reste '
     'von echtem Terpentin oder Zitrusreiniger können das Aushärten stören.'),
    ('Auf der Haut',
     'Erst trocken abwischen, dann mit Speise- oder Babyöl einreiben und abwischen, danach Seife und warmes Wasser. Möglichst '
     'keine Lösemittel auf die Haut.'),
    ('Ausgehärtet',
     'Abziehen oder abrubbeln, aus Ritzen abschaben. Hartnäckige Reste mit Waschbenzin anquellen lassen, dann abschaben.'),
    ('Damit es überhaupt aushärtet',
     'Genau nach Gewicht abwiegen und gründlich mischen, auch am Boden und an den Wänden des Bechers - ungemischte Reste bleiben '
     'klebrig. Bei additionsvernetzendem (Platin-)Silikon keine Latexhandschuhe: Latex und schwefelhaltige Knete verhindern '
     'das Aushärten, der Hersteller Smooth-On empfiehlt Vinylhandschuhe. Resin-Drucke vorher ganz nachhärten (rundum belichten) '
     'oder mit Acryl versiegeln (Acryllack oder -farbe sprühen, pinseln oder tauchen, ganz trocknen lassen), sonst bleibt '
     'Platin-Silikon an ihnen klebrig. Bei neuem Material erst eine kleine Probe gießen.'),
)
SILICONE_NOTE = 'Nach Herstellerangaben (Smooth-On, Dow) und Werkstatt-Versuchen.'
VIER = {'1a': '%s Gussform 1a', '1b': '%s Gussform 1b', '2a': '%s Gussform 2a', '2b': '%s Gussform 2b'}      # Namen bei 4 Teilen


class MoldMixin:
    def _mold_init(self):
        self._mold_win = None
        self._mold_src = None              # Nummer des Ausgangsobjekts
        self._mold_pair = None             # beim Bearbeiten: Kennung der vorhandenen Haelften
        self._mold_mc = None               # (Schluessel, Netz des Objekts)
        self._mold_ver = None
        self._mold_state = mg.norm({})                          # seit 0.121.0: immer die Vorgaben (nichts gespeichert)

    def _mold_obj(self):
        return next((x for x in self.objs if x.id == self._mold_src), None)

    @staticmethod
    def _mold_info(o):
        """Herkunft einer Haelfte (params['mold'] als JSON-Text: Werte in params muessen hashbar sein) -> dict oder None"""
        p = getattr(o, 'params', None)
        m = p.get('mold') if isinstance(p, dict) else None
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = None
        return m if isinstance(m, dict) else None

    def _mold_manifold(self, o):
        key = (o.id, o.version)
        if self._mold_mc is None or self._mold_mc[0] != key:
            self._mold_mc = (key, hw.manifold_of(o), {})
        return self._mold_mc[1]

    def _mold_plan(self, o):
        M = self._mold_manifold(o)
        return mg.plan(M, self._mold_state, self._mold_mc[2])

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_mold(self):
        """Fenster fuer das gewaehlte Objekt - oder, ist eine Haelfte einer Gussform gewaehlt, fuer deren Objekt (bearbeiten)."""
        if self._mold_win is not None:
            self._mold_close()
            return
        if len(self.sel) != 1 or self.sel[0].hole:
            self.nein('Gussform: zuerst genau ein Objekt wählen (kein Loch)')
            return
        o, info = self.sel[0], self._mold_info(self.sel[0])
        if info is not None:
            src = sc.find_source(self.objs, info, 'mold', o)
            if src is None:
                self.nein('Gussform: das Objekt dieser Form gibt es nicht mehr - wähle ein Objekt für eine neue Form')
                return
            o = src
        for closer in ('_hollow_close', '_lid_close', '_negmold_close', '_flatbox_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_mech_win', '_mech_close'), ('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._mold_src = o.id
        self._mold_pair = info.get('pair') if info else None
        st = dict(info.get('defn') or {}) if info else {}       # neue Form: Vorgaben (seit 0.121.0 nichts gespeichert)
        self._mold_state = mg.norm(st)
        t = self._mold_win = _ToolWin(self, 'Gussform', 'Geteilter Block um das Objekt - mit Rand, Steckern und Gießlöchern',
                                      'Gussform machen', self._mold_apply, self._mold_close, size=dict(hf=0.90, max_wh=1.40))
        t.merker(_mold_mc=None, _mold_last=None)
        t.info_button(SILICONE_TITLE, SILICONE_INFO, SILICONE_NOTE)
        t.profile_setup('Gussform_positiv', 'Gussform (positiv)', lambda: dict(self._mold_state), self._mold_profile_apply,
                        lambda: mg.norm({}), pr.MOLD_KEEP)       # Profile (seit 0.133.0); Schnitte und Gießlöcher bleiben
        t.name.configure(text=o.name)
        t.help.configure(text='Der Block umschließt das Objekt mit wenig Abstand und wird an der Trennfläche geteilt. „X-Ray“ '
                              'zeigt durch die Form: grün = Stecker passt, blau = Gießloch, rot = da stimmt etwas nicht.')
        self.b_mold.set_active(True)
        t.preview_setup([('xray', 'X-Ray'), ('cut', 'Schnitt'), ('print', 'Teile')], self._mold_scene)
        t.preview_toggles([('plane', 'Trennebene', 'Zeigt, wo die Form geteilt wird: violette Fläche und Linie auf dem Objekt, '
                            'gestrichelt = Mitte', ('xray',), ())])
        self._mold_tri = self._mold_sec = None
        t.overlay = self._mold_overlay
        self._mold_ver = o.version
        t.on_rebuild = self._mold_build
        self._mold_build()
        t.preview_request(60)                                    # erste Vorschau von selbst (nicht erst nach einer Aenderung)
        self._mold_poll()

    def _mold_poll(self):
        t = self._mold_win
        if t is None:
            return
        o = self._mold_obj()
        if o is None:                                            # geloescht oder durch Rueckgaengig verschwunden
            self._mold_close()
            return
        if o.version != self._mold_ver:                          # Objekt veraendert: Vorschau neu
            self._mold_ver = o.version
            t.preview_request()
        self.after(400, self._mold_poll)

    def _mold_close(self):
        t = self._mold_win
        if t is None:
            return
        self._mold_win = None
        self._mold_tri = self._mold_sec = None
        self.b_mold.set_active(False)
        t.win.destroy()

    # ------------------------------------------------------------ Vorschau
    def _mold_overlay(self, mode):
        """Trennebene im X-Ray (0.165.0), sofort nach den Einstellungen; bei 4 Teilen auch die zweite"""
        t, o, st = self._mold_win, self._mold_obj(), self._mold_state
        if mode != 'xray' or t is None or o is None or not t.shown('plane'):
            return None
        lo, hi, ctr = self._mold_box()
        a, b = lo - st['margin'], hi + st['margin']
        planes = [(mg.AXES.index(st['axis']), st['cut'])]
        if st['parts'] == 4:
            planes.append((mg.axis2_of(st, a, b), st['cut2']))
        key = (o.id, o.version)
        if self._mold_tri is None or self._mold_tri[0] != key:
            self._mold_tri = (key, np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3))
        sec = (key, tuple(planes), st['margin'])
        if self._mold_sec is None or self._mold_sec[0] != sec:
            w = 2.5 * t.ui.ui_factor(self)
            self._mold_sec = (sec, [q for k, cut in planes for q in p3.plane_over(k, float(ctr[k] + cut), a, b, self._mold_tri[1],
                                                                                 float(ctr[k]), width=w)])
        return self._mold_sec[1]

    def _mold_scene(self):
        o = self._mold_obj()
        if o is None:
            raise hw.HollowError('Das Objekt der Gussform fehlt.')
        win = self._mold_win.win if self._mold_win is not None else None
        for w in (self, win):                                    # grosse Netze: 1-3 s - Sanduhr zeigen
            if w is not None:
                w.configure(cursor='watch')
        self.update_idletasks()
        try:
            P = self._mold_plan(o)
        except mg.MoldError as ex:
            raise hw.HollowError(str(ex))
        finally:
            for w in (self, win):
                if w is not None:
                    try:
                        w.configure(cursor='')
                    except Exception:   # noqa - Fenster inzwischen zu
                        pass
        self._mold_last = P
        memo = {}

        def show_warn():
            warn = '\n'.join('⚠ ' + i18n.T(txt) % args for txt, args in P['warn'])
            if self._mold_win is not None:
                self.after_idle(lambda w=self._mold_win: w.error(warn) if w is self._mold_win else None)

        def full():
            if 'r' not in memo:
                memo['r'] = mg.make(P)
                if memo['r'].get('loose'):                       # 4 Teile: ein Stueck liegt lose - Warnung erst jetzt bekannt
                    show_warn()
            return memo['r']

        def build(mode, side):
            if mode == 'xray':
                return mg.xray(P)
            r = full()
            if mode == 'print':
                return [(m, c) for _k, m, c in r['parts']]
            return self._pv_cut([(m, c) for _k, m, c in r['asm']], mg.block(P), side)
        show_warn()
        return dict(build=build, info=self._mold_text(P), edges=True)

    def _mold_fill(self, P, vols=None):
        """(Text "Fuellmenge: … ml ≈ … g", ml) - fuer Vorschau und Statuszeile (1 ml = 1000 mm3)"""
        _vo, _ch, tot = vols if vols is not None else mg.fill_volume(P)
        ml, dens = tot / 1000.0, self._mold_state['density']
        nd = 1 if ml >= 10.0 else 2
        return (i18n.T('Füllmenge: %s ml ≈ %s g (Dichte %s g/cm³)') % (_num(ml, nd), _num(ml * dens, nd), _num(dens, 2))), ml

    def _mold_text(self, P):
        T = i18n.T
        lo, hi = P['lo'], P['hi']
        vols = mg.fill_volume(P)
        nd = 1 if vols[0] >= 10000.0 else 2
        s = self._mold_fill(P, vols)[0] + '\n' + T('davon Figur %s ml, Gießlöcher %s ml') % (
            _num(vols[0] / 1000.0, nd), _num(vols[1] / 1000.0, 2))
        s += '\n' + T('Block %s × %s × %s mm, Hälften %s / %s mm dick') % (
            _num(hi[0] - lo[0], 1), _num(hi[1] - lo[1], 1), _num(hi[2] - lo[2], 1), _num(P['t'][0], 1), _num(P['t'][1], 1))
        if P['pins_on']:
            s += '\n' + T('Stecker Ø %s mm, %s mm hoch (berechnet) - Löcher Ø %s mm, %s mm tief') % (
                _num(2 * P['r_pin'], 1), _num(P['h'], 1), _num(2 * P['rh'], 2), _num(P['h'] + mg.HOLE_EXTRA, 1))
            moved = [str(p['n']) for p in P['pins'] if p['moved']]
            if moved:
                s += '\n' + T('Stecker %s zur Seite gerückt (Objekt im Weg)') % ', '.join(moved)
        s += '\n' + T('Gießlöcher: %d') % sum(1 for h in P['holes'] if h['ok'])
        if P['k2'] is not None:                                  # seit 0.132.0
            s += '\n' + T('4 Teile: zweite Trennfläche quer zur %s-Achse, %d lose Passstifte Ø %s × %s mm') % (
                AX_NAMES[P['k2']], sum(1 for dw in P['dowels'] if dw['ok']), _num(2 * P['r_pin'], 1), _num(2 * P['hd'], 1))
        if P['d']['wall']:
            k, ext, sp = P['k'], hi - lo, P['d']['wall_clr']
            a, b = [i for i in range(3) if i != k]
            s += '\n' + T('Außenwand %s mm dick, innen %s × %s mm (Spiel %s mm je Seite), %s mm hoch') % (
                _num(P['d']['wall_t'], 2).rstrip('0').rstrip('.'), _num(ext[a] + 2 * sp, 2), _num(ext[b] + 2 * sp, 2), _num(sp, 2),
                _num(ext[k], 1))
        for txt, args in P['notes']:
            s += '\n' + T(txt) % args
        return s

    # ------------------------------------------------------------ Einstellungen
    def _mold_set(self, key, value, rebuild=False):
        st = dict(self._mold_state)
        st[key] = value
        if key == 'axis':
            st['cut'] = 0.0
            st['holes'] = [dict(h, u=0.0, v=0.0) for h in st['holes']]
            st['axis2'], st['cut2'] = 'auto', 0.0
        if key == 'axis2':
            st['cut2'] = 0.0
        self._mold_state = mg.norm(st)
        t = self._mold_win
        if t is None:
            return
        if key in ('cut', 'cut2', 'axis', 'axis2', 'parts', 'margin'):
            t.preview_refresh()                                  # Trennebene sofort, der Rest folgt nach dem Rechnen
        t.preview_request()
        if rebuild:
            y = t.canvas.yview()[0]
            self._mold_build()
            t.canvas.yview_moveto(y)

    def _mold_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0). Andere Achse: Schnitt und Gießlöcher wieder mittig (wie beim Achsen-Knopf)."""
        d = dict(d)
        old = self._mold_state
        if d.get('axis') != old['axis']:
            d['cut'], d['cut2'], d['axis2'] = 0.0, 0.0, d.get('axis2', 'auto')
            d['holes'] = [dict(h, u=0.0, v=0.0) for h in old['holes']]
        elif d.get('axis2') != old['axis2']:
            d['cut2'] = 0.0
        t = self._mold_win
        self._mold_state = mg.norm(d)
        if t is None:
            return
        y = t.canvas.yview()[0]
        self._mold_build()
        t.canvas.yview_moveto(y)
        t.preview_request()

    def _mold_hole_add(self):
        st = self._mold_state
        if len(st['holes']) >= 12:
            return
        self._mold_set('holes', list(st['holes']) + [mg.default_hole(st['hole_d'])], rebuild=True)

    def _mold_hole_del(self, n):
        holes = [h for i, h in enumerate(self._mold_state['holes']) if i != n]
        self._mold_set('holes', holes, rebuild=True)

    def _mold_hole_set(self, n, key, value, rebuild=False):
        holes = [dict(h) for h in self._mold_state['holes']]
        if not 0 <= n < len(holes):
            return
        holes[n][key] = value
        if key == 'side':
            holes[n]['u'] = holes[n]['v'] = 0.0
        self._mold_set('holes', holes, rebuild=rebuild)

    def _mold_box(self):
        """(untere Ecke, obere Ecke, Mitte) der Huelle des Objekts in Welt-Koordinaten"""
        o = self._mold_obj()
        try:
            if self._mold_mc is not None and self._mold_mc[0] == (o.id, o.version):
                b = np.asarray(self._mold_mc[1].bounding_box(), dtype=np.float64)
            else:                                                # schnell, ohne das Netz zu pruefen (das macht die Vorschau)
                V = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3)
                b = np.concatenate([V.min(0), V.max(0)])
        except Exception:   # noqa - Fenster trotzdem aufbauen (Meldung kommt von der Vorschau)
            b = np.array([-10.0, -10.0, -10.0, 10.0, 10.0, 10.0])
        return b[:3], b[3:], (b[:3] + b[3:]) / 2.0

    def _mold_build(self):
        t, st = self._mold_win, self._mold_state
        if t is None:
            return
        t.clear()
        lo, hi, ctr = self._mold_box()
        k = mg.AXES.index(st['axis'])
        t.head('Trennfläche')
        t.chips([(a, '%s-Achse' % a.upper()) for a in mg.AXES], 3, {st['axis']},
                lambda a: self._mold_set('axis', a, rebuild=True),
                hints={a: 'Die Trennfläche steht quer zur %s-Achse' % a.upper() for a in mg.AXES})
        half = max(0.5, (hi[k] - lo[k]) / 2.0)
        t.slider('Lage (0 = Mitte)', -half, half, st['cut'], lambda v: self._mold_set('cut', v), step=0.5, nd=1)
        t.hint('Standard: mitten durch das Objekt; die Stelle lässt sich frei verschieben.')
        t.hint('In „X-Ray“ ist die Trennebene violett; die Linie zeigt, wo sie das Objekt teilt, gestrichelt ist die Mitte.')
        t.chips([('2', '2 Teile'), ('4', '4 Teile')], 2, {str(st['parts'])},
                lambda v: self._mold_set('parts', int(v), rebuild=True),
                hints={'2': 'Zwei Hälften, geteilt an der Trennfläche',
                       '4': 'Jede Hälfte zusätzlich quer geteilt - schwierige Formen gehen leichter auseinander, kleinere Teile '
                            'zum Drucken'})
        if st['parts'] == 4:                                     # seit 0.132.0
            k2 = mg.axis2_of(st, lo, hi)
            others = [a for a in mg.AXES if a != st['axis']]
            t.chips([(a, '%s-Achse' % a.upper()) for a in others], 2, {mg.AXES[k2]},
                    lambda a: self._mold_set('axis2', a, rebuild=True),
                    hints={a: 'Die zweite Trennfläche steht quer zur %s-Achse' % a.upper() for a in others})
            half2 = max(0.5, (hi[k2] - lo[k2]) / 2.0)
            t.slider('Lage der zweiten Trennfläche (0 = Mitte)', -half2, half2, st['cut2'], lambda v: self._mold_set('cut2', v),
                     step=0.5, nd=1)
            t.hint('4 Teile: Jede Hälfte ist an der zweiten Trennfläche noch einmal geteilt - jedes Teil geht für sich vom Guss ab. '
                   'Dort richten lose Passstifte die Teile aus (Ø wie die Stecker, einzeln stehend gedruckt); ihre Löcher haben '
                   'oben eine Spitze, so druckt man sie ohne Stützen. Zusammen hält sie die Außenwand (unten), sonst Zwingen oder '
                   'Gummibänder.')
        t.head('Block')
        t.slider('Abstand zum Objekt', 2.0, 30.0, st['margin'], lambda v: self._mold_set('margin', v), step=0.5, nd=1)
        t.slider('Spiel (Rand und Stecker)', 0.0, 0.6, st['clr'], lambda v: self._mold_set('clr', v), step=0.01, nd=2)
        t.check('Rand (Steg und Stufe)', st['rim'], lambda v: self._mold_set('rim', v, rebuild=True))
        if st['rim']:
            t.slider('Randbreite', 1.0, 6.0, st['rim_w'], lambda v: self._mold_set('rim_w', v), step=0.1, nd=1)
            t.slider('Randhöhe', 1.0, 8.0, st['rim_h'], lambda v: self._mold_set('rim_h', v), step=0.5, nd=1)
        t.head('Stecker')
        t.check('4 Stecker (gerundet)', st['pins'], lambda v: self._mold_set('pins', v, rebuild=True))
        if st['pins']:
            t.chips(list(mg.LAYOUTS), 2, {st['pin_layout']}, lambda v: self._mold_set('pin_layout', v, rebuild=True))
            t.chips([(1, 'an Hälfte 1'), (2, 'an Hälfte 2')], 2, {st['pin_half']},
                    lambda v: self._mold_set('pin_half', v, rebuild=True),
                    hints={1: 'Hälfte 1 (orange) bekommt Stecker und Steg, Hälfte 2 (gelb) die Löcher und die Stufe',
                           2: 'Hälfte 2 (gelb) bekommt Stecker und Steg, Hälfte 1 (orange) die Löcher und die Stufe'})
            t.slider('Durchmesser', 2.0, 12.0, st['pin_d'], lambda v: self._mold_set('pin_d', v), step=0.5, nd=1)
            auto = st['pin_inset'] <= 0
            t.slider('Abstand vom Außenrand', 2.0, 40.0, mg.pin_inset_auto(st) if auto else st['pin_inset'],
                     lambda v: self._mold_set('pin_inset', v), step=0.5, nd=1)
            t.wide('Abstand automatisch', auto, lambda: self._mold_set('pin_inset', 0.0, rebuild=True),
                   'So nah wie möglich am Rand; liegt ein Stecker über dem Objekt, rückt er zur nächsten freien Stelle')
            t.hint('Die Höhe der Stecker wird berechnet. Im X-Ray: grün = passt, rot = kein Platz.')
        t.head('Außenwand')
        t.check('Außenwand um die Form (statt Schraubzwingen)', st['wall'], lambda v: self._mold_set('wall', v, rebuild=True))
        if st['wall']:
            t.slider('Wanddicke', 1.0, 20.0, st['wall_t'], lambda v: self._mold_set('wall_t', v), step=0.5, nd=2)
            t.slider('Spiel je Seite', 0.0, 1.0, st['wall_clr'], lambda v: self._mold_set('wall_clr', v), step=0.01, nd=2)
        t.hint('Ein Rohr, das über die zusammengesetzte Form geschoben wird: Es hält die Teile zusammen und deckt die Fugen ab. '
               'Innen ist es um das Spiel je Seite größer als der Block (0.15 mm sitzt stramm - geht es zu schwer, mehr Spiel). '
               'Fasen an beiden Enden helfen beim Aufschieben, die Kanten des Blocks bekommen eine kleine Fase. Über den '
               'Gießlöchern hat die Wand Löcher: so aufschieben, dass sie übereinanderliegen. Sie druckt stehend ohne Stützen.')
        t.head('Gießlöcher')
        t.slider('Größe neuer Löcher (Ø)', 1.0, 12.0, st['hole_d'], lambda v: self._mold_set('hole_d', v), step=0.5, nd=1)
        t.wide('+ Gießloch hinzufügen', False, self._mold_hole_add,
               'Neues Loch mit der eingestellten Größe - Seite und Lage danach wählen')
        for n, h in enumerate(st['holes']):
            t.head('Gießloch %d' % (n + 1))
            t.chips([(s, mg.SIDE_NAMES[s]) for s in HOLE_SIDES], 3, {h['side']},
                    lambda s, n=n: self._mold_hole_set(n, 'side', s, rebuild=True))
            _a, _s, pa, qa = mg.hole_axes(h['side'])
            for ax, key in ((pa, 'u'), (qa, 'v')):
                org = ctr[ax] + (st['cut'] if ax == k else 0.0)
                lo_, hi_ = lo[ax] - st['margin'] - org + h['d'] / 2.0, hi[ax] + st['margin'] - org - h['d'] / 2.0
                t.slider('Lage %s' % AX_NAMES[ax], min(lo_, 0.0), max(hi_, 0.0), h[key],
                         lambda v, n=n, key=key: self._mold_hole_set(n, key, v), step=0.5, nd=1)
            t.slider('Durchmesser', 1.0, 12.0, h['d'], lambda v, n=n: self._mold_hole_set(n, 'd', v), step=0.5, nd=1)
            t.wide('Gießloch %d entfernen' % (n + 1), False, lambda n=n: self._mold_hole_del(n))
        t.hint('Lage 0 / 0 = mitten auf das Objekt (entlang der Schnittachse: auf die Trennfläche). Die Löcher werden aus der '
               'zusammengesetzten Form geschnitten - sie passen an beiden Hälften, Rand und Stecker verdecken sie nicht.')
        t.head('Füllmenge')
        t.slider('Dichte des Gießmaterials', 0.5, 3.0, st['density'], lambda v: self._mold_set('density', v), step=0.01,
                 unit='g/cm³', nd=2)
        t.hint('Die Füllmenge (unter der Vorschau) ist der Hohlraum der Figur plus die Gießlöcher bis zur Außenseite - so viel '
               'braucht die geschlossene Form. Dichte aus dem Datenblatt eintragen (Silikon meist um 1.1 g/cm³), dann stimmt '
               'auch das Gewicht für die Waage. Reste in Becher und Rührstab sind nicht eingerechnet.')
        t.head('Ablage')
        t.hint('Alle Teile liegen danach mit der offenen Seite nach oben nebeneinander rechts neben dem Objekt (Außenwand und '
               'Passstifte stehend) - fertig zum Drucken. Das Objekt bleibt unverändert.')
        t.fit()

    # ------------------------------------------------------------ machen
    def mold_add(self, o, P, r):
        """Die Teile (Haelften 1, 2 oder Viertel 1a ... 2b, Aussenwand, Passstifte) als Netz-Objekte einfuegen (ein
        Rueckgaengig-Schritt). Beim Bearbeiten ersetzen sie die alten an deren Stelle. -> [Netz-Objekte]"""
        old = {}
        if self._mold_pair:
            for x in self.objs:
                inf = self._mold_info(x)
                if inf is not None and inf.get('pair') == self._mold_pair:
                    old[inf.get('part')] = x
        pair = uuid.uuid4().hex[:12]
        defn = dict(P['d'])
        self.push_undo()
        made = []
        for part, Mp, col in r['parts']:
            A = hw.arrays_of(Mp)
            if part in old:                                      # an die Stelle des alten Teils
                Ao = np.asarray(sc.world_tri_array(old[part])[0], dtype=np.float64).reshape(-1, 3)
                A = A + (Ao.min(0) - A.reshape(-1, 3).min(0))
            if part == 'wall':
                nm_ = '%s Gussform Außenwand' % o.name
            elif str(part).startswith('dowel'):
                nm_ = '%s Gussform Passstift %d' % (o.name, int(str(part)[5:]))
            else:
                nm_ = VIER[part] % o.name if part in VIER else '%s Gussform %d' % (o.name, int(part))
            x = sc.mesh_from_array(A, col, nm_)
            x.params = dict(getattr(x, 'params', None) or {})
            x.params['mold'] = json.dumps(dict(defn=defn, part=part, pair=pair, **sc.source_ref(o)), sort_keys=True)
            made.append(x)
        for x in old.values():
            if x in self.objs:
                self.objs.remove(x)
        self.objs.extend(made)
        self._mold_pair = pair
        return made

    def _mold_apply(self):
        """Gussform aus den Einstellungen machen; ein Rueckgaengig-Schritt. -> [Teile] oder None"""
        o, t = self._mold_obj(), self._mold_win
        if o is None:
            if t is not None:
                t.error('Das Objekt der Gussform fehlt.')
            return None
        self.configure(cursor='watch')
        self.hint('Gussform entsteht …')
        self.update_idletasks()
        t0 = time.time()
        try:
            P = self._mold_plan(o)
            r = mg.make(P)
            err = None
        except (mg.MoldError, hw.HollowError) as ex:
            P, r, err = None, None, str(ex)
        except Exception as ex:   # noqa
            P, r, err = None, None, 'Die Gussform ließ sich nicht machen (%s).' % (repr(ex)[:120])
        finally:
            self.configure(cursor='')
        if r is None:
            self.hint('Gussform: ' + i18n.T(err))
            if t is not None:
                t.error(err)
            return None
        made = self.mold_add(o, P, r)
        self._mold_close()
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        if len(made) == 2:
            msg = i18n.T('Gussform: beide Hälften liegen rechts neben „%s“, offene Seite oben') % o.name
        else:
            msg = i18n.T('Gussform: %d Teile liegen rechts neben „%s“, offene Seite oben') % (len(made), o.name)
        msg += ' - ' + self._mold_fill(P)[0]
        if P['warn']:
            txt, args = P['warn'][0]
            msg += ' - ' + i18n.T('bitte prüfen: %s') % (i18n.T(txt) % args)
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return made
