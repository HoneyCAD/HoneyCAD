# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Uebernehmen: das Objekt im Projekt durch seine Teile ersetzen (ein Schritt fuer Strg+Z)"""


def bare(s):
    """Zeichnet HoneyCAD die ganze Figur ohne Kantenlinien (zu viele, nur Gewirr)? Dann bleiben auch die kleineren Teile ohne"""
    import numpy as np
    from hc import fastedges, glrender
    o = s.obj
    if (o.params or {}).get('no_edges'):
        return True
    n = sum(len(g.F) for g in s.figs)
    if n > glrender.EDGE_MAX_TRIS:
        return True
    if n < glrender.EDGE_MAX_LINES / 2:
        return False
    A, c = np.concatenate([g.V[g.F] for g in s.figs]), None
    if s.cols is not None and all(g.src is not None for g in s.figs):
        k = {h: i for i, h in enumerate(dict.fromkeys(s.cols))}
        t = np.array([[int(str(h or s.color).lstrip('#')[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] for h in k])
        c = t[np.array([k[s.cols[i]] for g in s.figs for i in g.src])]
    return fastedges.feature_edges(A, c, max_edges=glrender.EDGE_MAX_LINES) is None and n > 0


def home(app, s):
    """Mitte der Teile auf der Platte: liegen dort andere Objekte, bleiben sie am Platz der Figur"""
    import numpy as np
    return np.array([s.obj.pos[0], s.obj.pos[1], 0.0]) if any(q.id != s.obj.id for q in app.objs) else np.zeros(3)


def to_project(api, s, spread=False, keep_colors=None, laid=False):
    """Sitzung -> neue Objekte im Projekt (ausgewaehlt). keep_colors: Farben des Modells behalten (None: wenn es eigene hat), laid: fuer den Druck ausgerichtet"""
    return put(api, s, make(api, s, spread, keep_colors, laid))


def make(api, s, spread=False, keep_colors=None, laid=False):
    """Die neuen Objekte bauen, das Projekt bleibt noch, wie es ist (darf in einem eigenen Faden laufen)"""
    from hc import scene as sc, threemf
    app = api.app
    if keep_colors is None:
        keep_colors = s.colorful
    rows = s.result(spread, keep_colors, app.plane, s.lay_place(home(app, s)) if laid else None)
    base = (s.name or '').strip()
    new, plain = [], bare(s)
    if spread and not laid:
        rows = [(n, c, A + home(app, s), k) for n, c, A, k in rows]
    for (name, color, A, cols), shield in zip(rows, s.shields):
        o = sc.mesh_from_array(A, color, (base + ' – ' + name) if base else name, cols)
        if plain:
            o.params['no_edges'] = True
        if shield:                                                # Gesicht: der 3MF-Export sperrt dort Stuetzen
            threemf.set_no_support(o, shield)
        o.touch()
        o.aabb()                                                  # gleich hier rechnen: beim Anzeigen wuerde das Fenster darauf warten
        new.append(o)
    return new


def put(api, s, new):
    """Fertige Objekte new anstelle der Figur ins Projekt setzen"""
    app = api.app
    app.push_undo()
    i = next((k for k, q in enumerate(app.objs) if q.id == s.obj.id and s.project in (None, api.project)), None)
    if i is None:                                                 # inzwischen geloescht oder anderes Projekt: die Teile gehen nicht verloren
        app.objs.extend(new)
    else:
        app.objs[i:i + 1] = new
    app.sel = list(new)
    app._selection_changed()
    app.redraw()
    return new
