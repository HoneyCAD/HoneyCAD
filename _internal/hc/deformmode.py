# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Deformer-Modus (Mixin fuer die App): Menue "Deformer" in der Werkzeugleiste (neben "Selektives Glaetten").

Ablauf: "Deformer Modus aktivieren" > 1. den Former anklicken (das Objekt, das drueckt) > 2. das Objekt anklicken, das verformt
werden soll. Danach verformt der Former das andere Objekt in Echtzeit, solange der Modus an ist - Former (oder das Objekt) ganz
normal bewegen, drehen, skalieren. Regler: Staerke (wie weit das Feld ueber die Oberflaeche des Formers hinausreicht, mm) und
Schaerfe (hart = genauer Abdruck, weich = sanfter Uebergang). "Deformer Modus deaktivieren" (oder Esc) uebernimmt das Ergebnis:
das verformte Objekt wird ein Netz, der Former bleibt unveraendert. Strg+Z nimmt es zurueck.

Rechenweg: hc/deform.py. Waehrend des Modus wird das verformte Netz direkt aus numpy-Feldern gezeichnet (glrender.raw); das
eigentliche Objekt bleibt unveraendert und wird solange nicht gezeichnet."""
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from . import deform as df
from . import i18n
from . import scene as sc
from . import textfit

T = i18n.T
MAX_TRIS = 260000        # Obergrenze des verformten Netzes ...
MAX_GROW = 150000        # ... ein schon grosses Netz (z. B. frueher verformt) darf aber immer noch um so viele Dreiecke wachsen
KEEP_INSIDE = False      # Punkte im urspruenglichen Koerper halten (aus: duenne Platten sollen hinten ausbeulen duerfen)
RESET_TRIS = 120000      # waechst das Ruhenetz beim Ziehen um so viel ueber das Grundnetz, wird es an der jetzigen Stelle neu aufgebaut
# Detailgrad: Kantenlaenge des verformten Netzes = mittlere Groesse des Formers / Teiler
DETAIL = {'low': 16.0, 'mid': 28.0, 'fine': 46.0}
# Vereinfachen beim Uebernehmen: so weit (mm) darf die urspruengliche Oberflaeche hoechstens vom vereinfachten Netz entfernt sein
SIMPLIFY_TOL = {'low': 0.02, 'mid': 0.01, 'fine': 0.005}
SIMPLIFY_FAIL = 4.0      # liegt die nachgemessene Abweichung ueber dem So-fachen der Grenze, wird das unvereinfachte Netz uebernommen
# Knicke (deform.refine_kinks): wo die Verschiebung entlang einer Kante deutlich von der geraden Linie abweicht (Umriss, Kante
# oder Spitze des Formers, Rand der Delle), wird weiter halbiert - so oft (je Detailgrad), bis zur Kantenlaenge h / 2^n.
KINK_LEVELS = {'low': 1, 'mid': 2, 'fine': 2}
KINK_EPS = 0.05          # "deutlich" = mehr als dieser Anteil der Kantenlaenge h
KINK_SOFT = 1.5          # nur solange die Weichheit k hoechstens das So-fache von h ist: ein weicher Uebergang hat keine Knicke,
#                          die Pruefung kostete dort (grosser Wirkbereich) viel und braechte nichts


def _rgb(col):
    return (int(col[1:3], 16) / 255.0, int(col[3:5], 16) / 255.0, int(col[5:7], 16) / 255.0)


class DeformModeMixin:
    # ------------------------------------------------------------------ Zustand
    def _deform_init(self):
        self.deform = None
        self._df_panel = None
        self._df_sliding = False
        self._df_w = {}
        self.deform_s = float(self.settings.get('deform_strength', 0.0))
        self.deform_sharp = float(self.settings.get('deform_sharp', 85.0))
        self.deform_detail = self.settings.get('deform_detail', 'mid') if self.settings.get('deform_detail') in DETAIL else 'mid'
        self.deform_simplify = bool(self.settings.get('deform_simplify', True))

    def _deform_get(self):
        """(Former, Zielobjekt) des aktiven Modus oder (None, None), wenn eines fehlt (dann endet der Modus)."""
        d = self.deform
        if d is None or d['stage'] != 'active':
            return None, None
        f = next((o for o in self.objs if o.id == d['fid']), None)
        t = next((o for o in self.objs if o.id == d['tid']), None)
        if f is None or t is None:
            self._deform_end()
            self.hint('Deformer beendet (Former oder Objekt fehlt)')
            return None, None
        return f, t

    # ------------------------------------------------------------------ Ein/Aus
    def cmd_deform_toggle(self):
        if self.deform is not None:
            self._deform_finish()
            return
        if self.gpu is None:
            self.hint('Der Deformer braucht den GPU-Renderer (OpenGL)')
            return
        if len([o for o in self.objs if not o.hidden]) < 2:
            self.hint('Deformer: es werden zwei Objekte gebraucht - ein Former und ein Objekt, das verformt wird')
            return
        for name, off in (('selr', '_selr_exit'), ('align', '_align_exit'), ('bend', '_bend_off')):
            if getattr(self, name, None):
                getattr(self, off)()
        if self.mirror is not None:
            self._mirror_off()
        self.tbend = self.tfit = None
        self.deform = dict(stage='former', fid=None, tid=None, rest=None, tver=None, field=None, fkey=None, key=None, out=None,
                           moved=0.0, ms=0.0, tris=0, nb={})
        self.sel = []
        self._selection_changed()
        self._deform_ui()
        self.hint('Deformer: 1. den FORMER anklicken (das Objekt, das seine Form eindrückt). Esc = abbrechen')
        self.request_redraw()

    def _deform_end(self):
        """Modus verlassen, ohne etwas zu uebernehmen."""
        self.deform = None
        if self.gpu is not None:
            self.gpu.raw = []
        self._deform_ui()
        self.request_redraw()

    def _deform_finish(self):
        """Modus beenden und das verformte Objekt uebernehmen (als Netz). Ohne Verformung bleibt alles, wie es war."""
        d = self.deform
        if d is None:
            return
        f, t = self._deform_get() if d['stage'] == 'active' else (None, None)
        if self.deform is None:
            return
        if f is None or d['out'] is None or d['moved'] < 1e-4:
            self._deform_end()
            self.hint('Deformer Modus aus (nichts verformt)')
            return
        self._deform_update(final=True)
        d = self.deform
        V, F, C, pal = d['out']
        simp = self._deform_simplified(V, F, C) if self.deform_simplify else None
        if simp is not None:
            V, F, C = simp[:3]
        self.push_undo()
        o = sc.mesh_from_array(V[F], t.color, t.name)
        if len(pal) > 1:                                 # mehrfarbige Objekte (Gruppen) behalten ihre Farben je Flaeche
            from . import npmesh as _npm
            cl = [pal[c] for c in C.tolist()]
            if _npm.is_lazy(o.base):
                o.base = _npm.LazyBase(_npm.tri_array(o.base), cl)
            else:
                o.base = [(verts, c) for (verts, _n), c in zip(o.base, cl)]
        o.hole, o.locked = t.hole, t.locked
        self.objs = [o if q is t else q for q in self.objs]
        self.sel = [o]
        n = len(F)
        self._deform_end()
        self._selection_changed()
        if simp is not None:
            self.hint('Deformer: Verformung übernommen und vereinfacht (%d statt %d Dreiecke, Abweichung höchstens %s mm). Strg+Z = rückgängig'
                      % (n, simp[3]['tris0'], ('%.3f' % simp[3]['dev']).replace('.', ',')))
        else:
            self.hint('Deformer: Verformung übernommen (%d Dreiecke). Strg+Z = rückgängig' % n)

    def _deform_simplified(self, V, F, C):
        """Verformtes Netz vereinfachen (siehe deform.simplify) und nachmessen. -> (V, F, C, info) oder None, wenn nichts gewonnen
        ist, das Rust-Modul fehlt oder die Nachmessung zu viel Abweichung zeigt (dann bleibt das Netz, wie es ist)."""
        tol = SIMPLIFY_TOL[self.deform_detail]
        try:
            res = df.simplify(V, F, C, tol)
            if res is None or res[3]['tris'] > 0.9 * len(F):
                return None
            dev = df.deviation(V, F, res[0], res[1], keep=res[3]['keep'])
        except Exception:   # noqa
            return None
        if dev is None or max(dev) > SIMPLIFY_FAIL * tol:
            return None
        res[3]['dev'] = max(dev)
        self.deform_last_simplify = res[3]
        return res

    # ------------------------------------------------------------------ Auswahl der beiden Objekte
    def _deform_press(self, e):
        """True, wenn der Klick vom Deformer verbraucht wurde (Auswahl von Former bzw. Objekt)."""
        d = self.deform
        if d is None or d['stage'] == 'active':
            return False
        o = self._pick_obj(e.x, e.y)
        if o is None:
            self.nein('Deformer: bitte ein Objekt anklicken (Esc = abbrechen)')
            return True
        if d['stage'] == 'former':
            d['fid'] = o.id
            d['stage'] = 'target'
            self.sel = [o]
            self._selection_changed()
            self.hint('Deformer: 2. das Objekt anklicken, das verformt werden soll')
            return True
        if o.id == d['fid']:
            self.nein('Das ist der Former - bitte ein ANDERES Objekt anklicken, das verformt werden soll')
            return True
        if o.locked:
            self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)')
            return True
        d['tid'] = o.id
        d['stage'] = 'active'
        f = next(q for q in self.objs if q.id == d['fid'])
        self.sel = [f]
        self._selection_changed()
        self._deform_ui()
        self.hint('Deformer AKTIV: den Former bewegen/drehen - er drückt seine Form in das Objekt. Regler im Menü "Deformer". '
                  'Esc oder "Deformer Modus deaktivieren" = übernehmen')
        self.request_redraw()
        return True

    # ------------------------------------------------------------------ Rechnen (bei jedem Neuzeichnen)
    def _deform_params(self, f, final=False):
        size = float(min(f.size))
        k = df.softness(self.deform_sharp, size)
        S = max(0.0, float(self.deform_s))
        mean = float(sum(f.size)) / 3.0
        h = max(0.3, min(4.0, mean / DETAIL[self.deform_detail]))       # Kantenlaenge des verformten Netzes am Former (Detailgrad)
        from .ui import DRAG_MODES
        # schnelle Stufe: Ziehen in der Ansicht, Regler im Deformer-Menue oder im Eigenschaften-Feld gehalten
        fast = bool(self._interacting or (self.drag and self.drag.get('mode') in DRAG_MODES) or getattr(self, '_df_sliding', False)
                    or getattr(self, '_slide_drag', None) is not None)
        if fast and not final:
            h = max(h * 2.0, min(6.0, mean / 9.0))                      # beim Bewegen: Low-Poly (fluessig); beim Absetzen volle Details
        else:
            fast = False
        return S, k, h, fast, df.round_length(self.deform_sharp, size)

    def _deform_update(self, final=False):
        """Verformtes Netz fuer den aktuellen Stand berechnen und dem Renderer uebergeben. -> Zielobjekt (wird nicht gezeichnet)."""
        d = self.deform
        f, t = self._deform_get()
        if f is None:
            return None
        t0 = time.perf_counter()
        if d['rest'] is None or d['tver'] != t.version:               # Ruhenetz des Objekts (bei Aenderung des Objekts neu)
            A = textfit.world_tris(t)
            pal, cidx = [t.color], None
            base = t.base_polys()
            from . import npmesh as _npm
            tcol = _npm.tri_colors(base) if base and len(base) < 400000 else None
            if tcol is not None:
                names = {}
                cl = [names.setdefault(c or t.color, len(names)) for c in tcol]
                if len(cl) == len(A):
                    pal = [None] * len(names)
                    for c, i in names.items():
                        pal[i] = c
                    cidx = np.asarray(cl, dtype=np.int64)
            V, F, ok = df.weld(A)
            C = cidx[ok] if cidx is not None else np.zeros(len(F), dtype=np.int64)
            CN = df.corner_normals(V, F)                         # Ecknormalen: neue Punkte beim Verfeinern auf der runden Flaeche
            # einmalige Grundunterteilung wie Blenders Subdivision Surface: gekruemmte Bereiche des ganzen Objekts auf ca. 1/20 seiner
            # Groesse, ebene Flaechen bleiben grob - sonst entstehen am Rand der feinen Zone Stufen (fein = rund, grob = Facette)
            hg = max(0.4, float(sum(t.size)) / 3.0 / 20.0)
            nfix = len(V)
            V, F, C, CN, _c = df.refine(V, F, C, V.min(0) - 1, V.max(0) + 1, hg, MAX_TRIS // 2, CN=CN, curved_deg=4.0)
            V, F, C, CN = df.improve(V, F, C, CN, n_fixed=nfix)          # gleichmaessige Dreiecke (keine Splitter)
            d['rest'] = {'base': (V, F, C, CN), 'pal': pal, 'nfix': nfix, 'solid': np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)}      # je Feinheit ein eigenes, nach Bedarf verfeinertes Ruhenetz
            d['nb'] = {}
            d['tver'] = t.version
            d['key'] = None
        fkey = (f.id, id(f.base_polys()), tuple(f.size), tuple(f.flip))
        S, k, h, fast, rlen = self._deform_params(f, final)
        if d['field'] is None or d['fkey'] != fkey:                    # Feld des Formers (bei Form-/Groessenaenderung neu)
            R = np.asarray(f.rot_mat(), dtype=np.float64)
            L = (textfit.world_tris(f) - np.asarray(f.pos, dtype=np.float64)) @ R
            d['field'] = df.Field(L, spacing=max(0.25, min(1.0, float(sum(f.size)) / 3.0 / 46.0 * 0.6)))
            d['fkey'] = fkey
            d['key'] = None
        key = (tuple(f.pos), tuple(f.rot), S, k, h, rlen, bool(self.gpu.smooth))
        if d['key'] == key and d['out'] is not None and not final:
            return t
        lvl = round(h, 4)                                              # je Kantenlaenge ein eigenes Ruhenetz (Low-Poly / Detailgrad)
        pal = d['rest']['pal']
        cached = d['rest'].get(lvl)
        # Grenzen bezogen auf das Grundnetz: ein Netz, das schon mit 200 000 Dreiecken ankommt (frueher verformt), wurde sonst bei
        # JEDEM Bild verworfen und neu aufgebaut (Verfeinern, Nachbarschaft, Normalen) und stiess sofort an die Obergrenze
        base_n = len(d['rest']['base'][1])
        cap = max(MAX_TRIS, base_n + MAX_GROW)
        if cached is not None and (final or len(cached[1]) - base_n >= RESET_TRIS):
            # Das Ruhenetz wird ueberall verfeinert, wo der Former beim Ziehen war - gebraucht wird das nur an seiner jetzigen
            # Stelle. Beim Uebernehmen (und wenn es beim Ziehen zu gross wird) deshalb neu vom Grundnetz aus verfeinern: sonst
            # traegt das Objekt Hunderttausende unnoetige Dreiecke (Runden/Gruppieren scheitern), und an der Obergrenze
            # MAX_TRIS wuerde gar nicht mehr verfeinert (neue Dellen kantig).
            d['rest'].pop(lvl, None)
            d['nb'].pop(lvl, None)
            cached = None
        V, F, C, CN = cached or d['rest']['base']
        reach = df.reach_of(S, k)
        mn, mx = f.aabb()
        mn, mx = np.asarray(mn), np.asarray(mx)
        # Schubrichtung: von der letzten Stelle, an der der Former das Objekt noch nicht beruehrte, zur jetzigen. Ohne sie (der
        # Former stand schon beim Einschalten am oder im Objekt) weichen die Punkte zur NAECHSTEN Seite des Formers aus - ein
        # tiefer Abdruck wird dann rundlich statt formtreu. (Versuch 0.101.0: ersatzweise die Bewegung seit dem Einschalten
        # nehmen - ergab an schon verformten Stellen bei schraeger Bewegung duenne Zacken, deshalb nicht.)
        push = None
        if d.get('free') is not None:
            pv = np.asarray(f.pos, dtype=np.float64) - np.asarray(d['free'], dtype=np.float64)
            ln = float(np.linalg.norm(pv))
            if ln > 1e-6:
                push = pv / ln
        if len(F) < cap:
            # adaptiv nach dem echten Abstand zum Former (nicht nach seiner Box): nah am Former fein (h), im Wirkbereich groeber,
            # ausserhalb gar nicht - so entstehen nur dort Dreiecke, wo sich die Form aendert
            inner = S + 2.0 * k + 3.0 * h
            h2 = max(h, min(k * 0.9, 5.0 * h))
            fld, fpos, fR = d['field'], np.asarray(f.pos, dtype=np.float64), np.asarray(f.rot_mat(), dtype=np.float64)

            vd = {'d': np.zeros(0)}
            far = reach + h2
            # Beim Ziehen mit Vorlauf verfeinern: sobald irgendwo nachverfeinert werden muss, gleich einen Streifen (lead) weiter -
            # sonst aendert sich das Netz bei JEDEM Bild ein wenig, und Nachbarschaft/Normalen des ganzen Netzes werden neu gebaut
            lead = [0.0, max(2.0 * h, 3.0) if fast else 0.0]

            def target(ia, ib, Vc, Lw):
                # Abstand je Punkt nur einmal abfragen (neue Punkte kommen hinten dazu); Abstand der KANTE ~ kleinerer
                # Endpunkt-Abstand minus halbe Laenge: lange Kanten, die in den Wirkbereich reichen, werden auch geteilt
                dv = vd['d']
                if len(dv) < len(Vc):
                    nd = np.full(len(Vc), np.nan)
                    nd[:len(dv)] = dv
                    dv = vd['d'] = nd
                need = np.unique(np.concatenate([ia, ib]))
                need = need[np.isnan(dv[need])]
                if len(need):
                    dv[need] = fld.distance_approx((Vc[need] - fpos) @ fR, far + lead[1] + 0.5 * float(Lw.max()))
                dd = np.maximum(np.minimum(dv[ia], dv[ib]) - 0.5 * Lw, 0.0)
                tl = np.where(dd <= inner + lead[0], h, np.where(dd <= far + lead[0], h2, np.inf))
                if lead[1] > lead[0] and (Lw > tl).any():
                    lead[0] = lead[1]                    # es wird ohnehin geteilt: ab jetzt (auch die weiteren Durchgaenge) mit Vorlauf
                    tl = np.where(dd <= inner + lead[0], h, np.where(dd <= far + lead[0], h2, np.inf))
                return tl
            nv0 = len(V)
            V, F, C, CN, ch = df.refine(V, F, C, mn - reach - h2 - lead[1], mx + reach + h2 + lead[1], h, cap, CN=CN, target=target)
            # (nur mit dem Rust-Modul: in reinem Python dauerte die Pruefung zu lange)
            lev = 0 if (fast or k > KINK_SOFT * h or df._rs() is None) else int(KINK_LEVELS.get(self.deform_detail, 0))
            if lev and len(F) < cap:
                # Knicke: mit der wirklichen Verschiebung pruefen (ohne Glaetten); als Flaechennormale gilt "dem Schub entgegen"
                frot = f.rot_mat()

                def raw_disp(Pts):
                    Pts = np.ascontiguousarray(Pts, dtype=np.float64)
                    Nn = None if push is None else np.ascontiguousarray(np.broadcast_to(-push, Pts.shape))
                    Wd, _m = df.displace(Pts, fld, f.pos, frot, S, k, None, 0.0, h, N=Nn, push=push)
                    return Wd - Pts
                zone = fld.distance_approx((V - fpos) @ fR, inner + h) <= inner
                V, F, C, CN, chk = df.refine_kinks(V, F, C, CN, raw_disp, zone, h / float(2 ** lev), KINK_EPS * h, cap, rounds=2 * lev)
                ch = ch or chk
            if ch and not fast:
                # Splitter beseitigen, nur um die neuen Punkte (beim Ziehen ausgelassen)
                V, F, C, CN = df.improve(V, F, C, CN, n_fixed=nv0, active=(F >= nv0).any(1))
            if ch:
                d['rest'][lvl] = (V, F, C, CN)
                d['nb'].pop(lvl, None)
                d.get('vn', {}).pop(lvl, None)
        Wn = d['nb'].get(lvl)
        if Wn is None or Wn.shape[0] != len(V):
            Wn = d['nb'][lvl] = df.neighbors(len(V), F, V)        # Kotangens-Gewichte (unabhaengig von der Dreiecksanordnung)
        Nv = d['vn'].get(lvl) if 'vn' in d else None
        if Nv is None or len(Nv) != len(V):
            Nv = d.setdefault('vn', {})
            Nv[lvl] = df.vertex_normals(V, F)
            Nv = Nv[lvl]
        dinf = {}
        W, moved = df.displace(V, d['field'], f.pos, f.rot_mat(), S, k, Wn, rlen, h, knn=3 if fast else None, N=Nv, push=push, info=dinf)   # beim Ziehen 3 Nachbarn
        if moved < 1e-4 or dinf.get('dmin', -1.0) >= S + 1e-6:
            # "frei": kein Punkt des Objekts ist naeher als die Staerke - der weiche Auslauf darf schon wirken. (Frueher galt nur
            # "verschiebt gar nichts"; bei geringer Schaerfe reicht der Auslauf aber weit, und es gab nie eine Schubrichtung.)
            d['free'] = tuple(f.pos)
        elif d.get('free') is None and not d.get('touch_hint'):
            d['touch_hint'] = True                        # einmal je Sitzung: so wird der Abdruck formtreu
            self.hint('Deformer: Der Former berührt das Objekt schon. Für einen formtreuen Abdruck den Former erst abheben und dann hineindrücken')
        elif KEEP_INSIDE and not fast and d['rest'].get('solid') is not None:
            W, _nk = df.keep_inside(V, W, d['rest']['solid'], N=Nv)           # nichts verlaesst den urspruenglichen Koerper
        d['out'] = (W, F, C, pal)
        d['moved'] = moved
        d['key'] = key
        d['tris'] = len(F)
        cols = np.asarray([_rgb(c) for c in pal], dtype='f4')
        from .glrender import SMOOTH_DEG
        Ns = df.shade_normals(V, W, F, CN, SMOOTH_DEG, exact=not fast) if self.gpu.smooth else None     # glatte Schattierung, nur um bewegte Punkte neu berechnet
        rm = dict(name='deform', key=(id(d), key, len(F)), C=cols[C] if len(pal) > 1 else cols[0], sel=any(q is t for q in self.sel))
        R = df._rs()
        if R is not None:
            # fertig gepackt (Ort, Normale, Farbe je Ecke als float32) - der Renderer laedt es nur noch hoch
            rm['data'] = R.pack_tris(np.ascontiguousarray(W, dtype=np.float64), np.ascontiguousarray(F, dtype=np.int64), cols,
                                     np.ascontiguousarray(C, dtype=np.int64) if len(pal) > 1 else None,
                                     None if Ns is None else np.ascontiguousarray(Ns, dtype=np.float64).reshape(-1, 9))
        else:
            rm['P'], rm['N'] = W[F], Ns
        self.gpu.raw = [rm]
        d['ms'] = (time.perf_counter() - t0) * 1000.0
        return t

    def _deform_vis(self, vis):
        """Aus der Zeichenliste das Zielobjekt herausnehmen (es wird als verformtes Roh-Netz gezeichnet)."""
        d = self.deform
        if d is None or d['stage'] != 'active' or self.gpu is None:
            if self.gpu is not None and self.gpu.raw:
                self.gpu.raw = []
            return vis
        try:
            t = self._deform_update()
        except Exception as ex:   # noqa
            self._deform_end()
            self.hint('Deformer beendet: %s' % ex)
            return vis
        if t is None:
            return vis
        return [o for o in vis if o is not t]

    def _draw_deform(self):
        """Hinweiszeile oben links im Bild."""
        d = self.deform
        if d is None:
            return
        c = self.canvas
        if d['stage'] == 'former':
            txt = T('Deformer: 1. den Former anklicken (das Objekt, das drückt)')
        elif d['stage'] == 'target':
            txt = T('Deformer: 2. das Objekt anklicken, das verformt werden soll')
        else:
            txt = T('Deformer aktiv - Former bewegen. Esc = übernehmen') + '   (%d Dreiecke, %.0f ms)' % (d['tris'], d['ms'])
        t0 = c.create_text(15, 15, anchor='nw', fill='#ffffff', font=('Segoe UI', 10, 'bold'), text=txt)
        t1 = c.create_text(14, 14, anchor='nw', fill='#a85d00', font=('Segoe UI', 10, 'bold'), text=txt)
        from .ruler import aero_hint_box
        aero_hint_box(c, t0, t1)                                 # Aero: Glaskasten dahinter (auf dem Himmel sonst kaum lesbar)

    # ------------------------------------------------------------------ Menue mit Reglern
    def _deform_ui(self):
        on = self.deform is not None
        b = getattr(self, 'b_deform', None)
        if b is not None:
            b.set_active(on)
        w = self._df_w
        if w.get('toggle') is not None:
            try:
                w['toggle'].configure(text=T('Deformer Modus deaktivieren') if on else T('Deformer Modus aktivieren'))
            except Exception:   # noqa
                pass

    def _deform_panel_toggle(self):
        if self._df_panel is not None:
            self._deform_panel_close()
            return
        from . import ui as _u
        P, F, M, P2 = _u.PANEL, _u.FG, _u.MUTED, _u.PANEL2
        win = tk.Toplevel(self)
        win.overrideredirect(True)
        from .hollowmode import _aero_mapped
        win.bind('<Map>', _aero_mapped, add='+')                 # Aero (0.140.0): gestreckter Knopf bekam sonst die flache Groesse
        try:
            win.transient(self)                          # bleibt ueber dem Hauptfenster, auch wenn dort geklickt wird
        except Exception:   # noqa
            pass
        win.configure(bg=_u.LINE)
        fr = tk.Frame(win, bg=P, padx=10, pady=8)
        fr.pack(padx=1, pady=1)
        self._df_panel = win
        w = self._df_w = {}
        w['toggle'] = _u.Btn(fr, '', self.cmd_deform_toggle,
                             'Deformer: erst den Former anklicken, dann das Objekt, das verformt werden soll', self, bg=P2)
        w['toggle'].pack(fill='x', pady=(0, 8))

        def slider(label, key, lo, hi, val, fmt_, cmd):
            row = tk.Frame(fr, bg=P)
            row.pack(fill='x')
            tk.Label(row, text=label, bg=P, fg=F, font=_u.FONT, anchor='w').pack(side='left')
            w[key + '_val'] = tk.Label(row, text=fmt_ % val, bg=P, fg=M, font=_u.FONT_B, width=8, anchor='e')
            w[key + '_val'].pack(side='right')
            sc_ = ttk.Scale(fr, from_=lo, to=hi, orient='horizontal', length=_u.px(self, 230), command=cmd)
            sc_.set(val)
            sc_.pack(fill='x', pady=(0, 8))
            # solange der Regler gehalten wird: schnelle Stufe wie beim Bewegen des Formers, beim Loslassen volle Details
            sc_.bind('<ButtonPress-1>', lambda _e: self._deform_slide(True), add='+')
            sc_.bind('<ButtonRelease-1>', lambda _e: self._deform_slide(False), add='+')
            w[key] = sc_
        slider(T('Stärke (Abstand in mm)'), 's', 0.0, 20.0, self.deform_s, '%.1f mm', lambda v: self._deform_set('s', v))
        slider(T('Schärfe'), 'sharp', 0.0, 100.0, self.deform_sharp, '%.0f %%', lambda v: self._deform_set('sharp', v))
        tk.Label(fr, text=T('Detailgrad'), bg=P, fg=F, font=_u.FONT, anchor='w').pack(fill='x')
        drow = tk.Frame(fr, bg=P)
        drow.pack(fill='x', pady=(2, 8))
        w['detail_var'] = tk.StringVar(value=self.deform_detail)
        for val, lab in (('low', 'Gering'), ('mid', 'Mittel'), ('fine', 'Fein')):
            tk.Radiobutton(drow, text=T(lab), value=val, variable=w['detail_var'], command=self._deform_set_detail, bg=P, fg=F,
                           selectcolor=P2, activebackground=P, activeforeground=F, font=_u.FONT).pack(side='left', padx=(0, 10))
        w['simp_var'] = tk.BooleanVar(value=bool(self.deform_simplify))
        tk.Checkbutton(fr, text=T('Netz beim Übernehmen vereinfachen'), variable=w['simp_var'], command=self._deform_set_simplify, bg=P, fg=F,
                       selectcolor=P2, activebackground=P, activeforeground=F, font=_u.FONT, anchor='w').pack(fill='x')
        tk.Label(fr, text=T('Flache Stellen bekommen wieder große Dreiecke,\nder Abdruck bleibt, wie er ist.'),
                 bg=P, fg=M, font=_u.FONT, justify='left', anchor='w').pack(fill='x', pady=(0, 8))
        tk.Label(fr, text=T('Stärke 0 = genauer Abdruck des Formers.\nSchärfe: hoch = harte Kante, niedrig = weicher Übergang.'),
                 bg=P, fg=M, font=_u.FONT, justify='left', anchor='w').pack(fill='x')
        self._deform_ui()
        self._deform_panel_place()
        for ms in (30, 150):                             # nach dem Einblenden noch einmal: manche Fenstermanager setzen die Lage zurueck
            self.after(ms, self._deform_panel_place)

    def _deform_slide(self, on):
        """Regler im Menue gehalten / losgelassen (siehe _deform_params)."""
        self._df_sliding = bool(on)
        if not on and self.deform is not None:
            self.request_redraw()

    def _deform_panel_place(self):
        win = self._df_panel
        if win is None:
            return
        try:
            b = self.b_deform
            win.update_idletasks()
            x = b.winfo_rootx()
            x = max(0, min(x, self.winfo_rootx() + self.winfo_width() - win.winfo_reqwidth() - 4))
            win.geometry('+%d+%d' % (x, b.winfo_rooty() + b.winfo_height() + 1))
            win.lift()
        except Exception:   # noqa
            pass

    def _deform_panel_close(self):
        win, self._df_panel = self._df_panel, None
        self._df_w = {}
        self._df_sliding = False
        if win is not None:
            try:
                win.destroy()
            except Exception:   # noqa
                pass

    def _deform_set_detail(self):
        from .ui import save_settings
        v = self._df_w['detail_var'].get()
        if v in DETAIL and v != self.deform_detail:
            self.deform_detail = v
            self.settings['deform_detail'] = v
            save_settings(self.settings)
            self.hint('Deformer Detailgrad: %s' % {'low': 'Gering', 'mid': 'Mittel', 'fine': 'Fein'}[v])
            if self.deform is not None:
                self.request_redraw()

    def _deform_set_simplify(self):
        from .ui import save_settings
        v = bool(self._df_w['simp_var'].get())
        if v != self.deform_simplify:
            self.deform_simplify = v
            self.settings['deform_simplify'] = v
            save_settings(self.settings)
            self.hint('Deformer: Netz wird beim Übernehmen vereinfacht' if v else 'Deformer: Netz wird beim Übernehmen nicht vereinfacht')

    def _deform_set(self, which, v):
        from .ui import save_settings
        v = float(v)
        if which == 's':
            v = round(max(0.0, min(20.0, v)) * 10.0) / 10.0
            if abs(v - self.deform_s) < 1e-9:
                return
            self.deform_s = v
            self.settings['deform_strength'] = v
            lab = self._df_w.get('s_val')
            if lab is not None:
                lab.configure(text='%.1f mm' % v)
        else:
            v = float(round(max(0.0, min(100.0, v))))
            if abs(v - self.deform_sharp) < 1e-9:
                return
            self.deform_sharp = v
            self.settings['deform_sharp'] = v
            lab = self._df_w.get('sharp_val')
            if lab is not None:
                lab.configure(text='%.0f %%' % v)
        save_settings(self.settings)
        if self.deform is not None:
            self.request_redraw()
