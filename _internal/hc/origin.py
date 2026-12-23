# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Herkunft eines Netz-Objekts, das ein Werkzeug gerechnet hat (Deckel, angepasster Koerper, Zubehoer, schraeg ausgehoehlter
Koerper): params['origin'] haelt als JSON-Text, aus welchem Ausgangskoerper (Bauplan-Schritte) und mit welchem Werkzeug-Aufruf
das Netz entstanden ist. Damit kann der Bauplan der technischen Zeichnung (drawing.plan_steps) auch solche Netze nachbauen.
Als Text abgelegt, weil Parameter als Schluessel taugen muessen (siehe textsign)."""
import json
import uuid


def new_uid():
    return uuid.uuid4().hex[:12]


def fingerprint(o):
    """Kennzahl des Netzes (Anzahl Dreiecke, Summe der Betraege im Einheitskasten): aendert jemand das Netz selbst, passt sie
    nicht mehr und die Herkunft gilt nicht mehr."""
    b = o.base
    U = getattr(b, '_U', None)
    if U is not None:
        import numpy as np
        return [int(len(U)), round(float(np.abs(np.asarray(U, dtype=np.float64)).sum()), 3)]
    n, s = 0, 0.0
    for p, _c in b:
        n += 1
        for v in p:
            s += abs(v[0]) + abs(v[1]) + abs(v[2])
    return [n, round(s, 3)]


def source(o):
    """Bauplan des Ausgangskoerpers o, wie er jetzt dasteht. -> (Schritte, Name des Schritts, der o liefert)"""
    from . import drawing
    c = o.clone()
    c.hidden = False
    refs = []
    steps = drawing.plan_steps([c], refs)
    return json.loads(json.dumps(steps)), (refs[0] if refs else None)


def stamp(o, uid, src, op, role, main, roles, src_id=None):
    """Herkunft am Netz-Objekt o festhalten. src = (Schritte, Schritt-Name) des Ausgangskoerpers, op = dict(tool, args) ohne id,
    role = was o im Ergebnis des Aufrufs ist, main = die Rolle, deren id der Aufruf als 'id' liefert, roles = alle Rollen."""
    o.params = dict(o.params or {})
    o.params['origin'] = json.dumps(dict(uid=uid, steps=src[0], src=src[1], src_id=src_id, op=op, role=role, main=main,
                                         roles=list(roles), pos=[float(v) for v in o.pos], size=[float(v) for v in o.size],
                                         name=o.name, color=o.color, fp=fingerprint(o)))


def get(o):
    """Herkunft von o - oder None, wenn es keine gibt oder das Netz seither veraendert wurde."""
    s = (getattr(o, 'params', None) or {}).get('origin')
    if not isinstance(s, str) or getattr(o, 'kind', None) != 'mesh':
        return None
    if getattr(o, 'merge_members', None) or getattr(o, 'wrap', None) or getattr(o, 'fillet_src', None) is not None:
        return None
    try:
        d = json.loads(s)
        fp, now = d['fp'], fingerprint(o)
        if int(fp[0]) != now[0] or abs(float(fp[1]) - now[1]) > 1e-4 * max(1.0, abs(now[1])):
            return None
        if not d.get('src') or not isinstance(d.get('steps'), list) or not d.get('op', {}).get('tool'):
            return None
        return d
    except Exception:   # noqa
        return None
