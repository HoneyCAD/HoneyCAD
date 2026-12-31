# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Verlauf auf der Platte (seit 0.98.0): Datei verlauf.dat im Ordner des Projekts.

Der Verlauf merkt sich jeden Stand des Entwurfs. Alle Staende einzeln zu speichern waere viel zu schwer (gemessen: das 150-Fache
der Projektdatei). Darum wird jedes Objekt zerlegt in
  * leicht: Name, Lage, Groesse, Drehung, Farbe, Schalter - das steht in jedem Stand,
  * schwer: die Form (Art, Einstellungen, Netz, Teile einer Gruppe ...) - als gepackter Text, in der Datei nur EINMAL je
    unterschiedlicher Form; die Staende nennen sie ueber ihre Pruefsumme.
Ein verschobenes oder umgefaerbtes Teil kostet so fast nichts.

Die Datei wird nur verlaengert (Satz fuer Satz angehaengt). Bricht das Schreiben ab, fehlt hoechstens der letzte Satz: beim Lesen
zaehlt alles bis zum letzten vollstaendigen Satz, ein angefangener wird beim naechsten Schreiben ueberschrieben.

Aufbau: Kennung, dann Saetze aus  Art (1 Byte: P = Form, S = Stand) + Laenge (4 Byte) + Inhalt.
  P: 20 Byte Pruefsumme (SHA-1 des ungepackten Texts) + gepackter Text (JSON der schweren Felder)
  S: gepackter Text  {"at": Zeit, "o": [[Kennung, Fassung, {leichte Felder}, Pruefsumme], ...]}

