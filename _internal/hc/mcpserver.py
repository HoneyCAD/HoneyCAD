# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""MCP-Server fuer HoneyCAD (Model Context Protocol, Streamable HTTP, nur lokal).

KI-Programme (Claude Code, Claude Desktop ueber die stdio-Bruecke, Cursor, VS Code ...) koennen damit Modelle lesen, bauen und
aendern. Ohne Fremdpakete (nur Python-Standardbibliothek).

* Transport: Streamable HTTP, ein Endpunkt (/mcp), POST mit JSON-RPC (Anfrage -> application/json, Benachrichtigung -> 202), keine
  Sitzungen (zustandslos), GET/DELETE -> 405. Protokollversionen 2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05 (Aushandlung).
* Sicherheit: bindet nur an 127.0.0.1; Host- und Origin-Header muessen lokal sein (Schutz vor DNS-Rebinding, sonst 403);
  Zugriffstoken (Authorization: Bearer ...) standardmaessig verlangt; optional Nur-Lesen-Modus; Dateizugriff nur im Projektordner.
* Alle Werkzeuge laufen im Hauptthread der Oberflaeche (Tk ist nicht threadsicher): der HTTP-Thread legt den Auftrag in eine
  Warteschlange und wartet auf das Ergebnis (MainThreadBridge).
