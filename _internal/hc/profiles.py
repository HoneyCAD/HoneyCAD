# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Profile der Generatoren (seit 0.133.0) - gespeicherte Einstellungen je Generator, ohne Tk (Fenster: hc/profilemode.py).

Nutzer: "einen kleinen profil-manager mit öffnen/speichern/umbenennen/löschen und einer liste von profilen" - so muss man nicht
jedes Mal alles neu einstellen. Ablage: Ordner "Profile" neben dem Programm, darin je Generator ein Ordner (z. B.
"SVG_Generator", "Stempel") mit je einer Datei <Name>.profile. Entwicklung und EXE sind getrennt: die Python-Fassung nimmt
"Profile" im Projektordner, die EXE den neben HoneyCAD.exe; der EXE-Bau legt dort nur die Standard-Profile an
(exe_tool.py profiles).

 * Datei: JSON (UTF-8, lesbar) mit Kennung, Formatversion, Generator, Name, Programmversion, Zeitpunkt und den Einstellungen.
   Beim Laden zaehlen nur die Einstellungen; fehlende (neuere) Schluessel bekommen die Vorgabe, unbekannte fallen weg.
 * "Standard" = die Vorgaben des Programms: geschuetzt (nicht ueberschreiben, umbenennen, loeschen), wird neu geschrieben, wenn
   es fehlt oder nicht mehr zu den Vorgaben passt (wie die System-Profile bei PrusaSlicer, die nur lesbar sind).
 * Speichern ueber eine Zwischendatei im selben Ordner, flush + fsync, dann os.replace: nie ein halb geschriebenes Profil.
 * Namen wie unter Windows erlaubt: keine Zeichen < > : " / \\ | ? *, keine Steuerzeichen, nicht CON/PRN/AUX/NUL/COM0-9/LPT0-9,
   kein Punkt oder Leerzeichen am Ende; Gross-/Kleinschreibung zaehlt beim Vergleich nicht (wie im Dateisystem)."""
import datetime
import json
import os
import re
import sys
import tempfile

FORMAT = 'HoneyCAD-Profil'
VERSION = 1
EXT = '.profile'
STANDARD = 'Standard'
INDIVIDUAL = 'Individuell...'
MAX_NAME = 60
BAD_CHARS = '<>:"/\\|?*'
RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % i for i in range(10)} | {'LPT%d' % i for i in range(10)}


class ProfileError(Exception):
    """Meldung fuer den Nutzer: deutsche Vorlage + Werte (tr(T) uebersetzt sie)."""

    def __init__(self, txt, args=()):
        self.txt, self.vals = txt, tuple(args)
        super().__init__(txt % self.vals if self.vals else txt)

    def tr(self, T):
        return T(self.txt) % self.vals if self.vals else T(self.txt)


# ------------------------------------------------------------------ Ordner
def root():
    """Ordner "Profile": HC_PROFILES (nur Tests) - sonst neben dem Programm (EXE: neben HoneyCAD.exe)."""
    env = os.environ.get('HC_PROFILES')
    if env:
        return env
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'Profile')
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Profile')


def folder_name(title):
    """Titel eines Generators -> Ordnername (wie "SVG_Generator"): Umlaute ausgeschrieben, Leerzeichen als _, nur A-Z a-z 0-9 _ -"""
    s = str(title)
    for a, b in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('Ä', 'Ae'), ('Ö', 'Oe'), ('Ü', 'Ue'), ('ß', 'ss')):
        s = s.replace(a, b)
    s = re.sub(r'[^A-Za-z0-9_-]+', '_', s).strip('_')
    return s or 'Generator'


def folder(gen, create=True):
    p = os.path.join(root(), gen)
    if create:
        os.makedirs(p, exist_ok=True)
    return p


def path_of(gen, name):
    return os.path.join(folder(gen, create=False), name + EXT)


# ------------------------------------------------------------------ Namen
def check_name(name, allow_standard=False):
    """Fehlertext (deutsch, mit %s-Werten als Tupel) oder None, wenn der Name als Dateiname taugt."""
    n = str(name or '')
    if not n.strip():
        return ('Bitte einen Namen eingeben.', ())
    if n != n.strip() or n.endswith('.'):
        return ('Der Name darf nicht mit einem Leerzeichen oder Punkt enden oder mit einem Leerzeichen beginnen.', ())
    if len(n) > MAX_NAME:
        return ('Der Name ist zu lang (höchstens %d Zeichen).', (MAX_NAME,))
    bad = sorted(set(c for c in n if c in BAD_CHARS or ord(c) < 32))
    if bad:
        return ('Diese Zeichen gehen in einem Namen nicht: %s', (' '.join(c if ord(c) >= 32 else '?' for c in bad),))
    if n.split('.')[0].upper() in RESERVED:
        return ('„%s“ ist unter Windows ein reservierter Name - bitte einen anderen wählen.', (n,))
    if not allow_standard and n.lower() == STANDARD.lower():
        return ('„Standard“ sind die Vorgaben des Programms und bleiben geschützt - bitte einen anderen Namen wählen.', ())
    return None


def _err(msg):
    return ProfileError(msg[0], msg[1])


def names(gen):
    """Alle Profile des Generators: Standard zuerst, dann nach Namen (ohne Gross-/Kleinschreibung, Zahlen der Groesse nach)."""
    p = folder(gen, create=False)
    try:
        files = [f[:-len(EXT)] for f in os.listdir(p) if f.lower().endswith(EXT) and os.path.isfile(os.path.join(p, f))]
    except OSError:
        files = []

    def key(n):
        return [(0, int(t), '') if t.isdigit() else (1, 0, t) for t in re.split(r'(\d+)', n.lower()) if t]
    rest = sorted((n for n in files if n.lower() != STANDARD.lower()), key=key)
    return ([STANDARD] if any(n.lower() == STANDARD.lower() for n in files) else []) + rest


def find(gen, name):
    """Vorhandener Name in der Schreibweise auf der Platte (Vergleich ohne Gross-/Kleinschreibung) oder None"""
    low = str(name).lower()
    return next((n for n in names(gen) if n.lower() == low), None)


# ------------------------------------------------------------------ Lesen / Schreiben
def plain(x):
    """Werte wie nach dem Speichern (Tupel -> Listen, nur JSON-Typen) - zum Vergleichen"""
    return json.loads(json.dumps(x, ensure_ascii=False))


def _write(path, data):
    """Sicher schreiben: Zwischendatei im selben Ordner, flush + fsync, os.replace (ersetzt in einem Schritt)."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.~', suffix=EXT + '.tmp', dir=d)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def read(gen, name):
    """Ganze Profil-Datei (dict) oder ProfileError (fehlt, kaputt, falscher Generator)."""
    real = find(gen, name)
    if real is None:
        raise ProfileError('Das Profil „%s“ gibt es nicht (mehr).', (name,))
    try:
        with open(path_of(gen, real), 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as ex:
        raise ProfileError('Das Profil „%s“ lässt sich nicht lesen (%s).', (real, type(ex).__name__))
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('settings'), dict):
        raise ProfileError('„%s“ ist kein HoneyCAD-Profil.', (real,))
    if data.get('generator') not in (None, gen):
        raise ProfileError('Das Profil „%s“ gehört zu einem anderen Generator (%s).', (real, data.get('generator')))
    data['name'] = real
    return data


