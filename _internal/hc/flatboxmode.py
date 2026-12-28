# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Flache Gussform" (Menue Gussform, seit 0.188.0): eine oder mehrere 3D-Figuren werden hinten flach geschnitten (Hochrelief) und in eine
offene Giesswanne fuer Silikon gesetzt. Rechnung: hc.flatbox.

Ergebnis: die Wanne und je Figur ein Netz-Objekt, rechts neben den Figuren (die Figuren selbst bleiben). Die Teile merken sich Einstellungen und
Figuren (params['flatbox']): Mit einem gewaehlten Teil oeffnet der Menuepunkt das Fenster wieder und ersetzt danach alle Teile an ihrer Stelle."""
import json
import time
import uuid

import numpy as np

from . import flatbox as fb
from . import hollow as hw
from . import i18n
from . import preview3d as p3
from . import profiles as pr
from . import scene as sc
from .hollowmode import _ToolWin
from .mechgen import _ch, _ck, _hd, _nt, _sl, tri_array

VIEWS = [('set', 'In der Wanne'), ('top', 'Von oben'), ('xray', 'X-Ray'), ('print', 'Zum Drucken'), ('back', 'Rückseite'), ('sil', 'Silikonform'),
         ('cast', 'Fertiger Guss')]
ANGLES = {'set': (-18.0, 52.0), 'top': (0.0, 89.0), 'print': (-32.0, 40.0), 'back': (-32.0, 40.0), 'sil': (-18.0, 60.0), 'cast': (-18.0, 48.0)}
C_CAST, C_SIL = '#ece7dc', '#8fc3e0'
XRAY = 0.3

_mold = lambda d: d['what'] == 'mold'     # noqa: E731
_cut = lambda d: d['fill']     # noqa: E731
FIELDS = [
    _hd('Was entstehen soll'), _ch('what', fb.WHAT, 2, rebuild=True),
    _nt('Eine Wanne für Silikon, darin eine oder mehrere Figuren. Das fertige Silikonstück ist dann die Form für Gips, Wachs oder Schokolade.', when=_mold),
    _nt('Nur die Figuren mit flacher Rückseite, zum Beispiel als Wandbild oder für einen Magneten.', when=lambda d: not _mold(d)),
    _hd('Schauseite'), _ch('side', fb.SIDES, 3, rebuild=True),
    dict(t='button', label='Aktuellen Blick übernehmen', act='flatbox_view'),
    _nt('Diese Seite der Figur zeigt später nach oben, die Seite dahinter wird flach. „Aktuellen Blick übernehmen“ zeigt sie so, wie du sie gerade im Entwurf siehst.'),
    _sl('turn', 'Im Bild drehen', -180.0, 180.0, 1.0, nd=0, unit='°'),
    _hd('Größe'), _ch('fit', fb.FITS, 2, rebuild=True),
    _sl('size', 'Längste Seite jeder Figur', 10.0, 300.0, 1.0, nd=1, when=lambda d: d['fit'] == 'size'),
    _sl('depth', 'Tiefe der Vorderseite höchstens (von der Größe)', 10.0, 100.0, 1.0, nd=0, unit='%'),
    _nt('Weniger Tiefe spart Silikon. Die Figur wird dann gleichmäßig flacher, ihre Feinheiten bleiben.'),
    _hd('Schnitt'), _ck('auto', 'Automatisch an der breitesten Stelle'),
    _sl('keep', 'So viel bleibt von vorn gesehen', 5.0, 100.0, 1.0, nd=0, unit='%', when=lambda d: not d['auto']),
    _sl('back', 'Dahinter Liegendes nach vorn holen (von der Größe)', 0.0, 40.0, 1.0, nd=0, unit='%', when=_cut),
    _nt('Schweif, Flügel oder Füße hinter dem Schnitt rücken nach vorn und bekommen so viel Platz. Mehr macht sie dicker, 0 schneidet sie weg.', when=_cut),
    _sl('thick', 'Mindestdicke überall', 0.0, 15.0, 0.5, nd=1),
    _ck('fill', 'Überhänge auffüllen (druckt ohne Stützen)'),
    _nt('Ohne Auffüllen bleiben echte Hinterschneidungen. Der Druck braucht dann Stützen, und das Silikon sitzt fester.', when=lambda d: not _cut(d)),
    _hd('Anzahl'), _sl('count', 'Jede Figur so oft', 1, 24, 1, nd=0, unit=''),
    _sl('gap', 'Abstand der Figuren (Silikon dazwischen)', 3.0, 40.0, 0.5, nd=1),
    _hd('Befestigung', when=_mold), _ch('join', fb.JOINS, 2, rebuild=True, when=_mold),
    _nt('Jede Figur hat hinten eine quadratische Tasche, in der Wanne steht der passende Zapfen. Figuren einstecken und festkleben, dann läuft kein '
        'Silikon darunter.', when=lambda d: _mold(d) and d['join'] == 'pins'),
    _nt('Figuren und Wanne werden zusammen gedruckt. Nichts muss geklebt werden, dafür druckt auch die Wanne so fein wie die Figuren.',
        when=lambda d: _mold(d) and d['join'] == 'one'),
    _sl('tol', 'Toleranz am Zapfen', 0.01, 1.0, 0.01, nd=2, when=lambda d: _mold(d) and d['join'] == 'pins'),
    _hd('Gießwanne', when=_mold), _ch('shape', fb.SHAPES, 2, rebuild=True, when=_mold),
    _sl('sil_wall', 'Silikon am Rand', 3.0, 40.0, 0.5, nd=1, when=_mold),
    _sl('sil_top', 'Silikon über der höchsten Stelle', 3.0, 40.0, 0.5, nd=1, when=_mold),
    _sl('wall', 'Wand der Wanne', 1.2, 20.0, 0.2, nd=2, when=_mold),
    _sl('floor', 'Boden der Wanne', 0.8, 20.0, 0.2, nd=2, when=_mold),
    _ck('grip', 'Griff an der Seite', when=_mold),
    _hd('Füllmenge', when=_mold),
    _sl('mark', 'Markierung innen: so weit unter dem Rand', 0.0, 10.0, 0.5, nd=2, when=_mold),
    _ck('fill_text', 'Füllmenge aufdrucken', when=_mold),
    _nt('Außen steht das Silikon in Gramm. Innen steht, wie viel später in die Silikonform kommt: Die Zahl drückt sich in ihre Seite ein.', when=_mold),
    _sl('density', 'Dichte des Silikons', 0.5, 3.0, 0.01, nd=2, unit='g/cm³', when=_mold),
]


class FlatBoxMixin:
    def _flatbox_init(self):
        self._fb_win = None
        self._fb_src = []                                        # Nummern der Figuren
        self._fb_set = None                                      # beim Bearbeiten: Kennung der vorhandenen Teile
        self._fb_mc = {}                                         # (Nummer, Fassung) -> Netz der Figur
        self._fb_memo = {}
        self._fb_state = fb.norm({})
        self._fb_ver = None
        self._fb_applying = False
        self._fb_bg = None

    def _fb_figs(self):
        by = {o.id: o for o in self.objs}
        return [by[i] for i in self._fb_src if i in by]

    @staticmethod
    def _fb_info(o):
        """Herkunft eines Teils (params['flatbox'] als JSON-Text) -> dict oder None"""
        p = getattr(o, 'params', None)
        m = p.get('flatbox') if isinstance(p, dict) else None
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = None
        return m if isinstance(m, dict) else None

    def _fb_resolve(self, objs):
        """gewaehlte Objekte -> (Figuren, Herkunft): Ist ein Teil einer flachen Gussform dabei, gelten deren Figuren und Einstellungen"""
        part = next((o for o in objs if self._fb_info(o) is not None), None)
        if part is None:
            return [o for o in objs if not o.hole], None
        info, figs = self._fb_info(part), []
        for ref in info.get('figs') or []:
            o = sc.find_source(self.objs, ref, 'flatbox', part)
            if o is not None and o not in figs:
                figs.append(o)
        return figs, info

    @staticmethod
    def _fb_start(figs):
        """Vorschlag fuer neue Figuren: Was flach auf dem Bett liegt, zeigt nach oben"""
        a, b = figs[0].aabb()
        x, y, z = (float(b[i] - a[i]) for i in range(3))
        return dict(side='top' if z < 0.45 * min(x, y) else 'front')

    # ------------------------------------------------------------ oeffnen / schliessen
    def cmd_flatbox(self):
        """Fenster fuer die gewaehlten Figuren - oder, ist ein Teil einer flachen Gussform gewaehlt, fuer deren Figuren"""
        if self._fb_win is not None:
            self._flatbox_close()
            return
        figs, info = self._fb_resolve(self.sel)
        if not figs and info is not None:
            self.nein('Flache Gussform: die Figuren dieser Form gibt es nicht mehr - wähle Figuren für eine neue Form')
            return
        if not figs:
            self.nein('Flache Gussform: zuerst eine oder mehrere 3D-Figuren wählen')
            return
        if len(figs) > 24:
            self.nein('Flache Gussform: höchstens 24 Figuren auf einmal')
            return
        for closer in ('_hollow_close', '_lid_close', '_mold_close', '_negmold_close', '_stamp_close'):
            if hasattr(self, closer):
                getattr(self, closer)()
        for other, close in (('_mech_win', '_mech_close'), ('_sign_win', '_sign_close'), ('_chain_win', '_chain_close')):
            if getattr(self, other, None) is not None:
                getattr(self, close)(keep=True)
        self._fb_src = [o.id for o in figs]
        self._fb_set = info.get('set') if info else None
        self._fb_state = fb.norm(dict(info.get('defn') or {}) if info else self._fb_start(figs))
        t = self._fb_win = _ToolWin(self, 'Flache Gussform', 'Figuren mit flacher Rückseite in einer Wanne für Silikon', 'Gussform machen',
                                    self._flatbox_apply, self._flatbox_close, size=dict(hf=0.90, max_wh=1.40))
        t.info_button(fb.INFO_TITLE, fb.INFO, fb.INFO_NOTE)
        t.profile_setup('Gussform_flach', 'Flache Gussform', lambda: dict(self._fb_state), self._flatbox_profile_apply, lambda: fb.norm({}), pr.FLATBOX_KEEP)
        t.name.configure(text=', '.join(o.name for o in figs)[:80])
        t.help.configure(text='Die Figur wird an der breitesten Stelle geteilt: Vorn bleibt ihre echte Tiefe mit allen Feinheiten, hinten wird sie flach. '
                              'So ein Bild heißt Hochrelief.')
        self.b_mold.set_active(True)
        t.preview_setup(VIEWS, self._flatbox_scene, cols=4, job=self._flatbox_job)
        for key, b in t.pv['btn'].items():
            b._cmd = (lambda k=key: self._flatbox_look(k))
        t.pv['yaw'], t.pv['pitch'] = ANGLES['set']
        self._fb_ver = [o.version for o in figs]
        t.on_rebuild = self._flatbox_build
        self._flatbox_build()
        t.preview_request(60)
        self._flatbox_poll()

    def _flatbox_look(self, key):
        t = self._fb_win
        if t is None:
            return
        if key in ANGLES:
            t.pv['yaw'], t.pv['pitch'] = ANGLES[key]
        t.preview_mode(key)

    def _flatbox_poll(self):
        t = self._fb_win
        if t is None:
            return
        figs = self._fb_figs()
        if not figs:                                             # geloescht oder durch Rueckgaengig verschwunden
            self._flatbox_close()
            return
        ver = [o.version for o in figs]
        if ver != self._fb_ver:
            self._fb_ver = ver
            t.preview_request()
        self.after(400, self._flatbox_poll)

    def _flatbox_close(self):
        t = self._fb_win
        if t is None or self._fb_applying:
            return
        self._fb_win = None
        self._fb_bg = t.preview_thread() or self._fb_bg          # rechnet die Vorschau noch: die naechste Rechnung wartet
        self.b_mold.set_active(False)
        t.win.destroy()

    # ------------------------------------------------------------ rechnen
    def _fb_inputs(self, figs):
        """Was die Rechnung im Hintergrund braucht, im Hauptfaden eingesammelt -> [(Name, Schluessel, Farbe, Dreiecke oder None)]"""
        out = []
        for o in figs:
            key = (o.id, o.version)
            A = None if key in self._fb_mc else np.asarray(sc.world_tri_array(o)[0], dtype=np.float64)
            out.append((o.name, key, o.color if isinstance(o.color, str) else fb.COL_FIG, A))
        return out

    def _fb_calc(self, inputs, st, bed):
        """Im Hilfsfaden: Netze der Figuren (gemerkt) und die Form -> Ergebnis von flatbox.make"""
        figs = []
        for name, key, col, A in inputs:
            if key not in self._fb_mc:
                if len(self._fb_mc) > 24:
                    self._fb_mc.clear()
                try:
                    self._fb_mc[key] = hw.manifold_from_tris(A)
                except hw.HollowError:
                    raise fb.FlatError(i18n.T('„%s“ ist nicht geschlossen. Schließe oder repariere die Figur zuerst.') % name)
            figs.append((name, self._fb_mc[key], key, col))
        return fb.make(figs, st, self._fb_memo, bed)

    def _flatbox_scene(self):
        work, finish = self._flatbox_job()
        return finish(work())

    def _flatbox_job(self):
        """Vorschau im Hintergrund wie bei der negativen Gussform -> (work, finish) fuer _ToolWin.preview_setup"""
        figs = self._fb_figs()
        if not figs:
            raise hw.HollowError('Die Figur der Gussform fehlt.')
        inputs, st, bed, t = self._fb_inputs(figs), dict(self._fb_state), self.plane, self._fb_win
        mode = t.pv['mode'] if t is not None and t.pv is not None else None
        prev = self._fb_bg

        def work():
            if prev is not None and prev.is_alive():
                prev.join()
            if self._fb_win is not t:
                return None
            try:
                r = self._fb_calc(inputs, st, bed)
            except fb.FlatError as ex:
                raise hw.HollowError(str(ex))
            build = self._flatbox_builder(r)
            cache = {}
            try:
                cache[(mode, None)] = p3.items_of(build(mode, None), False)
            except Exception:   # noqa - dann zeichnet die Vorschau sie selbst
                cache = {}
            return r, build, cache

        def finish(res):
            if res is None:
                raise hw.HollowError('Die Figur der Gussform fehlt.')
            r, build, cache = res
            warn = '\n'.join('⚠ ' + n for n in r['notes'])
            if self._fb_win is not None:
                self.after_idle(lambda w=self._fb_win: w.error(warn) if w is self._fb_win else None)
            return dict(build=build, info=self._flatbox_text(r), edges=False, cache=cache)
        return work, finish

    @staticmethod
    def _flatbox_builder(r):
        """-> build(Ansicht, _) = [(Netz, Farbe)] (ohne Tk, auch im Hilfsfaden)"""
        memo = {}

        def build(mode, _side):
            parts = [(m, c) for _k, m, c, _n in r['parts']]
            z = r['d']['floor'] if r['d']['what'] == 'mold' else 0.0
            up = [(m.translate((0.0, 0.0, z)), c) for m, c in r['cast']]
            if mode == 'back':                                   # umgedreht: Rueckseite mit der Tasche
                return [(m.rotate((0.0, 180.0, 0.0)), c) for m, c in (parts[1:] or up)]
            if r['sil'] is None or mode == 'print':
                return parts
            if mode == 'cast':
                return [(m, C_CAST) for m, _c in up]
            if mode == 'sil':
                if 'sil' not in memo:
                    memo['sil'] = r['sil']().rotate((0.0, 180.0, 0.0))        # die offene Seite nach oben
                return [(memo['sil'], C_SIL)]
            own = r['d']['join'] == 'pins'
            if mode == 'xray':
                return [(parts[0][0], parts[0][1], XRAY)] + (up if own else [])
            return [parts[0]] + (up if own else [])
        return build

    @staticmethod
    def _flatbox_text(r):
        s = ['%s: %s' % (a, b) for a, b in r['facts']]
        n = len(s)
        return '\n'.join(s if n <= 9 else s[:4] + ['…'] + s[-4:])

    # ------------------------------------------------------------ Einstellungen
    def flatbox_view(self):
        """Knopf: die Figur so nehmen, wie sie gerade im Entwurf zu sehen ist"""
        cam = self.cam
        R = [float(v) for v in tuple(cam.r) + tuple(cam.u) + tuple(-v for v in cam.f)]
        self._fb_state = fb.norm(dict(self._fb_state, side='view', rot=R, turn=0.0))
        self._flatbox_changed(True)

    def _flatbox_set(self, key, value, rebuild=False):
        self._fb_state = fb.norm(dict(self._fb_state, **{key: value}))
        self._flatbox_changed(rebuild)

    def _flatbox_changed(self, rebuild):
        t = self._fb_win
        if t is None:
            return
        if rebuild:
            y = t.canvas.yview()[0]
            self._flatbox_build()
            t.canvas.yview_moveto(y)
        t.preview_request()

    def _flatbox_profile_apply(self, d):
        self._fb_state = fb.norm(dict(d, **{k: self._fb_state[k] for k in pr.FLATBOX_KEEP}))
        self._flatbox_changed(True)

    def _flatbox_build(self):
        t, st = self._fb_win, self._fb_state
        if t is None:
            return
        t.clear()
        t.w = {}
        self._mech_put(t, FIELDS, st, self._flatbox_set)
        if st['side'] == 'view':
            t.w['btn_flatbox_view'].set_active(True)
        if t.pv is not None:                                     # ohne Wanne gibt es nur die Figuren
            for k in ('top', 'xray', 'print', 'sil', 'cast'):
                b = t.pv['btn'][k]
                if st['what'] == 'mold':
                    b.grid()
                else:
                    b.grid_remove()
            t.pv['btn']['set'].configure(text=i18n.T('In der Wanne' if st['what'] == 'mold' else 'Schräg'))
            if st['what'] != 'mold' and t.pv['mode'] not in ('set', 'back'):
                self._flatbox_look('set')
        t.error('')
        t.fit()

    # ------------------------------------------------------------ machen
    def flatbox_add(self, figs, r, arrays=None):
        """Wanne und Figuren als Netz-Objekte einfuegen (ein Rueckgaengig-Schritt). Beim Bearbeiten ersetzen sie die alten Teile an deren Stelle."""
        old = [x for x in self.objs if self._fb_set and (self._fb_info(x) or {}).get('set') == self._fb_set]
        arrays = arrays or [tri_array(m) for _k, m, _c, _n in r['parts']]
        lo = np.min([a.reshape(-1, 3).min(0) for a in arrays], axis=0)
        first = next((x for x in old if (self._fb_info(x) or {}).get('part') == r['parts'][0][0]), None)
        if first is not None:                                    # das erste Teil bleibt mit seiner Mitte stehen
            a, b = first.aabb()
            q = arrays[0].reshape(-1, 3)
            off = [(a[0] + b[0]) / 2.0 - (q[:, 0].min() + q[:, 0].max()) / 2.0, (a[1] + b[1]) / 2.0 - (q[:, 1].min() + q[:, 1].max()) / 2.0, -lo[2]]
        else:                                                    # rechts neben die Figuren
            box = [o.aabb() for o in figs]
            hi = np.max([a.reshape(-1, 3).max(0) for a in arrays], axis=0)
            off = [max(b[0] for _a, b in box) + 10.0 - lo[0],
                   (min(a[1] for a, _b in box) + max(b[1] for _a, b in box)) / 2.0 - (lo[1] + hi[1]) / 2.0, -lo[2]]
        sid = uuid.uuid4().hex[:12]
        defn, refs = dict(r['d']), [sc.source_ref(o) for o in figs]
        self.push_undo()
        made = []
        for (part, _m, col, name), A in zip(r['parts'], arrays):
            x = sc.mesh_from_array(A + np.asarray(off, dtype=np.float64), col, name if part == 'tray' else i18n.T('%s Hochrelief') % name)
            x.params = dict(getattr(x, 'params', None) or {})
            x.params['flatbox'] = json.dumps(dict(defn=defn, part=part, set=sid, figs=refs), sort_keys=True)
            made.append(x)
        for x in old:
            self.objs.remove(x)
        self.objs.extend(made)
        self._fb_set = sid
        return made

    def _flatbox_apply(self):
        """Knopf „Gussform machen“; ein Rueckgaengig-Schritt -> Liste der Teile oder None"""
        from . import busy
        figs, t = self._fb_figs(), self._fb_win
        if not figs:
            if t is not None:
                t.error('Die Figur der Gussform fehlt.')
            return None
        if busy.active():
            return None
        inputs, st, bed = self._fb_inputs(figs), dict(self._fb_state), self.plane
        prev = (t.preview_thread() if t is not None else None) or self._fb_bg
        self.hint('Flache Gussform entsteht …')
        self.update_idletasks()
        t0 = time.time()
        box = dict(frac=0.05)

        def work():
            if prev is not None and prev.is_alive():
                prev.join()
            r_ = self._fb_calc(inputs, st, bed)
            box['frac'] = 0.8
            return r_, [tri_array(m) for _k, m, _c, _n in r_['parts']]
        self._fb_applying, err, r, arrays = True, None, None, None
        try:
            r, arrays = self._nm_run(work, box, 'Flache Gussform entsteht …')
        except (fb.FlatError, hw.HollowError) as ex:
            err = str(ex)
        except Exception as ex:   # noqa
            err = i18n.T('Die Gussform ließ sich nicht machen (%s).') % (repr(ex)[:120])
        finally:
            self._fb_applying = False
        if r is None:
            self.hint(i18n.T('Flache Gussform') + ': ' + i18n.T(err))
            if t is not None:
                t.error(i18n.T(err))
            return None
        made = self.flatbox_add(figs, r, arrays)
        self._flatbox_close()
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        msg = i18n.T('Flache Gussform: %d Teile liegen druckfertig rechts neben den Figuren') % len(made)
        if r['notes']:
            msg += ' - ' + i18n.T('bitte prüfen: %s') % r['notes'][0]
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return made