"""
import hmac
import json
import queue
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import busy
from .version import VERSION

PROTOCOLS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
SERVER_NAME = 'honeycad'
LOCAL_HOSTS = ('127.0.0.1', 'localhost', '[::1]', '::1')
MAX_BODY = 8 * 1024 * 1024
CALL_TIMEOUT = 300.0

INSTRUCTIONS = (
    "HoneyCAD is a small offline 3D CAD tool for 3D printing. Units are millimetres, Z points up, the work plane "
    "is the XY plane at z=0 centred on the origin (see get_scene_info for its size). 'position' of an object is the CENTRE of its "
    "bounding box; 'size' is [x, y, z] extent before rotation; 'rotation' is Euler angles in degrees (R = Rz*Ry*Rx). Objects with "
    "hole=true are subtracted from solids when grouped (group_objects). Typical workflow: list_shapes -> add_shape / update_object "
    "-> group_objects / align_objects -> screenshot to check the result -> export_model (STL/OBJ) or save_scene. hollow_object hollows a body, make_lid makes a lid for it, add_text_sign adds a layered text sign. Gears, timing belts, threaded screws/nuts and springs come from parametric generators: list_generators -> add_generator / update_generator (the answer contains key figures such as centre distance or spring rate). export_drawing writes a dimensioned PDF drawing and returns a build plan (tool calls that rebuild the model exactly). Every change is "
    "undoable (undo). The user sees all changes live in the HoneyCAD window. Add-ons can bring more tools (get_scene_info lists them): "
    "with the add-on Colorierer, paint_start / paint_view / paint / paint_finish colour a model for multi-colour printing; "
    "with the add-on Objekt separieren, split_start / split_view / split_auto / split_cut / split_check / split_finish split a figure into printable body parts "
    "with peg and hole."
)


class ToolError(Exception):
    """Fehler eines Werkzeugs (kommt als isError-Ergebnis beim Modell an)."""


class MainThreadBridge:
    """Fuehrt Funktionen im Tk-Hauptthread aus; Aufrufer (HTTP-Threads) warten auf das Ergebnis."""

    def __init__(self, root, poll_ms=15):
        self.root = root
        self.q = queue.Queue()
        self.poll_ms = poll_ms
        self._job = None
        self._stopped = False

    def start(self):
        self._stopped = False
        self._job = self.root.after(self.poll_ms, self._poll)

    def stop(self):
        self._stopped = True
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:   # noqa
                pass
            self._job = None
        while True:                       # wartende Auftraege freigeben
            try:
                job = self.q.get_nowait()
            except queue.Empty:
                break
            job['box'].update(ok=False, err=ToolError('HoneyCAD: MCP-Server wurde gestoppt'))
            job['ev'].set()

    def _poll(self):
        self._job = None
        if busy.active():                 # mitten in einer Rechnung (die Warteschleifen lassen Zeitgeber laufen): der Auftrag kommt danach dran
            if not self._stopped:
                self._job = self.root.after(self.poll_ms, self._poll)
            return
        n = 0
        while n < 6:
            try:
                job = self.q.get_nowait()
            except queue.Empty:
                break
            n += 1
            if job['cancel'].is_set():
                continue
            try:
                job['box'].update(ok=True, val=job['fn']())
            except BaseException as ex:   # noqa
                job['box'].update(ok=False, err=ex)
            job['ev'].set()
        if not self._stopped:
            self._job = self.root.after(self.poll_ms, self._poll)

    def call(self, fn, timeout=CALL_TIMEOUT):
        job = dict(fn=fn, ev=threading.Event(), box={}, cancel=threading.Event())
        self.q.put(job)
        if not job['ev'].wait(timeout):
            job['cancel'].set()
            raise ToolError('Zeitüberschreitung: HoneyCAD hat nicht rechtzeitig geantwortet (läuft gerade eine Berechnung oder ein Dialog?)')
        if job['box'].get('ok'):
            return job['box']['val']
        raise job['box']['err']


def _host_only(value):
    """'127.0.0.1:8765' -> '127.0.0.1'; '[::1]:80' -> '[::1]'."""
    v = (value or '').strip().lower()
    if v.startswith('['):
        return v.split(']')[0] + ']'
    return v.split(':')[0]


def validate_args(schema, args):
    """Sehr kleine JSON-Schema-Pruefung (type, enum, required, items) - gibt Fehlertext oder None zurueck."""
    if not isinstance(args, dict):
        return 'arguments muss ein Objekt sein'
    props = schema.get('properties', {})
    for k in schema.get('required', ()):
        if k not in args or args[k] is None:
            return 'Pflichtparameter fehlt: %s' % k
    for k, v in args.items():
        sp = props.get(k)
        if sp is None or v is None:
            continue
        err = _check(sp, v, k)
        if err:
            return err
    return None


def _check(sp, v, name):
    t = sp.get('type')
    if isinstance(t, list):
        if any(_check(dict(sp, type=x), v, name) is None for x in t):
            return None
        return '%s: falscher Typ' % name
    if t == 'string' and not isinstance(v, str):
        return '%s muss ein Text sein' % name
    if t == 'boolean' and not isinstance(v, bool):
        return '%s muss true/false sein' % name
    if t == 'integer' and (isinstance(v, bool) or not isinstance(v, int)):
        if isinstance(v, float) and v == int(v):
            return None
        return '%s muss eine ganze Zahl sein' % name
    if t == 'number' and (isinstance(v, bool) or not isinstance(v, (int, float))):
        return '%s muss eine Zahl sein' % name
    if t == 'array':
        if not isinstance(v, list):
            return '%s muss eine Liste sein' % name
        it = sp.get('items')
        if it:
            for i, x in enumerate(v):
                e = _check(it, x, '%s[%d]' % (name, i))
                if e:
                    return e
        if 'minItems' in sp and len(v) < sp['minItems']:
            return '%s braucht mindestens %d Einträge' % (name, sp['minItems'])
        if 'maxItems' in sp and len(v) > sp['maxItems']:
            return '%s darf höchstens %d Einträge haben' % (name, sp['maxItems'])
    if t == 'object' and not isinstance(v, dict):
        return '%s muss ein Objekt sein' % name
    if 'enum' in sp and v not in sp['enum']:
        return '%s muss eines von %s sein' % (name, ', '.join(map(str, sp['enum'])))
    return None


class McpServer:
    """HTTP-Server + JSON-RPC-Verteiler. `tools` = McpTools (Registry mit call/list)."""

    def __init__(self, bridge, tools, port=8765, token='', token_required=True):
        self.bridge = bridge
        self.tools = tools
        self.port = int(port)
        self.token = token
        self.token_required = bool(token_required)
        self.httpd = None
        self.thread = None
        self.ready = threading.Event()
        self.error = None
        self.log = []                    # (zeit, werkzeug, ok, kurztext)
        self.on_log = None               # Rueckruf im Hauptthread (optional)

    # ---- Start/Stopp
    def start(self):
        srv = self
        last = None
        base = self.port
        for k in range(0, 21 if base else 1):
            try:
                self.httpd = ThreadingHTTPServer(('127.0.0.1', base + k if base else 0), self._handler_class(srv))
                break
            except OSError as ex:
                last = ex
                self.httpd = None
        if self.httpd is None:
            self.error = last
            raise last
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs=dict(poll_interval=0.1), daemon=True)
        self.thread.start()
        self.ready.set()

    def stop(self):
        self.ready.clear()
        h, self.httpd = self.httpd, None
        if h is not None:
            try:
                h.shutdown()
            except Exception:   # noqa
                pass
            try:
                h.server_close()
            except Exception:   # noqa
                pass

    @property
    def url(self):
        return 'http://127.0.0.1:%d/mcp' % self.port

    # ---- JSON-RPC
    def handle_message(self, msg):
        """-> Antwort-dict oder None (Benachrichtigung/Antwort)."""
        if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0':
            return self._err(msg.get('id') if isinstance(msg, dict) else None, -32600, 'Ungültige JSON-RPC-Nachricht')
        method = msg.get('method')
        if method is None:
            return None                      # Antwort des Clients - nichts zu tun
        mid = msg.get('id')
        is_note = 'id' not in msg
        params = msg.get('params') or {}
        try:
            res = self._dispatch(method, params)
        except ToolError as ex:
            return None if is_note else self._err(mid, -32602, str(ex))
        except _MethodNotFound:
            return None if is_note else self._err(mid, -32601, 'Methode nicht gefunden: %s' % method)
        except Exception as ex:   # noqa
            return None if is_note else self._err(mid, -32603, 'Interner Fehler: %s' % ex)
        if is_note:
            return None
        return {'jsonrpc': '2.0', 'id': mid, 'result': res}

    @staticmethod
    def _err(mid, code, text):
        return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': code, 'message': text}}

    def _dispatch(self, method, params):
        if method == 'initialize':
            want = params.get('protocolVersion')
            ver = want if want in PROTOCOLS else PROTOCOLS[0]
            return {'protocolVersion': ver,
                    'capabilities': {'tools': {'listChanged': False}},
                    'serverInfo': {'name': SERVER_NAME, 'title': 'HoneyCAD', 'version': VERSION},
                    'instructions': INSTRUCTIONS}
        if method == 'ping':
            return {}
        if method.startswith('notifications/'):
            return None
        if method == 'tools/list':
            return {'tools': self.tools.list_tools()}
        if method == 'tools/call':
            name = params.get('name')
            if not self.tools.has(name):
                raise ToolError('Unbekanntes Werkzeug: %s' % name)
            return self._call_tool(name, params.get('arguments') or {})
        if method in ('resources/list', 'resources/templates/list'):
            return {'resources' if method == 'resources/list' else 'resourceTemplates': []}
        if method == 'prompts/list':
            return {'prompts': []}
        if method == 'logging/setLevel':
            return {}
        raise _MethodNotFound()

    def _call_tool(self, name, args):
        t0 = time.time()
        try:
            err = validate_args(self.tools.schema(name), args)
            if err:
                raise ToolError(err)
            out = self.bridge.call(lambda: self.tools.run(name, args), timeout=CALL_TIMEOUT)
            res = self.tools.to_result(out)
            ok = True
            short = ''
        except ToolError as ex:
            res = {'content': [{'type': 'text', 'text': 'Fehler: %s' % ex}], 'isError': True}
            ok, short = False, str(ex)
        except Exception as ex:   # noqa
            res = {'content': [{'type': 'text', 'text': 'Fehler: %s' % ex}], 'isError': True}
            ok, short = False, str(ex)
        self.log.append((time.time(), name, ok, short or json.dumps(args, ensure_ascii=False)[:120], round(time.time() - t0, 2)))
        if len(self.log) > 200:
            del self.log[:50]
        return res

    # ---- HTTP
    @staticmethod
    def _handler_class(srv):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            server_version = 'HoneyCAD-MCP/' + VERSION

            def log_message(self, *a):          # still
                pass

            def _send(self, code, body=None, ctype='application/json', extra=None):
                data = b'' if body is None else (body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8'))
                self.send_response(code)
                if data:
                    self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype == 'application/json' else ''))
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if data:
                    self.wfile.write(data)

            def _guard(self):
                """Prueft Pfad, Host, Origin, Token. -> True, wenn die Anfrage weiterbearbeitet werden darf."""
                path = self.path.split('?')[0]
                if path not in ('/mcp', '/mcp/', '/'):
                    self._send(404, {'error': 'nicht gefunden - der MCP-Endpunkt ist /mcp'})
                    return False
                if _host_only(self.headers.get('Host')) not in LOCAL_HOSTS:
                    self._send(403, {'error': 'Host nicht erlaubt (nur localhost)'})
                    return False
                org = self.headers.get('Origin')
                if org is not None:
                    m = re.match(r'^[a-z][a-z0-9+.-]*://([^/]+)', org.strip().lower())
                    if not m or _host_only(m.group(1)) not in LOCAL_HOSTS:
                        self._send(403, {'error': 'Origin nicht erlaubt'})
                        return False
                if srv.token_required:
                    auth = self.headers.get('Authorization') or ''
                    got = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
                    if not got or not hmac.compare_digest(got.encode('utf-8'), srv.token.encode('utf-8')):
                        self._send(401, {'error': 'Zugriffstoken fehlt oder falsch (Authorization: Bearer <Token>)'},
                                   extra={'WWW-Authenticate': 'Bearer realm="HoneyCAD MCP"'})
                        return False
                return True

            def do_POST(self):
                if not self._guard():
                    return
                pv = self.headers.get('MCP-Protocol-Version')
                if pv is not None and not re.match(r'^\d{4}-\d{2}-\d{2}$', pv.strip()):
                    self._send(400, srv._err(None, -32600, 'Ungültiger MCP-Protocol-Version-Header'))
                    return
                try:
                    n = int(self.headers.get('Content-Length') or '0')
                except ValueError:
                    n = -1
                if n <= 0 or n > MAX_BODY:
                    self.close_connection = True                 # den (zu grossen) Inhalt nicht einlesen
                    self._send(400 if n <= 0 else 413, srv._err(None, -32600, 'Ungültige oder zu große Anfrage'),
                               extra={'Connection': 'close'})
                    return
                try:
                    raw = self.rfile.read(n)
                    msg = json.loads(raw.decode('utf-8'))
                except Exception:   # noqa
                    self._send(400, srv._err(None, -32700, 'Ungültiges JSON'))
                    return
                if isinstance(msg, list):
                    outs = [r for r in (srv.handle_message(m) for m in msg) if r is not None]
                    if not outs:
                        self._send(202)
                    else:
                        self._send(200, outs)
                    return
                res = srv.handle_message(msg)
                if res is None:
                    self._send(202)
                else:
                    self._send(200, res)

            def do_GET(self):
                if not self._guard():
                    return
                self._send(405, {'error': 'kein SSE-Strom - bitte POST verwenden'}, extra={'Allow': 'POST'})

            def do_DELETE(self):
                if not self._guard():
                    return
                self._send(405, {'error': 'Sitzungen werden nicht verwendet'}, extra={'Allow': 'POST'})

            def do_OPTIONS(self):                 # kein CORS: Browser-Seiten sollen nicht zugreifen koennen
                self._send(405, extra={'Allow': 'POST'})

        return Handler


class _MethodNotFound(Exception):
    pass