def load(gen, name):
    return dict(read(gen, name)['settings'])


def save(gen, name, settings, title='', protect=True):
    """Einstellungen als Profil speichern (vorhandenes gleichen Namens wird ersetzt). -> Name wie gespeichert"""
    msg = check_name(name, allow_standard=not protect)
    if msg:
        raise _err(msg)
    real = find(gen, name) or name
    if protect and real.lower() == STANDARD.lower():
        raise _err(check_name(STANDARD))
    from .version import VERSION as APP
    data = dict(format=FORMAT, version=VERSION, generator=gen, title=title or gen, name=real, app=APP,
                saved=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), settings=plain(settings))
    _write(path_of(gen, real), data)
    return real


def rename(gen, old, new):
    real = find(gen, old)
    if real is None:
        raise ProfileError('Das Profil „%s“ gibt es nicht (mehr).', (old,))
    if real.lower() == STANDARD.lower():
        raise _err(check_name(STANDARD))
    msg = check_name(new)
    if msg:
        raise _err(msg)
    other = find(gen, new)
    if other is not None and other.lower() != real.lower():
        raise ProfileError('Ein Profil „%s“ gibt es schon.', (other,))
    data = read(gen, real)
    data['name'] = new
    src, dst = path_of(gen, real), path_of(gen, new)
    if real.lower() == new.lower():                              # nur Gross-/Kleinschreibung: ueber einen Zwischennamen
        tmp = src + '.~ren'
        os.replace(src, tmp)
        src = tmp
    _write(dst, data)
    if os.path.abspath(src) != os.path.abspath(dst):
        os.remove(src)
    return new


