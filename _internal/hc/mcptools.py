# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Werkzeuge des HoneyCAD-MCP-Servers. Alle laufen im Hauptthread (siehe mcpserver.MainThreadBridge) und benutzen dieselben
Befehle wie die Oberflaeche (Undo, Auswahl, Gruppieren ...), damit der Nutzer alles live sieht und mit Strg+Z zuruecknehmen kann."""
import base64
import contextlib
import io
import math
import os
import time

from . import hollow as hw
from . import scene as sc
from .geom import DEFAULT_PARAMS, PARAM_SPECS, axis_matrix
from .mcpserver import ToolError
from .version import VERSION

MAX_OBJECTS = 2000
SIZE_MIN, SIZE_MAX = 0.01, 5000.0
VIEWS = {'iso': (-50.0, 32.0), 'front': (-90.0, 0.0), 'back': (90.0, 0.0), 'left': (180.0, 0.0), 'right': (0.0, 0.0),
         'top': (-90.0, 89.9), 'bottom': (-90.0, -89.9)}
FILE_EXT = ('.honeycad', '.stl', '.obj', '.glb', '.gltf')
AXES = {'x': 0, 'y': 1, 'z': 2}


def S(props=None, required=()):
    return {'type': 'object', 'properties': props or {}, 'required': list(required)}


VEC3 = {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}
IDS = {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 1, 'maxItems': 500,
       'description': 'IDs der Objekte (aus list_objects)'}
AXIS = {'type': 'string', 'enum': ['x', 'y', 'z']}

TOOLS = []          # (meta, name)
EXTRA = {}          # Werkzeuge von Add-ons (addons.AddonAPI.add_mcp_tool, seit 0.152.0): Name -> wie in TOOLS, 'call' statt 'fn'


def add_extra(name, description, schema, fn, write=True, title=None, addon=''):
    import re
    name = str(name)
    if not re.fullmatch(r'[a-z][a-z0-9_]{2,60}', name):
        raise ValueError('Ungültiger Werkzeugname: %s' % name)
    if any(t['name'] == name for t in TOOLS) or EXTRA.get(name, {}).get('addon', addon) != addon:
        raise ValueError('Das Werkzeug „%s“ gibt es schon.' % name)
    EXTRA[name] = dict(name=name, call=fn, description=description, schema=schema or S(), write=bool(write), title=title or name, addon=addon)


def remove_extra(name, addon=''):
    if EXTRA.get(name, {}).get('addon') == addon:
        del EXTRA[name]


def tool(name, description, schema=None, write=True, title=None):
    def deco(fn):
        TOOLS.append(dict(name=name, fn=fn.__name__, description=description, schema=schema or S(), write=write,
                          title=title or name))
        return fn
    return deco


class McpTools:
    def __init__(self, app):
        self.app = app
        self.readonly = False
        self.by_name = {t['name']: t for t in TOOLS}

    # ------------------------------------------------------------------ Registry
    def has(self, name):
        return name in self.by_name or name in EXTRA

    def schema(self, name):
        return (self.by_name.get(name) or EXTRA[name])['schema']

    def list_tools(self):
        out = []
        for t in TOOLS + [EXTRA[k] for k in sorted(EXTRA)]:
            out.append({'name': t['name'], 'title': t['title'], 'description': t['description'], 'inputSchema': t['schema'],
                        'annotations': {'readOnlyHint': not t['write'], 'destructiveHint': False, 'openWorldHint': False}})
        return out

    def run(self, name, args):
        """Im Hauptthread: Werkzeug ausfuehren."""
        t = self.by_name.get(name) or EXTRA.get(name)
        if t is None:
            raise ToolError('Das Werkzeug „%s“ gibt es nicht mehr (das Add-on wurde ausgeschaltet).' % name)
        if t['write'] and self.readonly:
            raise ToolError('Nur-Lesen-Modus ist aktiv - der Nutzer hat Änderungen für KI gesperrt (Fenster "MCP-Server").')
        app = self.app
        try:
            app.hint('MCP: %s' % name)
        except Exception:   # noqa
            pass
        with self._no_dialogs():
            if 'call' in t:
                try:
                    return t['call'](**args)
                except ValueError as ex:
                    raise ToolError(str(ex))
            return getattr(self, t['fn'])(**args)

    def _addons(self):
        """Add-ons fuer get_scene_info: so weiss die KI, was es noch gibt und was der Nutzer einschalten koennte (seit 0.152.0)"""
        m = getattr(self.app, '_addons', None)
        out = []
        for i in (m.infos.values() if m is not None else ()):
            d = {'name': i.name, 'active': m.is_on(i.key)}
            tl = [k for k, t in EXTRA.items() if t['addon'] == i.key]
            if tl:
                d['mcp_tools'] = sorted(tl)
            elif not d['active'] and i.meta.get('mcp'):
                d['note'] = 'Bringt KI-Werkzeuge mit (%s). Nur der Nutzer kann es einschalten: Optionen > Add-On Manager; danach die Werkzeugliste neu laden.' % i.meta.get('mcp')
            out.append(d)
        return out

    def to_result(self, out):
        if isinstance(out, dict) and '__image__' in out:
            im = out.pop('__image__')
            buf = io.BytesIO()
            im.save(buf, 'PNG')
            return {'content': [{'type': 'text', 'text': self._json(out)},
                                {'type': 'image', 'data': base64.b64encode(buf.getvalue()).decode('ascii'),
                                 'mimeType': 'image/png'}], 'isError': False}
        return {'content': [{'type': 'text', 'text': self._json(out)}], 'isError': False}

    @staticmethod
    def _json(o):
        import json
        return json.dumps(o, ensure_ascii=False, indent=1)

    @contextlib.contextmanager
    def _no_dialogs(self):
        """Modale Dialoge der Oberflaeche duerfen nie blockieren: Fehlermeldungen werden zu ToolError, Rueckfragen = Nein."""
        from tkinter import messagebox as mb
        saved = {n: getattr(mb, n) for n in ('showerror', 'showwarning', 'showinfo', 'askyesno', 'askyesnocancel', 'askokcancel')}
        msgs = []

        def rec(title=None, message=None, **kw):
            msgs.append('%s: %s' % (title, message))
        mb.showerror = rec
        mb.showwarning = rec
        mb.showinfo = lambda *a, **k: None
        mb.askyesno = lambda *a, **k: False
        mb.askyesnocancel = lambda *a, **k: None
        mb.askokcancel = lambda *a, **k: False
        try:
            yield
        finally:
            for n, f in saved.items():
                setattr(mb, n, f)
        if msgs:
            raise ToolError(' | '.join(msgs))

    # ------------------------------------------------------------------ Helfer
    def _obj(self, oid):
        for o in self.app.objs:
            if o.id == oid:
                return o
        raise ToolError('Objekt %s gibt es nicht (list_objects zeigt die gültigen IDs)' % oid)

    def _objs(self, ids):
        seen, out = set(), []
        for i in ids:
            if i in seen:
                continue
            seen.add(i)
            out.append(self._obj(i))
        return out

    @staticmethod
    def _vec(v, name, lo=None, hi=None, n=3):
        if not isinstance(v, (list, tuple)) or len(v) != n:
            raise ToolError('%s braucht %d Zahlen' % (name, n))
        out = []
        for x in v:
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
                raise ToolError('%s: ungültige Zahl %r' % (name, x))
            x = float(x)
            if lo is not None and x < lo:
                raise ToolError('%s: Werte müssen >= %g sein' % (name, lo))
            if hi is not None and x > hi:
                raise ToolError('%s: Werte müssen <= %g sein' % (name, hi))
            out.append(x)
        return out

    @staticmethod
    def _color(c):
        c = str(c).strip()
        if len(c) == 7 and c[0] == '#':
            try:
                int(c[1:], 16)
                return c.lower()
            except ValueError:
                pass
        raise ToolError('color muss wie "#e8554e" aussehen (7 Zeichen, hex)')

    @staticmethod
    def _r(v, n=3):
        return [round(float(x), n) for x in v]

    def _info(self, o, detail=False):
        mn, mx = o.aabb()
        from . import offset as _of
        d = {'id': o.id, 'name': o.name, 'kind': o.kind, 'position': self._r(o.pos), 'size': self._r(_of.actual_size(o)),
             'rotation': self._r(o.rot), 'color': o.color, 'hole': bool(o.hole), 'locked': bool(o.locked),
             'hidden': bool(o.hidden), 'selected': any(q is o for q in self.app.sel),
             'bounds': {'min': self._r(mn), 'max': self._r(mx)}}
        if (o.params or {}).get('painted'):                # Bemalung aus dem Add-on Colorierer (seit 0.152.0)
            d['painted'] = True
        if o.kind not in ('group', 'mesh'):
            d['params'] = {k: (list(v) if isinstance(v, tuple) else v) for k, v in o.params.items() if not k.startswith('_') and k != 'tolg'}
        if any(_of.total(o)):                           # ganze Toleranz: um so viel sind die Masse X, Y, Z groesser (kleiner) als ohne
            d['tolerance_total'] = [round(q, 6) for q in _of.total(o)]
        if abs(_of.offs(o)) > 1e-12:                   # Toleranz (Knoepfe + / - in den Eigenschaften): Versatz je Seite in mm
            v_ = _of.vec(o)                           # (je Achse verschieden: [x, y, z] entlang der eigenen Achsen)
            d['tolerance_offset_per_side'] = round(v_[0], 6) if len(set(v_)) == 1 else [round(q, 6) for q in v_]
        if o.kind == 'text':
            d['fitted_to_surface'] = o.wrap is not None
            d['straight_text_size'] = self._r(sc.text_dims(o))
        if detail:
            if isinstance((o.params or {}).get('mech'), str):           # Generator-Teil: seine Einstellungen (aendern mit update_generator)
                from . import mechgen as mg
                d['generator'] = self._gen_public(mg.get(o)) if mg.fremd(o) is None else {'style': mg.fremd(o)[0], 'addon_off': mg.fremd(o)[1]}
            d['flip'] = list(o.flip)
            d['triangles'] = sum(max(0, len(p) - 2) for p, _c in o.world_polys())
            d['can_ungroup'] = bool(sc.can_split(o))
            if d['can_ungroup']:
                try:
                    d['parts'] = [{'name': q.name, 'kind': q.kind} for q in (sc.split_parts(o) or [])][:100]
                except Exception:   # noqa
                    pass
            if o.kind in sc.BENDABLE and o.params.get('d0'):
                d['straight_tube_size'] = self._r(o.params['d0'])
        return d

    def _after(self, sel=None):
        app = self.app
        if sel is not None:
            app.sel = list(sel)
        app._selection_changed()

    def _check_count(self, extra=1):
        if len(self.app.objs) + extra > MAX_OBJECTS:
            raise ToolError('Zu viele Objekte (Grenze %d)' % MAX_OBJECTS)

    def _params(self, kind, params, o=None):
        allowed = set(DEFAULT_PARAMS.get(kind, {}))
        specs = {s[0]: s for s in PARAM_SPECS.get(kind, [])}
        out = {}
        for k, v in (params or {}).items():
            if k not in allowed:
                raise ToolError('Parameter "%s" gibt es bei %s nicht. Erlaubt: %s' % (k, kind, ', '.join(sorted(allowed)) or '(keine)'))
            if k in ('text', 'font'):
                v = str(v)
                if k == 'text' and (not v or len(v) > 200):
                    raise ToolError('text muss 1-200 Zeichen haben')
            else:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise ToolError('Parameter %s muss eine Zahl sein' % k)
                sp = specs.get(k)
                if sp and isinstance(sp[2], (int, float)):
                    v = max(sp[2], min(sp[3], v))
                    if sp[4]:
                        v = int(round(v))
                    else:
                        v = float(v)
            out[k] = v
        return out

    def _text_width(self, o):
        sc.text_fit_width(o)
        if o.wrap is not None:
            self.app._textfit_refit(o)

    # ------------------------------------------------------------------ Lesen
    @tool('get_scene_info', 'Überblick über die Szene: Version, Größe der Arbeitsfläche, Anzahl Objekte, Auswahl, Kamera, Datei, '
          'Gesamt-Abmessungen und verfügbare Form-Arten. Zuerst aufrufen.', write=False, title='Szene-Überblick')
    def t_scene_info(self):
        app = self.app
        vis = [o for o in app.objs if not o.hidden]
        b = None
        if vis:
            los, his = zip(*(o.aabb() for o in vis))
            b = {'min': self._r([min(l[i] for l in los) for i in range(3)]), 'max': self._r([max(h[i] for h in his) for i in range(3)])}
        cam = app.cam
        return {'app': 'HoneyCAD', 'version': VERSION, 'units': 'mm', 'plane_size': list(app.plane),
                'object_count': len(app.objs), 'selected_ids': [o.id for o in app.sel], 'bounds': b,
                'file': app.path, 'unsaved_changes': bool(app.dirty), 'can_undo': bool(app.undo_stack),
                'can_redo': bool(app.redo_stack),
                'camera': {'yaw': round(cam.yaw, 2), 'pitch': round(cam.pitch, 2), 'distance': round(cam.dist, 2),
                           'target': self._r(cam.target), 'orthographic': bool(cam.ortho)},
                'view_mode': app.view_mode, 'gpu': app.gpu is not None, 'snap_mm': app.snap or 0,
                'shape_kinds': [k for k in DEFAULT_PARAMS if k not in ('group', 'mesh')], 'addons': self._addons(),
                'coordinate_system': 'Z up; position = centre of the bounding box; size = extent in x/y/z; rotation = Euler degrees'}

    @tool('list_objects', 'Alle Objekte der Szene mit ID, Name, Art, Position (Mitte), Größe, Drehung, Farbe, Loch/gesperrt/versteckt, '
          'Begrenzungsbox und Parametern.', S({'include_hidden': {'type': 'boolean', 'description': 'auch versteckte Objekte (Standard true)'}}),
          write=False, title='Objekte auflisten')
    def t_list_objects(self, include_hidden=True):
        objs = [o for o in self.app.objs if include_hidden or not o.hidden]
        return {'count': len(objs), 'objects': [self._info(o) for o in objs]}

    @tool('get_object', 'Alle Einzelheiten eines Objekts (inkl. Dreiecksanzahl, Teile einer Gruppe, Rohr-Maße).',
          S({'id': {'type': 'integer'}}, ['id']), write=False, title='Objekt-Details')
    def t_get_object(self, id):
        return self._info(self._obj(id), detail=True)

    @tool('list_shapes', 'Alle Form-Arten (kind) mit Standardgröße, Parametern und deren Grenzen - zum Bauen mit add_shape.',
          write=False, title='Formen auflisten')
    def t_list_shapes(self):
        seen, out = set(), []
        for cat, lib in sc.CATEGORIES:
            for (label, kind, params, size, color), folder in sc.walk_entries(lib):
                specs = [{'key': s[0], 'label': s[1], 'min': s[2], 'max': s[3], 'integer': bool(s[4])}
                         for s in PARAM_SPECS.get(kind, []) if not s[0].endswith('_mm') and not s[0].startswith('tb_')]
                out.append({'kind': kind, 'label': label, 'category': cat, 'folder': folder, 'default_size': list(size), 'default_color': color,
                            'default_params': dict(DEFAULT_PARAMS.get(kind, {}), **params), 'parameters': specs})
        return {'shapes': out, 'note': 'kind="group"/"mesh" entstehen nur durch gruppieren bzw. importieren. Einträge mit kind="mech" '
                'sind Generatoren (default_params.style): bauen mit add_generator, Einstellungen mit list_generators.'}

    @tool('list_fonts', 'Installierte Schriften für Text-Objekte.', write=False, title='Schriften')
    def t_list_fonts(self):
        from .textgen import font_names
        return {'fonts': font_names()}

    @tool('measure', 'Begrenzungsbox (min/max/Mitte/Größe) der angegebenen Objekte oder der ganzen Szene; bei mehreren Objekten '
          'zusätzlich Abstände und Überlappungen der Begrenzungsboxen paarweise.',
          S({'ids': {'type': 'array', 'items': {'type': 'integer'}, 'maxItems': 500}}), write=False, title='Messen')
    def t_measure(self, ids=None):
        objs = self._objs(ids) if ids else [o for o in self.app.objs if not o.hidden]
        if not objs:
            return {'empty': True}
        bbs = [o.aabb() for o in objs]
        mn = [min(b[0][i] for b in bbs) for i in range(3)]
        mx = [max(b[1][i] for b in bbs) for i in range(3)]
        out = {'min': self._r(mn), 'max': self._r(mx), 'center': self._r([(mn[i] + mx[i]) / 2 for i in range(3)]),
               'size': self._r([mx[i] - mn[i] for i in range(3)])}
        if 2 <= len(objs) <= 40:
            pairs = []
            for i in range(len(objs)):
                for j in range(i + 1, len(objs)):
                    a, b = bbs[i], bbs[j]
                    gap = [max(a[0][k] - b[1][k], b[0][k] - a[1][k], 0.0) for k in range(3)]
                    pairs.append({'a': objs[i].id, 'b': objs[j].id, 'gap_per_axis': self._r(gap),
                                  'bounding_boxes_overlap': all(g <= 1e-9 and a[0][k] < b[1][k] and b[0][k] < a[1][k]
                                                                for k, g in enumerate(gap))})
            out['pairs'] = pairs
        return out

    @tool('screenshot', 'Rendert ein Bild der Szene (PNG), ohne die Ansicht des Nutzers zu verändern. view: current (Ansicht des Nutzers), '
          'iso, front, back, left, right, top, bottom. Standardmäßig wird auf alle (oder die gewählten) Objekte eingepasst.',
          S({'view': {'type': 'string', 'enum': ['current', 'iso', 'front', 'back', 'left', 'right', 'top', 'bottom']},
             'width': {'type': 'integer'}, 'height': {'type': 'integer'},
             'fit': {'type': 'boolean', 'description': 'auf die Objekte einpassen (Standard true, bei view=current false)'},
             'only_ids': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'nur diese Objekte anzeigen'},
             'highlight_selection': {'type': 'boolean'}}), write=False, title='Bild der Szene')
    def t_screenshot(self, view='iso', width=900, height=600, fit=None, only_ids=None, highlight_selection=False):
        from . import render
        app = self.app
        width = max(200, min(1600, int(width)))
        height = max(150, min(1200, int(height)))
        objs = [o for o in app.objs if not o.hidden]
        if only_ids:
            keep = {o.id for o in self._objs(only_ids)}
            objs = [o for o in objs if o.id in keep]
        cam = render.Camera()
        cam.yaw, cam.pitch, cam.dist = app.cam.yaw, app.cam.pitch, app.cam.dist
        cam.target = list(app.cam.target)
        cam.ortho, cam.fov = app.cam.ortho, app.cam.fov
        if view != 'current':
            cam.yaw, cam.pitch = VIEWS[view]
        cam.set_size(width, height)
        if fit is None:
            fit = view != 'current'
        if fit and objs:
            sel = [o for o in objs if any(q is o for q in app.sel)] if highlight_selection and app.sel else objs
            sel = sel or objs
            los, his = zip(*(o.aabb() for o in sel))
            cam.fit([min(l[i] for l in los) for i in range(3)], [max(h[i] for h in his) for i in range(3)])
            cam.set_size(width, height)
        teile = app._deform_vis(list(objs)) if not only_ids else list(objs)                      # Deformer-Modus: verformte Vorschau zeigen
        vis = app._display_objs(teile)
        sel_ids = {o.id for o in app.sel} if highlight_selection else set()
        pm = max(app.plane)
        step = app.grid_step or (5 if pm <= 50 else 10 if pm <= 400 else 50)
        if app.gpu is not None:
            g = app.gpu
            g.hole_alpha = 115 if app.hole_transparent else 255
            g.auto_hide_minor = True
            g.wire = app.wire
            g.vmode = {'clay': 1, 'overhang': 2, 'backface': 3}.get(app.view_mode, 0)
            g.xray = app.view_mode == 'xray'
            g.draw_edges = bool(app.edges_var.get())
            g.interacting = False
            g.decals = []
            if app.shadow_var.get() and app.view_mode != 'wire':
                d = app._shadow_decal(teile)                 # (wie in der Ansicht: jedes Teil wirft seinen eigenen Schatten)
                if d:
                    g.decals = [d]
            img = g.render(cam, vis, sel_ids, app.plane, step).convert('RGB')
            app.request_redraw()
        else:
            app.renderer.hole_alpha = 115 if app.hole_transparent else 255
            img = app.renderer.render_pil(cam, vis, sel_ids, app.plane, step, ss=1, lod=False, regions=None).convert('RGB')
        return {'__image__': img, 'view': view, 'width': img.width, 'height': img.height, 'objects_shown': len(objs),
                'camera': {'yaw': round(cam.yaw, 1), 'pitch': round(cam.pitch, 1), 'distance': round(cam.dist, 1)}}

    @tool('list_files', 'Dateien im Modell-Ordner (Ordner "Modelle" im HoneyCAD-Ordner): .honeycad, .stl, .obj, .glb, .gltf. '
          'Dateizugriffe der Werkzeuge sind auf diesen Ordner beschränkt.', write=False, title='Dateien')
    def t_list_files(self):
        from .ui import MODEL_DIR
        out = []
        if os.path.isdir(MODEL_DIR):
            for root, _dirs, files in os.walk(MODEL_DIR):
                for f in sorted(files):
                    if f.lower().endswith(FILE_EXT):
                        p = os.path.join(root, f)
                        out.append({'file': os.path.relpath(p, MODEL_DIR).replace('\\', '/'), 'bytes': os.path.getsize(p)})
                if len(out) > 500:
                    break
        return {'folder': MODEL_DIR, 'files': out}

    # ------------------------------------------------------------------ Bauen / Aendern
    @tool('add_shape', 'Fügt ein neues Objekt hinzu. kind z. B. box, cylinder, sphere, cone, pyramid, wedge, roof, dome, torus, tube, star, '
          'heart, rbox, paraboloid, roundroof, icosa, gear, text (siehe list_shapes). position = Mitte [x,y,z]; ohne z liegt das '
          'Objekt auf der Arbeitsfläche; ganz ohne position wird ein freier Platz gewählt.',
          S({'kind': {'type': 'string'}, 'name': {'type': 'string'}, 'position': {'type': 'array', 'items': {'type': 'number'},
             'minItems': 2, 'maxItems': 3}, 'size': VEC3, 'rotation': VEC3, 'color': {'type': 'string'}, 'hole': {'type': 'boolean'},
             'params': {'type': 'object', 'description': 'z. B. {"sides": 6} bei cylinder/cone/tube, {"text": "Hallo", "font": "arial"} bei text'}},
            ['kind']), title='Form hinzufügen')
    def t_add_shape(self, kind, name=None, position=None, size=None, rotation=None, color=None, hole=False, params=None):
        app = self.app
        if kind == 'spring':                                     # seit 0.94.0 nicht mehr angeboten (alte Projekte zeigen sie weiter)
            raise ToolError('Die alte Form "spring" (Feder) gibt es nicht mehr. Federn kommen jetzt aus dem Ordner "Federn" im Reiter "Generator" '
                            '(Druck-, Kegel-, Zug-, Schenkel-, Spiral-, Blatt-, Wellen-, Mäander- und Planarfeder).')
        if kind in ('group', 'mesh') or kind not in DEFAULT_PARAMS:
            raise ToolError('Unbekannte Form-Art "%s". Erlaubt: %s' % (kind, ', '.join(k for k in DEFAULT_PARAMS if k not in ('group', 'mesh', 'spring'))))
        self._check_count()
        entry = next((e for e in sc.all_entries() if e[1] == kind), None)
        dsize = list(entry[3]) if entry else [20.0, 20.0, 20.0]
        dcol = entry[4] if entry else '#e8554e'
        dpar = dict(entry[2]) if entry else {}
        dpar.update(self._params(kind, params))
        sz = self._vec(size, 'size', SIZE_MIN, SIZE_MAX) if size else dsize
        rot = self._vec(rotation, 'rotation') if rotation else [0.0, 0.0, 0.0]
        col = self._color(color) if color else dcol
        o = sc.Obj(kind, (0.0, 0.0, sz[2] / 2.0), sz, rot, col, bool(hole), dpar, name or sc.NAMES.get(kind, kind))
        if kind == 'text' and not size:
            self._text_width(o)
        o.touch()
        if position:
            p = self._vec(position, 'position', n=len(position)) if len(position) in (2, 3) else None
            if p is None:
                raise ToolError('position braucht 2 oder 3 Zahlen')
            o.pos[0], o.pos[1] = p[0], p[1]
            if len(p) == 3:
                o.pos[2] = p[2]
            else:
                o.pos[2] += 0.0
                mn, _mx = o.aabb()
                o.pos[2] -= mn[2]                              # auf die Arbeitsfläche setzen
        else:
            k = 0
            at = (0.0, 0.0)
            while any(abs(q.pos[0] - at[0]) < 1 and abs(q.pos[1] - at[1]) < 1 for q in app.objs) and k < 60:
                k += 1
                at = (k * 10.0, 0.0)
            o.pos[0], o.pos[1] = at
            mn, _mx = o.aabb()
            o.pos[2] -= mn[2]
        o.touch()
        app.push_undo()
        app.objs.append(o)
        self._after([o])
        return self._info(o, True)

    @tool('update_object', 'Ändert Eigenschaften eines Objekts: name, position (Mitte), size, rotation, color, hole, hidden, locked, params. '
          'Nur angegebene Felder werden geändert. Bei Gruppen/Importen skaliert size das ganze Objekt.',
          S({'id': {'type': 'integer'}, 'name': {'type': 'string'}, 'position': VEC3, 'size': VEC3, 'rotation': VEC3,
             'color': {'type': 'string'}, 'hole': {'type': 'boolean'}, 'hidden': {'type': 'boolean'}, 'locked': {'type': 'boolean'},
             'params': {'type': 'object'}}, ['id']), title='Objekt ändern')
    def t_update_object(self, id, name=None, position=None, size=None, rotation=None, color=None, hole=None, hidden=None,
                        locked=None, params=None):
        o = self._obj(id)
        new_pos = self._vec(position, 'position') if position else None
        new_size = self._vec(size, 'size', SIZE_MIN, SIZE_MAX) if size else None
        new_rot = self._vec(rotation, 'rotation') if rotation else None
        new_col = self._color(color) if color else None
        new_par = self._params(o.kind, params) if params else None
        if params and o.kind in ('group', 'mesh'):
            raise ToolError('Gruppen und Importe haben keine Parameter')
        if o.locked and (new_pos or new_size or new_rot or new_par) and locked is not False:
            raise ToolError('Objekt ist gesperrt - zuerst locked=false setzen')
        self.app.push_undo()
        if name is not None:
            o.name = str(name)[:80]
        if hole is not None:
            o.hole = bool(hole)
        if hidden is not None:
            o.hidden = bool(hidden)
        if locked is not None:
            o.locked = bool(locked)
        if new_col:
            o.set_color(new_col)
        if new_par:
            if o.kind in sc.BENDABLE and (o.params.get('bends') or o.params.get('twists')):
                base = sc.tube_snapshot(o)
                o.params.update(new_par)
                sc.tube_rebase(o, base)
            else:
                o.params.update(new_par)
        if new_size:
            from . import offset as _of
            o.size = [max(0.1, v - 2.0 * d) for v, d in zip(new_size, _of.vec(o))]    # mit Toleranz: 'size' meint die wirkliche Groesse (wie B/T/H)
        if new_rot:
            o.rot = new_rot
        if new_pos:
            o.pos = new_pos
        if o.kind == 'text' and not new_size and (params and ('text' in params or 'font' in params)):
            self._text_width(o)
        o.touch()
        self._after()
        return self._info(o, True)

    @tool('move_objects', 'Verschiebt Objekte relativ um [dx,dy,dz] mm.', S({'ids': IDS, 'offset': VEC3}, ['ids', 'offset']),
          title='Verschieben')
    def t_move_objects(self, ids, offset):
        objs = self._unlocked(self._objs(ids))
        d = self._vec(offset, 'offset')
        self.app.push_undo()
        for o in objs:
            for i in range(3):
                o.pos[i] += d[i]
            o.touch()
        self._after()
        return {'moved': [o.id for o in objs]}

    @tool('rotate_objects', 'Dreht Objekte um eine Weltachse (x/y/z) um einen Winkel in Grad. pivot: selection_center (Standard, alle '
          'zusammen), each_center (jedes um seine Mitte) oder ein Punkt [x,y,z].',
          S({'ids': IDS, 'axis': AXIS, 'degrees': {'type': 'number'},
             'pivot': {'description': 'selection_center | each_center | [x,y,z]'}}, ['ids', 'axis', 'degrees']), title='Drehen')
    def t_rotate_objects(self, ids, axis, degrees, pivot='selection_center'):
        objs = self._unlocked(self._objs(ids))
        Rw = axis_matrix(AXES[axis], float(degrees))
        piv = None
        if isinstance(pivot, list):
            piv = self._vec(pivot, 'pivot')
        elif pivot == 'selection_center' or pivot is None:
            piv = self._center(objs)
        elif pivot != 'each_center':
            raise ToolError('pivot: selection_center, each_center oder [x,y,z]')
        self.app.push_undo()
        for o in objs:
            sc.rotate_obj(o, Rw, piv if piv is not None else self._center([o]))
        self._after()
        return {'rotated': [o.id for o in objs], 'objects': [self._info(o) for o in objs[:50]]}

    @tool('scale_objects', 'Skaliert Objekte um einen Faktor (Zahl oder [fx,fy,fz]) um die gemeinsame Mitte (about=selection_center) '
          'oder jedes um seine eigene Mitte (each_center) bzw. so, dass die Unterkante auf der Platte bleibt (each_base).',
          S({'ids': IDS, 'factor': {'type': ['number', 'array'], 'items': {'type': 'number'}},
             'about': {'type': 'string', 'enum': ['selection_center', 'each_center', 'each_base']}}, ['ids', 'factor']),
          title='Skalieren')
    def t_scale_objects(self, ids, factor, about='selection_center'):
        objs = self._unlocked(self._objs(ids))
        f = self._vec(factor, 'factor', 0.001, 1000.0) if isinstance(factor, list) else [float(factor)] * 3
        if not isinstance(factor, list) and not (0.001 <= f[0] <= 1000.0):
            raise ToolError('factor muss zwischen 0.001 und 1000 liegen')
        c = self._center(objs)
        self.app.push_undo()
        for o in objs:
            mn, mx = o.aabb()
            ns = [max(SIZE_MIN, min(SIZE_MAX, o.size[i] * f[i])) for i in range(3)]
            if about == 'selection_center':
                for i in range(3):
                    o.pos[i] = c[i] + (o.pos[i] - c[i]) * f[i]
            o.size = ns
            o.touch()
            if about == 'each_base':
                mn2, _ = o.aabb()
                o.pos[2] += mn[2] - mn2[2]
                o.touch()
        self._after()
        return {'scaled': [o.id for o in objs], 'objects': [self._info(o) for o in objs[:50]]}

    @tool('delete_objects', 'Löscht Objekte.', S({'ids': IDS}, ['ids']), title='Löschen')
    def t_delete_objects(self, ids):
        objs = self._objs(ids)
        rm = {o.id for o in objs}
        self.app.push_undo()
        self.app.objs = [o for o in self.app.objs if o.id not in rm]
        self._after([o for o in self.app.sel if o.id not in rm])
        return {'deleted': sorted(rm), 'remaining': len(self.app.objs)}

    @tool('duplicate_objects', 'Dupliziert Objekte count-mal; jede Kopie wird um offset weiter verschoben (Reihe/Muster).',
          S({'ids': IDS, 'count': {'type': 'integer'}, 'offset': VEC3}, ['ids']), title='Duplizieren')
    def t_duplicate_objects(self, ids, count=1, offset=None):
        objs = self._objs(ids)
        count = max(1, min(100, int(count)))
        d = self._vec(offset, 'offset') if offset else [0.0, 0.0, 0.0]
        self._check_count(len(objs) * count)
        self.app.push_undo()
        new = []
        for k in range(1, count + 1):
            for o in objs:
                c = o.clone(new_id=True)
                for i in range(3):
                    c.pos[i] += d[i] * k
                c.touch()
                self.app.objs.append(c)
                new.append(c)
        self._after(new[-len(objs):])
        return {'new_ids': [o.id for o in new]}

    @tool('select_objects', 'Wählt Objekte aus (leere Liste = Auswahl aufheben); der Nutzer sieht die Auswahl im Fenster.',
          S({'ids': {'type': 'array', 'items': {'type': 'integer'}, 'maxItems': 500}}, ['ids']), title='Auswählen')
    def t_select_objects(self, ids):
        objs = self._objs(ids)
        self._after(objs)
        return {'selected': [o.id for o in objs]}

    @tool('group_objects', 'Gruppiert mindestens 2 Objekte zu einem Körper: Löcher (hole=true) werden von den Körpern abgezogen. merge=true '
          'verschmilzt alles zu EINEM Objekt in der Farbe des ersten.', S({'ids': {'type': 'array', 'items': {'type': 'integer'},
          'minItems': 2, 'maxItems': 500}, 'merge': {'type': 'boolean'}}, ['ids']), title='Gruppieren')
    def t_group_objects(self, ids, merge=False):
        objs = self._objs(ids)
        if len(objs) < 2:
            raise ToolError('Mindestens 2 verschiedene Objekte nötig')
        app = self.app
        app.sel = list(objs)
        app.cmd_group(merge=bool(merge))
        # (nicht an der Laenge des Rueckgaengig-Stapels pruefen: der ist auf 60 Schritte begrenzt)
        if len(app.sel) != 1 or app.sel[0] in objs:
            raise ToolError('Gruppieren hat kein Ergebnis geliefert (ein Loch entfernt alles, oder der Nutzer hat abgebrochen)')
        return self._info(app.sel[0], True)

    @tool('ungroup_object', 'Trennt eine Gruppe / ein zusammengefügtes Objekt wieder in seine Teile.', S({'id': {'type': 'integer'}}, ['id']),
          title='Trennen')
    def t_ungroup_object(self, id):
        o = self._obj(id)
        if not sc.can_split(o):
            raise ToolError('Das Objekt ist keine Gruppe')
        self.app.sel = [o]
        self.app.cmd_ungroup()
        return {'new_ids': [q.id for q in self.app.sel]}

    @tool('separate_mesh', 'Zerlegt ein importiertes Netz in seine zusammenhängenden Teile (jedes wird ein eigenes Objekt).',
          S({'id': {'type': 'integer'}}, ['id']), title='Netz separieren')
    def t_separate_mesh(self, id):
        o = self._obj(id)
        if o.kind != 'mesh':
            raise ToolError('Nur importierte Netze (kind=mesh) lassen sich separieren')
        self.app.sel = [o]
        self.app.cmd_separate()
        return {'new_ids': [q.id for q in self.app.sel], 'count': len(self.app.sel)}

    @tool('align_objects', 'Richtet mindestens 2 Objekte an einer Achse aus: mode min (alle an die kleinste Kante), mid (Mitte), max.',
          S({'ids': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 2, 'maxItems': 500}, 'axis': AXIS,
             'mode': {'type': 'string', 'enum': ['min', 'mid', 'max']}}, ['ids', 'axis', 'mode']), title='Ausrichten')
    def t_align_objects(self, ids, axis, mode):
        objs = self._unlocked(self._objs(ids))
        if len(objs) < 2:
            raise ToolError('Mindestens 2 Objekte nötig')
        self.app.sel = list(objs)
        self.app.cmd_align(AXES[axis], mode)
        return {'aligned': [o.id for o in objs], 'objects': [self._info(o) for o in objs[:50]]}

    @tool('mirror_objects', 'Spiegelt Objekte an der Mitte der Auswahl entlang einer Achse (x/y/z).', S({'ids': IDS, 'axis': AXIS},
          ['ids', 'axis']), title='Spiegeln')
    def t_mirror_objects(self, ids, axis):
        objs = self._unlocked(self._objs(ids))
        self.app.sel = list(objs)
        self.app.cmd_mirror(AXES[axis])
        return {'mirrored': [o.id for o in objs]}

    @tool('drop_to_plane', 'Setzt Objekte auf die Arbeitsfläche (Unterkante z=0).', S({'ids': IDS}, ['ids']), title='Auf Plane')
    def t_drop_to_plane(self, ids):
        objs = self._unlocked(self._objs(ids))
        self.app.sel = list(objs)
        self.app.cmd_drop()
        return {'dropped': [o.id for o in objs]}

    @tool('dock_objects', 'Andocken (wie Taste S): setzt Objekte mit ihrer Unterseite (lokal -z) auf eine Fläche eines anderen Objekts '
          'oder der Platte. face = Seite des Zielobjekts in dessen eigenem System: top (+z), bottom (-z), right (+x), left (-x), '
          'back (+y), front (-y) - oder point = [x,y,z] auf der Fläche (Welt) mit normal (sonst die Fläche am nächsten Dreieck). '
          'Ohne target: die Platte (z=0, point = Ort). align = [u, v], je min / center / max (Rand der Auswahl bündig innen mit dem '
          'Rand der Fläche bzw. Mitte auf Mitte) oder free (Mitte der Unterseite auf point); u/v der Fläche: liegend u = x-Richtung des '
          'Ziels, v = y; stehend u = waagerecht, v = nach oben. offset = [du, dv] mm dazu. sink = true versenkt (Oberseite in der '
          'Fläche, der Körper steckt im Ziel). parallel = false behält die eigene Drehung um die Normale (sonst Kanten parallel zur Fläche).',
          S({'ids': IDS, 'target': {'type': 'integer'}, 'face': {'type': 'string', 'enum': ['top', 'bottom', 'right', 'left', 'back', 'front']},
             'point': VEC3, 'normal': VEC3,
             'align': {'type': 'array', 'items': {'type': 'string', 'enum': ['min', 'center', 'max', 'free']}, 'minItems': 2, 'maxItems': 2},
             'offset': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2},
             'sink': {'type': 'boolean'}, 'parallel': {'type': 'boolean'}}, ['ids']), title='Andocken')
    def t_dock_objects(self, ids, target=None, face=None, point=None, normal=None, align=None, offset=None, sink=False, parallel=True):
        import numpy as np
        from . import dock
        objs = self._unlocked(self._objs(ids))
        app = self.app
        tgt = None
        if target is not None:
            tgt = self._obj(target)
            if any(o is tgt for o in objs):
                raise ToolError('Das Zielobjekt darf nicht selbst angedockt werden')
        if face is not None and tgt is None:
            raise ToolError('face braucht ein target (Zielobjekt)')
        if face is None and point is None and tgt is not None:
            face = 'top'
        al = tuple(align) if align is not None else (('center', 'center') if face is not None else ('free', 'free'))
        off = tuple(float(v) for v in (offset or (0.0, 0.0)))
        if tgt is None:                                          # Platte
            P = np.asarray(self._vec(point, 'point') if point is not None else list(self._center(objs)[:2]) + [0.0], dtype=np.float64)
            P[2] = 0.0
            n = np.array([0.0, 0.0, 1.0])
            axes = (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]))
            bounds = None
            al = ('free', 'free')
        else:
            if face is not None:
                P, n = dock.support_face(tgt, face)
                if point is not None:                            # Ort auf dieser Seite vorgegeben: in die Ebene legen
                    q = np.asarray(self._vec(point, 'point'), dtype=np.float64)
                    P = q - float((q - P) @ n) * n
            else:
                q = np.asarray(self._vec(point, 'point'), dtype=np.float64)
                if normal is not None:
                    n = np.asarray(self._vec(normal, 'normal'), dtype=np.float64)
                    n = n / (np.linalg.norm(n) or 1.0)
                    hit = dock.raycast(q + n * 1.0, -n, [tgt])
                    if hit is None:
                        raise ToolError('point liegt nicht auf dem Zielobjekt (kein Treffer entlang -normal)')
                    P = hit['P']
                else:
                    e = dock._entry(tgt)
                    d_ = np.abs((e['N'] * (q - e['A'][:, 0])).sum(1)) + np.linalg.norm(e['A'].mean(1) - q, axis=1) * 1e-3
                    k = int(np.argmin(d_))
                    n = e['N'][k].copy()
                    P = q - float((q - e['A'][k, 0]) @ n) * n
            hit = dock.raycast(P + n * 0.5, -n, [tgt])
            fc = dock.face(tgt, hit['k']) if hit is not None else None
            axes = dock.face_axes(tgt, n, fc)
            fr = dock.frame_corners(np.asarray(tgt.pos, float), np.asarray(tgt.rot_mat(), float),
                                    *[np.asarray(v, float) for v in app._hull_frame(tgt)])
            bounds = tuple((float((fr @ ax).min()), float((fr @ ax).max())) for ax in axes)
        frames = [app._dock_frame(o) for o in objs]
        try:
            res, info = dock.place_exact(frames, 0, P, n, axes, al, bounds, off, bool(sink) and tgt is not None, bool(parallel))
        except ValueError as ex:
            raise ToolError(str(ex))
        from .geom import euler_from_matrix
        app.push_undo()
        for o, (pos, R) in zip(objs, res):
            o.pos = [round(float(v), 6) + 0.0 for v in pos]
            o.rot = list(euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R)))
            o.touch()
        self._after()
        app._dock_vergessen()
        return {'docked': [o.id for o in objs], 'target': tgt.id if tgt is not None else 'plate', 'contact_point': self._r(info['foot']),
                'normal': self._r(n), 'u': self._r(axes[0]), 'v': self._r(axes[1]), 'sink': bool(sink) and tgt is not None,
                'objects': [self._info(o) for o in objs[:50]]}

    @tool('repeat_objects', 'Duplikation (wie Taste O): macht aus der Auswahl eine Reihe oder einen Kreis gleicher Stücke. count = Stück '
          'insgesamt (mit Original). mode "row": entlang axis (x, y, z, auch -x, -y, -z), Stück an Stück mit gap mm Abstand (Vorgabe 0). '
          'mode "circle": um die Achse axis durch pivot (Vorgabe Mitte der Auswahl), angle_step Grad je Stück; ohne angle_step werden '
          'die Stücke gleichmäßig auf den ganzen Kreis verteilt.',
          S({'ids': IDS, 'mode': {'type': 'string', 'enum': ['row', 'circle']}, 'axis': {'type': 'string', 'enum': ['x', 'y', 'z', '-x', '-y', '-z']},
             'count': {'type': 'integer', 'minimum': 2, 'maximum': 500}, 'gap': {'type': 'number'}, 'angle_step': {'type': 'number'}, 'pivot': VEC3},
            ['ids', 'axis', 'count']), title='Duplikation')
    def t_repeat_objects(self, ids, axis, count, mode='row', gap=0.0, angle_step=None, pivot=None):
        import numpy as np
        from . import dupl
        objs = self._unlocked(self._objs(ids))
        count = max(2, min(dupl.MAX_N, int(count)))
        self._check_count(len(objs) * (count - 1))
        if dupl.tri_count(objs) * count > dupl.MAX_TRIS:
            raise ToolError('Zu viele Dreiecke - weniger Stücke nehmen')
        i = 'xyz'.index(axis[-1])
        a = np.eye(3)[i] * (-1.0 if axis[0] == '-' else 1.0)
        mn, mx = dupl.box_of(objs)
        if mode == 'row':
            step = float(mx[i] - mn[i]) + float(gap)
            if step < 0.01:
                raise ToolError('gap ist zu klein: die Stücke lägen aufeinander')
            new, res = dupl.copies_lin(objs, a * step, count - 1), {'step_mm': round(step, 4)}
        else:
            P = np.asarray(self._vec(pivot, 'pivot') if pivot is not None else 0.5 * (mn + mx), dtype=np.float64)
            step = float(angle_step) if angle_step is not None else 360.0 / count
            if not 0.01 <= abs(step) <= 360.0:
                raise ToolError('angle_step muss zwischen 0.01 und 360 Grad liegen')
            new, res = dupl.copies_rot(objs, P, a, step, count - 1), {'step_degrees': round(step, 4), 'pivot': self._r(P)}
        self.app.push_undo()
        self.app.objs.extend(new)
        self._after(list(objs) + new)
        return dict(res, new_ids=[o.id for o in new])

    @tool('extend_objects', 'Erweitert Objekte durchgehend (wie Taste O mit Shift) statt sie zu kopieren oder zu strecken: der Querschnitt wird an einer '
          'passenden Stelle fortgesetzt, Wände, Löcher und Enden behalten ihr Maß. Entweder length (mm, > 0) entlang axis (x, y, z, -x, -y, '
          '-z = Ende, das wächst) oder angle (Grad, Vorzeichen = Drehrichtung) um axis durch pivot (Vorgabe Mitte der Auswahl). '
          'repeats = k: statt length ein erkanntes Muster (Lochreihe, Zähne, Gewinde) um k ganze Teilungen fortsetzen.',
          S({'ids': IDS, 'axis': {'type': 'string', 'enum': ['x', 'y', 'z', '-x', '-y', '-z']}, 'length': {'type': 'number'},
             'repeats': {'type': 'integer', 'minimum': 1, 'maximum': 1000}, 'angle': {'type': 'number'}, 'pivot': VEC3}, ['ids', 'axis']),
          title='Durchgehend erweitern')
    def t_extend_objects(self, ids, axis, length=None, repeats=None, angle=None, pivot=None):
        import numpy as np
        from . import dupl
        objs = self._unlocked(self._objs(ids))
        if any(o.kind == 'image' for o in objs):
            raise ToolError('Bilder lassen sich nicht erweitern')
        if sum(v is not None for v in (length, repeats, angle)) != 1:
            raise ToolError('Genau eins von length, repeats oder angle angeben')
        i, sg = 'xyz'.index(axis[-1]), -1 if axis[0] == '-' else 1
        a = np.eye(3)[i]
        res = {}
        try:
            if angle is None:
                pl = dupl.plan_lin(objs, a, sg, pattern=repeats is not None)
                if repeats is not None and not pl.get('pattern'):
                    raise ToolError('Kein Muster gefunden, das sich entlang dieser Achse mindestens dreimal wiederholt')
                new = dupl.extend_lin(objs, pl, float(length or 0.0), int(repeats) if repeats is not None else None)
                if repeats is not None:
                    res['pattern_mm'] = round(pl['pattern']['p'], 4)
            else:
                mn, mx = dupl.box_of(objs)
                P = np.asarray(self._vec(pivot, 'pivot') if pivot is not None else 0.5 * (mn + mx), dtype=np.float64)
                new = dupl.extend_rot(objs, dupl.plan_rot(objs, P, a), float(angle) * sg)
                res['pivot'] = self._r(P)
        except dupl.DuplError as ex:
            raise ToolError(str(ex))
        self.app.push_undo()
        base = {id(o): k for k, o in enumerate(objs)}
        self.app.objs = [new[base[id(o)]] if id(o) in base else o for o in self.app.objs]
        self._after(new)
        return dict(res, objects=[self._info(o) for o in new[:50]])

    @tool('round_edges', 'Rundet alle Kanten der Objekte ab (radius 0.1-5 mm; 0 = Rundung entfernen). steps = Feinheit 1-20. '
          'chamfer = true: Fase statt Rundung (radius = Abstand von der Kante auf beiden Flächen; steps entfällt).',
          S({'ids': IDS, 'radius': {'type': 'number'}, 'steps': {'type': 'integer'}, 'chamfer': {'type': 'boolean'}}, ['ids', 'radius']),
          title='Kanten abrunden')
    def t_round_edges(self, ids, radius, steps=None, chamfer=False):
        objs = self._unlocked(self._objs(ids))
        r = float(radius)
        if r < 0 or r > 5:
            raise ToolError('radius muss zwischen 0 und 5 mm liegen')
        self.app.sel = list(objs)
        self.app.cmd_fillet(r, steps=steps, kind='c' if chamfer else 'r')
        # result sagt ehrlich, wenn das Mass kleiner wurde, Kanten scharf blieben oder nichts ging (seit 0.185.1)
        return {'objects': [self._info(o) for o in self.app.sel[:50]], 'result': self.app._hint_de}

    @tool('hollow_object', 'Höhlt einen Körper aus: Wände gleicher Stärke (wall, 0.2-20 mm) wachsen nach innen, außen bleibt alles gleich. '
          'open_sides = offene Seiten (top, bottom, front, back, left, right; vorn ist -Y; leere Liste = rundum geschlossen; '
          'Vorgabe ["top"]). edges: round oder sharp (innere Kanten). stack_height > 0 macht die Box stapelbar (Kragen oben, Nut unten; '
          'nur mit open_sides ["top"] und wall >= 1.2). frame: world (Seiten, wie man sie sieht) oder object (Seiten im System des '
          'Objekts vor seiner Drehung). wall = 0 entfernt die Aushöhlung. Die Aushöhlung bleibt ein Merkmal des Objekts: beim '
          'Skalieren bleibt die Wand gleich dick (nur ein schräg gedrehter Körper wird zum festen Netz).',
          S({'id': {'type': 'integer'}, 'wall': {'type': 'number'}, 'open_sides': {'type': 'array', 'items': {'type': 'string',
             'enum': list(hw.SIDES)}, 'maxItems': 6}, 'edges': {'type': 'string', 'enum': ['round', 'sharp']},
             'stack_height': {'type': 'number'}, 'frame': {'type': 'string', 'enum': ['world', 'object']}}, ['id', 'wall']),
          title='Aushöhlen')
    def t_hollow_object(self, id, wall, open_sides=None, edges='round', stack_height=0, frame='world'):
        o = self._unlocked([self._obj(id)])[0]
        app = self.app
        if o.hole:
            raise ToolError('Ein Loch lässt sich nicht aushöhlen')
        w = float(wall)
        if w == 0:
            if not o.params.get('shell'):
                raise ToolError('Das Objekt hat keine Aushöhlung, die sich entfernen ließe')
            app.push_undo()
            old = o.base_polys()
            o.params.pop('shell', None)
            o.touch()
            if hasattr(app, '_gpu_forget'):
                app._gpu_forget(old)
            self._after([o])
            return dict(self._info(o, True), hollow=None)
        if w < hw.MIN_WALL or w > 20.0:
            raise ToolError('wall muss zwischen %g und 20 mm liegen (0 = Aushöhlung entfernen)' % hw.MIN_WALL)
        sides = ['top'] if open_sides is None else [s for s in hw.SIDES if s in open_sides]
        sh = float(stack_height or 0)
        if sh and (sh < hw.STACK_MIN_H or sh > hw.STACK_MAX_H):
            raise ToolError('stack_height muss zwischen %g und %g mm liegen (0 = nicht stapelbar)' % (hw.STACK_MIN_H, hw.STACK_MAX_H))
        if sh and sides != ['top']:
            raise ToolError('Stapelbar geht nur, wenn allein die Oberseite offen ist (open_sides ["top"])')
        try:
            new, feat = app.hollow_do(o, w, sides, edges if edges in ('round', 'sharp') else 'round', sh,
                                      'object' if frame == 'object' else 'world')
        except hw.HollowError as ex:
            raise ToolError(str(ex))
        self._after([new])
        return dict(self._info(new, True), hollow={'wall': w, 'open_sides': sides, 'edges': edges, 'stack_height': sh,
                                                   'frame': frame, 'feature': bool(feat)})

    @tool('make_flat_mold', 'Flache Gussform (Hochrelief): schneidet eine oder mehrere 3D-Figuren hinten flach und stellt sie in eine offene '
          'Gießwanne für Silikon. Das ausgehärtete Silikon ist dann die Form für Gips, Wachs oder Schokolade. ids = die Figuren, oder ein Teil '
          'einer schon gemachten flachen Gussform: dann werden deren Einstellungen mit params geändert und alle Teile an ihrer Stelle ersetzt. '
          'params (alles freiwillig): what mold|figs (figs = nur die Figuren ohne Wanne), side front|back|left|right|top|bottom (Schauseite), '
          'turn (Grad im Bild), fit keep|size, size (längste Seite in mm bei fit size), depth (Tiefe höchstens, % der Größe), auto (Schnitt an '
          'der breitesten Stelle), keep (% von vorn bei auto false), back (Platz für Schweif oder Flügel hinter dem Schnitt, % der Größe, 0 = weg), thick '
          '(Mindestdicke), fill (Überhänge auffüllen), count (jede Figur so oft), gap, join pins|one (Figuren einstecken oder aus einem Stück), '
          'tol (Toleranz am Zapfen), shape wave|rect, sil_wall, sil_top, wall, floor, mark, grip, fill_text, density.',
          S({'ids': IDS, 'params': {'type': 'object'}}, ['ids']), title='Flache Gussform')
    def t_make_flat_mold(self, ids, params=None):
        from . import flatbox as fb
        app = self.app
        figs, info = app._fb_resolve(self._objs(ids))
        if not figs:
            raise ToolError('Die Figuren dieser Gussform gibt es nicht mehr' if info else 'Es ist keine Figur gewählt.')
        params = params or {}
        if not isinstance(params, dict):
            raise ToolError('params muss ein Objekt sein, z. B. {"size": 60}')
        for k, v in params.items():
            if k not in fb.DEF or k == 'rot':
                raise ToolError('Einstellung "%s" gibt es nicht. Erlaubt: %s' % (k, ', '.join(q for q in fb.DEF if q != 'rot')))
            if k in fb.LIMITS and not (isinstance(v, (int, float)) and fb.LIMITS[k][0] <= v <= fb.LIMITS[k][1]):
                raise ToolError('%s muss zwischen %g und %g liegen' % ((k,) + tuple(fb.LIMITS[k])))
        d = fb.norm(dict(info.get('defn') or {} if info else app._fb_start(figs), **params))
        for k, v in params.items():
            if isinstance(v, str) and d[k] != v:
                raise ToolError('%s: "%s" gibt es nicht' % (k, v))
        app._flatbox_close()
        try:
            r = fb.make(fb.figuren([q[:4] for q in app._fb_inputs(figs, alle=True)], {}), d, None, app.plane)
        except (fb.FlatError, hw.HollowError) as ex:
            raise ToolError(str(ex))
        app._fb_set = info.get('set') if info else None
        made = app.flatbox_add(figs, r)
        self._after(made)
        return dict(objects=[self._info(o) for o in made], facts=dict(r['facts']), notes=r['notes'], silicone_ml=round(r['sil_ml'], 1),
                    cast_ml=round(r['cast_ml'], 1), params={k: v for k, v in r['d'].items() if k != 'rot'})

    @tool('make_lid', 'Macht einen Deckel für einen oben offenen Körper (vorher hollow_object mit open_sides ["top"]). Der Deckel folgt dem '
          'Umriss und der Öffnung und liegt danach umgedreht (Platte unten) 10 mm rechts neben dem Körper. type: plug (Lippe in der '
          'Öffnung), cap (übergestülpt), both, flat, screw (Gewinde außen), screwin (Gewinde in der Öffnung), bayonet, slide '
          '(Schiebedeckel). options (alle freiwillig): thickness, gap, depth, wall, magnets, magnet_d, magnet_h, magnet_gap, bumps, '
          'bump_h, handle (none/tab/notch), pitch, turns, lugs, bdepth, hinge, hinge_pin, hinge_style (outside/flush/pivot), '
          'hinge_side, latches, latch_back, slide_side, slide_frame, detent, tether, flip, flip_d, thread_std. Antwort: id und lid = '
          'Deckel, body = Körper (neue id, wenn etwas in ihn eingearbeitet wurde: Gewinde, Nuten, Taschen - er ist dann ein festes '
          'Netz), extra = Zubehör (Clips, Halteband), notes = Hinweise.',
          S({'id': {'type': 'integer'}, 'type': {'type': 'string', 'enum': list(hw.LID_TYPES)}, 'options': {'type': 'object'}}, ['id']),
          title='Deckel')
    def t_make_lid(self, id, type='plug', options=None):
        o = self._unlocked([self._obj(id)])[0]
        if o.hole:
            raise ToolError('Ein Loch bekommt keinen Deckel')
        if type not in hw.LID_TYPES:
            raise ToolError('type muss eines von %s sein' % ', '.join(hw.LID_TYPES))
        opts = dict(options or {})
        bad = [k for k in opts if k not in hw.LID_DEFAULTS or k == 'type']
        if bad:
            raise ToolError('Unbekannte options: %s. Erlaubt: %s' % (', '.join(sorted(bad)),
                                                                     ', '.join(k for k in sorted(hw.LID_DEFAULTS) if k != 'type')))
        self._check_count(8)
        try:
            r = self.app.lid_do(o, dict(opts, type=type))
        except hw.HollowError as ex:
            raise ToolError(str(ex))
        self._after([r['lid']])
        return dict(self._info(r['lid'], True), lid=r['lid'].id, body=r['body'].id, body_changed=r['body'] is not o,
                    extra=[x.id for x in r['extra']], extra_names=[x.name for x in r['extra']], notes=r['notes'])

    @tool('add_text_sign', 'Legt ein Text-Schild ab: Buchstaben auf breiteren farbigen Schichten (für mehrfarbigen Druck), als Gruppe. '
          'size = Höhe der Großbuchstaben in mm (1-200). layers = 2 bis 6 Schichten von oben nach unten, die erste sind die '
          'Buchstaben: [{"grow": mm ringsum breiter als die Buchstaben, "height": mm, "color": "#rrggbb", "solid": true = ohne die '
          'Löcher der Buchstaben, "join": round/bevel/miter}]. edge: none/round/chamfer und edge_size für die obere Kante der '
          'Buchstaben. ring = Loch für einen Schlüsselring (ring_d Durchmesser, ring_side left/right/top, ring_along Versatz). '
          'vertical = Buchstaben untereinander. position = Mitte [x,y] oder [x,y,z]; ohne z liegt das Schild auf der Arbeitsfläche.',
          S({'text': {'type': 'string'}, 'font': {'type': 'string'}, 'size': {'type': 'number'}, 'vertical': {'type': 'boolean'},
             'layers': {'type': 'array', 'items': {'type': 'object'}, 'minItems': 1, 'maxItems': 6},
             'edge': {'type': 'string', 'enum': ['none', 'round', 'chamfer']}, 'edge_size': {'type': 'number'},
             'ring': {'type': 'boolean'}, 'ring_d': {'type': 'number'}, 'ring_side': {'type': 'string', 'enum': ['left', 'right', 'top']},
             'ring_along': {'type': 'number'}, 'name': {'type': 'string'},
             'position': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 3}}, ['text']),
          title='Text-Schild')
    def t_add_text_sign(self, text, font=None, size=None, vertical=None, layers=None, edge=None, edge_size=None, ring=None,
                        ring_d=None, ring_side=None, ring_along=None, name=None, position=None):
        from . import textsign as ts
        text = str(text)
        if not text.strip() or len(text) > 80:
            raise ToolError('text muss 1-80 Zeichen haben')
        self._check_count()
        defn = {k: v for k, v in dict(text=text, font=font, size=size, vertical=vertical, layers=layers, edge=edge,
                                      edge_size=edge_size, ring=ring, ring_d=ring_d, ring_side=ring_side,
                                      ring_along=ring_along).items() if v is not None}
        try:
            g, res = ts.make_obj(defn, str(name)[:80] if name else 'Text-Schild')
        except (ts.SignError, hw.HollowError) as ex:
            raise ToolError(str(ex))
        except Exception as ex:   # noqa
            raise ToolError('Das Schild ließ sich nicht aufbauen (%s)' % repr(ex)[:100])
        if position:
            p = self._vec(position, 'position', n=len(position)) if len(position) in (2, 3) else None
            if p is None:
                raise ToolError('position braucht 2 oder 3 Zahlen')
            g.pos[0], g.pos[1] = p[0], p[1]
            if len(p) == 3:
                g.pos[2] = p[2]
            g.touch()
        app = self.app
        app.push_undo()
        app.objs.append(g)
        self._after([g])
        return dict(self._info(g, True), sign=ts.get(g)[0], letters=self._r(res['letters']), notes=res['notes'])

    # ------------------------------------------------------------------ Generatoren (hc.mechgen): Getriebe, Riemen, Schrauben, Federn
    @staticmethod
    def _gen_fields(style):
        """Einstellungen eines Generators aus mechgen.FIELDS -> Liste fuer die KI (Schluessel, Bezeichnung, Art, Grenzen / Auswahl)"""
        from . import mechgen as mg
        out, group = [], ''
        dflt = mg.default(style)
        seen = set()
        for f in mg.all_fields(style):
            if f.get('k') in seen:                               # dieselbe Einstellung steht je nach Zustand zweimal im Fenster
                same = next((q for q in out if f.get('k') is not None and q['key'] == f['k']), None)
                if same is not None and f.get('label') and f['label'] not in same['label'].split(' / '):
                    same['label'] += ' / ' + f['label']          # z. B. Aussen- oder Innendurchmesser: beide Namen nennen
                continue
            seen.add(f.get('k'))
            if f['t'] == 'head':
                group = f['text']
            elif f['t'] == 'slider':
                whole = f['nd'] == 0 and f['unit'] == ''
                out.append({'key': f['k'], 'label': f['label'], 'group': group, 'type': 'integer' if whole else 'number', 'min': f['lo'],
                            'max': f['hi'], 'unit': f['unit'], 'default': dflt[f['k']]})
                if f.get('note'):
                    out[-1]['note'] = f['note']
            elif f['t'] == 'chips':
                out.append({'key': f['k'], 'label': group, 'group': group, 'type': 'choice', 'default': dflt[f['k']],
                            'choices': [{'value': v, 'label': lab} for v, lab in f['items']]})
            elif f['t'] == 'check':
                out.append({'key': f['k'], 'label': f['label'], 'group': group, 'type': 'boolean', 'default': dflt[f['k']]})
            elif f['t'] == 'text':
                out.append({'key': f['k'], 'label': f['label'], 'group': group, 'type': 'string', 'max_length': f.get('max', 2000),
                            'default': dflt[f['k']]})
            elif f['t'] == 'font':
                out.append({'key': f['k'], 'label': f['label'] + ' (' + group + ')', 'group': group, 'type': 'string', 'max_length': 120,
                            'default': dflt[f['k']], 'note': 'Name einer installierten Schrift (list_fonts); leer = passender Vorschlag'})
            elif f['t'] == 'color':
                out.append({'key': f['k'], 'label': f['label'] + ' (' + group + ')', 'group': group, 'type': 'color', 'default': dflt[f['k']]})
        if style not in mg.NO_TOL:
            out.append({'key': 'tol', 'label': 'Toleranz (Spiel)', 'group': 'Toleranz', 'type': 'number', 'min': mg.TOL_MIN, 'max': mg.TOL_MAX,
                        'unit': 'mm', 'default': dflt['tol']})
        out.append({'key': 'fine', 'label': 'Feinheit', 'group': 'Feinheit', 'type': 'choice', 'default': dflt['fine'],
                    'choices': [{'value': v, 'label': lab} for v, lab in mg.FINES]})
        if 'color' not in seen:
            out.append({'key': 'color', 'label': 'Farbe', 'group': 'Farbe', 'type': 'color', 'default': dflt['color']})
        if 'img' in dflt:                                        # Bild der Verzierung oder fuer das Relief: als Datei aus dem Modell-Ordner
            out.append({'key': 'img_file', 'label': 'Bild für das Relief (Datei im Modell-Ordner: png, jpg, bmp, gif, webp, tif; "" = Bild entfernen)',
                        'group': 'Verzierung der Außenwand' if style == 'vase' else 'Bild', 'type': 'file', 'default': ''})
        return out

    @staticmethod
    def _gen_public(d):
        """Einstellungen fuer die Antwort: das Bild einer Vase (grosser Text) wird nicht mitgeschickt, nur ob eines da ist"""
        if 'img' not in d:
            return d
        out = {k: v for k, v in d.items() if k != 'img'}
        out['has_image'] = bool(d['img'])
        return out

    def _gen_apply(self, d, params):
        """Einstellungen der Reihe nach setzen (abhaengige Werte ziehen mit, wie im Fenster). Unbekanntes wird abgelehnt."""
        from . import mechgen as mg
        if params is None:
            return d
        if not isinstance(params, dict):
            raise ToolError('params muss ein Objekt sein, z. B. {"turns": 6}')
        fields = {f['key']: f for f in self._gen_fields(d['style'])}
        first = {f['k'] for f in mg.all_fields(d['style']) if f.get('first')}        # bestimmt andere Werte mit (Art des Wuerfels): zuerst setzen
        ranged = {f['k']: f for f in mg.all_fields(d['style']) if f.get('range')}    # Grenzen haengen von anderen ab: zuletzt
        for k, v in sorted(params.items(), key=lambda p: (p[0] not in first, p[0] in ranged)):
            f = fields.get(k)
            if f is None:
                raise ToolError('Einstellung "%s" gibt es bei %s nicht. Erlaubt: %s (siehe list_generators)' % (k, d['style'], ', '.join(fields)))
            if f['type'] == 'file':                              # Bild der Vase oder des Reliefs aus dem Modell-Ordner laden
                if not v:
                    d = mg.norm(dict(d, img='', img_name=''))
                    continue
                pth = self._path(str(v), ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp', '.tif', '.tiff'), True)
                try:
                    now = mg.with_image(d, pth)
                except mg.MechError as ex:
                    raise ToolError(str(ex))
                if d['style'] in mg.EXTERN:                      # ebenso: Genanntes gilt mehr als der Vorschlag zum Bild
                    now = mg.norm(dict(now, **{k: d[k] for k in params if k in d and k != 'img_file'}))
                if d['style'] == 'relief':                       # was ausdruecklich genannt ist, gilt mehr als der Vorschlag zum Bild
                    now = mg.norm(dict(now, **{k: d[k] for k in ('bg', 'im_rot', 'im_flip', 'im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b') if k in params}))
                d = now
                continue
            if f['type'] in ('number', 'integer'):
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise ToolError('%s muss eine Zahl sein' % k)
                if not (f['min'] <= v <= f['max']):
                    raise ToolError('%s muss zwischen %g und %g liegen' % (k, f['min'], f['max']))
                v = int(round(v)) if f['type'] == 'integer' else float(v)
                if k in ranged:
                    lo, hi, step = mg.limits(ranged[k], d)
                    if not lo <= v <= hi or abs((v - lo) / step - round((v - lo) / step)) > 1e-9:
                        raise ToolError('%s muss hier zwischen %g und %g liegen (Schritt %g)' % (k, lo, hi, step))
            elif f['type'] == 'choice':
                if v not in [c['value'] for c in f['choices']]:
                    raise ToolError('%s: erlaubt sind %s' % (k, ', '.join(repr(c['value']) for c in f['choices'])))
            elif f['type'] == 'boolean':
                if not isinstance(v, bool):
                    raise ToolError('%s muss true oder false sein' % k)
            elif f['type'] == 'string':
                if not isinstance(v, str):
                    raise ToolError('%s muss ein Text sein' % k)
                if len(v) > f['max_length']:
                    raise ToolError('%s: höchstens %d Zeichen' % (k, f['max_length']))
            elif f['type'] == 'color':
                v = self._color(v)
            d, _again = mg.on_change(d, k, v)
        return d

    def _gen_result(self, o, res):
        return dict(self._info(o, True), generator=self._gen_public(res['defn']), parts=[n for _m, _c, n in res['parts']],
                    facts={lab: val for lab, val in res['facts']}, notes=list(res['notes']))

    @tool('list_generators', 'Parametrische Generatoren: Zahnräder (Planetengetriebe, Schnecke, Kegelräder, Schraubenräder, Zahnstange), '
          'Zahnriemen und Scheiben, Schraube/Mutter mit Gewinde, Loch-Schraube (Schraube als Loch zum Ausschneiden), Federn (Druck-, Kegel-, Zug-, Schenkel-, Spiral-, Blatt-, Wellen-, '
          'Mäander-, Planarfeder), Vase (Grundformen, Muster, Bild als Relief, Ornamente), Haken, Rührbesen für Bohrmaschinen (stir: Bügel oder Blätter, gerade/verdreht, Bogen oder flacher Boden, auf Wunsch geteilt mit Steckern und Ring), Rohradapter (pipe: je Ende Außen- oder Innenmaß des Rohrs, Verjüngung, Anschlag, Biegung), Würfel (dice: W4 bis W30 oder ganzer Satz, Augen oder Zahlen, auf Wunsch gezinkt), Scharniere (Kegel, Stift/Schraube, Aushebe-, Clip-, Rast-, Filmscharnier), Steckverbinder (cn_pin Rastbolzen, cn_hook Rasthaken/Doppelclip, cn_buckle Steckschnalle, cn_fir Tannenbaumclip, cn_rivet Spreizniet, cn_plug Gehäusestecker, cn_button Druckknopf, cn_bayonet Bajonettverschluss, cn_slide Schwalbenschwanz/T-Profil/Puzzle; parts = both/a/b/cut, cut legt die Aussparung als Loch-Objekt ab), Hirth-Verzahnung, QR-Code (text = Inhalt), Text-Großbuchstabe (bigletter: großer Anfangsbuchstabe + Name; auf, bündig oder getrennt mit Stiften), Blindenschrift (text = Inhalt, lang = de/en/fr/es/it/nl/pt; Punkte nach Norm auf einer Platte), Schraubdom (M1-M12: Gewinde, Einsatz, Kernloch, Mutter, Durchgang), Ventilkappe (Auto-, Dunlop-, Presta-Ventil). Ohne style: Übersicht aller Generatoren. Mit style: alle Einstellungen dieses Generators mit '
          'Grenzen, Auswahlwerten und Vorgaben, dazu Beschreibung und Druck-Hinweis - zum Bauen mit add_generator.',
          S({'style': {'type': 'string'}}), write=False, title='Generatoren auflisten')
    def t_list_generators(self, style=None):
        from . import mechgen as mg
        folder = {}                                              # Fundort: Ordner im Reiter "Generator", sonst der Reiter (Blindenschrift: "Spezial")
        for cname, lib in sc.CATEGORIES:
            for e, f in sc.walk_entries(lib):
                if e[1] == 'mech':
                    folder.setdefault(e[2]['style'], f or cname)
        if style is None:
            return {'generators': [{'style': st, 'label': lab, 'folder': folder.get(st), 'description': mg.HELP[st]} for st, lab in mg.STYLES],
                    'note': 'list_generators mit style nennt die Einstellungen; add_generator baut das Teil.'}
        if style not in mg.DEF:
            raise ToolError('Unbekannter Generator "%s". Erlaubt: %s' % (style, ', '.join(st for st, _l in mg.STYLES)))
        return {'style': style, 'label': mg.label(style), 'folder': folder.get(style), 'description': mg.HELP[style], 'printing': mg.PRINT[style],
                'settings': self._gen_fields(style),
                'note': 'Mehrere Teile (Gegenstück) liegen als EIN Objekt im Entwurf; separate_mesh trennt sie. Maße in mm.'}

    @tool('add_generator', 'Baut ein Teil mit einem Generator (style aus list_generators) und legt es ab. params = nur die Einstellungen, die '
          'von der Vorgabe abweichen, z. B. {"turns": 8, "length": 50} bei spr_comp oder {"size": "M8", "mate": true} bei screw. '
          'position = Mitte [x,y] oder [x,y,z]; ohne z steht das Teil auf der Arbeitsfläche. rotation_z dreht es um die Hochachse. '
          'Antwort: Objekt, alle Einstellungen, Kennwerte (facts, z. B. Achsabstand oder Federrate) und Hinweise (notes).',
          S({'style': {'type': 'string'}, 'params': {'type': 'object'}, 'name': {'type': 'string'}, 'rotation_z': {'type': 'number'},
             'position': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 3}}, ['style']),
          title='Generator-Teil hinzufügen')
    def t_add_generator(self, style, params=None, name=None, position=None, rotation_z=None):
        from . import mechgen as mg
        if style not in mg.DEF:
            raise ToolError('Unbekannter Generator "%s". Erlaubt: %s' % (style, ', '.join(st for st, _l in mg.STYLES)))
        self._check_count()
        d = self._gen_apply(mg.norm(mg.default(style)), params)
        try:
            g, res = mg.make_obj(d, str(name)[:80] if name else None)
        except mg.MechError as ex:
            raise ToolError(str(ex))
        except Exception as ex:   # noqa
            raise ToolError('Das Teil ließ sich nicht aufbauen (%s)' % repr(ex)[:100])
        if position is not None:
            if len(position) not in (2, 3):
                raise ToolError('position braucht 2 oder 3 Zahlen')
            p = self._vec(position, 'position', n=len(position))
            g.pos[0], g.pos[1] = p[0], p[1]
            if len(p) == 3:
                g.pos[2] = p[2]
        if rotation_z is not None:
            if isinstance(rotation_z, bool) or not isinstance(rotation_z, (int, float)) or not math.isfinite(rotation_z):
                raise ToolError('rotation_z muss eine Zahl sein')
            g.rot = [0.0, 0.0, float(rotation_z)]
        g.touch()
        app = self.app
        app.push_undo()
        app.objs.append(g)
        self._after([g])
        return self._gen_result(g, res)

    @tool('update_generator', 'Ändert die Einstellungen eines Generator-Teils (von add_generator oder aus dem Reiter "Generator") und baut es an '
          'derselben Stelle neu. params = nur die Einstellungen, die sich ändern. Das Objekt bekommt dabei eine neue ID (steht in der Antwort).',
          S({'id': {'type': 'integer'}, 'params': {'type': 'object'}}, ['id', 'params']), title='Generator-Teil ändern')
    def t_update_generator(self, id, params):
        from . import mechgen as mg
        o = self._obj(id)
        if not mg.is_mech(o):
            raise ToolError('Objekt %s ist kein Generator-Teil (nur Teile aus add_generator bzw. dem Reiter "Generator")' % id)
        if o.locked:
            raise ToolError('Objekt %s ist gesperrt' % id)
        if mg.fremd(o) is not None:
            raise ToolError('Objekt %s gehört zum Add-on "%s", und das ist gerade aus oder fehlt (Optionen > Add-On Manager)' % (id, mg.fremd(o)[1]))
        app = self.app
        if getattr(app, '_mech_win', None) is not None:              # offenes Generator-Fenster erst schliessen (es haelt die alte ID)
            app._mech_close(keep=True)
            o = self._obj(id) if any(q.id == id for q in app.objs) else app.objs[-1]
        d = self._gen_apply(mg.get(o), params)
        try:
            g, res = mg.make_obj(d, o.name)
        except mg.MechError as ex:
            raise ToolError(str(ex))
        except Exception as ex:   # noqa
            raise ToolError('Das Teil ließ sich nicht aufbauen (%s)' % repr(ex)[:100])
        mg.place_like(g, o)
        g.hidden = o.hidden
        g.hole = mg.keep_hole(d, mg.get(o), o.hole)
        g.touch()
        app.push_undo()
        was_sel = any(q is o for q in app.sel)
        app.objs[app.objs.index(o)] = g
        if hasattr(app, '_gpu_forget'):
            try:
                app._gpu_forget(o.base_polys())
            except Exception:   # noqa
                pass
        self._after([g if q is o else q for q in app.sel] if was_sel else None)
        app.request_redraw()
        return dict(self._gen_result(g, res), replaced_id=id)

    @tool('set_tube', 'Röhre, Zylinder (auch Sechskant/Dreieck) oder Quader (kind=tube/cylinder/box) biegen/verdrehen. bends = [[h, bx, by], ...]: Biegung ab Höhe h (mm) um die lokale X/Y-Achse in Grad '
          '(bis ±360). twists = [[h, grad, zone_mm], ...]: Verdrehung ab Höhe h über eine Zone (bis ±720°). twist_end=true: Ende dreht mit. '
          'length = Röhrenlänge. Leere Listen entfernen Biegungen/Verdrehungen. Nicht angegebene Felder bleiben.',
          S({'id': {'type': 'integer'}, 'bends': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3,
             'maxItems': 3}}, 'twists': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3,
             'maxItems': 3}}, 'twist_end': {'type': 'boolean'}, 'length': {'type': 'number'}}, ['id']), title='Röhre biegen/verdrehen')
    def t_set_tube(self, id, bends=None, twists=None, twist_end=None, length=None):
        from . import tubebend as tb
        o = self._obj(id)
        if o.kind not in sc.BENDABLE:
            raise ToolError('Nur für Röhre, Zylinder (auch Sechskant/Dreieck) und Quader (kind=tube/cylinder/box)')
        H = (o.params.get('d0') or o.size)[2]
        if length is not None and not (0.5 <= float(length) <= SIZE_MAX):
            raise ToolError('length muss zwischen 0.5 und %g mm liegen' % SIZE_MAX)
        Hn = float(length) if length is not None else H
        bl = tw = None
        if bends is not None:
            bl = []
            for b in bends:
                h, bx, by = self._vec(b, 'bends')
                if not (0 < h < Hn):
                    raise ToolError('Biegung: h muss zwischen 0 und der Länge (%g) liegen' % Hn)
                bl.append((h, max(-tb.BEND_MAX, min(tb.BEND_MAX, bx)), max(-tb.BEND_MAX, min(tb.BEND_MAX, by))))
        if twists is not None:
            tw = []
            for t in twists:
                h, d, z = self._vec(t, 'twists')
                if not (0 <= h < Hn) or z < 0.5:
                    raise ToolError('Verdrehung: 0 <= h < Länge und zone >= 0.5')
                tw.append((h, max(-tb.TWIST_MAX, min(tb.TWIST_MAX, d)), z))
        self.app.push_undo()
        if length is not None:
            sc.tube_set_length(o, Hn)
        if twist_end is not None:
            base = sc.tube_snapshot(o)
            if twist_end:
                o.params['twist_end'] = True
            else:
                o.params.pop('twist_end', None)
            sc.tube_rebase(o, base)
        if bl is not None or tw is not None:
            sc.tube_set_mods(o, bends=bl, twists=tw)
        self._after()
        return self._info(o, True)

    @tool('bend_text', 'Text-Objekt (kind=text) um seine Mitte biegen: bend = [x, y, z] in Grad (-360..360). z = Bogen in der Textebene '
          '(Regenbogen-Text), y = entlang der Länge wölben (wie ein Etikett um eine Dose), x = entlang der Buchstabenhöhe wölben. '
          '[0,0,0] = wieder gerade.', S({'id': {'type': 'integer'}, 'bend': VEC3}, ['id', 'bend']), title='Text biegen')
    def t_bend_text(self, id, bend):
        o = self._obj(id)
        if o.kind != 'text':
            raise ToolError('Nur für Text-Objekte (kind=text)')
        if o.wrap is not None:
            raise ToolError('Der Text ist an eine Fläche angepasst - erst unfit_text aufrufen')
        tb = self._vec(bend, 'bend', -360.0, 360.0)
        self.app.push_undo()
        sc.text_set_bend(o, tb)
        self._after()
        return self._info(o, True)

    @tool('fit_text_to_surface', 'Text-Objekt an die Oberfläche anderer Objekte schmiegen (der Text folgt der Krümmung, auch um Kanten). '
          'point = Weltpunkt nahe der gewünschten Stelle auf dem Objekt; normal = Richtung, aus der man auf die Fläche schaut (zeigt vom Objekt weg, '
          'z. B. [0,-1,0] für die Vorderseite); ohne normal wird vom Objektmittelpunkt nach außen gerechnet. depth = Tiefe im Objekt (mm), '
          'rotation = Drehung des Textes auf der Fläche (Grad).',
          S({'id': {'type': 'integer'}, 'point': VEC3, 'normal': VEC3, 'depth': {'type': 'number'}, 'rotation': {'type': 'number'}},
            ['id', 'point']), title='Text an Fläche anpassen')
    def t_fit_text(self, id, point, normal=None, depth=None, rotation=None):
        import numpy as np
        from . import textfit
        o = self._obj(id)
        if o.kind != 'text':
            raise ToolError('Nur für Text-Objekte (kind=text)')
        app = self.app
        P = np.asarray(self._vec(point, 'point'))
        surf = app._textfit_surface(o)
        if not surf.count:
            raise ToolError('Es gibt kein anderes sichtbares Objekt, an das der Text angepasst werden könnte')
        if normal:
            d = np.asarray(self._vec(normal, 'normal'))
        else:
            others = [q for q in app.objs if q is not o and not q.hidden]
            c = min((np.asarray([(a + b) / 2.0 for a, b in zip(*q.aabb())]) for q in others), key=lambda c_: float(np.linalg.norm(c_ - P)))
            d = P - c
        ln = float(np.linalg.norm(d))
        d = d / ln if ln > 1e-9 else np.asarray((0.0, 0.0, 1.0))
        O = P + d * 2000.0
        t, n = surf.cast([O], [-d], 1e9)
        if t[0] >= textfit.INF:
            raise ToolError('Von dieser Seite wird keine Fläche getroffen - point/normal prüfen')
        app.push_undo()
        if depth is not None:
            o.params['fit_depth'] = max(-50.0, min(50.0, float(depth)))
        if rotation is not None:
            o.params['fit_rot'] = max(-180.0, min(180.0, float(rotation)))
        if not app._textfit_apply(o, tuple(O - d * t[0]), tuple(n[0])):
            app.undo_stack.pop()
            raise ToolError('Anpassung fehlgeschlagen')
        self._after()
        return self._info(o, True)

    @tool('unfit_text', 'Macht einen an eine Fläche angepassten Text wieder zu einem normalen Text.', S({'id': {'type': 'integer'}}, ['id']),
          title='Text-Anpassung lösen')
    def t_unfit_text(self, id):
        o = self._obj(id)
        if o.kind != 'text' or o.wrap is None:
            raise ToolError('Dieses Objekt ist kein angepasster Text')
        self.app.push_undo()
        sc.text_unwrap(o)
        self._after()
        return self._info(o, True)

    @tool('undo', 'Macht die letzten Änderungen rückgängig (steps = Anzahl, höchstens 20).', S({'steps': {'type': 'integer'}}), title='Rückgängig')
    def t_undo(self, steps=1):
        n = 0
        for _ in range(max(1, min(20, int(steps)))):
            if not self.app.undo_stack:
                break
            self.app.cmd_undo()
            n += 1
        return {'undone': n, 'object_count': len(self.app.objs)}

    @tool('redo', 'Stellt rückgängig gemachte Änderungen wieder her.', S({'steps': {'type': 'integer'}}), title='Wiederholen')
    def t_redo(self, steps=1):
        n = 0
        for _ in range(max(1, min(20, int(steps)))):
            if not self.app.redo_stack:
                break
            self.app.cmd_redo()
            n += 1
        return {'redone': n, 'object_count': len(self.app.objs)}

    # ------------------------------------------------------------------ Ansicht
    @tool('set_view', 'Ändert die Ansicht des Nutzers: view (iso/front/back/left/right/top/bottom), yaw/pitch/distance/target, fit '
          '(auf Auswahl oder alles einpassen), orthographic, view_mode (solid, wire, xray, clay, overhang, backface).',
          S({'view': {'type': 'string', 'enum': list(VIEWS)}, 'yaw': {'type': 'number'}, 'pitch': {'type': 'number'},
             'distance': {'type': 'number'}, 'target': VEC3, 'fit': {'type': 'boolean'}, 'orthographic': {'type': 'boolean'},
             'view_mode': {'type': 'string', 'enum': ['solid', 'wire', 'xray', 'clay', 'overhang', 'backface']}}), title='Ansicht')
    def t_set_view(self, view=None, yaw=None, pitch=None, distance=None, target=None, fit=False, orthographic=None, view_mode=None):
        app = self.app
        cam = app.cam
        app._sc_stop()
        if view:
            cam.yaw, cam.pitch = VIEWS[view]
        if yaw is not None:
            cam.yaw = float(yaw)
        if pitch is not None:
            cam.pitch = float(pitch)
        if distance is not None:
            cam.dist = max(2.0, min(6000.0, float(distance)))
        if target:
            cam.target = self._vec(target, 'target')
        if orthographic is not None and bool(orthographic) != bool(cam.ortho):
            app.toggle_ortho()
        cam.update()
        if fit:
            app.view_fit()
        if view_mode:
            app.set_view_mode(view_mode)
            if app.view_mode != view_mode:
                raise ToolError('Diese Ansicht braucht den GPU-Renderer')
        app.request_redraw()
        return {'camera': {'yaw': round(cam.yaw, 2), 'pitch': round(cam.pitch, 2), 'distance': round(cam.dist, 2),
                           'target': self._r(cam.target), 'orthographic': bool(cam.ortho)}, 'view_mode': app.view_mode}

    @tool('set_plane', 'Setzt die Größe der Arbeitsfläche (mm, 10-5000), ohne sie dauerhaft zu speichern.',
          S({'width': {'type': 'number'}, 'length': {'type': 'number'}}, ['width']), title='Arbeitsfläche')
    def t_set_plane(self, width, length=None):
        w = float(width)
        d = float(length) if length is not None else w
        if not (10 <= w <= 5000 and 10 <= d <= 5000):
            raise ToolError('Größe muss zwischen 10 und 5000 mm liegen')
        self.app.set_plane((w, d), save=False)
        return {'plane_size': list(self.app.plane)}

    # ------------------------------------------------------------------ Dateien
    def _path(self, file, exts, must_exist=False):
        from .ui import MODEL_DIR
        if not file or not isinstance(file, str):
            raise ToolError('file fehlt')
        p = file if os.path.isabs(file) else os.path.join(MODEL_DIR, file)
        p = os.path.realpath(p)
        root = os.path.realpath(MODEL_DIR)
        try:
            inside = os.path.commonpath([p, root]) == root
        except ValueError:                       # z. B. anderes Laufwerk
            inside = False
        if not inside:
            raise ToolError('Dateizugriff nur im Modell-Ordner (%s) erlaubt' % root)
        if not p.lower().endswith(tuple(exts)):
            raise ToolError('Erlaubte Endungen: %s' % ', '.join(exts))
        if exts == ('.honeycad',) and os.path.dirname(p) == root and not os.path.isfile(p):
            # Projekte liegen seit 0.98.0 in ihrem eigenen Ordner: "Name.honeycad" meint Modelle/Name/Name.honeycad
            from . import startmenu as smn
            p = smn.project_path(root, os.path.splitext(os.path.basename(p))[0])
        if must_exist and not os.path.isfile(p):
            raise ToolError('Datei nicht gefunden: %s (list_files zeigt die vorhandenen Dateien)' % file)
        return p

    def _entwurf_frei(self, discard):
        """Vor new_scene und open_scene: ist der Entwurf gespeichert? Offene Generator-Fenster gehoeren zu ihm und schliessen wie mit „Fertig“
        (sonst traf das Fenster danach ein fremdes Teil mit derselben Nummer); ihre letzte Aenderung kann ihn dabei noch aendern"""
        app = self.app

        def pruefen():
            if app.dirty and app.objs and not discard:
                raise ToolError('Es gibt ungespeicherte Änderungen - erst save_scene aufrufen oder discard_unsaved=true setzen')
        pruefen()
        app._live_finish()
        if not discard:
            app._auto_flush()
        pruefen()

    @tool('new_scene', 'Leert die Szene. Bei ungespeicherten Änderungen nur mit discard_unsaved=true.',
          S({'discard_unsaved': {'type': 'boolean'}}), title='Neue Szene')
    def t_new_scene(self, discard_unsaved=False):
        app = self.app
        self._entwurf_frei(discard_unsaved)
        app._hist_reset()
        app.objs, app.sel, app.path = [], [], None
        app.undo_stack.clear()
        app.redo_stack.clear()
        app._set_dirty(False)
        app._selection_changed()
        return {'object_count': 0}

    @tool('open_scene', 'Öffnet ein .honeycad-Modell aus dem Modell-Ordner (jedes Projekt liegt in seinem eigenen Ordner: '
          '"Name.honeycad" meint Name/Name.honeycad). Ungespeicherte Änderungen nur mit discard_unsaved=true verwerfen.',
          S({'file': {'type': 'string'}, 'discard_unsaved': {'type': 'boolean'}}, ['file']), title='Szene öffnen')
    def t_open_scene(self, file, discard_unsaved=False):
        app = self.app
        p = self._path(file, ('.honeycad',), True)
        self._entwurf_frei(discard_unsaved)
        app._auto_wait()
        try:
            objs, plane = sc.load_scene(p)
        except Exception as ex:   # noqa
            raise ToolError('Datei konnte nicht gelesen werden: %s' % ex)
        app._hist_reset()
        app.objs, app.sel, app.path = objs, [], p
        app._hist_load()                             # Verlauf aus dem Projektordner
        app.set_plane(plane, save=False)
        app.undo_stack.clear()
        app.redo_stack.clear()
        app._set_dirty(False)
        app._selection_changed()
        app.view_fit()
        return {'object_count': len(objs), 'file': p}

    @tool('save_scene', 'Speichert die Szene als .honeycad im Modell-Ordner (ohne file: unter dem aktuellen Namen). Ein neuer Name '
          '"Name.honeycad" bekommt seinen eigenen Projektordner Name/Name.honeycad.',
          S({'file': {'type': 'string'}}), title='Szene speichern')
    def t_save_scene(self, file=None):
        app = self.app
        if file:
            p = self._path(file, ('.honeycad',))
        elif app.path:
            p = app.path
        else:
            raise ToolError('Noch kein Dateiname - bitte file angeben (z. B. "mein_modell.honeycad")')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        app._auto_wait()
        sc.save_scene(p, app.objs, app.plane)
        app.path = p
        app._set_dirty(False)
        app._hist_flush()                            # Verlauf in die Datei daneben
        return {'saved': p, 'object_count': len(app.objs)}

    @tool('export_model', 'Exportiert als STL oder OBJ (Endung der Datei) in den Modell-Ordner. Ohne object_ids werden alle sichtbaren Objekte '
          'exportiert. apply_holes=true zieht Löcher von den Körpern ab (Standard). separate=true speichert jedes Teil in eine eigene Datei: aus '
          '"werwolf.stl" werden werwolf_001.stl, werwolf_002.stl ... (eine Gruppe und ineinander steckende Körper sind ein Teil).',
          S({'file': {'type': 'string'}, 'object_ids': {'type': 'array', 'items': {'type': 'integer'}, 'maxItems': 500},
             'apply_holes': {'type': 'boolean'}, 'separate': {'type': 'boolean'}}, ['file']), write=False, title='Exportieren')
    def t_export_model(self, file, object_ids=None, apply_holes=True, separate=False):
        p = self._path(file, ('.stl', '.obj'))
        objs = self._objs(object_ids) if object_ids else list(self.app.objs)
        if not [o for o in objs if not o.hidden]:
            raise ToolError('Nichts zu exportieren')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fn = sc.export_stl if p.lower().endswith('.stl') else sc.export_obj
        if separate:
            from . import partexport
            ps = partexport.parts(objs)
            base, ext = os.path.splitext(p)
            out = partexport.write(ps, [o for o in objs if o.hole and not o.hidden], fn, os.path.dirname(p), os.path.basename(base), ext.lower(),
                                   bool(apply_holes))
            if not out:
                raise ToolError('Nichts zu exportieren')
            return {'files': [{'file': q, 'triangles': n} for q, n in out], 'parts': len(out)}
        n = fn(p, objs, bool(apply_holes))
        return {'exported': p, 'triangles': n, 'bytes': os.path.getsize(p)}

    @tool('export_drawing', 'Speichert eine technische Zeichnung nach ISO als PDF im Modell-Ordner: EIN Blatt mit Vorderansicht, '
          'Draufsicht darunter, Seitenansicht von links rechts daneben (Projektionsmethode 1), Raumbild, vollständiger Bemaßung '
          '(Maßketten mit Gesamtmaß in Klammern, Ø und Anzahl, "durch" / Tiefe, Lochkreise, Winkel, Rundungen und Fasen) und '
          'Schriftfeld; Teile mit Bohrungen oder Zahnrädern im Schnitt A–A / B–B (sections = false: ohne Schnitte). Exakt für eigene '
          'Grundformen und Gruppen daraus, auch mit selektiv gerundeten / gefasten Kanten ("4× R2", "Fase 1 × 45°"); Generator-Teile '
          'als Vielflächner mit Verzahnungsdaten-Tabelle (Zahnräder, Schnecke, Zahnstange, Zahnscheibe ...); verformte und importierte '
          'Netze als Netz (feine aus dem Tiefenbild, auch im Schnitt). Bis zu drei Zusatzblätter im selben PDF (pages, extra): '
          'Einzelteile, gedrehte Teile ungedreht, Rückseite / Unterseite. legacy = true erzwingt den alten '
          'Zeichnungssatz (Maßblätter, Bauplan im PDF). '
          'Ohne object_ids alle sichtbaren Objekte. Die Antwort enthält die Maße auch als Daten (chains: Ketten-Koordinaten je Ansicht/Seite, '
          'leaders: Ø-/R-Hinweise, angles, notes) und mit plan = true den Bauplan aus Werkzeug-Aufrufen.',
          S({'file': {'type': 'string'}, 'object_ids': {'type': 'array', 'items': {'type': 'integer'}, 'maxItems': 500},
             'sheet': {'type': 'string', 'enum': ['auto', 'A4', 'A3', 'A2', 'A1']},
             'scale': {'type': 'string', 'description': 'z. B. "1:2" oder "2:1"; ohne = automatisch (ISO 5455)'},
             'title': {'type': 'string', 'description': 'Benennung im Schriftfeld (sonst Objektname)'},
             'material': {'type': 'string', 'description': 'Werkstoff im Schriftfeld'},
             'hidden_edges': {'type': 'boolean'}, 'iso_view': {'type': 'boolean'}, 'plan': {'type': 'boolean'},
             'legacy': {'type': 'boolean'}, 'detail': {'type': 'boolean', 'description': 'nur mit legacy: Maßblätter'},
             'sections': {'type': 'boolean', 'description': 'Schnittansichten A–A / B–B (Vorgabe true)'}}, ['file']),
          write=False, title='Technische Zeichnung')
    def t_export_drawing(self, file, object_ids=None, sheet='auto', scale=None, title=None, material=None, hidden_edges=True,
                         iso_view=True, plan=True, legacy=False, detail=True, sections=True):
        from .drawingmode import scale_value
        p = self._path(file, ('.pdf',))
        objs = [o for o in (self._objs(object_ids) if object_ids else list(self.app.objs)) if not o.hidden]
        if not objs:
            raise ToolError('Nichts zu exportieren')
        sv = scale_value(scale) if scale else None
        if scale and not sv:
            raise ToolError('scale wie "1:2" oder "2:1" angeben')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        try:
            sh = self.app.drawing_export(p, objs, sheet if sheet in ('auto', 'A4', 'A3', 'A2', 'A1') else 'auto', sv, bool(hidden_edges),
                                         bool(detail), bool(plan), title=title, material=material, iso=bool(iso_view), legacy=bool(legacy),
                                         section=bool(sections))
        except ValueError as ex:
            raise ToolError(str(ex))
        i = sh.info
        out = {'exported': p, 'generator': i.get('generator'), 'pages': i['pages'], 'bytes': i['bytes'], 'scale': i['scale'],
               'sheet': i.get('sheet'), 'size': self._r(i['size'])}
        if i.get('generator') == 'iso':
            out.update(scale_text=i.get('scale_txt'), chains=i.get('chains'), leaders=i.get('leaders'), angles=i.get('angles'),
                       notes=i.get('notes'), sections=i.get('sections'))
        elif i.get('why_legacy'):
            out['note'] = 'vereinfachte Übersicht: %s' % i['why_legacy']
        if plan:
            out['plan'] = [dict(step=s['ref'], tool=s['tool'], arguments=s['args'], note=s['note']) for s in (i.get('steps') or [])][:400]
        return out

    @tool('import_model', 'Importiert eine STL-, OBJ-, GLB- oder glTF-Datei aus dem Modell-Ordner als Netz-Objekt (size = Zielgröße [x,y,z], sonst Originalgröße; '
          'GLB/glTF: Meter werden zu mm, y-oben wird z-oben; texture = true übernimmt Farben/Textur je Dreieck).',
          S({'file': {'type': 'string'}, 'size': VEC3, 'name': {'type': 'string'}, 'texture': {'type': 'boolean'}}, ['file']), title='Importieren')
    def t_import_model(self, file, size=None, name=None, texture=False):
        p = self._path(file, ('.stl', '.obj', '.glb', '.gltf'), True)
        self._check_count()
        try:
            from . import glbio
            o = sc.import_mesh(p, texture=bool(texture) and p.lower().endswith(('.glb', '.gltf')) and glbio.color_info(p) is not None)
            note = glbio.LAST_NOTE[0] if p.lower().endswith(('.glb', '.gltf')) else ''
        except Exception as ex:   # noqa
            raise ToolError('Datei konnte nicht gelesen werden: %s' % ex)
        if size:
            o.size = self._vec(size, 'size', SIZE_MIN, SIZE_MAX)
        if name:
            o.name = str(name)[:80]
        o.pos[2] = o.size[2] / 2.0
        o.touch()
        self.app.push_undo()
        self.app.objs.append(o)
        self._after([o])
        warn = ['sehr viele Dreiecke - Darstellung kann langsam werden'] if len(o.base) > 30000 else []
        if not size and max(o.size) < 3.0:                          # Datei ohne Einheit (KI-Seiten): 1,9 mm meint niemand (0.177.0)
            warn.insert(0, 'Das Modell ist nur %.2f mm gross - die Datei hat wohl keine Einheit. Mit size=[x,y,z] neu importieren oder die '
                           'Groesse mit update_object setzen (Seitenverhaeltnis behalten)' % max(o.size))
        return dict(self._info(o, True), warning='; '.join(warn) or None,
                    note=(note if not size else '') or None)

    # ------------------------------------------------------------------ intern
    def _unlocked(self, objs):
        free = [o for o in objs if not o.locked]
        if not free:
            raise ToolError('Alle angegebenen Objekte sind gesperrt (update_object mit locked=false)')
        return free

    @staticmethod
    def _center(objs):
        bbs = [o.aabb() for o in objs]
        return tuple((min(b[0][i] for b in bbs) + max(b[1][i] for b in bbs)) / 2.0 for i in range(3))
