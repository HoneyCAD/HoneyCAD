# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Add-ons (seit 0.128.0): Erweiterungen in Python, je Add-on ein Ordner unter AddOn/ neben dem Programm (in der EXE neben
Modelle und _internal). Fenster: Optionen > Add-On Manager (hc/addonmode.py). Anleitung fuer Add-on-Schreiber:
AddOn/00_TUT_GER.txt und AddOn/00_TUT_ENG.txt.

Vorbild Blender (in Blender 5.2 nachgesehen, addon_utils):
  * Die Liste entsteht OHNE den Code auszufuehren: Name, Version, Beschreibung kommen aus addon.toml (Blender:
    blender_manifest.toml; alte Add-ons: bl_info, das Blender mit ast liest). Erst beim Aktivieren wird __init__.py geladen
    und register(api) aufgerufen; beim Deaktivieren unregister(api).
  * Aktiv/inaktiv gilt sofort und bleibt ueber den Neustart (einstellungen.json 'addons_on'); beim Programmstart werden die
    aktiven geladen. Jeder Fehler eines Add-ons wird abgefangen und im Add-On Manager gezeigt - HoneyCAD laeuft weiter.
  * Beim Aktivieren wird immer neu von der Platte geladen (Blender: neu laden, wenn die Datei geaendert ist).