def delete(gen, name):
    real = find(gen, name)
    if real is None:
        return
    if real.lower() == STANDARD.lower():
        raise _err(check_name(STANDARD))
    os.remove(path_of(gen, real))


# Ordner, die mit 0.166.0 einen neuen Namen haben (Kettengeflecht ohne fremde Namen): eigene Profile ziehen mit um
OLD_FOLDERS = {'Kettengeflecht_HoneyCAD-Gewebe': 'Kettengeflecht_NASA_Sechseck', 'Kettengeflecht_Dreieck-Gewebe': 'Kettengeflecht_NASA_Dreiecke',
               'Kettengeflecht_Bogenwaben': 'Kettengeflecht_MIT-Geflecht'}


def adopt_old(gen):
    """Profile aus dem frueheren Ordner eines umbenannten Generators uebernehmen. Gibt es den Namen im neuen Ordner schon, bleibt die
    alte Datei liegen; nur ein leerer alter Ordner verschwindet. -> Anzahl uebernommener eigener Profile"""
    old = OLD_FOLDERS.get(gen)
    if not old or not os.path.isdir(folder(old, create=False)):
        return 0
    n = 0
    for name in names(old):
        if name.lower() == STANDARD.lower():                     # Vorgaben schreibt HoneyCAD selbst neu
            try:
                os.remove(path_of(old, name))
            except OSError:
                pass
            continue
        if find(gen, name) is not None:
            continue
        try:
            d = read(old, name)
            d['generator'] = gen
            folder(gen)
            _write(path_of(gen, name), d)
            os.remove(path_of(old, name))
            n += 1
        except (ProfileError, OSError):
            pass
    try:
        os.rmdir(folder(old, create=False))                      # nur, wenn nichts mehr darin liegt
    except OSError:
        pass
    return n


def ensure_standard(gen, defaults, title=''):
    """Standard.profile schreiben, wenn es fehlt, kaputt ist oder nicht mehr den Vorgaben entspricht. -> True, wenn geschrieben"""
    adopt_old(gen)
    try:
        if plain(load(gen, STANDARD)) == plain(defaults):
            return False
    except ProfileError:
        pass
    old = find(gen, STANDARD)
    if old is not None and old != STANDARD:                      # falsch geschrieben ("standard"): ersetzen
        try:
            os.remove(path_of(gen, old))
        except OSError:
            pass
    save(gen, STANDARD, defaults, title, protect=False)
    return True


def same(state, settings):
    """Passt der Zustand zu den gespeicherten Einstellungen? Verglichen werden die Schluessel des Profils (aeltere Profile ohne
    neue Schluessel passen weiter); 2 und 2.0 sind gleich."""
    a, b = plain(state), plain(settings)
    return all(k in a and a[k] == v for k, v in b.items())


