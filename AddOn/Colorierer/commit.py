# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Bemalung ins Projekt uebernehmen und wieder loeschen (beides mit Strg+Z ruecknehmbar)"""
import base64
import json
import zlib

import numpy as np

from hc.i18n import T

from . import session as ss

KEYS = ('painted', ss.KEY_SRC, 'cymk_mix')


def find(app, oid):
    return next((o for o in app.objs if o.id == oid), None)


def _same_form(s, o):
    """Hat das Objekt noch die Form, mit der das Malen begann? (Lage, Drehung und Groesse duerfen sich aendern)"""
    from . import meshcore as mc
    if o.kind != s.o.kind and o.kind != 'mesh':
        return False
    U, _c = mc.unit_tris(o)
    if len(U) != s.n_start:
        return False
    k = np.linspace(0, len(U) - 1, min(len(U), 500)).astype(np.int64)
    F = s.mesh.F[:s.n_start]
    if s.mesh.n == s.n_start:                                     # nichts geteilt: Stichprobe der Ecken
        V = s.mesh.V[F[k][:, ::-1] if s.mesh.mirror else F[k]]
        return bool(np.abs(V - U[k]).max() < 1e-4)
    return True


def to_project(api, s, printer=None):
    """Session -> Objekt im Projekt. printer (colors.Printer): Mischtabelle fuer fuenf Rollen mitgeben"""
    from hc import scene as sc
    app = api.app
    o = find(app, s.o.id) if s.project in (None, api.project) else None      # (anderes Projekt offen: dort kann ein fremdes Teil dieselbe Nummer haben)
    s.drop_dust()
    U, cols = s.arrays()
    use = [(c or s.base_color, a) for c, a in s.usage()]
    merged = {}
    for c, a in use:
        merged[c] = merged.get(c, 0.0) + a
    par = {'painted': 1 if cols is not None else None, 'offs': None, ss.KEY_SRC: None, 'cymk_mix': None}
    if cols is not None:
        par[ss.KEY_SRC] = s.source_text()
        if printer is not None:
            par['cymk_mix'] = printer.mix_text(list(merged.items()))[0]
    if o is not None and _same_form(s, o):
        api.set_mesh(o, U, colors=cols, params=par)
        return o
    # inzwischen geloescht, umgeformt oder anderes Projekt: das Gemalte geht nicht verloren, es kommt als neues Objekt an die alte Stelle
    n = sc.mesh_from_array(s.mesh.tris(), s.base_color, (s.name or T('Objekt')) + ' ' + T('bemalt'), cols)
    for k, v in par.items():
        if v is not None and k != ss.KEY_SRC:
            n.params[k] = v
    n.touch()
    api.add_object(n)
    return n


def has_paint(o):
    """Traegt das Objekt Farben je Dreieck (gemalt oder aus einer Textur)?"""
    from . import meshcore as mc
    if o.kind != 'mesh':
        return False
    if (o.params or {}).get('painted'):
        return True
    return mc.unit_tris(o)[1] is not None


def clear(api, o):
    """Bemalung entfernen: die Form von vorher kommt zurueck, wenn sie bekannt ist und das Netz seither gleich blieb; hatte das Modell vorher
    schon Farben (Textur), kommen diese zurueck -> 'form', 'farben' oder 'entfernt'"""
    from hc import scene as sc
    from . import meshcore as mc
    app = api.app
    api._live(o)
    U, cols = mc.unit_tris(o)
    src = None
    t = (o.params or {}).get(ss.KEY_SRC)
    if t:
        try:
            src = json.loads(t)
        except ValueError:
            src = None
    if src and src.get('n') != len(U):
        src = None                                                # die Form wurde nach dem Malen geaendert
    extra = [k for k in (o.params or {}) if k not in KEYS and k not in ('ams', 'ams_hex')]
    if src and 'obj' in src and not extra and not o.fillet_r:
        new = sc.Obj.from_dict(src['obj'])
        for k in ('pos', 'size', 'rot', 'flip'):
            setattr(new, k, list(getattr(o, k)))
        new.name, new.color, new.hole, new.hidden, new.locked = o.name, o.color, o.hole, o.hidden, o.locked
        app.push_undo()
        new.id = o.id
        i = next(i for i, q in enumerate(app.objs) if q is o)
        app.objs[i] = new
        app.sel = [new if q is o else q for q in app.sel]
        new.touch()
        app._selection_changed()
        app.redraw()
        return 'form'
    back = None
    if src and 'ci' in src:
        ci = np.frombuffer(zlib.decompress(base64.b64decode(src['ci'])), dtype=np.uint16)
        if len(ci) == len(U):
            back = np.array(src['pal'], dtype=object)[ci].tolist()
    keep = {k: v for k, v in (o.params or {}).items() if k not in KEYS}
    api.set_mesh(o, U, colors=back, params={**{k: None for k in KEYS}, **keep})
    return 'farben' if back is not None else 'entfernt'