Anders als Blender: HoneyCAD merkt sich, was ein Add-on ueber die api anmeldet (Menue-Eintraege), und raeumt es beim
Deaktivieren selbst weg - unregister darf fehlen.
Sicherheit: Add-ons sind Python-Programme mit allen Rechten von HoneyCAD (Dateien, Netz ...). Neue Add-ons sind aus (nur die
mitgelieferten in OWN sind ab Werk an, seit 0.164.0; wer eines ausschaltet, behaelt das); das
Fenster sagt es deutlich (wie Blender und andere Programme mit Erweiterungen)."""
import importlib.util
import os
import re
import sys
import traceback

from .version import VERSION

DIRNAME = 'AddOn'
MANIFEST = 'addon.toml'
API_VERSION = 1
KEY_ON = 'addons_on'            # einstellungen.json: Liste der aktiven Add-ons (Ordnernamen)
KEY_OWN = 'addons_known'        # einstellungen.json: eigene Add-ons, die schon einmal von selbst eingeschaltet wurden
OWN = ('PictureImport', 'CYMKMischer', 'Wandloecher', 'Colorierer', 'Aufnahme', 'ObjektSeparieren', 'Lithophane')   # gehoeren zu HoneyCAD: ab Werk an (0.164.0)
KEY_SET = 'addon_settings'      # einstellungen.json: eigene Einstellungen je Add-on {Ordnername: {...}}
MENUS = {'file': '_file_menu', 'edit': '_edit_menu', 'view': '_view_menu', 'functions': '_func_menu',
         'options': '_opt_menu'}
MOD_PREFIX = 'hc_addon_'


def version_tuple(v):
    """'0.128.0' -> (0, 128, 0); Unlesbares -> ()"""
    out = []
    for part in str(v or '').strip().split('.'):
        m = re.match(r'\d+', part)
        if not m:
            break
        out.append(int(m.group()))
    return tuple(out)


class Info:
    """Ein Add-on-Ordner, wie er auf der Platte liegt (nichts davon wurde ausgefuehrt)."""

    def __init__(self, folder, key):
        self.folder, self.key = folder, key
        self.meta, self.problem = {}, None
        p = os.path.join(folder, MANIFEST)
        if os.path.isfile(p):
            try:
                import tomllib
                with open(p, 'rb') as f:
                    self.meta = tomllib.load(f)
            except Exception as ex:   # noqa - unlesbare Beschreibung: Add-on bleibt sichtbar, aber nicht aktivierbar
                self.problem = '%s: %s' % (MANIFEST, ex)
        self.has_code = os.path.isfile(os.path.join(folder, '__init__.py'))
        if not self.has_code and not self.problem:
            self.problem = 'keine __init__.py im Ordner'
        need = version_tuple(self.meta.get('honeycad_min', ''))
        if need and version_tuple(VERSION) < need and not self.problem:
            self.problem = 'braucht HoneyCAD %s oder neuer' % self.meta.get('honeycad_min')

    def text(self, field, lang='de'):
        """Feld in der Sprache (z. B. description_en), sonst das Feld ohne Sprache"""
        v = self.meta.get('%s_%s' % (field, lang))
        if v is None:
            v = self.meta.get(field, '')
        return str(v)

    @property
    def name(self):
        return str(self.meta.get('name') or self.key)

    @property
    def version(self):
        return str(self.meta.get('version', ''))

    @property
    def author(self):
        return str(self.meta.get('author', ''))

    def permissions(self, lang='de'):
        """[permissions] bzw. [permissions_en]: was das Add-on darf (nur zur Information, wie bei Blender)"""
        p = self.meta.get('permissions_%s' % lang)
        if not isinstance(p, dict):
            p = self.meta.get('permissions', {})
        return {str(k): str(v) for k, v in p.items()} if isinstance(p, dict) else {}

    @property
    def requires(self):
        """Ordnernamen der Add-ons, ohne die dieses nicht arbeitet (addon.toml: requires = ["..."], seit 0.193.0). Sie gehen mit an."""
        v = self.meta.get('requires', [])
        return [str(k) for k in ([v] if isinstance(v, str) else v if isinstance(v, list) else []) if str(k) != self.key]

    @property
    def usable(self):
        return self.problem is None


def scan(base):
    """Alle Add-on-Ordner unter base (ohne . _ und __pycache__), nach Namen sortiert -> [Info]"""
    out = []
    if not os.path.isdir(base):
        return out
    for nm in sorted(os.listdir(base), key=str.lower):
        d = os.path.join(base, nm)
        if os.path.isdir(d) and not nm.startswith(('.', '_')):
            out.append(Info(d, nm))
    return out


def module_name(key):
    return MOD_PREFIX + re.sub(r'\W', '_', key)


def _forget(name):
    for m in list(sys.modules):
        if m == name or m.startswith(name + '.'):
            del sys.modules[m]


def _import(info):
    """__init__.py des Ordners als Paket laden (eigene Dateien darin per relativem import: from . import helfer)."""
    name = module_name(info.key)
    _forget(name)
    spec = importlib.util.spec_from_file_location(name, os.path.join(info.folder, '__init__.py'),
                                                  submodule_search_locations=[info.folder])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True          # keine __pycache__-Ordner in AddOn (neben der EXE oft ohne Schreibrecht)
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        _forget(name)
        raise
    finally:
        sys.dont_write_bytecode = keep
    return mod


def load_generators(folder, modul):
    """Hilfsprozess eines Generator-Fensters (hc.rechner): nur das Rechenteil eines Add-ons laden und seine Generatoren anmelden, ohne register(api)
    und ohne Fenster (seit 0.193.0)"""
    from . import mechgen
    info = Info(folder, os.path.basename(os.path.normpath(folder)))
    m = importlib.import_module(_import(info).__name__ + '.' + modul)
    for spec in m.GENERATORS:
        mechgen.anmelden(spec, info.key)


def serve(folder):
    """Hilfsprozess ohne Fenster (hc.worker, Aufgabe "addon", seit 0.177.0): farm.py des Add-ons arbeitet Auftraege von der Standardeingabe ab"""
    if not os.path.isfile(os.path.join(folder, 'farm.py')):
        return 2
    m = _import(Info(folder, os.path.basename(os.path.normpath(folder))))
    return importlib.import_module(m.__name__ + '.farm').serve()


def _short_tb():
    """Fehler kurz: letzte Zeile + die Stelle im Add-on (fuer das Fenster); voll steht er in der Konsole."""
    tb = traceback.format_exc()
    print(tb, file=sys.stderr)
    lines = [ln for ln in tb.strip().splitlines() if ln.strip()]
    where = [ln.strip() for ln in lines if ln.strip().startswith('File') and DIRNAME in ln]
    return (lines[-1] if lines else 'Fehler') + (('  (' + where[-1] + ')') if where else '')


class Manager:
    """Kennt alle Add-on-Ordner, laedt die aktiven, schaltet ein und aus."""

    def __init__(self, app, base):
        self.app, self.base = app, base
        self.infos = {}            # Ordnername -> Info
        self.loaded = {}           # Ordnername -> (Modul, api)
        self.errors = {}           # Ordnername -> kurzer Fehlertext
        self.also = []             # was das letzte enable / disable im Fenster ausserdem umgeschaltet hat (Ordnernamen)

    # ------------------------------------------------------------ Liste, Zustand
    def rescan(self):
        self.infos = {i.key: i for i in scan(self.base)}
        return list(self.infos.values())

    def wanted(self):
        """Ordnernamen, die der Nutzer aktiviert hat (gespeichert)"""
        v = self.app.settings.get(KEY_ON, [])
        return [str(k) for k in v] if isinstance(v, list) else []

    def _save_wanted(self, keys):
        from . import ui
        self.app.settings[KEY_ON] = list(dict.fromkeys(keys))
        ui.save_settings(self.app.settings)

    def is_on(self, key):
        return key in self.loaded

    # ------------------------------------------------------------ Start, Ein, Aus
    def startup(self):
        """Programmstart: aktive Add-ons laden (Fehler je Add-on abgefangen)."""
        self.rescan()
        self._own_first_time()
        for key in self.wanted():
            if key in self.infos:
                self.enable(key, save=False)
            else:
                self.errors[key] = 'Ordner fehlt'

    def _own_first_time(self):
        """Mitgelieferte Add-ons einmal von selbst einschalten (0.164.0, Nutzer: „wir sollten die honeycad eigenen addons
        standartmäßig aktivieren“). Danach zaehlt nur noch der Haken: ausgeschaltet bleibt ausgeschaltet."""
        known = self.app.settings.get(KEY_OWN, [])
        known = [str(k) for k in known] if isinstance(known, list) else []
        new = [k for k in OWN if k in self.infos and k not in known]
        if new:
            self.app.settings[KEY_OWN] = known + new
            self._save_wanted(self.wanted() + new)

    def enable(self, key, save=True, _weg=()):
        """Laden + register(api). save: im Fenster eingeschaltet -> gemerkt, aber nur wenn es klappt (wie Blender); beim
        Programmstart (save=False) bleibt ein gemerktes Add-on gemerkt, auch wenn es diesmal scheitert. Was es braucht (Info.requires), geht
        vorher mit an und bleibt es auch (seit 0.193.0); self.also nennt, was dazukam."""
        from . import i18n
        if not _weg:
            self.also = []
        info = self.infos.get(key)
        if info is None:
            return False
        if key in self.loaded:
            return True
        if not info.usable:
            self.errors[key] = info.problem
            return False
        for q in info.requires:
            if q in self.loaded or q in _weg:                    # (im Kreis: das andere ist schon unterwegs)
                continue
            if not self.enable(q, True, _weg + (key,)):
                name = self.infos[q].name if q in self.infos else q
                self.errors[key] = i18n.T('braucht das Add-on „%s“, und das ließ sich nicht einschalten' if q in self.infos else
                                          'braucht das Add-on „%s“, und das fehlt im Ordner „AddOn“') % name
                return False
            self.also.append(q)
        api = AddonAPI(self.app, self, info)
        try:
            mod = _import(info)
            reg = getattr(mod, 'register', None)
            if callable(reg):
                reg(api)
        except BaseException:   # noqa - auch SystemExit eines Add-ons darf HoneyCAD nicht beenden
            self.errors[key] = _short_tb()
            api._cleanup()
            _forget(module_name(key))
            return False
        self.loaded[key] = (mod, api)
        self.errors.pop(key, None)
        if save:
            self._save_wanted(self.wanted() + [key])
        return True

    def disable(self, key, save=True):
        """Ausschalten. Im Fenster (save) gehen die Add-ons mit aus, die ohne dieses nicht arbeiten (self.also)"""
        if save:
            mit = []
            for q in [k for k, i in self.infos.items() if k in self.loaded and key in i.requires]:
                self.disable(q)
                mit += [q] + self.also
            self.also = mit
            self._save_wanted([k for k in self.wanted() if k != key])
        mod, api = self.loaded.pop(key, (None, None))
        ok = True
        if mod is not None:
            unreg = getattr(mod, 'unregister', None)
            if callable(unreg):
                try:
                    unreg(api)
                except BaseException:   # noqa
                    self.errors[key] = _short_tb()
                    ok = False
        if api is not None:
            api._cleanup()
        _forget(module_name(key))
        if ok:
            self.errors.pop(key, None)
        return ok

    def reload(self, key):
        """Neu von der Platte laden (nach Aenderungen am Code)."""
        if key in self.loaded:
            self.disable(key, save=False)
        self.rescan()
        return self.enable(key, save=False) if key in self.wanted() else False

    def may_quit(self):
        """HoneyCAD wird beendet: jedes Add-on darf einmal "noch nicht" sagen (AddonAPI.on_quit). Fehler zaehlen als ja."""
        for _mod, api in list(self.loaded.values()):
            for cb in api._quit:
                try:
                    if cb() is False:
                        return False
                except Exception:   # noqa
                    _short_tb()
        return True

    def shutdown(self):
        for key in list(self.loaded):
            self.disable(key, save=False)


class AddonAPI:
    """Was ein Add-on von HoneyCAD bekommt: register(api) / unregister(api). Fassung API_VERSION (steht in api.api_version).
    Alles, was hier angemeldet wird, raeumt HoneyCAD beim Deaktivieren wieder weg."""

    def __init__(self, app, manager, info):
        self.app = app                        # das Hauptfenster (fuer Fortgeschrittene - kann sich mit Versionen aendern)
        self._manager = manager
        self.info = info
        self.key = info.key
        self.name = info.name
        self.folder = info.folder
        self.version = VERSION                # HoneyCAD-Version
        self.api_version = API_VERSION
        self._menu_items = []                 # (tk.Menu, angezeigter Text, Trennlinie davor)
        self._bar_items = []                  # Knoepfe in der Menueleiste (add_bar_button, seit 0.138.0)
        self._features = []                   # eigene Merkmale (add_feature, seit 0.139.0)
        self._mcp = []                        # MCP-Werkzeuge (add_mcp_tool, seit 0.152.0)
        self._quit = []                       # Fragen vor dem Beenden (on_quit, seit 0.152.0)
        self._gens = []                       # Generatoren (add_generators, seit 0.193.0)
        self._tiles = []                      # Kachel-Ordner (add_tiles, seit 0.193.0): (Reiter, Ordner, Bilder)

    # ------------------------------------------------------------ Sprache
    @property
    def lang(self):
        from . import i18n
        return i18n.LANG

    def add_translations(self, mapping):
        """{deutscher Text: englischer Text} - HoneyCAD uebersetzt dann Menue-Eintraege, Knoepfe, Titel von selbst."""
        from . import i18n
        i18n.add(mapping)

    def tr(self, text):
        """Text in der aktuellen Sprache (aus den Uebersetzungen)"""
        from . import i18n
        return i18n.T(text)

    # ------------------------------------------------------------ Menues
    def _menu(self, menu):
        attr = MENUS.get(menu)
        m = getattr(self.app, attr, None) if attr else None
        if m is None:
            raise ValueError('Menue "%s" gibt es nicht - moeglich: %s' % (menu, ', '.join(MENUS)))
        return m

    @staticmethod
    def _find(m, shown):
        end = m.index('end')
        for i in range(0 if end is None else end + 1):
            try:
                if m.type(i) in ('command', 'checkbutton', 'radiobutton', 'cascade') and m.entrycget(i, 'label') == shown:
                    return i
            except Exception:   # noqa
                pass
        return None

    def _guard(self, command):
        def run(*a):
            try:
                return command(*a)
            except Exception:   # noqa - Fehler im Add-on: melden, HoneyCAD laeuft weiter
                msg = _short_tb()
                try:
                    from tkinter import messagebox
                    messagebox.showerror('Add-on: %s' % self.name, msg, parent=self.app)
                except Exception:   # noqa
                    pass
        return run

    def add_menu_item(self, menu, label, command, after=None, before=None, separator=False):
        """Eintrag in ein Menue: menu = 'file', 'edit', 'view', 'functions' oder 'options'; label deutsch (Uebersetzung
        ueber add_translations); after/before = deutscher Text eines vorhandenen Eintrags, sonst ans Ende (im Menue 'file'
        vor "Beenden"). separator = Trennlinie davor."""
        from . import i18n
        m = self._menu(menu)
        idx = None
        if after:
            i = self._find(m, i18n.T(after))
            idx = None if i is None else i + 1
        if idx is None and before:
            idx = self._find(m, i18n.T(before))
        if idx is None and menu == 'file':
            i = self._find(m, i18n.T('Beenden'))
            if i is not None:
                idx = i - 1 if i > 0 and m.type(i - 1) == 'separator' else i
        if idx is None:
            end = m.index('end')
            idx = 0 if end is None else end + 1
        if separator:
            m.insert_separator(idx)
            idx += 1
        m.insert_command(idx, label=label, command=self._guard(command))
        self._menu_items.append((m, m.entrycget(idx, 'label'), bool(separator)))

    def add_bar_button(self, label, command=None, hint='', menu=None):
        """Knopf oben in der Menueleiste, rechts neben "Optionen" (seit 0.138.0). label/hint deutsch (Uebersetzung
        ueber add_translations). menu = [(Text, Befehl), None (= Trennlinie), ...] macht daraus ein Auswahlmenue wie
        "Optionen ▾" (dann bleibt command leer). -> der Knopf (verschwindet beim Ausschalten des Add-ons)"""
        import tkinter as tk
        from . import i18n
        from . import ui as U
        bar = getattr(self.app, '_addon_bar', None)
        if bar is None:
            raise ValueError('Diese HoneyCAD-Fassung hat keinen Platz für Add-on-Knöpfe.')
        if menu:
            m = tk.Menu(self.app, tearoff=0)
            for it in menu:
                if it is None:
                    m.add_separator()
                else:
                    m.add_command(label=i18n.T(it[0]), command=self._guard(it[1]))
            b = U.Btn(bar, i18n.T(label) + ' ▾', None, i18n.T(hint) if hint else '', self.app, bg=U.PANEL2, pady=2)
            b._cmd = lambda: self.app._popup(m, b)
            b._menu = m
        else:
            b = U.Btn(bar, i18n.T(label), self._guard(command) if command else None, i18n.T(hint) if hint else '',
                      self.app, bg=U.PANEL2, pady=2)
        b.pack(side='left', padx=1, pady=2)
        self._bar_items.append(b)
        return b

    # ------------------------------------------------------------ Merkmale (seit 0.139.0)
    def add_feature(self, key, apply, label, norm=None):
        """Eigenes Merkmal: Schluessel 'x_...' in obj.params. apply(obj, Einheits-Netz) -> neues Einheits-Netz oder None (dann
        ohne). Es wirkt nach Aushoehlung und Oberflaeche, vor der Toleranz, und wird wie diese aus der Form in ihrer jetzigen
        Groesse neu gerechnet - Groesse aendern rechnet es neu. norm(Wert) -> hashbarer Wert oder None (beim Laden/Setzen).
        Beim Ausschalten des Add-ons bleiben die Werte im Objekt, wirken aber nicht, bis es wieder an ist."""
        from . import scene as sc
        key = str(key)
        if not key.startswith('x_'):
            raise ValueError('Ein Merkmal eines Add-ons braucht einen Schlüssel, der mit "x_" beginnt.')
        sc.ADDON_FEATURES[key] = dict(apply=apply, norm=norm, label=label, addon=self.key)
        if key not in self._features:
            self._features.append(key)
        self._touch_key(key)

    def _touch_key(self, key):
        """Objekte mit diesem Merkmal neu rechnen lassen. Neu gezeichnet wird NUR, wenn es solche Objekte gibt, und erst, wenn das
        Programm ruht (request_redraw): beim Programmstart ist die Ansicht noch nicht fertig - ein Zeichnen dort schaltete in
        0.139.0/0.139.1 die Grafikkarte fuer die ganze Sitzung ab (Nutzer: mit Wandloechern "unter 30fps", auch ohne Objekt)."""
        try:
            hit = False
            for o in self.app.objs:
                if key in (o.params or {}):
                    o.touch()
                    hit = True
            if hit:
                self.app.request_redraw()
        except Exception:   # noqa - beim Programmstart gibt es noch keine Ansicht
            pass

    def set_param(self, obj, key, value, undo=True):
        """Wert eines Merkmals setzen (value None = entfernen) - mit Rueckgaengig, neu rechnen, neu zeichnen. Das Objekt muss im
        Entwurf stehen (ValueError sonst; ein offener Verlauf-Rueckblick wird vorher geschlossen)."""
        from . import scene as sc
        app = self.app
        self._live(obj)
        if undo:
            app.push_undo()
        feat = sc.ADDON_FEATURES.get(key)
        if value is not None and feat is not None and feat.get('norm') is not None:
            value = feat['norm'](value)
        elif value is not None:
            value = sc.freeze(value)
        if value is None:
            obj.params.pop(key, None)
        else:
            obj.params[key] = value
        obj.touch()
        try:
            app._selection_changed()
        except Exception:   # noqa
            pass
        app.redraw()

    def _live(self, obj):
        """Vor einer Aenderung (seit 0.139.1): ein offener Verlauf-Rueckblick wird geschlossen (dort stehen nur Kopien, der
        Entwurf kommt zurueck); danach muss das Objekt wirklich im Entwurf stehen - sonst ginge die Aenderung an eine Kopie."""
        app = self.app
        if getattr(app, '_hist_win', None) is not None:
            app._hist_close()
        if not any(q is obj for q in getattr(app, 'objs', [])):
            raise ValueError('Das Objekt steht nicht im Entwurf (z. B. weil gerade der Verlauf offen war) – bitte neu wählen.')

    def _modes_off(self, obj):
        """Werkzeug-Modi, die an diesem Objekt haengen und mit seiner alten Form rechnen (Biegen/Verdrehen, Text biegen,
        Auto Anpassung, selektives Glaetten), beenden (seit 0.139.1, vor dem festen Einrechnen)."""
        app = self.app
        try:
            if isinstance(getattr(app, 'bend', None), dict) and app.bend.get('o') is obj:
                app._bend_off()
            if isinstance(getattr(app, 'tbend', None), dict) and app.tbend.get('o') is obj:
                app._textbend_off()
            if isinstance(getattr(app, 'tfit', None), dict) and app.tfit.get('o') is obj:
                app.tfit = None
                app._text_btn()
            if isinstance(getattr(app, 'selr', None), dict) and app.selr.get('obj') is obj:
                app._selr_exit()
        except Exception:   # noqa - die Anzeige der Modi soll das Einrechnen nicht aufhalten
            pass

    def set_mesh(self, obj, tris, color=None, undo=True, colors=None, params=None):
        """Festes Netz fuer ein Objekt (seit 0.139.1): tris = Dreiecke (n, 3, 3) in Einheitskoordinaten des Objekts (wie bei
        add_feature: apply bekommt und liefert solche Netze). Das Objekt wird an seiner Stelle ein Netz - Lage, Drehung, Groesse
        und Name bleiben, die Farbe auch (color: neue Farbe). Alles, was schon im Netz steckt (Grundform, Verformung,
        Aushoehlung, Oberflaeche, Merkmale), faellt weg; es bleiben die Toleranz und ein fester AMS-Steckplatz. Beim Strecken
        wird das Netz danach nur mitgestreckt. Mit Rueckgaengig (Strg+Z); undo=False z. B. beim Umstellen alter Projekte. Das
        Objekt muss im Entwurf stehen (ValueError sonst; ein offener Verlauf-Rueckblick wird vorher geschlossen); Werkzeug-Modi
        an diesem Objekt (Biegen, Text, selektives Glaetten) werden beendet. Seit 0.152.0: colors = Farbe je Dreieck (Liste mit hex
        oder None = Objektfarbe), params = Werte, die danach in obj.params stehen sollen (None = Schluessel entfernen)."""
        import numpy as np
        from . import scene as sc
        app = self.app
        U = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)      # vorher pruefen: bei einem Fehler bleibt alles, wie es war
        if not len(U) or not np.isfinite(U).all():
            raise ValueError('Das Netz ist leer oder ungültig.')
        if colors is not None and len(colors) != len(U):
            raise ValueError('Zahl der Farben und Dreiecke passt nicht zusammen.')
        self._live(obj)
        if undo:
            app.push_undo()
        else:
            try:
                app._set_dirty(True)
            except Exception:   # noqa
                pass
        self._modes_off(obj)
        sc.bake_mesh(obj, U, color, colors)
        for k, v in (params or {}).items():
            if v is None:
                obj.params.pop(k, None)
            else:
                obj.params[k] = sc.freeze(v)
        obj.touch()
        try:
            app._selection_changed()
        except Exception:   # noqa
            pass
        app.redraw()
        return obj

    # ------------------------------------------------------------ KI-Anbindung (MCP, seit 0.152.0)
    def add_mcp_tool(self, name, description, schema, fn, write=True, title=None):
        """Werkzeug fuer den MCP-Server (KI steuert HoneyCAD): name = kleine Buchstaben, Ziffern, _; description = kurz und genau,
        fuer die KI geschrieben; schema = JSON-Schema der Eingaben ({'type': 'object', 'properties': {...}, 'required': [...]}); fn(**eingaben)
        laeuft im Hauptfaden und gibt ein dict zurueck (Schluessel '__image__' = PIL-Bild wird mitgeschickt). ValueError = Meldung an
        die KI. write=False: auch im Nur-Lesen-Modus erlaubt. Verschwindet beim Ausschalten des Add-ons."""
        from . import mcptools
        mcptools.add_extra(name, description, schema, fn, write, title, self.key)
        self._mcp.append(name)

    # ------------------------------------------------------------ Generatoren und Kacheln (seit 0.193.0)
    def add_generators(self, module):
        """Eigene Generatoren: module = ein Modul des Add-ons (from . import gen) mit der Liste GENERATORS. Jeder Eintrag ist ein dict: style, label,
        defaults, help, print, fields und calc(d) -> dict(parts=[dict(mesh=Manifold, color, name)], facts, notes); dazu frei, was hc/mechgen.py bei
        EXTERN aufzaehlt. Das Fenster, die Vorschau, Profile, Rueckgaengig, „Generator bearbeiten“ und die KI-Werkzeuge kommen von HoneyCAD.
        Gerechnet wird meist in einem Hilfsprozess: das Modul und die __init__.py duerfen beim Laden kein Fenster und kein Tk brauchen."""
        from . import mechgen
        for spec in module.GENERATORS:
            mechgen.anmelden(spec, self.key, (self.folder, module.__name__.rsplit('.', 1)[-1]))
            self._gens.append(spec['style'])

    def add_tiles(self, folder, entries, images=None, tab='Generator'):
        """Ordner mit Kacheln rechts in der Bibliothek: entries = [(Beschriftung, 'mech', {'style': ..., Werte}, (B, T, H) in mm, Farbe)];
        images = {Beschriftung: PNG-Datei mit durchsichtigem Grund} fuer fertige Kachelbilder (sonst zeichnet HoneyCAD die Form)"""
        from . import scene as sc
        lib = dict(sc.CATEGORIES)[tab]
        f = sc.Folder(folder, entries)
        lib.append(f)
        sc.TILE_IMG.update(images or {})
        self._tiles.append((tab, f, list(images or {})))
        self._lib_new(tab)

    def _lib_new(self, tab):
        try:
            self.app._lib_neu(tab)
        except AttributeError:                                   # (Tests ohne Fenster)
            pass

    def on_quit(self, callback):
        """callback() vor dem Beenden von HoneyCAD: False = nicht beenden (z. B. weil im Fenster des Add-ons noch etwas offen ist und
        der Nutzer es behalten will). Seit 0.152.0."""
        self._quit.append(callback)

    def addon(self, key):
        """Modul eines anderen Add-ons (Ordnername), wenn es eingeschaltet ist, sonst None (seit 0.152.0)"""
        e = self._manager.loaded.get(key)
        return e[0] if e else None

    def _cleanup(self):
        from . import scene as sc
        if self._gens:
            from . import mechgen
            w = getattr(self.app, '_mech_win', None)
            if w is not None and self.app._mech_def.get('style') in self._gens:       # sein Fenster ist offen
                self.app._mech_close(keep=True)
            for st in self._gens:
                mechgen.abmelden(st)
            self._gens = []
        for tab, f, bilder in self._tiles:
            lib = dict(sc.CATEGORIES)[tab]
            lib[:] = [e for e in lib if e is not f]
            for b in bilder:
                sc.TILE_IMG.pop(b, None)
            self._lib_new(tab)
        self._tiles = []
        if self._mcp:
            from . import mcptools
            for n in self._mcp:
                mcptools.remove_extra(n, self.key)
            self._mcp = []
        for key in self._features:
            if sc.ADDON_FEATURES.get(key, {}).get('addon') == self.key:
                sc.ADDON_FEATURES.pop(key, None)
            self._touch_key(key)
        self._features = []
        for b in self._bar_items:
            try:
                m = getattr(b, '_menu', None)
                b.destroy()
                if m is not None:
                    m.destroy()
            except Exception:   # noqa
                pass
        self._bar_items = []
        for m, shown, sep in reversed(self._menu_items):
            try:
                i = self._find(m, shown)
                if i is not None:
                    m.delete(i)
                    if sep and i > 0 and m.type(i - 1) == 'separator':
                        m.delete(i - 1)
            except Exception:   # noqa
                pass
        self._menu_items = []

    # ------------------------------------------------------------ Objekte
    @property
    def project(self):
        """Nummer des offenen Projekts (seit 0.191.0): sie aendert sich, sobald ein anderes geoeffnet wird. Die Nummern der Teile (obj.id) koennen
        in zwei Projekten gleich sein. Ein Fenster, das zu einem Teil gehoert, merkt sich darum beide und vergleicht sie vor dem Uebernehmen"""
        return getattr(self.app, '_projekt', 0)

    def objects(self):
        return list(self.app.objs)

    def selected(self):
        return list(self.app.sel)

    def add_object(self, obj, select=True):
        """Ein neues Objekt (hc.scene.Obj) in den Entwurf - mit Rueckgaengig (Strg+Z)."""
        app = self.app
        app.push_undo()
        app.objs.append(obj)
        if select:
            app.sel = [obj]
        app._selection_changed()
        app.redraw()
        return obj

    def add_image_plane(self, image, width_mm=100.0, orientation='top', opacity=1.0, name=None, select=True):
        """Bild als Ebene (Vorlage zum Nachbauen): image = Dateiname oder PIL-Bild; Breite in mm (Hoehe nach dem
        Seitenverhaeltnis); orientation 'top' (liegend), 'front' (stehend, von vorne) oder 'side' (stehend, von rechts);
        opacity 0,05 .. 1. Mitten auf der Platte."""
        from . import imgplane
        if isinstance(image, str):
            from PIL import Image
            with Image.open(image) as im:
                im.load()
                o = imgplane.make(im, width_mm, orientation, opacity, name)
        else:
            o = imgplane.make(image, width_mm, orientation, opacity, name)
        return self.add_object(o, select)

    def redraw(self):
        self.app.redraw()

    def colors(self):
        """Farben und Schriften des aktuellen Designs fuer eigene Fenster: bg, panel, panel2, fg, muted, accent, font, font_b;
        dazu px(n): festes Pixelmass, das mit Bildschirm-DPI und UI-Groesse mitwaechst (seit 0.171.0)"""
        from . import ui as U
        return dict(bg=U.BG, panel=U.PANEL, panel2=U.PANEL2, fg=U.FG, muted=U.MUTED, accent=U.ACCTXT, font=U.FONT,
                    font_b=U.FONT_B, px=lambda n: U.px(self.app, n))

    # ------------------------------------------------------------ Meldungen, Dateien, Einstellungen
    def message(self, text):
        """Kurze Meldung in der Statuszeile"""
        self.app.hint(text)

    def error(self, text, title=None):
        from tkinter import messagebox
        messagebox.showerror(title or self.name, text, parent=self.app)

    def ask_open_file(self, title, filetypes):
        """Datei-Dialog 'Oeffnen' -> Pfad oder '' (filetypes wie tkinter: [('Bilder', '*.png *.jpg'), ...])"""
        from tkinter import filedialog
        try:
            start = self.app._work_dir()
        except Exception:   # noqa
            start = None
        return filedialog.askopenfilename(parent=self.app, title=title, filetypes=filetypes, initialdir=start)

    @property
    def settings(self):
        """Eigene Einstellungen des Add-ons (dict) - bleiben ueber den Neustart, wenn save_settings() gerufen wird."""
        allset = self.app.settings.setdefault(KEY_SET, {})
        return allset.setdefault(self.key, {})

    def save_settings(self):
        from . import ui
        ui.save_settings(self.app.settings)


def _stdlib_for_addons():
    """Wird nie aufgerufen: diese Module der Python-Standardbibliothek sollen in der EXE dabei sein, damit Add-ons sie
    benutzen koennen (exe_tool.imports liest die imports aus dem Quelltext)."""
    import base64, bisect, collections, colorsys, configparser, contextlib, copy, csv, dataclasses, datetime  # noqa
    import decimal, enum, fnmatch, fractions, functools, glob, hashlib, heapq, html, io, itertools, json, math  # noqa
    import operator, pathlib, queue, random, shutil, statistics, string, struct, tempfile, textwrap, threading  # noqa
    import time, tomllib, typing, urllib.parse, urllib.request, uuid, webbrowser, zipfile  # noqa
    import xml.etree.ElementTree  # noqa