def merged(defaults, current, settings, keep=()):
    """Zustand nach dem Laden: Vorgaben, darueber die nicht gespeicherten Werte des Objekts (keep), darueber das Profil"""
    out = dict(defaults)
    out.update({k: current[k] for k in keep if k in current})
    out.update({k: v for k, v in settings.items() if k in defaults and k not in keep})
    return out


def free_name(gen, base='Profil'):
    """Vorschlag fuer ein neues Profil: "Profil 1", "Profil 2", ..."""
    have = {n.lower() for n in names(gen)}
    i = 1
    while ('%s %d' % (base, i)).lower() in have:
        i += 1
    return '%s %d' % (base, i)


# ------------------------------------------------------------------ alle Generatoren (EXE-Bau, Tests)
def catalog():
    """[(Ordner, Titel, Vorgaben)] aller Generatoren mit Profilen - die Vorgaben genau so, wie die Fenster sie speichern."""
    from . import chainmail, flatbox, hollow, mechgen, moldgen, negmold, stamp, svggen, textsign, valvecalc
    out = [(folder_name(lab), lab, mechgen.norm({'style': st})) for st, lab in mechgen.STYLES]
    out += [chain_gen(st) + (chain_defaults(st),) for st, _lab in chainmail.STYLES]
    out += [('SVG_Generator', 'SVG Generator', svggen.profile_defaults()),
            ('Gussform_positiv', 'Gussform (positiv)', strip(moldgen.norm({}), MOLD_KEEP)),
            ('Gussform_negativ', 'Negative Gussform', strip(negmold.norm({}), NEGMOLD_KEEP)),
            ('Gussform_flach', 'Flache Gussform', strip(flatbox.norm({}), FLATBOX_KEEP)),
            ('Stempel', 'Stempel', stamp.norm({})),
            ('Ventilkappe_in_Figur', 'Ventilkappe in Figur einbauen', strip(valvecalc.norm({}), VALVE_KEEP)),
            ('Text-Schild', 'Text-Schild', textsign.norm({})),
            ('Aushoehlen', 'Körper aushöhlen', hollow.hollow_defaults()),
            ('Deckel', 'Deckel', hollow.lid_norm({}))]
    return out


def chain_gen(style):
    """Kettengeflecht: je Art ein Ordner wie die Kacheln im Ordner "Kettengeflecht" -> (Ordner, Titel)"""
    from . import chainmail as cm
    lab = dict(cm.STYLES).get(style, style)
    return 'Kettengeflecht_' + folder_name(lab), 'Kettengeflecht (%s)' % lab


def chain_defaults(style):
    """Vorgaben einer Art genau wie ihre Kachel (Anzahl, Farbe) - sonst die der Art"""
    from . import chainmail as cm
    from . import scene as sc
    for f in sc.LIBRARY_GEN:
        if isinstance(f, sc.Folder) and f.label == 'Kettengeflecht':
            for e in f.entries:
                if e[1] == 'chain' and e[2].get('style') == style:
                    return cm.norm(dict(e[2], color=e[4]))
    return cm.norm({'style': style})


# Werte, die zum Objekt gehoeren (Lage von Schnitten, Loechern, Noppen) - nicht im Profil, beim Laden bleiben sie
MOLD_KEEP = ('cut', 'cut2', 'holes')
NEGMOLD_KEEP = ('cut', 'knobs')
FLATBOX_KEEP = ('rot',)
VALVE_KEEP = ('cut', 'dx', 'dy')


def strip(d, keep):
    return {k: v for k, v in d.items() if k not in keep}


def write_standards(base):
    """EXE-Bau: unter base je Generator nur Standard.profile anlegen (vorhandene eigene Profile bleiben). -> Anzahl"""
    old = os.environ.get('HC_PROFILES')
    os.environ['HC_PROFILES'] = base
    try:
        n = 0
        for gen, title, d in catalog():
            ensure_standard(gen, d, title)
            n += 1
        return n
    finally:
        if old is None:
            os.environ.pop('HC_PROFILES', None)
        else:
            os.environ['HC_PROFILES'] = old
