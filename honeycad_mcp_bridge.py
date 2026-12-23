# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""HoneyCAD-MCP-Bruecke: stdio <-> HTTP.

Programme, die MCP-Server nur als Unterprozess (stdio) starten koennen (z. B. Claude Desktop), sprechen ueber diese kleine Datei mit dem
laufenden HoneyCAD-MCP-Server (HoneyCAD: Knopf "MCP" oben rechts). Nur Python-Standardbibliothek.

    python honeycad_mcp_bridge.py --url http://127.0.0.1:8765/mcp --token <Token>

(oder Umgebungsvariablen HONEYCAD_MCP_URL / HONEYCAD_MCP_TOKEN). Jede Zeile auf stdin ist eine JSON-RPC-Nachricht, jede Antwort
kommt als eine Zeile auf stdout. Meldungen/Fehler gehen auf stderr."""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def main(argv=None):
    ap = argparse.ArgumentParser(description='HoneyCAD MCP stdio bridge')
    ap.add_argument('--url', default=os.environ.get('HONEYCAD_MCP_URL', 'http://127.0.0.1:8765/mcp'))
    ap.add_argument('--token', default=os.environ.get('HONEYCAD_MCP_TOKEN', ''))
    ap.add_argument('--timeout', type=float, default=330.0)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', newline='\n')
        sys.stdin.reconfigure(encoding='utf-8')

    def out(obj):
        sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + '\n')
        sys.stdout.flush()

    def fail(mid, text):
        if mid is not None:
            out({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32000, 'message': text}})
        print('honeycad-bridge: ' + text, file=sys.stderr, flush=True)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            print('honeycad-bridge: ungueltiges JSON ignoriert', file=sys.stderr, flush=True)
            continue
        mid = msg.get('id') if isinstance(msg, dict) else None
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if a.token:
            headers['Authorization'] = 'Bearer ' + a.token
        req = urllib.request.Request(a.url, data=line.encode('utf-8'), headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=a.timeout) as r:
                body = r.read()
                if r.status == 202 or not body:
                    continue
                data = json.loads(body.decode('utf-8'))
                if isinstance(data, list):
                    for d in data:
                        out(d)
                else:
                    out(data)
        except urllib.error.HTTPError as ex:
            try:
                detail = json.loads(ex.read().decode('utf-8')).get('error', '')
            except Exception:   # noqa
                detail = ''
            fail(mid, 'HoneyCAD antwortet mit HTTP %d %s' % (ex.code, detail if isinstance(detail, str) else json.dumps(detail)))
        except (urllib.error.URLError, OSError) as ex:
            fail(mid, 'HoneyCAD ist nicht erreichbar (%s). Läuft HoneyCAD und ist der MCP-Server gestartet (Knopf "MCP")?' % ex)
    return 0


if __name__ == '__main__':
    sys.exit(main())
