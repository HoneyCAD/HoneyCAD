# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Update von GitHub (seit 0.170.0) oder aus einem Archiv (.rar / .zip): entpackt, ersetzt die Programmdateien, behaelt
Einstellungen, Modelle, eigene Profile und Add-ons. Fenster dazu: hc/updatemode.py.

Alles passiert im HoneyCAD-Ordner (Temp-Ordner _update_tmp, beim Quellcode Sicherung in _backup). Aktiv wird das Update nach dem
Neustart des Programms.

GitHub wird gefragt, wenn der Nutzer auf "Update ..." klickt, und einmal beim Programmstart (hc/updatehinweis.py, abschaltbar); uebertragen wird nichts ausser der Anfrage selbst (Kennung
"HoneyCAD"). Gelesen wird die neueste veroeffentlichte Version (keine Entwuerfe, keine Vorabversionen); geladen wird nur das
Programm-ZIP dieses Projekts, und nur mit passender SHA-256-Pruefsumme wird es entpackt.
"""
import errno
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

from .i18n import T

FROZEN = getattr(sys, 'frozen', False)
APP_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(APP_DIR, '_update_tmp')
NEU = os.path.join(TMP, 'neu')           # hierhin wird entpackt (eigener Unterordner: im ZIP liegt das Programm ganz oben)
BACKUP = os.path.join(APP_DIR, '_backup')

REPO = 'HoneyCAD/HoneyCAD'
API = 'https://api.github.com/repos/%s/releases/latest' % REPO
PAGE = 'https://github.com/%s/releases' % REPO
DOWNLOAD = 'https://github.com/%s/releases/download/' % REPO        # nur von hier wird geladen
SUMS = 'SHA256SUMS.txt'
AGENT = 'HoneyCAD'
PLATZ = 4.0                              # freier Platz, den ein Update braucht: Vielfaches der ZIP-Groesse (ZIP 1, entpackt 2,4, Reserve)

# Werden beim Update NIE ueberschrieben / angefasst (Nutzerdaten und Build-Ordner)
KEEP = {'einstellungen.json', 'modelle', 'test_modelle', '_temp', '_update_tmp', '_backup', '00_backup', '_pip_tmp', 'dist',
        'build', '__pycache__', '.git'}


def _tools():
    """Moegliche RAR-Entpacker (WinRAR, 7-Zip, Windows-tar) in Reihenfolge der Eignung."""
    pf = [os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', '')]
    cands = []
    for base in pf:
        if not base:
            continue
        cands += [(os.path.join(base, 'WinRAR', 'UnRAR.exe'), 'rar'),
                  (os.path.join(base, 'WinRAR', 'Rar.exe'), 'rar'),
                  (os.path.join(base, '7-Zip', '7z.exe'), '7z')]
    for name, kind in (('unrar', 'rar'), ('7z', '7z'), ('7za', '7z')):
        w = shutil.which(name)
        if w:
            cands.append((w, kind))
    sysroot = os.environ.get('SystemRoot', r'C:\Windows')
    cands.append((os.path.join(sysroot, 'System32', 'tar.exe'), 'tar'))
    return [c for c in cands if os.path.isfile(c[0])]


class UpdateError(RuntimeError):
    """Meldung fuer den Nutzer (schon uebersetzt); art: 'keine' (nichts veroeffentlicht), 'netz', 'limit', 'datei', 'ordner'"""

    def __init__(self, art, text):
        self.art = art
        super().__init__(text)


class Abgebrochen(Exception):
    """Der Nutzer hat abgebrochen"""


# ------------------------------------------------------------------ GitHub
def _curl():
    p = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'curl.exe')
    return p if os.path.isfile(p) else shutil.which('curl')


def _cert_problem(ex):
    r = getattr(ex, 'reason', ex)
    return isinstance(ex, ssl.SSLError) or isinstance(r, ssl.SSLError)


def _http_error(code):
    if code == 404:
        return UpdateError('keine', T('Auf GitHub ist noch keine Version zum Herunterladen veröffentlicht.'))
    if code in (403, 429):
        return UpdateError('limit', T('GitHub nimmt gerade keine weiteren Anfragen an. Bitte in einer Stunde noch einmal versuchen.'))
    return UpdateError('netz', T('GitHub antwortet mit einem Fehler (%s). Bitte später noch einmal versuchen.') % code)


def _offline():
    return UpdateError('netz', T('GitHub ist gerade nicht erreichbar. Besteht eine Internetverbindung?'))


def fetch(url, dest=None, progress=None, stop=None, timeout=20):
    """url in die Datei dest laden (None: Inhalt als bytes zurueck). progress(bytes), stop() -> True bricht ab (Abgebrochen).
    Wirft UpdateError. Fehlt Windows das Stammzertifikat (es laedt sie erst bei Bedarf nach, Python stoesst das nicht an),
    uebernimmt das curl von Windows, das ueber Windows prueft - die Pruefung wird nie abgeschaltet."""
    req = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': 'application/vnd.github+json, */*'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, (open(dest, 'wb') if dest else io.BytesIO()) as f:
            want, n = r.headers.get('Content-Length'), 0
            while True:
                if stop is not None and stop():
                    raise Abgebrochen()
                b = r.read(1 << 18)
                if not b:
                    break
                f.write(b)
                n += len(b)
                if progress is not None:
                    progress(n)
            if want and want.isdigit() and int(want) != n:
                raise UpdateError('netz', T('Der Download ist unvollständig. Bitte noch einmal versuchen.'))
            return None if dest else f.getvalue()
    except urllib.error.HTTPError as ex:
        raise _http_error(ex.code)
    except (OSError, http.client.HTTPException) as ex:           # auch URLError, Zeitueberschreitung, abgerissen, volle Platte
        if _cert_problem(ex) and _curl():
            return _fetch_curl(url, dest, progress, stop)
        if getattr(ex, 'errno', None) == errno.ENOSPC:
            raise _voll()
        raise _offline()


def _fetch_curl(url, dest=None, progress=None, stop=None):
    cmd = [_curl(), '-sSL', '--connect-timeout', '20', '--speed-limit', '1', '--speed-time', '60', '-A', AGENT, '-w', '\n%{http_code}']
    cmd += (['-o', dest] if dest else []) + (['--proto', '=https', '--proto-redir', '=https'] if url.startswith('https:') else []) + [url]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        while True:
            try:
                out = p.communicate(timeout=0.2)[0]
                break
            except subprocess.TimeoutExpired:
                if stop is not None and stop():
                    raise Abgebrochen()
                if progress is not None and dest and os.path.exists(dest):
                    progress(os.path.getsize(dest))
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()
    body, _nl, code = out.rpartition(b'\n')
    code = int(code) if code.isdigit() else 0
    if p.returncode or not code:
        raise _offline()
    if code != 200:
        raise _http_error(code)
    return None if dest else body


def _fetch_text(url):
    return fetch(url).decode('utf-8', 'replace')


def plain_notes(md, limit=4000):
    """Text der Veroeffentlichung (Markdown) lesbar machen: Ueberschriften, Sterne, Links und Bilder ohne ihre Zeichen"""
    s = str(md or '').replace('\r', '')
    s = re.sub(r'<!--.*?-->', '', s, flags=re.S)
    s = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', s)
    s = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', s)
    s = re.sub(r'(?m)^\s{0,3}#{1,6}\s*', '', s)
    s = re.sub(r'(?m)^(\s*)[*+-]\s+', r'\1•  ', s)
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s).replace('`', '')
    s = re.sub(r'\n{3,}', '\n\n', s).strip()
    return s if len(s) <= limit else s[:limit].rsplit('\n', 1)[0] + '\n…'


def latest():
    """Neueste veroeffentlichte Version auf GitHub -> dict(version, date, notes, page, name, url, size, sha). Wirft UpdateError."""
    try:
        d = json.loads(_fetch_text(API))
        tag, assets = str(d['tag_name']), d.get('assets') or []
    except (ValueError, KeyError, TypeError):
        raise UpdateError('netz', T('Die Antwort von GitHub war nicht lesbar. Bitte später noch einmal versuchen.'))
    ver = tag.lstrip('vV')
    if not re.fullmatch(r'\d+(\.\d+)*', ver):
        raise UpdateError('keine', T('Auf GitHub ist noch keine Version zum Herunterladen veröffentlicht.'))
    out = dict(version=ver, date=str(d.get('published_at') or '')[:10], notes=plain_notes(d.get('body')), page=PAGE + '/tag/' + tag, name=None, url=None, size=0, sha=None)
    want = 'HoneyCAD-%s-win64.zip' % ver
    a = next((x for x in assets if x.get('name') == want and x.get('state', 'uploaded') == 'uploaded'), None)
    if a is not None and str(a.get('browser_download_url')).startswith(DOWNLOAD):
        dig = str(a.get('digest') or '')
        out.update(name=want, url=a['browser_download_url'], size=int(a.get('size') or 0), sha=dig[7:].lower() if dig.startswith('sha256:') else None)
        if out['sha'] is None:                                   # Pruefsumme sonst aus der mitveroeffentlichten Liste
            q = next((x for x in assets if x.get('name') == SUMS and str(x.get('browser_download_url')).startswith(DOWNLOAD)), None)
            if q is not None:
                m = re.search(r'(?m)^([0-9a-fA-F]{64})\s+\*?%s\s*$' % re.escape(want), _fetch_text(q['browser_download_url']))
                out['sha'] = m.group(1).lower() if m else None
    return out


def _voll():
    return UpdateError('ordner', T('Auf dem Laufwerk ist zu wenig Platz für das Update.'))


def check_folder(size=0):
    """Darf und kann im Programmordner entpackt werden? Wirft UpdateError."""
    try:
        os.makedirs(TMP, exist_ok=True)
        with tempfile.TemporaryFile(dir=TMP):
            pass
        p = tempfile.mkdtemp(prefix='.~hc', dir=APP_DIR)
        os.rmdir(p)
    except OSError:
        raise UpdateError('ordner', T('HoneyCAD darf in seinem Ordner nichts ändern:\n%s\nVerschiebe den Ordner zum Beispiel in „Dokumente“ oder auf ein anderes Laufwerk.') % APP_DIR)
    if size and shutil.disk_usage(APP_DIR).free < PLATZ * size:
        raise _voll()


def download(info, progress=None, stop=None):
    """Programm-ZIP nach _update_tmp laden und die Pruefsumme vergleichen. -> Pfad. Wirft UpdateError / Abgebrochen."""
    if not info.get('url') or not info.get('sha'):
        raise UpdateError('datei', T('Zu dieser Version fehlt auf GitHub das Programm-ZIP oder seine Prüfsumme.'))
    cleanup()
    check_folder(info['size'])
    p = os.path.join(TMP, info['name'])
    try:
        fetch(info['url'], p, progress, stop)
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                if stop is not None and stop():
                    raise Abgebrochen()
                h.update(b)
        if h.hexdigest() != info['sha']:
            raise UpdateError('datei', T('Die heruntergeladene Datei ist beschädigt (die Prüfsumme stimmt nicht). Bitte noch einmal versuchen.'))
    except BaseException:
        cleanup()
        raise
    return p


# ------------------------------------------------------------------ Archiv
def extract(archive, dest, progress=None, stop=None):
    """Entpackt archive nach dest. progress(Anteil 0..1) und stop() nur bei ZIP. Wirft RuntimeError mit lesbarer Meldung."""
    os.makedirs(dest, exist_ok=True)
    low = archive.lower()
    if low.endswith('.zip'):
        with zipfile.ZipFile(archive) as z:
            inf = z.infolist()
            tot, n = float(sum(i.file_size for i in inf) or 1), 0
            for i in inf:
                if stop is not None and stop():
                    raise Abgebrochen()
                z.extract(i, dest)
                n += i.file_size
                if progress is not None:
                    progress(n / tot)
        return
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    errors = []
    for exe, kind in _tools():
        if kind == 'rar':
            cmd = [exe, 'x', '-y', '-idq', archive, dest + os.sep]
        elif kind == '7z':
            cmd = [exe, 'x', '-y', '-o' + dest, archive]
        else:
            cmd = [exe, '-xf', archive, '-C', dest]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=600)
        except Exception as ex:  # noqa
            errors.append('%s: %s' % (os.path.basename(exe), ex))
            continue
        if r.returncode == 0:
            return
        errors.append('%s: %s' % (os.path.basename(exe), (r.stderr or r.stdout).strip()[:200]))
    if not errors:
        raise RuntimeError(T('Zum Entpacken von RAR-Dateien wird WinRAR oder 7-Zip benötigt - '
                             'beides wurde nicht gefunden.\nAlternativ das Archiv als .zip packen.'))
    raise RuntimeError(T('Entpacken fehlgeschlagen:\n') + '\n'.join(errors))


def find_root(base):
    """(Ordner, Art) der HoneyCAD-Version im entpackten Archiv: 'src' (honeycad.py + hc) oder 'exe'
    (HoneyCAD.exe + _internal); max. 3 Ebenen tief."""
    for dp, dn, fn in os.walk(base):
        if 'honeycad.py' in fn and os.path.isdir(os.path.join(dp, 'hc')):
            return dp, 'src'
        if 'HoneyCAD.exe' in fn and os.path.isdir(os.path.join(dp, '_internal')):
            return dp, 'exe'
        if dp[len(base):].count(os.sep) >= 3:
            dn[:] = []
    return None, None


def read_version(root):
    """Version aus hc/version.py (Quellcode) oder version.txt (EXE-Ordner)."""
    for rel in (os.path.join('hc', 'version.py'), 'version.txt'):
        try:
            with open(os.path.join(root, rel), 'r', encoding='utf-8') as f:
                txt = f.read()
        except OSError:
            continue
        m = re.search(r"VERSION\s*=\s*['\"]([^'\"]+)['\"]", txt) or re.match(r"\s*([0-9][0-9.]*)", txt)
        if m:
            return m.group(1)
    return None


def vkey(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r'[.\-]', v or '0'))


def prepare(archive, progress=None, stop=None):
    """Entpackt ins Temp-Verzeichnis. Gibt (root, neue_version, art) zurueck. Ein Archiv, das selbst dort liegt (von GitHub
    geladen), wird danach geloescht."""
    eigen = os.path.normcase(os.path.abspath(archive)).startswith(os.path.normcase(TMP) + os.sep)
    shutil.rmtree(NEU if eigen else TMP, ignore_errors=True)
    try:
        extract(archive, NEU, progress, stop)
        if eigen:
            os.remove(archive)
    except zipfile.BadZipFile:
        cleanup()
        raise RuntimeError(T('Das Archiv ist beschädigt und lässt sich nicht entpacken.'))
    except BaseException:
        cleanup()
        raise
    root, kind = find_root(NEU)
    if not root:
        cleanup()
        raise RuntimeError(T('Im Archiv wurde keine HoneyCAD-Version gefunden (weder honeycad.py + hc noch HoneyCAD.exe + _internal).'))
    return root, read_version(root), kind


def _copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def apply(root, old_version):
    """Ersetzt die Programmdateien. Gibt Liste der Zeilen (Protokoll) zurueck."""
    log = []
    bak = os.path.join(BACKUP, 'v%s' % old_version)
    shutil.rmtree(bak, ignore_errors=True)
    # 1) Sicherung der alten Programmdateien (ohne libs/Nutzerdaten)
    for name in os.listdir(APP_DIR):
        if name.lower() in KEEP or name.lower() == 'libs':
            continue
        s = os.path.join(APP_DIR, name)
        d = os.path.join(bak, name)
        if os.path.isdir(s):
            shutil.copytree(s, d, ignore=shutil.ignore_patterns('__pycache__'))
        else:
            _copy(s, d)
    log.append(T('Sicherung der alten Version: _backup\\v%s') % old_version)
    # 2) neue Dateien kopieren
    n = 0
    for name in os.listdir(root):
        if name.lower() in KEEP:
            continue
        s = os.path.join(root, name)
        d = os.path.join(APP_DIR, name)
        if name.lower() == 'libs':          # geladene .pyd lassen sich nicht ersetzen: nur Fehlendes ergaenzen
            for dp, dn, fn in os.walk(s):
                dn[:] = [x for x in dn if x != '__pycache__']
                for f in fn:
                    t = os.path.join(APP_DIR, 'libs', os.path.relpath(os.path.join(dp, f), s))
                    if not os.path.exists(t):
                        _copy(os.path.join(dp, f), t)
                        n += 1
            continue
        if os.path.isdir(s):
            for dp, dn, fn in os.walk(s):
                dn[:] = [x for x in dn if x != '__pycache__']
                for f in fn:
                    t = os.path.join(d, os.path.relpath(os.path.join(dp, f), s))
                    _copy(os.path.join(dp, f), t)
                    n += 1
        else:
            _copy(s, d)
            n += 1
    # 3) veraltete Module in hc entfernen
    new_hc = set(os.listdir(os.path.join(root, 'hc')))
    for f in os.listdir(os.path.join(APP_DIR, 'hc')):
        if f.endswith('.py') and f not in new_hc:
            try:
                os.remove(os.path.join(APP_DIR, 'hc', f))
                log.append(T('Entfernt (nicht mehr benötigt): hc\\%s') % f)
            except OSError:
                pass
    log.append(T('%d Dateien aktualisiert') % n)
    return log


def cleanup():
    shutil.rmtree(TMP, ignore_errors=True)


CRLF = chr(13) + chr(10)


def _q(p):
    """Pfad in Anfuehrungszeichen fuer eine Batch-Datei (% verdoppelt)"""
    return '"%s"' % p.replace('%', '%%')


def exe_script(root):
    """Hilfsskript der EXE-Fassung (Text): wartet, bis HoneyCAD zu ist, legt das alte Programm (_internal, HoneyCAD.exe) in
    _update_tmp beiseite, schiebt das neue an seine Stelle und startet es. Geht das nicht, kommt das alte zurueck. Verschieben auf
    demselben Laufwerk geht sofort, und vom alten Programm bleiben keine Dateien liegen. Einstellungen, Modelle, eigene Profile und
    Add-ons werden nicht angefasst (der Rest wird nur dazukopiert)."""
    exe, inn = os.path.join(APP_DIR, 'HoneyCAD.exe'), os.path.join(APP_DIR, '_internal')
    alt = os.path.join(TMP, 'alt')
    aexe, ainn = os.path.join(alt, 'HoneyCAD.exe'), os.path.join(alt, '_internal')
    nexe, ninn = os.path.join(root, 'HoneyCAD.exe'), os.path.join(root, '_internal')
    pak = os.path.join(APP_DIR, 'honeycad.pak')
    return CRLF.join([
        '@echo off',
        'chcp 65001 >nul',
        'title HoneyCAD Update',
        T('echo HoneyCAD wird aktualisiert - bitte warten ...'),
        'set /a N=0',
        ':wait',
        'ping -n 2 127.0.0.1 >nul',
        'set /a N+=1',
        'if %N%==20 ' + T('echo Bitte alle offenen HoneyCAD-Fenster schließen, dann geht es weiter.'),
        # Oeffnen zum Anhaengen geht erst, wenn kein HoneyCAD aus diesem Ordner mehr laeuft (geschrieben wird dabei nichts)
        '2>nul (>>%s (call )) || goto wait' % _q(exe),
        'mkdir %s 2>nul' % _q(alt),
        'set /a N=0',
        ':weg',
        'set /a N+=1',
        'move /y %s %s >nul 2>nul && goto weg2' % (_q(inn), _q(ainn)),
        'if %N%==15 goto fehler',
        'ping -n 2 127.0.0.1 >nul',
        'goto weg',
        ':weg2',
        'move /y %s %s >nul 2>nul || goto zurueck' % (_q(exe), _q(aexe)),
        'move /y %s %s >nul 2>nul || goto zurueck' % (_q(ninn), _q(inn)),
        'move /y %s %s >nul 2>nul || goto zurueck' % (_q(nexe), _q(exe)),
        'robocopy %s %s /E /R:5 /W:1 /NFL /NDL /NJH /NJS /NP /XD Modelle test_modelle _backup /XF einstellungen.json >nul' % (_q(root), _q(APP_DIR)),
        # ab 0.60.0 liegt der Programmcode offen in _internal/hc: eine alte honeycad.pak (0.57.0-0.59.0) wird nicht mehr gebraucht
        'if exist %s del /q %s 2>nul' % (_q(pak), _q(pak)),
        'start "" %s' % _q(exe),
        'cd /d "%TEMP%"',
        'rmdir /s /q %s & exit' % _q(TMP),                      # loescht auch dieses Skript: eine Zeile, danach liest cmd nichts mehr
        ':zurueck',
        'if exist %s if exist %s rmdir /s /q %s' % (_q(ainn), _q(inn), _q(inn)),
        'if exist %s move /y %s %s >nul' % (_q(ainn), _q(ainn), _q(inn)),
        'if exist %s move /y %s %s >nul' % (_q(aexe), _q(aexe), _q(exe)),
        ':fehler',
        T('echo FEHLER: Das Update ging nicht, die bisherige Version ist unverändert.'),
        T('echo Ist HoneyCAD noch offen, oder zeigt ein anderes Programm den Ordner an?'),
        'pause',
        'if exist %s start "" %s' % (_q(exe), _q(exe)),
        'if exist %s exit' % _q(ainn),                           # altes Programm nicht zurueckbekommen: nichts loeschen
        'if exist %s exit' % _q(aexe),
        'rmdir /s /q %s & exit' % _q(TMP)]) + CRLF


def child_env():
    """Umgebung fuer das neue Programm: ohne die Angaben, die das gerade laufende (PyInstaller) fuer sich gesetzt hat"""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('_PYI_', '_MEIPASS'))}
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env


def start_exe_update(root):
    """EXE-Version: startet das Hilfsskript (exe_script). Danach muss das Programm sich beenden."""
    bat = os.path.join(TMP, 'update.bat')
    with open(bat, 'w', encoding='utf-8', newline='') as f:
        f.write(exe_script(root))
    # ganze Zeile statt Liste: cmd nimmt sonst bei Pfaden mit Klammern oder & (C:/Program Files (x86)/...) die Anfuehrungszeichen weg
    subprocess.Popen('cmd /d /s /c "%s"' % ('"%s"' % bat), cwd=APP_DIR, env=child_env(),
                     creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
