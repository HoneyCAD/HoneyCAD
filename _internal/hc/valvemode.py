# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Generator "Ventilkappe in Figur" (seit 0.116.0, so benannt seit 0.116.1; Rechnung hc/valvecalc.py): erst eine Figur waehlen,
dann die Kachel "Ventilkappe in Figur" im Generator-Ordner "Ventilkappen" anklicken (ohne Auswahl: nur ein Hinweis). Das
Gewinde kommt direkt in die Figur oder eine Kappe mit Gewinde wird separat gedruckt und in ihre Form in der Figur geklebt;
wahlweise in zwei Haelften mit Passstiften. Die Figur wird an ihrem Platz ersetzt, das Original bleibt ausgeblendet im Projekt
(nicht exportiert) - so laesst sich alles nachtraeglich aendern: ein fertiges Teil waehlen und die Kachel erneut anklicken
(params['valve'] als JSON: Einstellungen, Original, Teil, Paar)."""
import json
import time
import uuid

import numpy as np

from . import hollow as hw
from . import i18n
from . import mechgen as mg
from . import scene as sc
from . import profiles as pr
from . import valvecalc as vc
from .hollowmode import _ToolWin

VIEWS = {'view': (-35.0, 28.0), 'bottom': (-35.0, -50.0), 'print': (-35.0, 40.0)}
XRAY_ALPHA = 0.25
PLANE_COLOR = '#ff7a1a'        # Schnittflaeche in der Vorschau


def _tone(col, k=0.45):
    """hellerer Ton derselben Farbe (zweite Haelfte in der Vorschau)"""
    c = col.lstrip('#')
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return '#%02x%02x%02x' % tuple(int(v + (255 - v) * k) for v in rgb)


_OWN = lambda d: d.get('valve') == 'own'      # noqa: E731
_INS = lambda d: d.get('mode') == 'insert'    # noqa: E731
_SPL = lambda d: d.get('split', 'none') != 'none'   # noqa: E731
_PIN = lambda d: _SPL(d) and bool(d.get('hexpins'))  # noqa: E731
FIELDS = [
    mg._hd('Ventil'), mg._ch('valve', list(vc.VALVES), 2, rebuild=True),
    mg._sl('own_d', 'Gewinde-Durchmesser', 3.0, 20.0, 0.05, nd=2, when=_OWN),
    mg._sl('own_p', 'Steigung', 0.3, 2.0, 0.01, nd=3, unit='mm', when=_OWN),
    mg._nt(vc.HINT),
    mg._hd('Einbau'), mg._ch('mode', list(vc.MODES), 2, rebuild=True),
    mg._nt('Gewinde direkt: das Gewinde wird in die Figur geschnitten - die Figur aufrecht drucken. Kappe separat: eine Kappe '
           'mit dem Gewinde wird für sich gedruckt (so wird das Gewinde am saubersten); in der Figur entsteht ihre Form mit Spiel '
           'zum Einkleben.'),
    mg._sl('thread_l', 'Gewindelänge (0 = Richtwert)', 0.0, 15.0, 0.5),
    mg._sl('depth', 'Innentiefe (0 = Richtwert)', 0.0, 30.0, 0.5),
    mg._sl('tol', 'Toleranz des Gewindes (Spiel)', 0.0, 0.8, 0.01, nd=2),
    mg._sl('gap', 'Spiel um die Kappe (zum Einkleben)', 0.0, 0.5, 0.01, nd=2, when=_INS),
    mg._hd('Lage'),
    mg._sl('dx', 'Verschieben in X', -60.0, 60.0, 0.5), mg._sl('dy', 'Verschieben in Y', -60.0, 60.0, 0.5),
    mg._ck('socket', 'Sockel unter dem Objekt', rebuild=True),
    mg._nt('Die Kappe sitzt unten dort, wo die Figur über die ganze Lochhöhe Material hat - möglichst in der Mitte. Steht sie '
           'auf Beinen oder ist sie unten zu schmal, gibt ein Sockel Halt.'),
    mg._hd('Objekt'), mg._sl('height', 'Höhe der Figur (0 = wie sie ist)', 0.0, 200.0, 0.5),
    mg._ch('split', list(vc.SPLITS), 3, rebuild=True),
    mg._sl('cut', 'Lage des Schnitts (0 = durch die Kappe)', -60.0, 60.0, 0.5, when=_SPL),
    mg._nt('Hälften: „Quer zu X“ gibt eine linke und eine rechte Hälfte, „Quer zu Y“ eine vordere und eine hintere. Die Vorschau '
           'zeigt die Schnittfläche orange und die Hälften in zwei Tönen. Beide liegen danach mit der Schnittfläche nach unten '
           '(ohne Stützen drucken) und werden zusammengeklebt.', when=_SPL),
    mg._hd('Passstifte', when=_SPL), mg._ck('hexpins', 'Passstifte (Sechskant)', rebuild=True, when=_SPL),
    mg._sl('pin_s', 'Schlüsselweite der Stifte', 2.0, 8.0, 0.5, when=_PIN),
    mg._sl('pin_tol', 'Spiel der Stifte (je Seite)', 0.0, 0.5, 0.01, nd=2, when=_PIN),
    mg._nt('Sechskant-Stifte richten die Hälften beim Kleben aus und verdrehen nicht. Es kommen zwei, wenn Platz ist - nur '
           'dort, wo die Löcher mit Wand ganz in der Figur bleiben (sie stoßen nirgends durch). Die Stifte liegen bei den Teilen.',
           when=_SPL),
]
ROLE_NAMES = {'fig': '%s (mit Ventilkappe)', 'half1': '%s (mit Ventilkappe, Hälfte 1)', 'half2': '%s (mit Ventilkappe, Hälfte 2)',
              'insert': '%s (Kappe mit Gewinde)', 'pin1': '%s (Passstift)', 'pin2': '%s (Passstift)'}


class ValveMixin:
    def _valve_init(self):
        self._valve_win = None
        self._valve_src = None             # Nummer des Ausgangsobjekts
        self._valve_pair = None            # beim Bearbeiten: Kennung der vorhandenen Teile
        self._valve_mc = None              # (Schluessel, Netz des Objekts)
        self._valve_ver = None
        self._valve_vis = None
        self._valve_state = vc.norm({})                          # jede Figur startet mit denselben Vorgaben

    def _valve_obj(self):
        return next((x for x in self.objs if x.id == self._valve_src), None)

    @staticmethod
    def _valve_info(o):
        """Herkunft eines Teils (params['valve'] als JSON-Text) -> dict oder None"""
        p = getattr(o, 'params', None)
        m = p.get('valve') if isinstance(p, dict) else None
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = None
        return m if isinstance(m, dict) else None

    def _valve_manifold(self, o):
        key = (o.id, o.version)
        if self._valve_mc is None or self._valve_mc[0] != key:
            self._valve_mc = (key, hw.manifold_of(o))
        return self._valve_mc[1]

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_valve(self):
        """Fenster fuer das gewaehlte Objekt - oder, ist ein fertiges Teil einer Ventilkappe gewaehlt, fuer dessen Objekt."""
        if self._valve_win is not None:
            self._valve_close()
        if len(self.sel) != 1 or self.sel[0].hole:
            self.nein('Ventilkappe in Figur: erst eine Figur auswählen, dann die Kachel anklicken')
            return
        o, info = self.sel[0], self._valve_info(self.sel[0])
        if info is not None:
            src = next((x for x in self.objs if x.id == info.get('src')), None)
            if src is None:
                self.nein('Ventilkappe: das Ausgangsobjekt gibt es nicht mehr - wähle ein Objekt für eine neue Kappe')
                return
            o = src
        for closer in ('_hollow_close', '_lid_close', '_mold_close', '_negmold_close', '_flatbox_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_mech_win', '_mech_close'), ('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._valve_src = o.id
        self._valve_pair = info.get('pair') if info else None
        st = dict(info.get('defn') or {}) if info else {}       # neue Figur: immer die Vorgaben (Nutzer: "immer gleich")
        self._valve_state = vc.norm(st)
        t = self._valve_win = _ToolWin(self, 'Ventilkappe in Figur einbauen', 'Gewinde für das Reifenventil - direkt in der Figur oder '
                                       'als Kappe zum Einkleben', 'Einbauen', self._valve_apply, self._valve_close)
        t.merker(_valve_mc=None, _valve_last=None)
        t.name.configure(text=o.name)
        t.profile_setup('Ventilkappe_in_Figur', 'Ventilkappe in Figur einbauen', lambda: dict(self._valve_state),
                        self._valve_profile_apply, lambda: vc.norm({}), pr.VALVE_KEEP)      # Profile (seit 0.133.0)
        t.help.configure(text='Unten in die Figur kommt das Gewinde für das Reifenventil. „Von unten“ zeigt das Loch und die '
                              'Kappe darunter, „X-Ray“ das Ventil (gelb-braun) in der Figur.')
        t.preview_setup([('view', 'Ansicht'), ('bottom', 'Von unten'), ('xray', 'X-Ray'), ('cut', 'Schnitt'), ('print', 'Druck')],
                        self._valve_scene)
        t.pv['yaw'], t.pv['pitch'] = VIEWS['view']
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self._valve_view(k))
        self._valve_ver = o.version
        t.on_rebuild = self._valve_build
        self._valve_build()
        t.preview_request(60)                                    # erste Vorschau von selbst
        self._valve_poll()

    def _valve_view(self, key):
        t = self._valve_win
        if t is None:
            return
        if key in VIEWS:                                         # X-Ray und Schnitt behalten den Blickwinkel
            t.pv['yaw'], t.pv['pitch'] = VIEWS[key]
        t.preview_mode(key)

    def _valve_poll(self):
        t = self._valve_win
        if t is None:
            return
        o = self._valve_obj()
        if o is None:                                            # geloescht oder durch Rueckgaengig verschwunden
            self._valve_close()
            return
        if o.version != self._valve_ver:
            self._valve_ver = o.version
            t.preview_request()
        self.after(400, self._valve_poll)

    def _valve_close(self):
        t = self._valve_win
        if t is None:
            return
        self._valve_win = None
        t.win.destroy()

    # ------------------------------------------------------------ Einstellungen
    def _valve_visible(self):
        return tuple(bool(f['when'](self._valve_state)) if f.get('when') else True for f in FIELDS)

    def _valve_set(self, key, value, rebuild=False):
        st = dict(self._valve_state)
        st[key] = value
        self._valve_state = vc.norm(st)
        if rebuild or self._valve_visible() != self._valve_vis:
            self._valve_build()
        if self._valve_win is not None:
            self._valve_win.preview_request()

    def _valve_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0); Lage in der Figur (Schnitt, Versatz) bleibt"""
        t = self._valve_win
        self._valve_state = vc.norm(d)
        if t is None:
            return
        y = t.canvas.yview()[0]
        self._valve_build()
        t.canvas.yview_moveto(y)
        t.preview_request()

    def _valve_build(self):
        t = self._valve_win
        if t is None:
            return
        t.clear()
        t.w = {}
        self._valve_vis = self._mech_put(t, FIELDS, self._valve_state, self._valve_set)
        t.head('Ablage')
        t.hint('Die Figur wird an ihrem Platz ersetzt (Hälften liegen dort mit der Schnittfläche unten); Kappe und Stifte liegen '
               'rechts daneben. Das Original bleibt ausgeblendet im Projekt - später Teil wählen und die Kachel erneut anklicken, '
               'dann lässt sich alles ändern.')
        t.fit()

    # ------------------------------------------------------------ Vorschau
    def _valve_plan(self):
        o = self._valve_obj()
        if o is None:
            raise hw.HollowError('Das Objekt der Ventilkappe fehlt.')
        try:
            return vc.plan(self._valve_manifold(o), self._valve_state)
        except vc.MechError as ex:
            raise hw.HollowError(str(ex))

    def _valve_scene(self):
        o = self._valve_obj()
        win = self._valve_win.win if self._valve_win is not None else None
        for w in (self, win):                                    # grosse Netze: einige Sekunden - Sanduhr zeigen
            if w is not None:
                w.configure(cursor='watch')
        self.update_idletasks()
        try:
            P = self._valve_plan()
            r = vc.make(P)
        except vc.MechError as ex:
            raise hw.HollowError(str(ex))
        finally:
            for w in (self, win):
                if w is not None:
                    try:
                        w.configure(cursor='')
                    except Exception:   # noqa - Fenster inzwischen zu
                        pass
        col = getattr(o, 'color', None) or '#9aa0ab'
        ins = r['insert_at']
        figs = [(r['halves_at'][0], col), (r['halves_at'][1], _tone(col))] if r['halves_at'] else [(r['fig'], col)]
        sheet = [(vc.plane_sheet(P, r['at']), PLANE_COLOR, 0.35)] if r['at'] is not None else []

        def build(mode, side):
            if mode == 'print':
                return [(X, col if role == 'fig' or role.startswith('half') else vc.INSERT_COLOR) for X, role in r['pieces']]
            if mode == 'xray':
                items = [(X, c, XRAY_ALPHA) for X, c in figs] + ([(ins, vc.INSERT_COLOR)] if ins is not None else [])
                return items + [(vc.stem(P['d']).translate((P['px'], P['py'], P['z0'])), vc.VALVE_COLOR)] + sheet
            if mode == 'bottom' and ins is not None:             # Kappe unter dem Loch: beides zu sehen
                return figs + [(ins.translate((0.0, 0.0, -(P['h_ins'] + 4.0))), vc.INSERT_COLOR)] + sheet
            pairs = figs + ([(ins, vc.INSERT_COLOR)] if ins is not None else [])
            if mode == 'cut':
                return self._pv_cut(pairs, P['cut'], side)
            return pairs + sheet                                 # Schnittflaeche orange, Haelften in zwei Toenen
        warn = '\n'.join('⚠ ' + i18n.T(txt) % args for txt, args in P['warn'] + r['warn'])
        if self._valve_win is not None:
            self.after_idle(lambda w=self._valve_win: w.error(warn) if w is self._valve_win else None)
        self._valve_last = P
        return dict(build=build, info='\n'.join(vc.info(P, r)), edges=True)

    # ------------------------------------------------------------ machen
    def valve_add(self, o, P, r):
        """Figur (oder Haelften), Kappe und Stifte als Netz-Objekte einfuegen, das Original ausblenden (ein Rueckgaengig-Schritt).
        Beim Bearbeiten ersetzen sie die alten Teile - an deren Stelle, wo es dieselbe Rolle wieder gibt. -> [Objekte]"""
        old = {}
        if self._valve_pair:
            for x in self.objs:
                inf = self._valve_info(x)
                if inf is not None and inf.get('pair') == self._valve_pair:
                    old[inf.get('part')] = x
        pair = uuid.uuid4().hex[:12]
        defn = dict(P['d'])
        self.push_undo()
        made = []
        col = getattr(o, 'color', None) or '#9aa0ab'
        for X, role in r['pieces']:
            A = hw.arrays_of(X)
            if role in old:                                      # an die Stelle des alten Teils
                Ao = np.asarray(sc.world_tri_array(old[role])[0], dtype=np.float64).reshape(-1, 3)
                A = A + (Ao.min(0) - A.reshape(-1, 3).min(0))
            own = role == 'fig' or role.startswith('half')
            x = sc.mesh_from_array(A, col if own else vc.INSERT_COLOR, i18n.T(ROLE_NAMES[role]) % o.name)
            x.params = dict(getattr(x, 'params', None) or {})
            x.params['valve'] = json.dumps(dict(defn=defn, src=o.id, part=role, pair=pair), sort_keys=True)
            made.append(x)
        for x in old.values():
            if x in self.objs:
                self.objs.remove(x)
        self.objs.extend(made)
        o.hidden = True                                          # Original: fuer das Nachbearbeiten, nicht gezeigt/exportiert
        self._valve_pair = pair
        return made

    def _valve_apply(self):
        """Ventilkappe aus den Einstellungen machen; ein Rueckgaengig-Schritt. -> [Objekte] oder None"""
        o, t = self._valve_obj(), self._valve_win
        if o is None:
            if t is not None:
                t.error('Das Objekt der Ventilkappe fehlt.')
            return None
        self.configure(cursor='watch')
        self.hint('Ventilkappe entsteht …')
        self.update_idletasks()
        t0 = time.time()
        try:
            P = self._valve_plan()
            r = vc.make(P)
            err = None
        except (vc.MechError, hw.HollowError) as ex:
            P, r, err = None, None, str(ex)
        except Exception as ex:   # noqa
            P, r, err = None, None, 'Die Ventilkappe ließ sich nicht machen (%s).' % (repr(ex)[:120])
        finally:
            self.configure(cursor='')
        if r is None:
            self.hint('Ventilkappe: ' + i18n.T(err))
            if t is not None:
                t.error(err)
            return None
        made = self.valve_add(o, P, r)
        self._valve_close()
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        msg = i18n.T('Ventilkappe in „%s“ eingebaut - das Original ist ausgeblendet (zum Ändern: Teil wählen, Kachel anklicken)') % o.name
        if P['warn']:
            txt, args = P['warn'][0]
            msg += ' - ' + i18n.T('bitte prüfen: %s') % (i18n.T(txt) % args)
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return made
