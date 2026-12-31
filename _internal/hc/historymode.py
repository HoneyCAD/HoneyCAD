# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Verlauf: zurueckschauen, ohne etwas zu aendern (Vorbild: layerling "Verlauf", eigener Code).

Jeder Stand des Entwurfs wird mit Uhrzeit gemerkt (bei jeder Aenderung, zusammen mit dem Rueckgaengig-Schritt). Das Fenster
"Verlauf" zeigt einen Regler ueber alle Staende; der gewaehlte Stand wird in der 3D-Ansicht gezeigt, der Entwurf selbst bleibt
unveraendert, bis man etwas zurueckholt:
    In den Entwurf holen      Kopie der (ausgewaehlten) Objekte dieses Standes in den heutigen Entwurf
    Diesen Stand exportieren  STL-Export dieses Standes
    Neues Projekt aus diesem Stand
    Verlauf loeschen          alle frueheren Staende entfernen (der Entwurf bleibt, wie er ist)
Dazu Abspielen vorwaerts/rueckwaerts (Tempo waehlbar), "Letzter Schritt / Naechster Schritt" als Text und eine Liste aller
Schritte. Die Beschreibung eines Schritts ergibt sich aus dem Vergleich zweier Staende (describe)."""
import json
import math
import os
import sys
import time
import tkinter as tk

from . import i18n as _i18n


def _state_col(now):
    """Farbe der Zeile „der aktuelle Stand“ (now) bzw. „n Schritte vor dem aktuellen Stand“; im Design Frutiger Aero (0.140.0)
    dunkler - auf dem hellen Blau waren Gruen und Orange kaum lesbar (Kontrast 2,3:1)."""
    from . import aero
    if aero.ACTIVE:
        return '#237a43' if now else '#9a5b00'
    return '#3fb86b' if now else '#d98a1f'
from tkinter import messagebox, ttk

HIST_MAX = 1500
HIST_SLACK = 300        # so viele Staende darf die Verlaufsdatei ueber HIST_MAX hinauswachsen, bevor sie aufgeraeumt wird
HIST_SETTLE_MS = 220    # so lange muss der Regler ruhen, bis der genaue Stand gebaut wird (vorher Vorschau)
TEMPO = (('Langsam', 900), ('Normal', 450), ('Schnell', 150))


def _fmt(v):
    s = ('%.2f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def _sig(objs):
    return tuple((o.id, o.version) for o in objs)


def _same_light(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class _Entry(dict):
    """Stand aus der Verlaufsdatei: seine Objekte entstehen erst, wenn jemand sie ansieht (e['objs'])."""

    def __missing__(self, key):
        if key != 'objs':
            raise KeyError(key)
        try:
            objs = self['make']()
        except Exception:   # noqa - Datei fehlt oder ist beschaedigt: dieser Stand ist dann leer
            objs = []
        dict.__setitem__(self, 'objs', objs)
        return objs


def _one(names, one, many):
    return (one % names[0]) if len(names) == 1 else (many % len(names))


def describe(prev, cur):
    """Was hat sich von Stand `prev` zu Stand `cur` geaendert? (Listen von Objekten) -> kurzer Text."""
    from . import scene as sc
    a = {o.id: o for o in prev}
    b = {o.id: o for o in cur}
    added = [b[i] for i in b if i not in a]
    removed = [a[i] for i in a if i not in b]
    if added and removed:
        if len(added) == 1 and added[0].kind == 'group' and len(removed) >= 2:
            return '%d Objekte gruppiert' % len(removed)
        if len(removed) == 1 and removed[0].kind == 'group' and len(added) >= 2:
            return 'Gruppe getrennt (%d Teile)' % len(added)
        if len(added) == 1 and len(removed) >= 2:
            return '%d Objekte zusammengefügt' % len(removed)
        if len(added) == 1 and len(removed) == 1:
            return '%s umgewandelt' % removed[0].name
        return '%d Objekte ersetzt' % len(removed)
    if added:
        return _one([o.name for o in added], '%s hinzugefügt', '%d Objekte hinzugefügt')
    if removed:
        return _one([o.name for o in removed], '%s gelöscht', '%d Objekte gelöscht')
    changes = []
    for i, o in b.items():
        p = a[i]
        what = None
        dpos = math.sqrt(sum((o.pos[k] - p.pos[k]) ** 2 for k in range(3)))
        dsize = max(abs(o.size[k] - p.size[k]) for k in range(3))
        drot = max(abs(o.rot[k] - p.rot[k]) for k in range(3))
        pa, pb = p.params, o.params
        if o.kind == 'mesh' and p.kind != 'mesh' and o.base is not p.base:
            what = 'fest eingerechnet (Netz)'                  # z. B. Wandloecher (api.set_mesh): Merkmale stecken jetzt im Netz
        elif pa.get('surf') != pb.get('surf'):
            from . import surface
            s = surface.get(pb)
            what = ('Oberfläche %s' % surface.PATTERNS[s['pattern']][0]) if s else 'Oberfläche entfernt'
        elif pa.get('offs') != pb.get('offs') or pa.get('tolg') != pb.get('tolg'):
            from . import offset
            v_ = offset.total(o)                              # Toleranz (hc.offset): gesamte Aenderung jedes Masses (X, Y, Z)
            t_ = max(v_, key=abs)
            what = ('Toleranz %s mm' % (('+' if t_ > 0 else '−') + _fmt(abs(t_)))) if t_ else 'Toleranz entfernt'
            if t_ and max(v_) - min(v_) > 1e-9:               # je Achse verschieden (Block X/Y/Z)
                what = 'Toleranz %s mm' % ' / '.join(('+' if q > 0 else '−' if q < 0 else '') + _fmt(abs(q)) for q in v_)
        elif sc.round_state(p) != sc.round_state(o):
            rs = sc.round_state(o)
            what = ((('Kanten gefast (%s mm)' if int(rs[1]) <= 0 else 'Kanten abgerundet (%s mm)') % _fmt(rs[0])) if rs
                    else 'Rundung entfernt')
        elif pa.get('ftwist') != pb.get('ftwist'):
            what = 'verdreht (%s°)' % _fmt(pb.get('ftwist') or 0.0)
        elif pa.get('taper') != pb.get('taper'):
            what = 'verjüngt' if pb.get('taper') else 'Verjüngung entfernt'
        elif pa.get('shear') != pb.get('shear'):
            what = 'geneigt' if pb.get('shear') else 'Neigung entfernt'
        elif pa.get('slope') != pb.get('slope') or pa.get('sdrop') != pb.get('sdrop'):
            what = 'Gefälle geändert' if (pb.get('slope') or pb.get('sdrop')) else 'Gefälle entfernt'
        elif pa.get('narrow') != pb.get('narrow'):
            what = 'Zulaufen geändert' if pb.get('narrow') else 'Zulaufen entfernt'
        elif pa.get('bends') != pb.get('bends'):
            what = 'gebogen' if pb.get('bends') else 'Biegung entfernt'
        elif pa.get('twists') != pb.get('twists'):
            what = 'verdreht' if pb.get('twists') else 'Verdrehung entfernt'
        elif dsize > 1e-6 and o.kind == p.kind:
            what = 'Größe geändert (%s × %s × %s mm)' % tuple(_fmt(v) for v in o.size)
        elif drot > 1e-6:
            what = 'gedreht (%s°)' % _fmt(max((o.rot[k] - p.rot[k] for k in range(3)), key=abs))
        elif dpos > 1e-6:
            what = 'verschoben (%s mm)' % _fmt(dpos)
        elif o.color != p.color or o.recolor != p.recolor:
            what = 'Farbe geändert'
        elif o.hole != p.hole:
            what = 'als Loch' if o.hole else 'als Volumenkörper'
        elif o.name != p.name:
            what = 'umbenannt'
        elif o.hidden != p.hidden:
            what = 'ausgeblendet' if o.hidden else 'eingeblendet'
        elif o.locked != p.locked:
            what = 'gesperrt' if o.locked else 'entsperrt'
        elif {k: v for k, v in pa.items()} != {k: v for k, v in pb.items()}:
            what = 'Form geändert'
        elif o.kind != p.kind or o.base is not p.base or o.version != p.version:
            what = 'bearbeitet'
        if what:
            changes.append((o.name, what))
    if not changes:
        return 'keine Änderung'
    if len(changes) == 1:
        return '%s %s' % changes[0]
    kinds = {w.split(' (')[0] for _n, w in changes}
    if len(kinds) == 1:
        return '%d Objekte %s' % (len(changes), kinds.pop())
    return '%d Objekte geändert' % len(changes)


class HistoryMixin:
    """Verlauf des Entwurfs (siehe Modul)."""

    def _hist_init(self):
        self.hist = []                 # [dict(objs=[Kopien], at=Zeit, sig=Kennung)]
        self._hist_win = None
        self._hist_live = None
        self._hist_i = 0
        self._hist_play = None
        self._hist_desc = {}
        self._hist_store = None        # Verlaufsdatei des offenen Projekts (histstore.Store)
        self._hist_loaded = None       # Pfad der Datei, deren Inhalt im Speicher steht
        self._hist_split = {}          # (Kennung, Fassung) -> (leichte Felder, Pruefsumme der Form)
        self._hist_rewrite = False
        self._hist_made = {}           # (Kennung, Fassung) -> gebautes Objekt (Staende aus der Datei, seit 0.112.5 auch der Entwurf)
        self._hist_protos = {}         # Pruefsumme der Form -> Objekt mit dieser Form (Vorlage)
        self._hist_byid = {}           # Kennung -> zuletzt gebaute Fassung (Vorschau beim Ziehen)
        self._hist_meta = {}           # Pruefsumme -> (Art, Einstellungen) fuer die Beschreibung der Schritte
        self._hist_settle_job = None

    # ---------------------------------------------------------------- Verlauf mitspeichern (seit 0.98.0, hc.histstore)
    def hist_save_on(self):
        """Option "Verlauf speichern" (Menue Optionen, Vorgabe an): neue Schritte in verlauf.dat schreiben?"""
        return bool(getattr(self, 'settings', {}).get('hist_save', True))

    def hist_save_set(self, on):
        from . import ui
        self.settings['hist_save'] = bool(on)
        ui.save_settings(self.settings)
        if on:
            self._hist_flush()
        self.hint('Verlauf wird mit dem Projekt gespeichert' if on else
                  'Verlauf wird nicht mehr gespeichert (gilt nur bis zum Schließen; schon gespeicherte Schritte bleiben, bis „Verlauf löschen“)')

    def _hist_file(self):
        """Pfad der Verlaufsdatei des offenen Projekts oder None (nur fuer Projekte in ihrem eigenen Ordner)"""
        from . import startmenu as smn
        if not getattr(self, '_projects', False) or not getattr(self, 'path', None):
            return None
        return smn.hist_path(self.path)

    def _hist_flush(self):
        """Die noch nicht gespeicherten Staende an die Verlaufsdatei anhaengen (nach jedem Speichern des Projekts). -> True / False"""
        self._auto_wait()
        plan = self._hist_plan()
        return plan if isinstance(plan, bool) else self._hist_done(plan, self._hist_write(plan))

    # Drei Schritte, damit das automatische Speichern den mittleren (er dauert) nebenher rechnen kann (0.190.0)
    def _hist_plan(self):
        """Was anzuhaengen ist -> dict fuer _hist_write, sonst True (nichts) / False (wird nicht gespeichert)"""
        from . import histstore as hs
        p = self._hist_file()
        if p is None or not hasattr(self, 'hist') or (self._hist_win is not None and self._hist_live is not None):
            return False
        if not self.hist_save_on():                              # Option "Verlauf speichern" aus: nichts in die Datei schreiben
            return False
        self._hist_record()
        st = self._hist_store
        if st is None or os.path.normcase(st.path) != os.path.normcase(p):
            st = self._hist_store = hs.Store(p)
        # die Datei gehoert zu diesem Verlauf, wenn er aus ihr geladen oder schon einmal in sie geschrieben wurde - sonst (neues Projekt,
        # "Speichern unter", Stand als neues Projekt) wird sie mit allen Staenden im Speicher neu angelegt
        fresh = self._hist_rewrite or self._hist_loaded is None or os.path.normcase(self._hist_loaded) != os.path.normcase(p)
        todo = list(self.hist) if fresh else [e for e in self.hist if not e.get('saved')]
        if not todo and not fresh:
            return True
        return dict(p=p, st=st, fresh=fresh, todo=[(e, list(e['objs'])) for e in todo], cache=self._hist_split)

    @staticmethod
    def _hist_write(plan):
        """Staende zerlegen und anhaengen (jeder Faden; fasst das Programm nicht an). -> True / False"""
        from . import histstore as hs
        st, fresh, cache, payloads, states, seen = plan['st'], plan['fresh'], plan['cache'], [], [], set()
        if not st.loaded:
            st.load()
        for e, objs in plan['todo']:
            rec = []
            for o in objs:
                k = (o.id, o.version)
                c = cache.get(k)
                if c is None or fresh or (c[1] not in st.index and c[1] not in seen):
                    light, text, h = hs.split(o)
                    c = cache[k] = (light, h)
                    if h not in seen and (fresh or h not in st.index):
                        payloads.append((h, text))
                        seen.add(h)
                rec.append([o.id, o.version, c[0], c[1]])
            states.append(dict(at=e['at'], o=rec))
        if fresh:                                                # Verlauf geloescht oder die Datei gehoert nicht zu diesem Verlauf: neu
            st.remove()
            st.loaded = True
        return st.append(payloads, states)

    def _hist_done(self, plan, ok):
        if ok:
            for e, _objs in plan['todo']:
                e['saved'] = True
            self._hist_rewrite = False
            self._hist_loaded = plan['p']
        if len(plan['cache']) > 20000:
            plan['cache'].clear()
        return ok

    def _hist_flush_keep_last(self):
        """Die Datei neu schreiben mit genau den Staenden im Speicher (nach "Verlauf loeschen"), ohne einen neuen Stand zu merken"""
        from . import histstore as hs
        self._auto_wait()
        p = self._hist_file()
        if p is None:
            return False
        if not self.hist_save_on():                              # "Verlauf loeschen" bei abgeschaltetem Speichern: Datei nur entfernen
            hs.Store(p).remove()
            self._hist_rewrite, self._hist_loaded, self._hist_split = False, None, {}
            return True
        payloads, states, seen = [], [], set()
        for e in self.hist:
            rec = []
            for o in e['objs']:
                light, text, h = hs.split(o)
                if h not in seen:
                    payloads.append((h, text))
                    seen.add(h)
                rec.append([o.id, o.version, light, h])
            states.append(dict(at=e['at'], o=rec))
        st = self._hist_store = hs.Store(p)
        st.remove()
        st.loaded = True
        ok = st.append(payloads, states)
        if ok:
            for e in self.hist:
                e['saved'] = True
            self._hist_rewrite, self._hist_loaded, self._hist_split = False, p, {}
        return ok

    def _hist_load(self):
        """Den Verlauf des gerade geoeffneten Projekts aus seiner Datei holen (gleich nach dem Laden der Objekte). -> Anzahl Staende"""
        from . import histstore as hs
        from . import scene as sc
        p = self._hist_file()
        self._hist_store, self._hist_loaded, self._hist_split, self._hist_rewrite = None, None, {}, False
        if p is None or not os.path.isfile(p):
            return 0
        st = hs.Store(p)
        recs = st.load()
        if not recs:
            return 0
        if len(recs) > HIST_MAX + HIST_SLACK:                    # die Datei ist ueber die Grenze gewachsen: aufraeumen
            recs = recs[-HIST_MAX:]
            st.rewrite(recs)
        recs = recs[-HIST_MAX:]
        protos, made, byid = {}, {}, {}
        self._hist_protos, self._hist_made, self._hist_byid, self._hist_meta = protos, made, byid, {}

        def make(items):
            # Objekte eines Stands bauen. Die Form (schwer) wird je Pruefsumme nur einmal aus der Datei geholt und aufgebaut
            # (bei Gruppen heisst das: einmal verschneiden); ein Objekt in derselben Fassung ist in allen Staenden dasselbe.
            out = []
            for oid, ver, light, h in items:
                o = made.get((oid, ver))
                if o is None:
                    pr = protos.get(h)
                    if pr is None:
                        pr = protos[h] = sc.Obj.from_dict(dict(json.loads(st.heavy(h)), **light))
                    o = pr.clone()
                    o.name, o.color = light['name'], light['color']
                    o.pos, o.size, o.rot, o.flip = list(light['pos']), list(light['size']), list(light['rot']), list(light['flip'])
                    o.hole, o.hidden, o.locked = light['hole'], light['hidden'], light['locked']
                    o.touch()                                    # wie nach jeder Aenderung: Abhaengiges nachziehen, eigener Zwischenspeicher
                    o.id, o.version = oid, ver
                    made[(oid, ver)] = o
                byid[oid] = o
                out.append(o)
            return out
        ents = [_Entry(at=r['at'], sig=tuple((it[0], it[1]) for it in r['o']), saved=True, rec=r['o'], make=(lambda r=r: make(r['o'])))
                for r in recs]
        ids = [it[0] for r in recs for it in r['o']] or [0]
        vers = [it[1] for r in recs for it in r['o']] or [0]
        sc.bump_ids(max(ids), max(vers))
        # Die eben geladenen Objekte bekommen Kennungen, die im Verlauf nicht vorkommen (auch die Teile von Gruppen). Ist der
        # geladene Entwurf der letzte Stand des Verlaufs (der Normalfall), uebernehmen seine Objekte dessen Kennungen - dann geht
        # der Verlauf nahtlos weiter. Sonst (Projektdatei von anderswo gespeichert) beginnt mit dem Entwurf ein neuer Stand.
        sc.renumber(self.objs)
        last = recs[-1]['o']
        mine = hs.split_alle(self.objs) if len(last) == len(self.objs) else None
        if mine is not None and all(m[2] == it[3] and _same_light(m[0], it[2]) for m, it in zip(mine, last)):
            for o, m, it in zip(self.objs, mine, last):
                o.id, o.version = it[0], it[1]
                self._hist_split[(o.id, o.version)] = (m[0], m[2])
                # Die Objekte des Entwurfs sind die des letzten Stands: als Momentaufnahme (Kopie) mitbenutzen - sonst baute der
                # Verlauf sie beim Oeffnen noch einmal aus der Datei (Gruppen: neu verschneiden; gemessen 4,7 s bei 455 Staenden)
                c = o.clone()
                made[(o.id, o.version)] = c
                protos.setdefault(m[2], c)
                byid[o.id] = c
        self.hist = ents
        self._hist_desc = {}
        self._hist_store, self._hist_loaded = st, p
        return len(ents)

    def _hist_record(self, objs=None):
        """Den jetzigen Stand merken (wenn er sich vom letzten gemerkten unterscheidet). objs: schon vorhandene Kopien."""
        if getattr(self, '_hist_win', None) is not None and self._hist_live is not None:
            return                                           # waehrend des Zurueckschauens zeigt self.objs nicht den Entwurf
        if not hasattr(self, 'hist'):
            self._hist_init()
        sig = _sig(self.objs)
        if self.hist and self.hist[-1]['sig'] == sig:
            return
        self.hist.append(dict(objs=objs if objs is not None else [o.clone() for o in self.objs], at=time.time(), sig=sig))
        if len(self.hist) > HIST_MAX:
            del self.hist[0]
            self._hist_desc = {}

    def _hist_reset(self):
        """Neuer/geoeffneter Entwurf: Verlauf beginnt neu."""
        self._auto_wait()
        self._hist_close()
        self.hist = []
        self._hist_desc = {}
        self._hist_store, self._hist_loaded, self._hist_split, self._hist_rewrite = None, None, {}, False
        if hasattr(self, '_mem_trim_later'):
            self._mem_trim_later()                               # Netze des vorigen Projekts freigeben
            self._teile_vergessen()

    def _teile_vergessen(self):
        """Werkzeug-Fenster des vorigen Projekts schliessen und ihre gemerkten Koerper vergessen: sie sind nach Nummer und Fassung des Teils
        abgelegt, und die koennen in zwei Projekten gleich sein (die Gussform bekam dann die Figur des vorigen Projekts)"""
        self._projekt = getattr(self, '_projekt', 0) + 1                                   # Fenster der Add-ons vergleichen sie (addons.AddonAPI.project)
        for f in ('_hollow_close', '_lid_close', '_mold_close', '_negmold_close', '_flatbox_close', '_valve_close', '_stamp_close'):
            getattr(self, f)()
        for job, f in (('_nm_ende', '_nm_schluss'), ('_fb_ende', '_flatbox_schluss')):     # Hilfsprozesse, die noch auf das naechste Mal warten
            if getattr(self, job, None) is not None:
                self.after_cancel(getattr(self, job))
                getattr(self, f)()
        self.__dict__.setdefault('_ucache', {}).clear()
        self._ugeo = self._ugruppen = self._mold_mc = self._valve_mc = self._nm_mc = self._nm_kgeo = self._nm_boxc = None
        self._tf_surf = self._fil_surf = None
        self._st_mc = {}

    def _hist_step_text(self, i, exact=True):
        """Beschreibung des Schritts, der zu Stand i fuehrte (i >= 1). Staende aus der Datei werden dafuer NICHT gebaut (seit
        0.112.5): Lage, Groesse, Farbe ... stehen im Satz, Art und Einstellungen in der Form (einmal je Form gelesen); exact=False
        (beim Ziehen): ohne die Form zu lesen - "Form geändert", bis die genaue Angabe da ist."""
        if i <= 0 or i >= len(self.hist):
            return None
        a, b = self.hist[i - 1], self.hist[i]
        key = (a['sig'], b['sig'])
        t = self._hist_desc.get(key)
        if t is None:
            try:
                if 'rec' in a and 'rec' in b and not ('objs' in a and 'objs' in b):
                    pa, pb = self._hist_light(a['rec'], exact), self._hist_light(b['rec'], exact)
                    t = describe(pa, pb)
                    if not exact and any(getattr(o, '_noparams', False) for o in pa + pb):
                        return t                                 # vorlaeufig: nicht merken
                else:
                    t = describe(a['objs'], b['objs'])
            except Exception:   # noqa
                t = 'geändert'
            self._hist_desc[key] = t
        return t

    def _hist_light(self, rec, exact=True):
        """Leichte Stellvertreter der Objekte eines Satzes (ohne Netz, ohne Verschneiden) fuer describe."""
        from . import scene as sc
        out = []
        for oid, ver, light, h in rec:
            meta = self._hist_meta.get(h)
            if meta is None and exact and self._hist_store is not None:
                try:
                    d = json.loads(self._hist_store.heavy(h))
                    meta = self._hist_meta[h] = (d.get('kind', 'box'), d.get('params') or {}, d.get('recolor'))
                except Exception:   # noqa
                    meta = None
            if meta is None:
                o = sc.Obj('box', light['pos'], light['size'], light['rot'], light['color'], light['hole'], {}, light['name'], new_id=False)
                o._noparams = True
            else:
                o = sc.Obj(meta[0], light['pos'], light['size'], light['rot'], light['color'], light['hole'], dict(meta[1]), light['name'],
                           new_id=False)
                o.recolor = meta[2]
            o.hidden, o.locked, o.flip = light['hidden'], light['locked'], list(light['flip'])
            o.id, o.version = oid, ver
            o.base = sys.intern(h)                               # gleiche Form = dasselbe Objekt (describe: "bearbeitet")
            out.append(o)
        return out

    def _hist_preview(self, e):
        """Schnelle Vorschau eines noch nicht gebauten Stands beim Ziehen: schon gebaute Fassungen, sonst eine Vorlage mit
        derselben Form, sonst die zuletzt gebaute Fassung desselben Objekts in der Lage dieses Stands."""
        from . import scene as sc
        out = []
        for oid, ver, light, h in e['rec']:
            o = self._hist_made.get((oid, ver))
            if o is None:
                src = self._hist_protos.get(h) or self._hist_byid.get(oid)
                if src is None:
                    continue
                o = src.clone()
                o.name, o.color = light['name'], light['color']
                o.pos, o.size, o.rot, o.flip = list(light['pos']), list(light['size']), list(light['rot']), list(light['flip'])
                o.hole, o.hidden, o.locked = light['hole'], light['hidden'], light['locked']
                o.id = oid
                o._cache = {}                                    # eigener Zwischenspeicher: nichts mit der Vorlage vermischen
                o.version = next(sc._versions)                   # eigene Fassung (Grafik-Zwischenspeicher nach Kennung/Fassung)
            out.append(o)
        return out

    # ---------------------------------------------------------------- Fenster
    def cmd_history(self):
        """Fenster "Verlauf" oeffnen (bzw. nach vorn holen)."""
        from . import ui
        if self._hist_win is not None:
            self._hist_win.lift()
            return
        for mode_off in ('_selr_exit',):
            if getattr(self, 'selr', None):
                getattr(self, mode_off)()
        self._auto_wait()
        self._hist_record()
        if not self.hist:
            self.nein('Verlauf: noch keine Schritte')
            return
        self._hist_live = (self.objs, [o.id for o in self.sel])
        P, P2, FG, MUTED, ACC = ui.PANEL, ui.PANEL2, ui.FG, ui.MUTED, ui.ACCTXT
        w = tk.Toplevel(self)
        w.title('Verlauf')
        w.configure(bg=P)
        w.transient(self)
        w.resizable(True, False)
        w.protocol('WM_DELETE_WINDOW', self._hist_close)
        self._hist_win = w
        pad = dict(padx=12)
        top = tk.Frame(w, bg=P)
        top.pack(fill='x', pady=(10, 4), **pad)
        tk.Label(top, text='Verlauf', bg=P, fg=FG, font=('Segoe UI', 12, 'bold')).pack(side='left')
        tk.Label(top, text='Zurückschauen, ohne etwas zu ändern', bg=P, fg=MUTED, font=ui.FONT).pack(side='left', padx=(10, 0))
        ui.Btn(top, '✕', self._hist_close, 'Verlauf schließen (der Entwurf bleibt, wie er ist)', self, padx=8, pady=2).pack(side='right')
        self._hist_list_btn = ui.Btn(top, '☰ Schritte', self._hist_toggle_list, 'Alle Schritte als Liste zeigen', self, padx=8, pady=2)
        self._hist_list_btn.pack(side='right', padx=(0, 6))
        row = tk.Frame(w, bg=P)
        row.pack(fill='x', pady=4, **pad)
        ui.Btn(row, '‹', lambda: self._hist_go(self._hist_i - 1), 'Früherer Stand', self, padx=10, pady=3, font=('Segoe UI', 12, 'bold')).pack(side='left')
        ui.Btn(row, '›', lambda: self._hist_go(self._hist_i + 1), 'Späterer Stand', self, padx=10, pady=3, font=('Segoe UI', 12, 'bold')).pack(side='right')
        self._hist_scale = ttk.Scale(row, from_=0, to=max(1, len(self.hist) - 1), orient='horizontal',
                                     command=lambda v: self._hist_go(int(round(float(v))), from_scale=True))
        self._hist_scale.pack(side='left', fill='x', expand=True, padx=8)
        self._hist_held = False                                  # Maustaste auf dem Regler: genauen Stand erst beim Loslassen bauen
        self._hist_scale.bind('<ButtonPress-1>', lambda e: setattr(self, '_hist_held', True), add='+')
        self._hist_scale.bind('<ButtonRelease-1>', lambda e: self._hist_release(), add='+')
        prow = tk.Frame(w, bg=P)
        prow.pack(pady=(2, 4))
        self._hist_bw = ui.Btn(prow, '◁', lambda: self._hist_play_toggle(-1), 'Rückwärts abspielen', self, padx=10, pady=3)
        self._hist_bw.pack(side='left', padx=3)
        self._hist_fw = ui.Btn(prow, '▷', lambda: self._hist_play_toggle(1), 'Vorwärts abspielen', self, padx=10, pady=3)
        self._hist_fw.pack(side='left', padx=3)
        tk.Label(prow, text='Tempo', bg=P, fg=MUTED, font=ui.FONT).pack(side='left', padx=(12, 4))
        self._hist_tempo = ttk.Combobox(prow, state='readonly', values=[_i18n.T(t) for t, _d in TEMPO], width=9, font=ui.FONT)
        self._hist_tempo.current(1)
        self._hist_tempo.pack(side='left')
        srow = tk.Frame(w, bg=P)
        srow.pack(fill='x', pady=(4, 2), **pad)
        self._hist_last = tk.Label(srow, text='', bg=P, fg=FG, font=ui.FONT, anchor='w')
        self._hist_last.pack(side='left')
        self._hist_next = tk.Label(srow, text='', bg=P, fg=MUTED, font=ui.FONT, anchor='e')
        self._hist_next.pack(side='right')
        irow = tk.Frame(w, bg=P)
        irow.pack(fill='x', pady=(2, 6), **pad)
        self._hist_pos = tk.Label(irow, text='', bg=P, fg=FG, font=ui.FONT_B, anchor='w')
        self._hist_pos.pack(side='left')
        self._hist_state = tk.Label(irow, text='', bg=P, fg=_state_col(True), font=ui.FONT_B, anchor='e')
        self._hist_state.pack(side='right')
        from . import aero
        from .hollowmode import theme_follow
        self._hist_aero = aero.ACTIVE
        theme_follow(self, self._hist_state, self._hist_theme)  # Designwechsel bei offenem Fenster (fenster-0)
        self._hist_info = tk.Label(irow, text='', bg=P, fg=MUTED, font=ui.FONT, anchor='e')
        self._hist_info.pack(side='right', padx=(0, 14))
        brow = tk.Frame(w, bg=P)
        brow.pack(fill='x', pady=(2, 4), **pad)
        brow2 = tk.Frame(w, bg=P)
        brow2.pack(fill='x', pady=(0, 10), **pad)
        ui.Btn(brow, 'Verlauf löschen', self._hist_delete, 'Alle früheren Schritte endgültig entfernen; der Entwurf behält seinen jetzigen Stand',
               self, padx=9, pady=4, fg='#c0392b').pack(side='left')
        ui.Btn(brow2, 'Neues Projekt aus diesem Stand', self._hist_new_project, 'Diesen Stand als neuen, ungespeicherten Entwurf übernehmen',
               self, padx=9, pady=4, bg=ui.HONEY, fg='#1b1d23').pack(side='right')
        ui.Btn(brow, 'Diesen Stand exportieren', self._hist_export, 'Die Objekte dieses Standes als STL-Datei speichern', self, padx=9, pady=4).pack(side='right', padx=(0, 6))
        self._hist_bring_btn = ui.Btn(brow, 'In den Entwurf holen', self._hist_bring,
                                      'Eine Kopie der ausgewählten Objekte dieses Standes (ohne Auswahl: alle) in den heutigen Entwurf holen', self, padx=9, pady=4)
        self._hist_bring_btn.pack(side='right', padx=(0, 6))
        self._hist_listf = tk.Frame(w, bg=P)
        self._hist_lb = tk.Listbox(self._hist_listf, height=10, bg=P2, fg=FG, selectbackground=ui.SEL, selectforeground=FG, font=ui.FONT,
                                   activestyle='none', highlightthickness=1, highlightbackground=ui.LINE, bd=0, exportselection=False)
        sb = ttk.Scrollbar(self._hist_listf, orient='vertical', command=self._hist_lb.yview)
        self._hist_lb.configure(yscrollcommand=sb.set)
        self._hist_lb.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self._hist_lb.bind('<<ListboxSelect>>', lambda e: self._hist_lb.curselection() and self._hist_go(self._hist_lb.curselection()[0]))
        w.bind('<Left>', lambda e: self._hist_go(self._hist_i - 1))
        w.bind('<Right>', lambda e: self._hist_go(self._hist_i + 1))
        w.bind('<Escape>', lambda e: self._hist_close())
        self._hist_next.configure(text='Nächster Schritt:  keiner - der neueste Stand')   # laengster Text: Breite reicht (0.161.1)
        w.update_idletasks()
        ww = max(int(780 * ui.ui_factor(self)), w.winfo_reqwidth() + 20)
        ww = min(ww, w.winfo_screenwidth() - 40)
        w.geometry('%dx%d+%d+%d' % (ww, w.winfo_reqheight(), self.winfo_rootx() + max(40, (self.winfo_width() - ww) // 2),
                                    max(0, self.winfo_rooty() + self.winfo_height() - w.winfo_reqheight() - 300)))
        self._hist_i = -1
        self._hist_go(len(self.hist) - 1)
        self.hint('Verlauf: der Entwurf bleibt unverändert - Regler ziehen oder abspielen')

    def _hist_fill_list(self):
        lb = self._hist_lb
        lb.delete(0, 'end')
        for i, e in enumerate(self.hist):
            txt = _i18n.T(self._hist_step_text(i) or 'Anfang')
            lb.insert('end', '%4d   %s   %s%s' % (i + 1, time.strftime('%H:%M:%S', time.localtime(e['at'])), txt,
                                                _i18n.T('   (jetzt)') if i == len(self.hist) - 1 else ''))

    def _hist_toggle_list(self):
        if self._hist_listf.winfo_manager():
            self._hist_listf.pack_forget()
        else:
            self._hist_fill_list()
            self._hist_listf.pack(fill='both', expand=True, padx=12, pady=(0, 10))
            self._hist_lb.selection_clear(0, 'end')
            self._hist_lb.selection_set(self._hist_i)
            self._hist_lb.see(self._hist_i)
        w = self._hist_win
        w.update_idletasks()
        w.geometry('%dx%d' % (w.winfo_width(), w.winfo_reqheight()))

    def _hist_go(self, i, from_scale=False):
        """Stand i (0 = aeltester) in der Ansicht zeigen."""
        if self._hist_win is None or not self.hist:
            return
        n = len(self.hist)
        i = max(0, min(n - 1, int(i)))
        if i == self._hist_i:
            return
        self._hist_i = i
        e = self.hist[i]
        quick = from_scale or self._hist_play is not None        # Regler ziehen / abspielen
        if self._hist_settle_job is not None:
            try:
                self.after_cancel(self._hist_settle_job)
            except Exception:   # noqa
                pass
            self._hist_settle_job = None
        if quick and 'objs' not in e and 'rec' in e:
            objs = self._hist_preview(e)                         # noch nicht gebaut: Vorschau, genau erst wenn der Regler ruht
        else:
            objs = e['objs']
        if quick:
            from . import roundfeat
            roundfeat.PREVIEW = roundfeat.PREVIEW_SHARP = True   # gerundete Grundformen nur skalieren (sonst vorerst scharf)
            self._hist_settle_job = self.after(HIST_SETTLE_MS, lambda j=i: self._hist_settle(j))
        if quick and hasattr(self, '_begin_interact'):
            self._begin_interact()                               # Schatten / Kanten vereinfacht, volle Guete nach dem Loslassen
            self._end_interact_later(HIST_SETTLE_MS)
        self.objs = [o.clone() for o in objs]
        self.sel = []
        self._selection_changed()
        if not from_scale:
            self._hist_scale.set(i)
        self._hist_labels(i, exact=not quick)

    def _hist_release(self):
        """Maustaste am Regler losgelassen: jetzt den genauen Stand."""
        self._hist_held = False
        if self._hist_settle_job is not None:
            try:
                self.after_cancel(self._hist_settle_job)
            except Exception:   # noqa
                pass
            self._hist_settle(self._hist_i)

    def _hist_settle(self, i):
        """Der Regler ruht: den genauen Stand bauen und zeigen (Vorschau ersetzen), genaue Schritt-Texte."""
        self._hist_settle_job = None
        if getattr(self, '_hist_held', False) and self._hist_win is not None:
            self._hist_settle_job = self.after(HIST_SETTLE_MS, lambda j=i: self._hist_settle(j))   # Regler noch gehalten: warten
            if hasattr(self, '_begin_interact'):                 # ... und weiter im Schnellmodus zeichnen (sonst einmal volle Guete
                self._begin_interact()                           #     mitten im Ziehen: Umrisse aller Objekte, gemessen bis 1,8 s)
                self._end_interact_later(HIST_SETTLE_MS + 120)
            return
        from . import roundfeat
        roundfeat.PREVIEW = roundfeat.PREVIEW_SHARP = False
        if self._hist_win is None or self._hist_i != i or not self.hist:
            return
        e = self.hist[i]
        for o in e['objs']:
            if o._cache.get('rf_prev') or o._cache.get('of_prev'):                          # nur skalierte Rundung aus der Vorschau: exakt neu rechnen
                o._cache.clear()
        self.objs = [o.clone() for o in e['objs']]
        self.sel = []
        self._selection_changed()
        self._hist_labels(i, exact=True)
        if hasattr(self, '_mem_trim_later'):
            self._mem_trim_later()                               # beim Durchblaettern nur die gezeigten Staende im Speicher

    def _hist_exact(self):
        """Vor Aktionen mit dem gezeigten Stand (holen, exportieren): genau, nicht die Vorschau."""
        if self._hist_settle_job is not None:
            try:
                self.after_cancel(self._hist_settle_job)
            except Exception:   # noqa
                pass
            self._hist_settle(self._hist_i)

    def _hist_labels(self, i, exact=True):
        n = len(self.hist)
        e = self.hist[i]
        last = self._hist_step_text(i, exact)
        nxt = self._hist_step_text(i + 1, exact)
        self._hist_last.configure(text='Letzter Schritt:  %s' % (last or 'keiner - der älteste Stand'))
        self._hist_next.configure(text='Nächster Schritt:  %s' % (nxt or 'keiner - der neueste Stand'))
        self._hist_pos.configure(text='Stand %d von %d' % (i + 1, n))
        k = len(e['rec']) if ('rec' in e and 'objs' not in e) else len(e['objs'])
        self._hist_info.configure(text='%s     %s' % (time.strftime('%d.%m.%Y, %H:%M', time.localtime(e['at'])), _i18n.T('1 Objekt' if k == 1 else '%d Objekte' % k)))
        back = n - 1 - i
        self._hist_state.configure(text='der aktuelle Stand' if back == 0 else ('1 Schritt vor dem aktuellen Stand' if back == 1 else '%d Schritte vor dem aktuellen Stand' % back),
                                   fg=_state_col(back == 0))
        if self._hist_listf.winfo_manager():
            self._hist_lb.selection_clear(0, 'end')
            self._hist_lb.selection_set(i)
            self._hist_lb.see(i)
        self.request_redraw()

    # ---------------------------------------------------------------- Abspielen
    def _hist_play_toggle(self, direction):
        if self._hist_play is not None:
            same = self._hist_play[0] == direction
            self._hist_stop()
            if same:
                return
        if direction > 0 and self._hist_i >= len(self.hist) - 1:
            self._hist_go(0)                                # am Ende: von vorn
        if direction < 0 and self._hist_i <= 0:
            self._hist_go(len(self.hist) - 1)
        self._hist_play = [direction, None]
        (self._hist_fw if direction > 0 else self._hist_bw).configure(text='‖')
        self._hist_tick()

    def _hist_tick(self):
        if self._hist_play is None or self._hist_win is None:
            return
        d = self._hist_play[0]
        j = self._hist_i + d
        if j < 0 or j >= len(self.hist):
            self._hist_stop()
            return
        self._hist_go(j)
        delay = TEMPO[max(0, self._hist_tempo.current())][1]
        self._hist_play[1] = self.after(delay, self._hist_tick)

    def _hist_stop(self):
        if self._hist_play is not None:
            if self._hist_play[1] is not None:
                try:
                    self.after_cancel(self._hist_play[1])
                except Exception:   # noqa
                    pass
            self._hist_play = None
        try:
            self._hist_fw.configure(text='▷')
            self._hist_bw.configure(text='◁')
        except Exception:   # noqa
            pass

    # ---------------------------------------------------------------- Aktionen
    def _hist_theme(self):
        """Nach einem Designwechsel (ui.App.theme_hook): Zeile „der aktuelle Stand“ / „n Schritte vor ...“ in der Farbe des neuen
        Designs (Aero weicht ab; apply_theme erreicht diese festen Farben nicht)."""
        from . import aero
        lb = self._hist_state
        lb.configure(fg=_state_col(str(lb.cget('fg')).lower() in ('#3fb86b', '#237a43')))
        w = self._hist_win
        if w is not None and getattr(self, '_hist_aero', None) != aero.ACTIVE:   # von/zu Aero: Hoehe wie beim Oeffnen
            self._hist_aero = aero.ACTIVE
            w.update_idletasks()
            if w.winfo_reqheight() != w.winfo_height():
                w.geometry('%dx%d' % (w.winfo_width(), w.winfo_reqheight()))

    def _hist_close(self, restore=True):
        """Fenster schliessen; der Entwurf steht danach wieder so da wie vor dem Zurueckschauen."""
        w = getattr(self, '_hist_win', None)
        if w is None:
            return
        self._hist_stop()
        if self._hist_settle_job is not None:                    # Vorschau nicht mehr gegen den genauen Stand tauschen
            try:
                self.after_cancel(self._hist_settle_job)
            except Exception:   # noqa
                pass
            self._hist_settle_job = None
        from . import roundfeat
        roundfeat.PREVIEW = roundfeat.PREVIEW_SHARP = False
        live = self._hist_live
        self._hist_win = None
        self._hist_live = None
        try:
            w.destroy()
        except Exception:   # noqa
            pass
        if restore and live is not None:
            self.objs = live[0]
            self.sel = [o for o in self.objs if o.id in live[1]]
            self._selection_changed()
        self.request_redraw()
        self.hint('')
        if hasattr(self, '_mem_trim_later'):
            self._mem_trim_later()                               # angesehene Staende: Grafik-Zwischenspeicher wieder frei

    def _hist_bring(self):
        """Kopie der ausgewaehlten Objekte dieses Standes (ohne Auswahl: alle) in den heutigen Entwurf holen."""
        self._hist_exact()
        src = list(self.sel) or list(self.objs)
        if not src:
            self.nein('Dieser Stand hat keine Objekte')
            return
        copies = [o.clone(new_id=True) for o in src]
        self._hist_close()
        self.push_undo()
        self.objs.extend(copies)
        self.sel = copies
        self._selection_changed()
        self.request_redraw()
        self.hint('%s aus dem Verlauf in den Entwurf geholt' % ('1 Objekt' if len(copies) == 1 else '%d Objekte' % len(copies)))

    def _hist_export(self):
        self._hist_exact()
        if not self.objs:
            self.nein('Dieser Stand hat keine Objekte')
            return
        self.cmd_export_stl(True)                             # exportiert die gerade gezeigten Objekte = diesen Stand

    def _hist_new_project(self):
        i, n = self._hist_i, len(self.hist)
        if not messagebox.askyesno('Verlauf', 'Stand %d von %d als neues Projekt übernehmen?\n\nDer heutige Entwurf wird ersetzt (Rückgängig holt ihn zurück). '
                                   'Das neue Projekt ist noch nicht gespeichert.' % (i + 1, n), parent=self._hist_win):
            return
        objs = [o.clone() for o in self.hist[i]['objs']]
        self._hist_close()
        self.push_undo()
        self.objs, self.sel, self.path = objs, [], None
        self._set_dirty(True)
        self._selection_changed()
        self.request_redraw()
        self.hint('Neues Projekt aus Stand %d (noch nicht gespeichert)' % (i + 1))

    def _hist_delete(self):
        if len(self.hist) <= 1:
            self.nein('Es gibt keine früheren Schritte zu löschen')
            return
        if not messagebox.askyesno('Den ganzen Verlauf löschen?', 'Der Entwurf bleibt genau so, wie er jetzt ist. Alle früheren Schritte werden endgültig '
                                   'entfernt - Rückgängig und dieser Blick können dann nicht mehr zurück.', parent=self._hist_win):
            return
        self._hist_stop()
        self.hist = [self.hist[-1]]
        self._hist_desc = {}
        self._hist_rewrite = True                                # auch die Datei behaelt nur diesen Stand
        self._hist_flush_keep_last()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._hist_scale.configure(to=1)
        self._hist_i = -1
        self._hist_go(0)
        if self._hist_listf.winfo_manager():
            self._hist_fill_list()
        self.hint('Verlauf gelöscht')