Seit 0.130.2 stehen GROSSE STUECKE einer Form (das Netz als Text, lange Zahlenlisten - auch in den Teilen einer Gruppe) als
eigener P-Satz nur EINMAL in der Datei; die Form nennt sie ueber {"$hcb": Pruefsumme}. Vorher schrieb jede Aenderung, die nicht
nur Lage/Groesse/Drehung/Farbe betraf (Einstellung am Netz, ein Teil in einer Gruppe verschoben), das ganze Netz noch einmal -
gemessen an Projekten des Nutzers: die Haelfte bis 85 % der Datei waren solche Kopien. Die Pruefsumme einer Form bleibt die des
ganzen Texts (alte Dateien und der Abgleich beim Oeffnen passen weiter); heavy() setzt die Stuecke wieder ein.
"""
import hashlib
import json
import os
import struct
import zlib

from . import bigtext

MAGIC = b'HCVERLAUF1\n'
NAME = 'verlauf.dat'
LIGHT = ('name', 'pos', 'size', 'rot', 'flip', 'color', 'hole', 'hidden', 'locked')
BLOB_MIN = 4096          # Stuecke ab so vielen Zeichen (als JSON) stehen einzeln und nur einmal in der Datei
REF = '$hcb'             # Verweis auf ein solches Stueck


def _cut(v, blobs):
    """Grosse Stuecke herausloesen und durch {"$hcb": Pruefsumme} ersetzen. Objekte und Listen von Objekten (Teile einer Gruppe)
    werden durchsucht, damit ein verschobenes Teil nicht die Netze der anderen mitschleppt. blobs: Pruefsumme -> JSON-Text"""
    if isinstance(v, dict):
        return {k: _cut(x, blobs) for k, x in v.items()}
    if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
        return [_cut(x, blobs) for x in v]
    if isinstance(v, (str, list)) and (len(v) * 2 >= BLOB_MIN or isinstance(v, list)):
        t = json.dumps(v, separators=(',', ':'))
        if len(t) >= BLOB_MIN:
            h = hashlib.sha1(t.encode('utf-8')).hexdigest()
            blobs[h] = t
            return {REF: h}
    return v


def _glue(v, get):
    """Gegenstueck zu _cut: Verweise durch die Stuecke ersetzen (get: Pruefsumme -> JSON-Text)"""
    if isinstance(v, dict):
        if len(v) == 1 and REF in v:
            return json.loads(get(v[REF]))
        return {k: _glue(x, get) for k, x in v.items()}
    if isinstance(v, list):
        return [_glue(x, get) for x in v]
    return v


class Form:
    """Schwere Felder eines Objekts; grosse Netze darin (bigtext.Big) werden erst beim Schreiben zu Text"""

    def __init__(self, d):
        self.d = d

    def parts(self):
        return bigtext.pieces(self.d, sort_keys=True, separators=(',', ':'))

    def text(self):
        return self.encode().decode('ascii')

    def encode(self, _code='ascii'):
        return b''.join(self.parts())

    def __len__(self):
        return sum(map(len, self.parts()))

    def __eq__(self, other):
        return self.text() == (other.text() if isinstance(other, Form) else other)

    def cut(self, blobs):
        """Wie _cut, grosse Netze stehen in blobs als Big. -> Text der Form"""
        def out(v):
            if isinstance(v, bigtext.Big):
                h = hashlib.sha1(b'"')
                for b in v.parts():
                    h.update(b)
                h.update(b'"')
                blobs[h.hexdigest()] = v
                return {REF: h.hexdigest()}
            if isinstance(v, dict):
                return {k: out(x) for k, x in v.items()}
            return [out(x) for x in v] if isinstance(v, list) and v and all(isinstance(x, dict) for x in v) else v
        return json.dumps(_cut(out(self.d), blobs), sort_keys=True, separators=(',', ':'))


def _pack(t):
    """Text oder Netz (Big) gepackt"""
    if not isinstance(t, bigtext.Big):
        return zlib.compress(t.encode('utf-8'), 6)
    c = zlib.compressobj(6)
    return b''.join([c.compress(b'"')] + [c.compress(b) for b in t.parts()] + [c.compress(b'"'), c.flush()])


def split(o):
    """Objekt -> (leichte Felder als dict, schwere Felder als Form, Pruefsumme ihres Texts)"""
    return split_alle([o])[0]


def split_alle(objs):
    """split fuer jedes Objekt; die Pruefsummen grosser Netze entstehen nebeneinander (0.191.0: 405 MB in 0.2 statt 0.5 s)"""
    L = []
    with bigtext.collect():
        for o in objs:
            d = o.to_dict()
            L.append(({k: d[k] for k in LIGHT if k in d}, Form({k: v for k, v in d.items() if k not in LIGHT})))

    def summe(f):
        h = hashlib.sha1()
        for b in f.parts():
            h.update(b)
        return h.hexdigest()
    if len(L) > 1 and sum(len(o.base or ()) for o in objs) > 100000:
        from concurrent.futures import ThreadPoolExecutor        # (hashlib und das Rust-Modul rechnen ohne die Python-Sperre)
        with ThreadPoolExecutor(min(len(L), 8, os.cpu_count() or 1)) as ex:
            S = list(ex.map(summe, [f for _l, f in L]))
    else:
        S = [summe(f) for _l, f in L]
    return [(li, f, s) for (li, f), s in zip(L, S)]


class Store:
    """Die Verlaufsdatei eines Projekts: lesen, verlaengern, neu schreiben."""

    def __init__(self, path):
        self.path = path
        self.index = {}                # Pruefsumme -> (Stelle des gepackten Texts in der Datei, Laenge)
        self.end = 0                   # bis hier ist die Datei vollstaendig (hier wird angehaengt)
        self.n_states = 0
        self.loaded = False

    # ------------------------------------------------------------ lesen
    def load(self):
        """Datei durchgehen -> Liste der Staende (dicts wie oben). Fehlt die Datei oder ist sie fremd: leere Liste."""
        self.index, self.end, self.n_states, self.loaded = {}, 0, 0, True
        states = []
        try:
            with open(self.path, 'rb') as f:
                if f.read(len(MAGIC)) != MAGIC:
                    return []
                self.end = len(MAGIC)
                size = os.fstat(f.fileno()).st_size
                while True:
                    head = f.read(5)
                    if len(head) < 5:
                        break
                    kind, n = head[:1], struct.unpack('<I', head[1:])[0]
                    at = f.tell()
                    if at + n > size:
                        break                                    # angefangener Satz am Ende: zaehlt nicht
                    data = f.read(n if kind == b'S' else min(n, 20))      # von den Formen nur die Pruefsumme (0.190.0)
                    f.seek(at + n)
                    if kind == b'P' and n > 20:
                        self.index[data[:20].hex()] = (at + 20, n - 20)
                    elif kind == b'S':
                        try:
                            states.append(json.loads(zlib.decompress(data).decode('utf-8')))
                        except Exception:   # noqa - beschaedigter Stand: ueberspringen
                            pass
                    self.end = at + n
        except OSError:
            return []
        self.n_states = len(states)
        return states

    def heavy(self, h):
        """Text der schweren Felder zu einer Pruefsumme (aus der Datei gelesen; einzeln abgelegte Stuecke wieder eingesetzt)"""
        with open(self.path, 'rb') as f:
            def get(k):
                at, n = self.index[k]
                f.seek(at)
                return zlib.decompress(f.read(n)).decode('utf-8')
            text = get(h)
            if '"%s"' % REF not in text:
                return text
            return json.dumps(_glue(json.loads(text), get), sort_keys=True, separators=(',', ':'))

    # ------------------------------------------------------------ schreiben
    @staticmethod
    def _rec(kind, data):
        return kind + struct.pack('<I', len(data)) + data

    def append(self, payloads, states):
        """Neue Formen [(Pruefsumme, Text)] und neue Staende anhaengen. -> True / False"""
        if not self.loaded:
            self.load()
        if not payloads and not states:
            return True
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            new = not os.path.isfile(self.path) or self.end < len(MAGIC)
            with open(self.path, 'wb' if new else 'r+b') as f:
                if new:
                    f.write(MAGIC)
                    self.end = len(MAGIC)
                    self.index = {}
                f.seek(self.end)
                f.truncate()
                for h, text in payloads:
                    if h in self.index:
                        continue
                    blobs = {}
                    if isinstance(text, Form):
                        text = text.cut(blobs)
                    elif len(text) >= BLOB_MIN:                    # grosse Stuecke einzeln (nur einmal in der Datei)
                        text = json.dumps(_cut(json.loads(text), blobs), sort_keys=True, separators=(',', ':'))
                    for bh, bt in blobs.items():
                        if bh in self.index:
                            continue
                        z = _pack(bt)
                        f.write(self._rec(b'P', bytes.fromhex(bh) + z))
                        self.index[bh] = (f.tell() - len(z), len(z))
                    z = zlib.compress(text.encode('utf-8'), 6)
                    f.write(self._rec(b'P', bytes.fromhex(h) + z))
                    self.index[h] = (f.tell() - len(z), len(z))
                for s in states:
                    f.write(self._rec(b'S', zlib.compress(json.dumps(s, separators=(',', ':')).encode('utf-8'), 6)))
                    self.n_states += 1
                self.end = f.tell()
            return True
        except OSError:
            return False

    def rewrite(self, states):
        """Datei neu schreiben mit genau diesen Staenden und nur den Formen, die sie brauchen (aufraeumen). -> True / False"""
        if not self.loaded:
            self.load()
        need = []
        for s in states:
            for it in s['o']:
                if it[3] not in need:
                    need.append(it[3])
        tmp = self.path + '.neu'
        try:
            texts = [(h, self.heavy(h)) for h in need if h in self.index]
            st = Store(tmp)
            st.loaded = True
            if not st.append(texts, states):
                return False
            os.replace(tmp, self.path)
            self.index, self.end, self.n_states = st.index, st.end, st.n_states
            return True
        except (OSError, KeyError, ValueError, zlib.error):
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            return False

    def remove(self):
        try:
            if os.path.isfile(self.path):
                os.remove(self.path)
        except OSError:
            pass
        self.index, self.end, self.n_states = {}, 0, 0
