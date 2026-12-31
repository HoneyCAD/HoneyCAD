# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Stempel" (seit 0.130.0): Silikon-Stempel aus den gewaehlten Objekten (Schrift, Logo, SVG ...). Einstellungen links,
Vorschau rechts: "X-Ray" (Kasten durchsichtig, Silikon hellblau), "Schnitt" (alles aufgeschnitten), "Teile" (wie sie zum Drucken
liegen). Rechnung: hc.stamp.

Ergebnis: Netz-Objekte - Giesskasten, Motivplatte, Stempel, Stifte (druckfertig mitten auf der Druckplatte oder zusammengebaut),
auf Wunsch das Stempelkissen zum Vergleich. Das Motiv bleibt unveraendert. Die Teile merken sich Einstellungen und Motiv
(params['stamp']): mit einem gewaehlten Teil oeffnet "Stempel" das Fenster wieder, "Stempel machen" ersetzt dann alle Teile
(jedes an seiner Stelle). Jeder neue Stempel beginnt mit den Vorgaben (wie die negative Gussform)."""
import json
import time
import uuid

import numpy as np

from . import hollow as hw
from . import i18n
from . import scene as sc
from . import stamp as sp
from .hollowmode import _ToolWin, _num
from .moldmode import SILICONE_INFO, SILICONE_NOTE, SILICONE_TITLE

TOLS = (('tol_m', 'Motivplatte im Kasten'), ('tol_s', 'Stempel im Kasten'), ('tol_ball', 'Rastkugeln in den Mulden'),
        ('tol_pin', 'Stifte in Tunneln und Kerben'))
HELP_FULL = ('Vollständig: zwei Teile direkt drucken - das Unterteil mit dem Motiv (kopfüber: das Motiv oben, ohne Stützen und '
             'Brücken; z. B. TPU - weich, kommt Silikon am nächsten - oder PLA, PETG) und den Kopf (z. B. PLA, steht auf seinem '
             'Gewindezapfen). Kopf ins Unterteil schrauben, bis sein Kegel in der Senkung sitzt - fertig, ohne Silikon. „X-Ray“: '
             'Unterteil durchsichtig.')
HELP = ('Motivplatte in den Kasten drücken, bis die Rastkugeln einklicken, die Fuge ringsum mit etwas Vaseline abdichten. '
        'Silikon bis zur Kerbe gießen, die Stifte durch den Stempel schieben und ihn einhängen: Er hängt in der Luft, die Grate '
        'tauchen ins Silikon. Nach dem Aushärten am Knopf herausziehen - das Silikon hält in den Rillen. „X-Ray“: hellblau = '
        'Silikon.')


def _part_name(key, n):
    return {'box': 'Gießkasten', 'plate': 'Motivplatte', 'stamp': 'Stempel', 'pad': 'Stempelkissen', 'base': 'Stempel-Unterteil',
            'head': 'Stempelkopf'}.get(key) or \
        i18n.T('Stift %d') % n


def _mm(v):
    """wie eingetippt, ohne Nullen am Ende (0,12 bleibt 0,12)"""
    return _num(v, 2).rstrip('0').rstrip('.')


class StampMixin:
    def _stamp_init(self):
        self._st_win = None
        self._st_src = []                  # Nummern der Objekte des Motivs
        self._st_set = None                # beim Bearbeiten: Kennung der vorhandenen Teile
        self._st_state = sp.norm({})
        self._st_mc = {}                   # Nummer -> ((Nummer, Version), Teil des Motivs)
        self._st_vers = None
        self._st_last = None

    @staticmethod
    def _st_info(o):
        """Herkunft eines Teils (params['stamp'] als JSON-Text) -> dict oder None"""
        p = getattr(o, 'params', None)
        m = p.get('stamp') if isinstance(p, dict) else None
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = None
        return m if isinstance(m, dict) else None

    @staticmethod
    def _st_name(o):
        """Name fuer Fenster und Teile: bei Schrift der Text selbst"""
        if o.kind == 'text':
            t = ' '.join(str(o.params.get('text') or '').split())
            if t:
                return t if len(t) <= 24 else t[:23] + '…'
        return o.name

    def _st_objs(self):
        ids = set(self._st_src)
        return [x for x in self.objs if x.id in ids]

    def _st_versions(self):
        return tuple((x.id, x.version) for x in self._st_objs())

    def _st_parts(self):
        """Teile des Motivs (Umriss von oben, Hoehe, flach?) - je Objekt zwischengespeichert, bis es sich aendert"""
        out = []
        for o in self._st_objs():
            key = (o.id, o.version)
            c = self._st_mc.get(o.id)
            if c is None or c[0] != key:
                try:
                    M = hw.manifold_of(o)
                except Exception as ex:   # noqa - Objekt laesst sich nicht als Koerper lesen
                    raise sp.StampError('„%s“ ist kein geschlossener Körper (%s).' % (self._st_name(o), repr(ex)[:60]))
                c = (key, sp.motif_part(self._st_name(o), M))
                self._st_mc[o.id] = c
            out.append(c[1])
        return out

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_stamp(self):
        """Fenster fuer die gewaehlten Objekte (das Motiv) - oder, ist ein Teil eines Stempels gewaehlt, fuer dessen Motiv."""
        if self._st_win is not None:
            self._stamp_close()
            return
        info = next((self._st_info(o) for o in self.sel if self._st_info(o) is not None), None)
        if info is not None:
            want = set(info.get('src') or [])
            src = [x.id for x in self.objs if x.id in want]
            if not src:
                self.nein('Stempel: das Motiv dieses Stempels gibt es nicht mehr - wähle Schrift, Logo oder SVG für einen neuen')
                return
        else:
            objs = [o for o in self.sel if not o.hole]
            if not objs:
                self.nein('Stempel: zuerst Schrift, Logo oder SVG wählen (kein Loch)')
                return
            src = [o.id for o in objs]
        for closer in ('_hollow_close', '_lid_close', '_mold_close', '_negmold_close', '_flatbox_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_mech_win', '_mech_close'), ('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._st_src = src
        self._st_set = info.get('set') if info else None
        self._st_state = sp.norm(dict(info.get('defn') or {}) if info else {})
        t = self._st_win = _ToolWin(self, 'Stempel', 'Stempel aus Schrift, Logo oder SVG - zum Gießen in Silikon oder ganz gedruckt',
                                    'Stempel machen',
                                    self._stamp_apply, self._stamp_close, size=dict(hf=0.90, max_wh=1.40))
        t.merker(_st_mc=dict, _st_last=None)
        t.info_button(SILICONE_TITLE, SILICONE_INFO, SILICONE_NOTE)     # wie bei den Gussformen (seit 0.130.4, Nutzer: "Ja, einbauen")
        t.profile_setup('Stempel', 'Stempel', lambda: dict(self._st_state), self._stamp_profile_apply,
                        lambda: sp.norm({}))                     # Profile (seit 0.133.0)
        t.name.configure(text=' + '.join(self._st_name(o) for o in self._st_objs()))
        self.b_stamp.set_active(True)
        t.preview_setup([('xray', 'X-Ray'), ('cut', 'Schnitt'), ('print', 'Teile')], self._stamp_scene)
        self._st_vers = self._st_versions()
        t.on_rebuild = self._stamp_build
        self._stamp_build()
        t.preview_request(60)                                    # erste Vorschau von selbst
        self._stamp_poll()

    def _stamp_poll(self):
        t = self._st_win
        if t is None:
            return
        v = self._st_versions()
        if not v:                                                # Motiv geloescht oder durch Rueckgaengig verschwunden
            self._stamp_close()
            return
        if v != self._st_vers:                                   # Motiv veraendert: Vorschau neu
            self._st_vers = v
            t.preview_request()
        self.after(400, self._stamp_poll)

    def _stamp_close(self, keep=False):
        t = self._st_win
        if t is None:
            return
        self._st_win = None
        self.b_stamp.set_active(False)
        t.win.destroy()

    # ------------------------------------------------------------ Vorschau
    def _stamp_plan(self):
        try:
            P = sp.plan(self._st_parts(), self._st_state)
            r = sp.make(P, bed=self.plane)
        except sp.StampError as ex:
            raise hw.HollowError(str(ex))
        return P, r

    def _stamp_scene(self):
        if not self._st_objs():
            raise hw.HollowError('Das Motiv des Stempels fehlt.')
        P, r = self._stamp_plan()
        self._st_last = (P, r)

        def build(mode, side):
            if mode == 'xray':
                return sp.xray(P, r)
            if mode == 'print':
                return [(m, c) for _k, m, c in r['print']]
            return self._pv_cut(sp.assembled(P, r), r['base'] if P['kind'] == 'full' else r['box'], side)
        warn = '\n'.join('⚠ ' + i18n.T(txt) % args for txt, args in P['warn'])
        if self._st_win is not None:
            self.after_idle(lambda w=self._st_win: w.error(warn) if w is self._st_win else None)
        return dict(build=build, info=self._stamp_text(P, r), edges=True)

    def _stamp_fill(self, P, r):
        """Text "Silikon: … ml ≈ … g, Füllmenge … g" (1 ml = 1000 mm3)"""
        ml, dens = r['V_sil'] / 1000.0, P['d']['density']
        nd = 1 if ml >= 10.0 else 2
        return i18n.T('Silikon: %s ml ≈ %s g (Dichte %s g/cm³), Füllmenge %d g (aufgerundet + %d g)') % (
            _num(ml, nd), _num(ml * dens, nd), _num(dens, 2), r['fill_g'], sp.FILL_EXTRA)

    def _stamp_text_full(self, P, r):
        """Info des vollstaendigen Stempels (zwei Teile, ohne Silikon)"""
        T = i18n.T
        st = P['d']
        s = T('Vollständiger Stempel: Unterteil %s × %s × %s mm (Stempelfläche), Motiv %s × %s mm, %s mm hoch') % (
            _num(P['Lx'], 1), _num(P['Ly'], 1), _num(P['Hb'], 1), _num(P['mw'], 1), _num(P['mh'], 1), _mm(P['dmax']))
        s += '\n' + T('Kopf Ø %s mm, %s mm über dem Unterteil (Hals %s mm); Gewinde Ø %s mm, Steigung %s mm, %s mm tief, '
                      'Spiel %s mm') % (_num(2.0 * P['R'], 1), _num(P['zc'] + P['Hd'] - sp.CS_D, 1), _num(P['neck'], 1),
                                        _mm(st['thread_d']), _mm(st['pitch']), _mm(sp.TH_LEN), _mm(st['tol_thread']))
        pw, pl = P['pad']
        if P['fits_pad']:
            s += '\n' + T('Passt auf das Stempelkissen %s × %s mm') % (_num(pw, 0), _num(pl, 0))
        else:
            s += '\n' + T('Größer als das Stempelkissen %s × %s mm - mehrmals tupfen') % (_num(pw, 0), _num(pl, 0))
        if not r.get('fits', True):
            pv = self.plane if isinstance(self.plane, (tuple, list)) else (self.plane, self.plane)
            s += '\n' + T('Die Teile passen nicht zusammen auf die Druckplatte (%s × %s mm) - einzeln drucken') % (
                _num(pv[0], 0), _num(pv[1], 0))
        for txt, args in P['notes']:
            s += '\n' + T(txt) % args
        return s

    def _stamp_text(self, P, r):
        if P['kind'] == 'full':
            return self._stamp_text_full(P, r)
        T = i18n.T
        st = P['d']
        s = self._stamp_fill(P, r)
        if r['labeled']:
            s += T(', steht außen auf dem Kasten')
        elif st['fill_text']:
            s += T(' - für die Schrift ist außen kein Platz')
        s += '\n' + T('Gießen bis %s mm über die Motivplatte (%s), dann den Stempel einhängen') % (
            _num(r['z_fill'] - P['z_m'], 1), T('Unterkante der Kerbe') if st['fill_mark'] else T('ohne Kerbe'))
        w = 2.0 * st['wall']
        s += '\n' + T('Kasten %s × %s × %s mm (innen %s × %s), Motiv %s × %s mm, %s mm tief') % (
            _num(P['Lx'] + w, 1), _num(P['Ly'] + w, 1), _num(P['z_top'], 1), _num(P['Lx'], 1), _num(P['Ly'], 1),
            _num(P['mw'], 1), _num(P['mh'], 1), _mm(P['dmax']))
        if P['hole'] > 0.0:
            s += '\n' + T('Loch im Boden Ø %s mm - vor dem Gießen von unten mit Klebeband abkleben') % _mm(P['hole'])
        s += '\n' + T('Stempel: %d Grate, Knopf Ø %s mm, %d Stifte halbrund %s mm; Silikon %s mm unter den Graten') % (
            r['n_ridges'], _num(2.0 * P['R'], 1), len(P['pins']), _mm(st['pin_w']), _mm(st['gap']))
        if P['ball']:
            s += '\n' + T('Rastkugeln Ø %s mm: greifen %s mm in die Motivplatte, Spiel in der Mulde %s mm') % (
                _mm(st['ball_d']), _mm(r['grip']), _mm(st['tol_ball']))
        pw, pl = P['pad']
        if P['fits_pad']:
            s += '\n' + T('Passt auf das Stempelkissen %s × %s mm') % (_num(pw, 0), _num(pl, 0))
        else:
            s += '\n' + T('Größer als das Stempelkissen %s × %s mm - mehrmals tupfen') % (_num(pw, 0), _num(pl, 0))
        if not r.get('fits', True):
            pv = self.plane if isinstance(self.plane, (tuple, list)) else (self.plane, self.plane)
            s += '\n' + T('Die Teile passen nicht zusammen auf die Druckplatte (%s × %s mm) - einzeln drucken') % (
                _num(pv[0], 0), _num(pv[1], 0))
        for txt, args in P['notes']:
            s += '\n' + T(txt) % args
        return s

    # ------------------------------------------------------------ Einstellungen
    def _stamp_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0)"""
        t = self._st_win
        self._st_state = sp.norm(d)
        if t is None:
            return
        y = t.canvas.yview()[0]
        self._stamp_build()
        t.canvas.yview_moveto(y)
        t.preview_request()

    def _stamp_set(self, key, value, rebuild=False):
        st = dict(self._st_state)
        st[key] = value
        self._st_state = sp.norm(st)
        t = self._st_win
        if t is None:
            return
        t.preview_request()
        if rebuild:
            y = t.canvas.yview()[0]
            self._stamp_build()
            t.canvas.yview_moveto(y)

    def _stamp_build(self):
        t, st = self._st_win, self._st_state
        if t is None:
            return
        t.clear()
        full = st['kind'] == 'full'
        t.help.configure(text=i18n.T(HELP_FULL if full else HELP))
        if t.info_btn is not None:                               # „Silikon entfernen“ nur, wenn gegossen wird
            if full:
                t.info_btn.pack_forget()
            elif not t.info_btn.winfo_manager():
                t.info_btn.pack(side='right', padx=(0, 6))
        t.head('Art des Stempels')
        t.chips([('parts', 'Verschiedene Teile'), ('full', 'Vollständig')], 2, {st['kind']},
                lambda k: self._stamp_set('kind', k, rebuild=True),
                hints={'parts': 'Gießkasten, Motivplatte, Stempel und Stifte - der Stempel wird in Silikon gegossen',
                       'full': 'Zwei Teile direkt drucken: Unterteil mit dem Motiv (z. B. TPU) und Kopf mit Gewinde - ohne Silikon'})
        if full:
            self._stamp_build_full(t, st)
            t.fit()
            return
        t.head('Motiv (gelb)')
        t.slider('Tiefe des Motivs', 0.3, sp.DEPTH_MAX, st['depth'], lambda v: self._stamp_set('depth', v), step=0.1, nd=2)
        t.check('Höhe angleichen (alle Teile gleich tief)', st['same_h'], lambda v: self._stamp_set('same_h', v))
        t.hint('So tief kommt das Motiv in die Motivplatte - so hoch stehen später die Buchstaben am Silikon. Mit Haken werden '
               'alle Teile des Motivs (zum Beispiel Schrift und Logo) gleich tief. Ohne Haken behält jedes Teil seine eigene '
               'Höhe, höchstens die Tiefe oben - flachere Teile liegen dann im Stempel zurück und drucken nicht mit.')
        t.check('Abdruck spiegelverkehrt', st['mirror'], lambda v: self._stamp_set('mirror', v))
        t.hint('Ohne Haken liest sich der Abdruck wie das Motiv von oben in der Ansicht: Die Gravur in der Motivplatte steht '
               'dafür lesbar, der fertige Stempel ist - wie jeder Stempel - spiegelverkehrt.')
        t.slider('Rand um das Motiv', 0.5, 20.0, st['margin'], lambda v: self._stamp_set('margin', v), step=0.5, nd=2)
        t.slider('Boden unter dem Motiv', 1.0, 5.0, st['m_floor'], lambda v: self._stamp_set('m_floor', v), step=0.1, nd=2)
        t.hint('Das Motiv ist der Umriss der gewählten Objekte von oben. Es sollte flach sein - oben und unten eben; sonst '
               'warnt das Fenster.')
        t.head('Gießkasten (rot)')
        t.slider('Wandstärke', 1.2, 5.0, st['wall'], lambda v: self._stamp_set('wall', v), step=0.1, nd=2)
        t.slider('Boden', 1.0, 5.0, st['floor'], lambda v: self._stamp_set('floor', v), step=0.1, nd=2)
        t.check('Loch im Boden (Motivplatte herausdrücken)', st['hole'], lambda v: self._stamp_set('hole', v, rebuild=True))
        if st['hole']:
            t.slider('Loch-Ø', 2.0, 20.0, st['hole_d'], lambda v: self._stamp_set('hole_d', v), step=0.5, nd=2)
            t.hint('Mittig im Boden, unten 0.4 mm gefast: Durch das Loch lässt sich die Motivplatte von unten herausdrücken. '
                   'Vor dem Gießen das Loch von unten mit Klebeband abkleben.')
        t.check('Füllkerbe innen', st['fill_mark'], lambda v: self._stamp_set('fill_mark', v))
        t.check('Füllmenge außen aufdrucken', st['fill_text'], lambda v: self._stamp_set('fill_text', v))
        t.slider('Dichte des Silikons', 0.5, 3.0, st['density'], lambda v: self._stamp_set('density', v), step=0.01,
                 unit='g/cm³', nd=2)
        t.hint('Innen an beiden Stirnwänden sitzt die Füllkerbe: bis zu ihrer Unterkante gießen, dann den Stempel einhängen - '
               'seine Grate tauchen ein, und das Silikon steigt bis unter seine Platte. Außen auf der Längswand steht die '
               'Füllmenge, 0.4 mm erhaben: Silikon in g aufgerundet + 4 g (Reste im Becher). Die Dichte bestimmt die Gramm.')
        t.check('Rastkugeln (an jeder Wand eine)', st['balls'], lambda v: self._stamp_set('balls', v))
        t.slider('Kugel-Ø', 1.0, 4.0, st['ball_d'], lambda v: self._stamp_set('ball_d', v), step=0.1, nd=2)
        t.slider('Kugel steht vor', 0.1, 1.5, st['ball_out'], lambda v: self._stamp_set('ball_out', v), step=0.05, nd=2)
        t.hint('Unten an jeder Wand sitzt eine Kugel, in der Motivplatte die passende Mulde: Platte von oben hineindrücken, bis '
               'sie einklickt (die Fase unten hilft über die Kugeln). Steht die Kugel weiter vor, sitzt die Platte strammer. '
               'Die Wände sind unten steif - wie stramm es wirklich klickt, zeigt erst der Druck.')
        t.head('Stempel (grün)')
        t.slider('Silikon unter den Graten', 0.5, 8.0, st['gap'], lambda v: self._stamp_set('gap', v), step=0.1, nd=2)
        t.slider('Knopf-Ø', 8.0, 40.0, st['knob_d'], lambda v: self._stamp_set('knob_d', v), step=0.5, nd=1)
        t.slider('Knopf-Höhe', 20.0, 80.0, st['knob_h'], lambda v: self._stamp_set('knob_h', v), step=0.5, nd=1)
        t.hint('Der Stempel hängt an den Stiften über der Motivplatte. Unten hat er Grate (gleichseitige Dreiecke, 1 mm hoch '
               'abgeschnitten, alle 7 mm), unten breiter als oben: Das Silikon setzt sich in die Rillen und hält. Gedruckt wird '
               'er stehend auf den Graten, ohne Stützen.')
        t.head('Stifte (braun)')
        t.chips([('2', '2 Stifte'), ('4', '4 Stifte'), ('6', '6 Stifte')], 3, {str(st['n_pins'])},
                lambda k: self._stamp_set('n_pins', int(k), rebuild=True))
        t.slider('Breite der Stifte', 2.0, 6.0, st['pin_w'], lambda v: self._stamp_set('pin_w', v), step=0.1, nd=2)
        t.hint('Halbrunde Stifte, flach auf dem Bett gedruckt. Durch die Tunnel des Stempels schieben, dann den Stempel '
               'einhängen: Die Stifte liegen auf beiden Längswänden in den Kerben des Randes - so hängt er immer an derselben '
               'Stelle und gerade.')
        t.head('Spiel')
        for key, label in TOLS:
            t.slider(label, 0.0, 1.0, st[key], lambda v, key=key: self._stamp_set(key, v), step=0.01, nd=2)
        t.hint('Unterschied der Maße in mm: Das Teil ist um so viel kleiner als seine Öffnung (je Seite die Hälfte), auf '
               '0.01 mm genau eintippbar.')
        t.head('Stempelkissen (grau)')
        t.chips([(k, '%s × %s mm' % (_num(w, 0), _num(h, 0))) for k, w, h in sp.PADS], 3, {st['pad']},
                lambda k: self._stamp_set('pad', k, rebuild=True),
                hints={'9051': 'Trodat 9051 (wie Imprint 9071)', '9052': 'Trodat 9052', '9053': 'Trodat 9053'})
        t.check('Zum Vergleich dazulegen', st['pad_add'], lambda v: self._stamp_set('pad_add', v))
        t.hint('Die gängigen Größen der Stempelkissen. Ist der Stempel größer als das Kissen, mehrmals tupfen - das geht '
               'auch. Das Kissen wird nicht gedruckt.')
        t.head('Ablage')
        t.chips([('print', 'Druckfertig'), ('assembled', 'Zusammengebaut')], 2, {st['layout']},
                lambda v: self._stamp_set('layout', v, rebuild=True),
                hints={'print': 'Die Teile liegen druckfertig nebeneinander mitten auf der Druckplatte',
                       'assembled': 'Die Teile stehen zusammengebaut mitten auf der Druckplatte'})
        t.hint('Das Motiv bleibt unverändert. Mit einem gewählten Teil öffnet „Stempel“ dieses Fenster wieder.')
        t.fit()

    def _stamp_build_full(self, t, st):
        """Einstellungen des vollstaendigen Stempels (nur diese - Nutzer: „So gibt es dann auch nur die einstellungen der jeweiligen
        stempel art“)"""
        t.head('Motiv')
        t.slider('Höhe des Motivs', 0.3, sp.DEPTH_MAX, st['depth'], lambda v: self._stamp_set('depth', v), step=0.1, nd=2)
        t.check('Höhe angleichen (alle Teile gleich tief)', st['same_h'], lambda v: self._stamp_set('same_h', v))
        t.check('Abdruck spiegelverkehrt', st['mirror'], lambda v: self._stamp_set('mirror', v))
        t.slider('Rand um das Motiv', 0.5, 20.0, st['margin'], lambda v: self._stamp_set('margin', v), step=0.5, nd=2)
        t.hint('Das Motiv steht als Relief unter dem Unterteil, so hoch wie eingestellt (üblich sind 1.5 bis 2 mm). Ohne Haken '
               'liest sich der Abdruck wie das Motiv von oben in der Ansicht.')
        t.head('Unterteil (grün)')
        t.slider('Höhe des Unterteils', 10.0, 60.0, st['base_h'], lambda v: self._stamp_set('base_h', v), step=0.5, nd=1)
        t.slider('Kanten abrunden', 0.0, 5.0, st['round_r'], lambda v: self._stamp_set('round_r', v), step=0.1, nd=2)
        t.hint('Unterkante und Ecken des Unterteils gerundet (0 = scharf), damit das Stempelkissen heil bleibt. Die Ecken werden '
               'doppelt so rund; neben dem Motiv bleibt immer der Rand.')
        t.hint('Trapez wie beim Stempel zum Gießen, die Seiten höchstens 45 Grad: kopfüber gedruckt (das Motiv oben) braucht es '
               'weder Stützen noch Brücken. Oben sitzen die Senkung und das Innengewinde (8 mm tief); das Loch endet als Kegel.')
        t.head('Kopf')
        t.slider('Kopf-Ø', 20.0, 70.0, st['head_d'], lambda v: self._stamp_set('head_d', v), step=0.5, nd=1)
        t.slider('Kopf-Höhe', 15.0, 70.0, st['head_h'], lambda v: self._stamp_set('head_h', v), step=0.5, nd=1)
        t.slider('Hals-Höhe', 0.0, 40.0, st['neck_h'], lambda v: self._stamp_set('neck_h', v), step=0.5, nd=1)
        t.hint('Oben rund zum Greifen, darunter der Hals mit leichter Taille für die Finger, unten ein 45-Grad-Kegel, der in der '
               'Senkung des Unterteils sitzt. Gedruckt steht der Kopf auf seinem Gewindezapfen, ohne Stützen.')
        t.head('Gewinde')
        t.slider('Gewinde-Ø', 12.0, 30.0, st['thread_d'], lambda v: self._stamp_set('thread_d', v), step=0.5, nd=1)
        t.slider('Steigung', 3.0, 6.0, st['pitch'], lambda v: self._stamp_set('pitch', v), step=0.5, nd=1)
        t.slider('Spiel im Gewinde', 0.0, 1.0, st['tol_thread'], lambda v: self._stamp_set('tol_thread', v), step=0.01, nd=2)
        t.hint('Grobes Gewinde: Flanken 45 Grad, Grat und Grund flach - druckt senkrecht ohne Stützen und ohne scharfe Kanten. '
               'Spiel = Unterschied der Maße (je Seite die Hälfte), auf 0.01 mm genau eintippbar.')
        t.head('Stempelkissen (grau)')
        t.chips([(k, '%s × %s mm' % (_num(w, 0), _num(h, 0))) for k, w, h in sp.PADS], 3, {st['pad']},
                lambda k: self._stamp_set('pad', k, rebuild=True),
                hints={'9051': 'Trodat 9051 (wie Imprint 9071)', '9052': 'Trodat 9052', '9053': 'Trodat 9053'})
        t.check('Zum Vergleich dazulegen', st['pad_add'], lambda v: self._stamp_set('pad_add', v))
        t.head('Ablage')
        t.chips([('print', 'Druckfertig'), ('assembled', 'Zusammengebaut')], 2, {st['layout']},
                lambda v: self._stamp_set('layout', v, rebuild=True),
                hints={'print': 'Unterteil kopfüber (Motiv oben), Kopf auf dem Gewindezapfen - mitten auf der Druckplatte',
                       'assembled': 'Der Stempel steht zusammengeschraubt mitten auf der Druckplatte'})
        t.hint('Material nach Wunsch: TPU ist weich und kommt Silikon am nächsten, PLA oder PETG gehen auch (hohe Füllung, damit '
               'die Fläche nicht nachgibt); den Kopf z. B. in PLA oder PETG. Das Motiv bleibt unverändert; mit einem gewählten Teil '
               'öffnet „Stempel“ dieses Fenster wieder.')

    # ------------------------------------------------------------ machen
    def stamp_add(self, P, r):
        """Alle Teile als Netz-Objekte einfuegen (ein Rueckgaengig-Schritt). Beim Bearbeiten ersetzen sie die alten, jedes an
        der Stelle seines Vorgaengers. -> Liste der neuen Objekte"""
        old = {}
        if self._st_set:
            for x in self.objs:
                inf = self._st_info(x)
                if inf is not None and inf.get('set') == self._st_set:
                    old[inf.get('part')] = x
        sid = uuid.uuid4().hex[:12]
        defn = dict(P['d'])
        objs = self._st_objs()
        name = self._st_name(objs[0]) if objs else i18n.T('Stempel')
        self.push_undo()
        made, count = [], {}
        for key, Mp, col in r['print']:
            count[key] = count.get(key, 0) + 1
            part = key if key != 'pin' else 'pin%d' % count[key]
            A = hw.arrays_of(Mp)
            if part in old:                                      # an die Stelle des alten Teils
                Ao = np.asarray(sc.world_tri_array(old[part])[0], dtype=np.float64).reshape(-1, 3)
                A = A + (Ao.min(0) - A.reshape(-1, 3).min(0))
            x = sc.mesh_from_array(A, col, '%s %s' % (name, i18n.T(_part_name(key, count[key]))))
            x.params = dict(getattr(x, 'params', None) or {})
            x.params['stamp'] = json.dumps(dict(defn=defn, src=list(self._st_src), part=part, set=sid), sort_keys=True)
            made.append(x)
        for x in old.values():
            if x in self.objs:
                self.objs.remove(x)
        self.objs.extend(made)
        self._st_set = sid
        return made

    def _stamp_apply(self):
        """Stempel aus den Einstellungen machen; ein Rueckgaengig-Schritt. -> Liste der Teile oder None"""
        t = self._st_win
        if not self._st_objs():
            if t is not None:
                t.error('Das Motiv des Stempels fehlt.')
            return None
        self.configure(cursor='watch')
        self.hint('Stempel entsteht …')
        self.update_idletasks()
        t0 = time.time()
        try:
            P, r = self._stamp_plan()
            err = None
        except hw.HollowError as ex:
            P, r, err = None, None, str(ex)
        except Exception as ex:   # noqa
            P, r, err = None, None, 'Der Stempel ließ sich nicht machen (%s).' % (repr(ex)[:120])
        finally:
            self.configure(cursor='')
        if r is None:
            self.hint(i18n.T('Stempel: %s') % i18n.T(err))
            if t is not None:
                t.error(err)
            return None
        made = self.stamp_add(P, r)
        self._stamp_close()
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        if P['d']['layout'] == 'print':
            msg = i18n.T('Stempel: %d Teile liegen druckfertig mitten auf der Druckplatte') % len(made)
        else:
            msg = i18n.T('Stempel: %d Teile stehen zusammengebaut mitten auf der Druckplatte') % len(made)
        if P['kind'] == 'parts':
            msg += ' - ' + self._stamp_fill(P, r)
        if P['warn']:
            txt, args = P['warn'][0]
            msg += ' - ' + i18n.T('bitte prüfen: %s') % (i18n.T(txt) % args)
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return made
