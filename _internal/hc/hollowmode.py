# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Körper aushöhlen" und "Deckel" (Vorbild: layerling; eigener Code, Rechnung in hc.hollow).

Bedienung wie dort: erst das Objekt wählen, dann die Funktion in der Leiste anklicken - es öffnet sich ein verschiebbares
Fenster mit allen Einstellungen; erst der Knopf unten ("Aushöhlen" / "Deckel machen") ändert den Entwurf (ein
Rückgängig-Schritt). Die Einstellungen stehen in self._hw_state / self._lid_state und werden gemerkt."""
import time
import tkinter as tk
from tkinter import ttk

from . import aero
from . import hollow as hw
from . import i18n
from . import preview3d as p3
from . import scene as sc

WRAP = 340
PV_W, PV_H = 400, 330                     # Groesse der Vorschau (rechte Spalte des Fensters)
PV_RATIO = 16.0 / 9.0                     # Seitenverhaeltnis der 3D-Vorschau (0.165.0, Nutzer: „eine 16:9 ansicht sollte standart sein“)
COL_F, COL_MAX = 0.34, 1.55               # Einstellungen: Anteil der Fensterbreite, hoechstens das 1,55-fache der Mindestbreite
PV_H_MIN = 160                            # so flach darf sie werden, wenn eine lange Info das Fenster sonst zu hoch macht
#                                           (0.145.0: 200 -> 160, Durchbruch-Warnung + Trennplatte an Evoli)
PV_BG = '#c3c7ce'                          # heller Grund: auch schwarze Teile bleiben erkennbar
PV_STILL = 0.2                             # (s) erst danach wird das alte Bild blass und es steht „Vorschau wird berechnet“ da
MERK_MS = 5000                             # so lange nach dem Schliessen gibt ein Fenster seine Zwischenspeicher her (_ToolWin.merker)
LID_COL, EXTRA_COL = '#f2b632', '#6fb7e8'
NBSP = chr(160)                                                  # geschuetztes Leerzeichen: dort bricht Tk nicht um


def _num(v, nd=2):
    return ('%.*f' % (nd, v))


_GC = dict(n=0, was=True, t=-9.0)


def gc_hold():
    """Seit 0.145.0, solange ein Hilfsfaden rechnet: Pythons Speicherbereinigung ruht (vorher im Hauptfaden einmal ganz, hoechstens alle 5 s).
    Sonst raeumt sie Tk-Variablen geschlossener Fenster IM HILFSFADEN ab - Variable.__del__ ruft Tk: „main thread is not in
    main loop“ (test_gussform_mehrere, test_profile). Paare mit gc_release, auch verschachtelt."""
    import gc
    if _GC['n'] == 0:
        _GC['was'] = gc.isenabled()
        if time.perf_counter() - _GC['t'] > 5.0:
            gc.collect()
            _GC['t'] = time.perf_counter()
        gc.disable()
    _GC['n'] += 1


def gc_release():
    import gc
    if _GC['n'] <= 0:
        return
    _GC['n'] -= 1
    if _GC['n'] == 0 and _GC['was']:
        gc.enable()


def _opt(w, name):
    """Wert einer Groessen-Option (bd, padx, highlightthickness) so, wie der flache Knopf sie hat: im Design Frutiger Aero zeigt
    ui.Btn ein Glanzbild und steht dann auf 0 - die Werte des flachen Knopfs merkt aero.show in _aero_orig."""
    o = getattr(w, '_aero_orig', None)
    k = 'borderwidth' if name == 'bd' else name
    if o and k in o:
        return o[k]
    return w.cget(name)


def _fit(w, room, justify='left'):
    """Beschriftung (Label, Knopf, Haken) in room Pixel unterbringen statt sie abzuschneiden (seit 0.115.1): erst gibt er
    vom Rand ab (Innenabstand bis 1 px, unsichtbarer flacher Rahmen), dann bricht der Text um - an Wortgrenzen, die Zeilen moeglichst gleich lang, kurze Klammern wie
    "(2 mm)" bleiben zusammen. -> True, wenn umgebrochen wird"""
    text = w.cget('text')
    if w.winfo_reqwidth() <= room or not text or chr(10) in text:
        return False
    for opt, val in (('padx', 3), ('bd', 0), ('padx', 1)):       # erst vom Rand abgeben (der flache Rahmen ist unsichtbar)
        if int(float(str(_opt(w, opt)))) > val and (opt != 'bd' or str(w.cget('relief')) == 'flat'):
            w.configure(**{opt: val})
            if w.winfo_reqwidth() <= room:
                return False
    over = w.winfo_reqwidth() - _measure(w, text)
    wl = max(24, room - over)
    kept = _keep(w, text, wl)
    if kept != text:
        w.configure(text=kept)
    words = [x for x in kept.split(' ') if x]
    lo = max(_measure(w, x) for x in words)
    if lo < wl:                                                  # ausgewogen: schmalste Breite mit derselben Zeilenzahl
        n, hi = _lines(w, words, wl), wl
        while lo < hi:
            mid = (lo + hi) // 2
            if _lines(w, words, mid) <= n:
                hi = mid
            else:
                lo = mid + 1
        wl = min(wl, hi + 2)
    w.configure(wraplength=wl, justify=justify)
    return True


def _keep(w, text, wl):
    """Leerzeichen in Klammern schuetzen, wenn die ganze Klammer in eine Zeile passt (Tk bricht nur an normalen Leerzeichen)"""
    out, i = '', 0
    while i < len(text):
        j = text.find('(', i)
        k = text.find(')', j + 1) if j >= 0 else -1
        if j < 0 or k < 0:
            return out + text[i:]
        grp = text[j:k + 1]
        out += text[i:j] + (grp.replace(' ', NBSP) if _measure(w, grp) <= wl else grp)
        i = k + 1
    return out


def _lines(w, words, wl):
    """Zeilenzahl bei Umbruch auf wl Pixel - wie Tk unter Windows: ein Wort kommt noch in die Zeile, wenn es samt dem
    folgenden Leerzeichen passt (beim letzten Wort ohne)"""
    n, cur = 1, ''
    for i, x in enumerate(words):
        t = x if not cur else cur + ' ' + x
        if cur and _measure(w, t + (' ' if i < len(words) - 1 else '')) > wl:
            n, cur = n + 1, x
        else:
            cur = t
    return n


def _measure(w, text):
    return int(w.tk.call('font', 'measure', w.cget('font'), '-displayof', w, text))


def _pad(w):
    """Rand eines Labels links + rechts (Rahmen, Innenabstand, Hervorhebung) in Pixeln"""
    return 2 * sum(int(float(str(_opt(w, o)))) for o in ('bd', 'padx', 'highlightthickness'))


# ---- Design Frutiger Aero (seit 0.140.0): Glanzbaender im Werkzeug-Fenster. Angemeldet im Aero-Design bzw. beim ersten Wechsel
# dorthin (_ToolWin._theme); in Hell/Dunkel nimmt aero.refresh die Baender wieder weg (dort sieht alles aus wie vorher).
AERO_MUTED = '#2f5373'      # Untertitel und Profilname auf dem Titelband (Aero): MUTED hatte dort nur 3,6:1, so mind. 5,4:1
def _aero_band(frame, kind, through=(), labels=()):
    """frame als Glanzband (aero.BARS[kind]); through = Rahmen darin, die den Verlauf zeigen; labels = Beschriftungen in
    natuerlicher Groesse (nie gestreckt), durchsichtig auf dem Band."""
    aero.bar(frame, kind)
    for f in through:
        aero.through(f)
    for lb in labels:
        aero.label_through(lb)


def aero_head(parent, text, ui, padx=0, pady=(10, 3), fit=None, flat_fg='MUTED', flat_padx=0, flat_pady=(10, 3), before=None):
    """Ueberschrift -> Label. In Hell/Dunkel genau die bisherige flache Ueberschrift (Label, gestreckt, Schrift flat_fg, Abstaende
    flat_padx/flat_pady) - ohne zusaetzliche Widgets, ein Neuaufbau kostet so viel wie vorher; das Label merkt sich die Angaben
    (_hc_head), damit aero_heads_follow es bei einem Wechsel nach Aero gegen die Glanz-Ueberschrift tauscht. Im Design Frutiger
    Aero auf einem Aqua-Glanzband (Text dunkelblau, Label in natuerlicher Groesse, Band mit padx/pady). Genutzt von
    _ToolWin.head, dem Zerschneider und dem SVG Generator; fit(Label): Text vorher umbrechen; before: an diese Stelle der Packliste.
    Das Band ist ein fertiges Bild (Verlauf, darin das Label mit dem Verlauf an seiner Stelle) und nicht bei aero angemeldet: die
    Ueberschriften entstehen bei jedem Neuaufbau des Fensters neu, angemeldet loesten sie je Neuaufbau drei zusaetzliche
    Auffrisch-Runden aus (Planetengetriebe, Klick auf „Schräg“: 5 statt 2 Runden). Wechselt das Design bei offenem Fenster,
    faerbt apply_theme das Label um - dabei schaltet sync() Bild, Schriftfarbe und Abstaende um (zurueck nach Hell/Dunkel liegt
    das Label dann genau wie die flache Ueberschrift: Band in Labelgroesse, gestreckt, mit flat_padx/flat_pady)."""
    at = {} if before is None else {'before': before}
    if not (aero.ACTIVE and aero.HAVE_PIL and aero.ImageTk is not None):
        lb = tk.Label(parent, text=text, bg=ui.PANEL, fg=getattr(ui, flat_fg), font=ui.FONT_B, anchor='w')
        lb.pack(fill='x', padx=flat_padx, pady=flat_pady, **at)
        if fit is not None:
            fit(lb)
        lb._hc_head = (text, ui, padx, pady, fit, flat_fg, flat_padx, flat_pady)
        return lb
    band = tk.Frame(parent, bg=ui.PANEL)
    band.pack(fill='x', padx=flat_padx, pady=flat_pady, **at)
    lb = tk.Label(band, text=text, bg=ui.PANEL, fg=getattr(ui, flat_fg), font=ui.FONT_B, anchor='w')
    lb.pack(fill='x')
    if fit is not None:
        fit(lb)
    cfg = lb.configure
    st = {'on': False, 'img': None, 'flat': None}

    def imgs():
        if st['img'] is None:                                    # Groesse des flachen Labels (Text samt Umbruch)
            W, H = lb.winfo_reqwidth(), lb.winfo_reqheight()
            rows = aero.bar_rows('head', H + 6)                   # Band = Label + 2 x 3 px (pady)
            Wd = aero.wide(band)                                  # breiter als 4096 px auf 5K-Bildschirmen (kern-7)
            bg = aero.photo(band, ('wide', Wd, tuple(rows)), lambda: aero.rows_img(Wd, rows))
            bl = tk.Label(band, image=bg, bd=0, highlightthickness=0, padx=0, pady=0, anchor='nw')
            bl._aero_ph = bg
            sub = rows[3:3 + H]                                   # der Verlauf an der Stelle des Labels
            ph = aero.photo(lb, ('hc_head', W, H, tuple(sub)), lambda: aero.rows_img(W, sub))
            lb._aero_ph = ph
            st['img'] = (W, H, ph, bl)
        return st['img']

    def sync():
        on = aero.ACTIVE
        if st['on'] == on:
            return
        st['on'] = on
        if on:
            if st['flat'] is None:                               # Werte des flachen Labels (fuer den Rueckweg)
                st['flat'] = {k: lb.cget(k) for k in ('borderwidth', 'padx', 'pady', 'width', 'height', 'highlightthickness',
                                                      'compound')}
            W, H, ph, bl = imgs()
            cfg(image=ph, compound='center', bd=0, highlightthickness=0, padx=0, pady=0, width=W, height=H, fg=ui.FG)
            band.pack_configure(padx=padx, pady=pady)
            lb.pack_configure(fill='none', anchor='w', padx=6, pady=3)
            bl.place(x=0, y=0, relwidth=1, relheight=1)
            bl.lower()
        else:                                                    # zurueck: genau die flache Ueberschrift (Lage wie frisch gebaut)
            cfg(image='', fg=getattr(ui, flat_fg), **st['flat'])
            band.pack_configure(padx=flat_padx, pady=flat_pady)
            lb.pack_configure(fill='x', anchor='center', padx=0, pady=0)
            st['img'][3].place_forget()

    def configure(cnf=None, **kw):
        r = cfg(cnf, **kw)
        if cnf or kw:
            sync()
        return r
    lb.configure = lb.config = configure
    sync()
    return lb


def aero_heads_follow(w):
    """Nach einem Wechsel nach Aero (theme_hook der Fenster): flache Ueberschriften unter w (in Hell/Dunkel mit aero_head gebaut)
    gegen Glanz-Ueberschriften tauschen - an genau derselben Stelle der Packliste, mit denselben Angaben."""
    if not (aero.ACTIVE and aero.HAVE_PIL and aero.ImageTk is not None):
        return
    try:
        kids = list(w.winfo_children())
    except tk.TclError:
        return
    for c in kids:
        a = getattr(c, '_hc_head', None)
        if a is None:
            aero_heads_follow(c)
            continue
        text, ui, padx, pady, fit, flat_fg, flat_padx, flat_pady = a
        try:
            aero_head(c.master, text, ui, padx, pady, fit, flat_fg, flat_padx, flat_pady, before=c)
            c.destroy()
        except tk.TclError:
            pass


def _aero_label(lb):
    """Beschriftung durchsichtig auf einem Glanzband, deren Text sich aendert (Profilname): neuer Text -> Bild neu einrechnen
    (nur wenn er sich wirklich aendert - der Profilknopf setzt ihn alle 0,6 s)."""
    aero.label_through(lb)
    cfg = lb.configure

    def configure(cnf=None, **kw):
        old = str(lb.cget('text'))
        r = cfg(cnf, **kw)
        if ('text' in kw or (isinstance(cnf, dict) and 'text' in cnf)) and aero.ACTIVE and str(lb.cget('text')) != old:
            aero.schedule(lb)
        return r
    lb.configure = lb.config = configure


def _aero_mapped(e):
    """Knoepfe im Raster oder gestreckt (fill/sticky) bekommen ihr Glanzbild in der Groesse, die sie beim Einblenden haben: ihre
    Groesse steht meist schon fest, bevor das Fenster zu sehen ist - aero.pill nahm dann die flache Groesse (der Rest des Felds
    blieb flach, beim aktiven Knopf ein Honig-Rahmen), und beim Einblenden meldet Tk keine neue Groesse."""
    b = e.widget
    if aero.ACTIVE and hasattr(b, '_aero_update'):
        try:
            b._aero_update()
        except tk.TclError:
            pass


def theme_follow(app, anchor, cb):
    """cb() nach jedem Designwechsel, solange das Widget anchor lebt (ui.App.theme_hook, seit 0.140.0): offene Fenster ziehen nach,
    was apply_theme ueber die Farbtabellen nicht erreicht (Glanzbaender, Statusfarben, Regler, Bildlaufleisten). anchor: ein Widget,
    das genau so lange lebt wie das Fenster, kein Toplevel (dessen <Destroy> kaeme bei jedem Neuaufbau fuer jedes Kind). Beim
    Schliessen abgemeldet. -> Abmelde-Funktion"""
    hook = getattr(app, 'theme_hook', None)
    if hook is None:
        return lambda: None
    st = {}

    def run():
        try:
            alive = bool(anchor.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            st['off']()
            return
        cb()
    st['off'] = hook(run)
    anchor.bind('<Destroy>', lambda e: st['off']() if e.widget is anchor else None, add='+')
    return st['off']


# ---- Bildlaufleisten (vollstaendig-8): die tk.Scrollbar laesst sich unter Windows nicht einfaerben. Im Design Frutiger Aero
# darum eine ttk.Scrollbar (dort greift der helle Stil aero.SCROLL); Hell/Dunkel behalten genau die bisherige tk.Scrollbar.
_TTK_SB = ('orient', 'command', 'cursor', 'takefocus')


def _cls_of(w):
    try:
        return w.winfo_class()
    except Exception:  # noqa
        return ''


def aero_sb(parent, views, keep=None, **kw):
    """Bildlaufleiste in parent: in Hell/Dunkel tk.Scrollbar(**kw) wie bisher, im Aero-Design ttk.Scrollbar (Optionen, die ttk
    nicht kennt, entfallen). views = [(Widget, 'x' | 'y')]: was sie rollt (xscrollcommand/yscrollcommand wird hier gesetzt).
    Nach einem Designwechsel tauscht aero_sb_follow sie gegen die passende Art; keep(neue Leiste) haelt Verweise aktuell."""
    kw0 = dict(kw)
    cmd = kw.get('command')
    for v, ax in views:                                      # Leinwand voller Bedienelemente: sofort fertig malen (aero.scroll_cmd, 0.155.2)
        if getattr(cmd, '__self__', None) is v and getattr(cmd, '__name__', '') in ('yview', 'xview') and _cls_of(v) == 'Canvas':
            kw = dict(kw, command=aero.scroll_cmd(v, ax))
    if aero.ACTIVE:
        sb = ttk.Scrollbar(parent, **{k: v for k, v in kw.items() if k in _TTK_SB})
        if str(kw.get('orient', 'vertical')) == 'vertical':      # gut greifbar breit (0.165.0)
            from . import ui
            sb.configure(style=ui.wide_sb(parent))
    else:
        sb = tk.Scrollbar(parent, **kw)
    sb._hc_sb = (kw0, tuple(views), keep)
    for v, ax in views:
        v.configure(**{ax + 'scrollcommand': sb.set})
    return sb


def _sb_swap(sb):
    kw, views, keep = sb._hc_sb
    if isinstance(sb, ttk.Scrollbar) == bool(aero.ACTIVE):
        return sb
    new = aero_sb(sb.master, views, keep, **kw)
    mgr = sb.winfo_manager()
    if mgr == 'pack':                                            # genau an dieselbe Stelle der Packliste
        info = sb.pack_info()
        info.pop('in', None)
        new.pack(before=sb, **info)
    elif mgr == 'grid':
        new.grid(**sb.grid_info())
    elif mgr == 'place':
        new.place(**sb.place_info())

    def sync(_e=None):                                           # Stand der Leiste (die native tk.Scrollbar uebernimmt ihn erst
        for v, ax in views:                                      # nach dem Einblenden - ohne das blieb sie ohne Griff)
            try:
                new.set(*(v.yview() if ax == 'y' else v.xview()))
            except tk.TclError:
                pass
    sync()
    new.bind('<Map>', sync, add='+')
    sb.destroy()
    if keep is not None:
        keep(new)
    return new


def aero_sb_follow(w):
    """Nach einem Designwechsel: alle mit aero_sb gebauten Leisten unter w (samt w) gegen die zum Design passende Art tauschen."""
    try:
        if getattr(w, '_hc_sb', None) is not None:
            _sb_swap(w)
            return
        kids = list(w.winfo_children())
    except tk.TclError:
        return
    for c in kids:
        aero_sb_follow(c)


# ---- klassische Schieberegler (vollstaendig-5): tk.Scale bleibt tk.Scale (gleiche Bedienung: Klick in die Rinne, Ziehen, Tasten).
# Im Aero-Design: Rinne hellblau (Glasrinne), Schieber hell und flach (ohne den schwarzen Windows-Rand), unter der Maus gelbes Gel.
AERO_SCALE = dict(troughcolor='#8fcdf2', sliderrelief='raised', borderwidth=1, activebackground='#ffd632')


def aero_scale(sc, trough='PANEL2'):
    """tk.Scale sc an das Design anpassen: Aero = AERO_SCALE; sonst die Werte vom Bau (Rinne = Farbe trough des Designs).
    Dicke und Schieber wachsen mit DPI und UI-Groesse (0.171.0)."""
    from . import ui
    try:
        if '_hc_px' not in sc.__dict__:
            sc._hc_px = True
            sc.configure(width=ui.px(sc, sc.winfo_fpixels(str(sc.cget('width')))),
                         sliderlength=ui.px(sc, sc.winfo_fpixels(str(sc.cget('sliderlength')))))
        o = sc.__dict__.get('_hc_scale0')
        if o is None:
            if not aero.ACTIVE:                                  # nie im Aero-Design gewesen: nichts zu tun
                return
            o = sc._hc_scale0 = {k: str(sc.cget(k)) for k in AERO_SCALE if k != 'troughcolor'}
        if aero.ACTIVE:
            sc.configure(**AERO_SCALE)
        else:
            sc.configure(troughcolor=getattr(ui, trough), **o)
    except tk.TclError:
        pass


class _ToolWin:
    """Verschiebbares Werkzeug-Fenster: Kopf; links die rollbaren Einstellungen, rechts fest Infokasten, Vorschau und Meldung; unten Abbrechen + Hauptknopf."""
    offen = []                                                   # alle offenen Fenster (auch die der Add-ons)

    def __init__(self, app, title, subtitle, apply_text, on_apply, on_close, size=None):
        from . import ui
        self.app, self.ui = app, ui
        # linke Spalte waechst mit DPI und UI-Groesse (0.162.0: bei 4K/200 % schnitt sie Knoepfe wie „Material-Info“ ab)
        f_ = ui.ui_factor(app)
        self._col0 = int(round((WRAP + 28) * f_))
        self._size = dict(size or {})                            # andere Startgroesse (wf, hf, max_wh wie ui.tool_geometry)
        self.wrap = self._wrap_for(ui.tool_geometry(app, str(title), int((WRAP + 28 + PV_W) * f_), int(420 * f_), **self._size)[0])
        self.on_rebuild = None                                   # baut die Einstellungen neu auf, wenn die Spalte breiter/schmaler wird
        self.on_size = None                                      # eigene Bilder (ohne preview_setup): Vorschau hat eine neue Groesse
        self.pv_ratio = PV_RATIO                                 # None = ganzen Platz nutzen (Druckseiten der Farbplatte)
        self.overlay = None                                      # overlay(Modus) -> over-Liste fuer preview3d (Trennebene)
        self.hide = {}                                           # Schalter -> Farben (rgb), die er ausblendet
        self.show = {}                                           # Schalter unter der Vorschau -> tk.BooleanVar (preview_toggles)
        self._quiet = False                                      # Neuaufbau nur wegen der Breite: nichts rechnen, Meldung behalten
        self._merker = {}
        self.pv_w, self.pv_hmax, self.pv_hmin = int(round(PV_W * f_)), int(round(PV_H * f_)), int(round(PV_H_MIN * f_))   # Vorschau ebenso
        P = ui.PANEL
        w = self.win = tk.Toplevel(app)
        w.title(title)
        w.configure(bg=P)
        w.transient(app)
        w.resizable(True, True)                                  # 0.163.0: in der Groesse veraenderbar, die Vorschau waechst mit
        self._size_key = str(title)
        self._rs_job = self._sz_job = self._rw_job = None
        w.protocol('WM_DELETE_WINDOW', on_close)
        w.bind('<Escape>', lambda e: on_close())
        w.bind('<Map>', _aero_mapped, add='+')                   # Aero: gestreckte Knoepfe beim Einblenden nachziehen
        w.bind('<Destroy>', self._weg, add='+')
        _ToolWin.offen.append(self)
        hw.merken(True)
        # Kopf (Titel, Knoepfe, Untertitel) in einem Rahmen ueber die ganze Breite: im Design Frutiger Aero ein Glanzband
        kopf = self.kopf = tk.Frame(w, bg=P)
        kopf.pack(fill='x')
        top = self.top = tk.Frame(kopf, bg=P)
        top.pack(fill='x', padx=14, pady=(12, 0))
        tl = tk.Label(top, text=title, bg=P, fg=ui.FG, font=('Segoe UI', 13, 'bold'))
        tl.pack(side='left')
        ui.Btn(top, '✕', on_close, 'Schließen, ohne etwas zu ändern', app, padx=8, pady=2).pack(side='right')
        self.info_btn, self._info_win = None, None
        self.profile = None                  # Knopf "Profil wählen" (seit 0.133.0, profile_setup)
        sub = self._sub = tk.Label(kopf, text=subtitle, bg=P, fg=AERO_MUTED if aero.ACTIVE else ui.MUTED, font=ui.FONT, anchor='w')
        sub.pack(anchor='w', padx=14, pady=(0, 8))               # nicht gestreckt: auf dem Glanzband stuende der Text sonst mittig
        tk.Frame(w, bg=ui.LINE, height=1).pack(fill='x', padx=14)
        fuss = tk.Frame(w, bg=P)                                 # Fuss ueber die ganze Breite (Aero: helle Glanzleiste)
        fuss.pack(side='bottom', fill='x')
        foot = tk.Frame(fuss, bg=P)
        foot.pack(fill='x', padx=14, pady=(6, 12))
        tk.Frame(w, bg=ui.LINE, height=1).pack(side='bottom', fill='x', padx=14)
        self._aero_kopf = (kopf, top, tl, sub, fuss, foot)       # Glanzbaender: angemeldet in _aero_on (Aero beim Bau bzw. Wechsel)
        self._info_kopf = None
        self._aero_was = aero.ACTIVE
        if aero.ACTIVE:
            self._aero_on()
        theme_follow(app, kopf, self._theme)                     # Designwechsel bei offenem Fenster (fenster-1/2)
        # rechte Spalte: Name + Erklaerung, Vorschau, Ansichten, Meldung - steht fest; links rollen nur die Einstellungen
        right = self.right = tk.Frame(w, bg=P)
        right.pack(side='right', fill='both', expand=True, padx=(0, 14), pady=(10, 4))   # bekommt den Platz eines groesseren Fensters
        box = tk.Frame(right, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE)
        box.pack(fill='x')
        self.name = tk.Label(box, text='', bg=ui.PANEL2, fg=ui.FG, font=('Segoe UI', 10, 'bold'), anchor='w')
        self.name.pack(fill='x', padx=10, pady=(8, 0))
        self.help = tk.Label(box, text='', bg=ui.PANEL2, fg=ui.FG, font=ui.FONT, anchor='w', justify='left', wraplength=self.pv_w - 24)
        self.help.pack(fill='x', padx=10, pady=(2, 8))
        # Vorschau: zeigt, was die Einstellungen ergeben; mit der Maus drehbar
        self.pv = None
        self.pv_frame = tk.Frame(right, bg=P)
        self.pv_label = tk.Label(self.pv_frame, bg=PV_BG, bd=0, cursor='fleur', width=self.pv_w, height=self.pv_hmax)
        self._pv_blank()
        self.pv_h = self.pv_hmax                                     # Hoehe der Vorschau (seit 0.144.0 flacher, wenn es eng wird)
        self.pv_bar = tk.Frame(self.pv_frame, bg=P)
        self.pv_tog = tk.Frame(self.pv_frame, bg=P)                  # Schalter (Klammern, Trennebene), siehe preview_toggles
        self.pv_info = tk.Label(self.pv_frame, text='', bg=P, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left', wraplength=self.pv_w)
        self.apply_btn = ui.Btn(foot, '✓  ' + apply_text, on_apply, apply_text, app, bg=ui.HONEY, fg='#1b1d23', padx=14, pady=7,
                                font=('Segoe UI', 10, 'bold'))
        self.apply_btn.pack(side='right')
        ui.Btn(foot, 'Abbrechen', on_close, 'Schließen, ohne etwas zu ändern', app, padx=12, pady=7).pack(side='right', padx=(0, 8))
        self.err = tk.Label(right, text='', bg=P, fg='#e05a4a', font=ui.FONT, anchor='w', justify='left', wraplength=self.pv_w)
        self.wraps = [(self.help, 24), (self.pv_info, 0), (self.err, 0)]     # Texte, die mit der rechten Spalte umbrechen
        mid = self._mid = tk.Frame(w, bg=P)
        mid.pack(side='left', fill='y', pady=(6, 0), before=right)   # Einstellungen zuerst: feste Breite (rollen bei Bedarf), die
        #                                                          Vorschau rechts bekommt den Rest - auch beim Verkleinern
        self.canvas = tk.Canvas(mid, bg=P, highlightthickness=0, width=self.wrap + 28)
        self.sb = ttk.Scrollbar(mid, orient='vertical', command=aero.scroll_cmd(self.canvas), style=ui.wide_sb(app))
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.body = self._wurzel = tk.Frame(self.canvas, bg=P)
        self._bau, self._da, self._reihe, self._kennt = [], {}, [], set()     # Bausteine der Einstellungen: siehe clear
        self._baut, self._stil = False, None
        self._bw = self.canvas.create_window(0, 0, anchor='nw', window=self.body, width=self.wrap + 28)
        w.bind('<MouseWheel>', self._wheel)
        w.bind('<Configure>', self._on_cfg, add='+')
        self._placed = False

    # ---- Design Frutiger Aero: Kopf und Fuss als Glanzbaender, Wechsel des Designs bei offenem Fenster
    def _aero_on(self):
        """Glanzbaender (Kopf, Fuss, Profil) bei aero anmelden - einmal je Fenster, beim Bau im Aero-Design oder beim ersten Wechsel
        dorthin. aero.refresh zeichnet sie im Aero-Design und nimmt sie in Hell/Dunkel wieder ganz weg."""
        kopf = self._aero_kopf
        if kopf is not None:
            self._aero_kopf = None
            kopf, top, tl, sub, fuss, foot = kopf
            _aero_band(kopf, 'title', (top,), (tl, sub))
            _aero_band(fuss, 'bar2', (foot,))
        p = self.profile
        if p is not None and not getattr(p, '_aero_on', False):
            p._aero_on = True
            aero.through(p.frame)
            _aero_label(p.lab)
            p.lab.configure(fg=AERO_MUTED)

    def _theme(self):
        """Nach einem Designwechsel (ui.App.theme_hook): Glanzbaender anmelden bzw. aero.refresh nimmt sie weg; Untertitel und
        Profilname in der zum Grund passenden Farbe; Bildlaufleisten (Generator-Felder); offenes Info-Fenster. Die Ueberschriften
        im Fenster schalten selbst um (aero_head)."""
        ui = self.ui
        on = aero.ACTIVE
        if on:
            self._aero_on()
            aero_heads_follow(self.body)                         # in Hell/Dunkel gebaute Ueberschriften -> Glanzband
            aero.schedule(self.win)                              # neu angemeldete Baender zeichnen (apply_theme frischte schon auf)
        self._sub.configure(fg=AERO_MUTED if on else ui.MUTED)
        if self.profile is not None:
            self.profile.lab.configure(fg=AERO_MUTED if on else ui.MUTED)
        aero_sb_follow(self.body)
        w, k = self._info_win, self._info_kopf
        if w is not None and k is not None and w.winfo_exists():
            kopf, top, tl = k
            top.pack_configure(pady=(10, 8) if on else (12, 2))
            if on and not getattr(kopf, '_aero_info', None):
                _aero_band(kopf, 'title', (top,), (tl,))
        if on != self._aero_was:                                 # von/zu Aero: Ueberschriften haben andere Abstaende -> Hoehe und
            self._aero_was = on                                  # Rollbereich wie bei einem frisch gebauten Fenster
            if self._placed:
                self.fit(keep=True)

    # ---- Profile (seit 0.133.0)
    def profile_setup(self, gen, title, get, apply, defaults, keep=()):
        """Knopf „Profil wählen“ im Kopf (links neben Info und ✕), darunter der Name des Profils, zu dem die Einstellungen
        passen, sonst „Individuell...“. gen = Ordner unter "Profile", get/apply/defaults: Einstellungen lesen, uebernehmen,
        Vorgaben; keep = Werte, die zum Objekt gehoeren (nicht im Profil). -> profilemode.ProfileBar"""
        from .profilemode import ProfileBar
        self.profile = ProfileBar(self.top, self.app, gen, title, get, apply, defaults, keep, owner=self.win)
        self.profile.frame.pack(side='right', padx=(0, 8))
        if aero.ACTIVE:                                          # Aero: Knopf und Profilname auf dem Glanzband des Kopfs
            self._aero_on()
        return self.profile

    # ---- Info (seit 0.130.3; Gussformen: Silikon entfernen)
    INFO_W = 420                         # Textbreite je Spalte (zwei Spalten)

    def info_button(self, title, sections, note=''):
        """Knopf „Info“ links neben ✕: oeffnet ein kleines Fenster mit Hinweisen. sections = [(Ueberschrift, Text), ...],
        note = kleine Zeile unten (z. B. Quellen)."""
        b = self.ui.Btn(self.top, 'Info', lambda: self.info_open(title, sections, note), title, self.app, padx=8, pady=2)
        b.pack(side='right', padx=(0, 6))
        self.info_btn = b
        return b

    def info_open(self, title, sections, note=''):
        ui = self.ui
        w = self._info_win
        if w is not None and w.winfo_exists():
            w.lift()
            w.focus_force()
            return w
        P = ui.PANEL
        w = self._info_win = tk.Toplevel(self.win)
        w.title(title)
        w.configure(bg=P)
        w.transient(self.win)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.info_close)
        w.bind('<Escape>', lambda e: self.info_close())
        w.bind('<Map>', _aero_mapped, add='+')
        kopf = tk.Frame(w, bg=P)
        kopf.pack(fill='x')
        top = tk.Frame(kopf, bg=P)
        top.pack(fill='x', padx=14, pady=(10, 8) if aero.ACTIVE else (12, 2))
        tl = tk.Label(top, text=title, bg=P, fg=ui.FG, font=('Segoe UI', 12, 'bold'), anchor='w', justify='left',
                      wraplength=2 * ui.px(self.app, self.INFO_W))
        tl.pack(side='left')
        ui.Btn(top, '✕', self.info_close, 'Schließen', self.app, padx=8, pady=2).pack(side='right')
        self._info_kopf = (kopf, top, tl)                        # Designwechsel bei offenem Info-Fenster: _theme
        if aero.ACTIVE:                                          # Aero: Kopf als Glanzband wie im Werkzeug-Fenster
            _aero_band(kopf, 'title', (top,), (tl,))
        # zwei Spalten nebeneinander (untereinander wurde das Fenster bei 150 % Skalierung hoeher als der Bildschirm)
        cols = tk.Frame(w, bg=P)
        cols.pack(fill='x', padx=14)
        n_all, acc, half = sum(len(t) for _h, t in sections), 0, len(sections)
        for i, (_h, t) in enumerate(sections):
            acc += len(t)
            if acc >= 0.5 * n_all:
                half = i + 1
                break
        for ci, part in enumerate((sections[:half], sections[half:])):
            col = tk.Frame(cols, bg=P)
            col.grid(row=0, column=ci, sticky='nw', padx=(0, 22) if ci == 0 else 0)
            for head, text in part:
                tk.Label(col, text=head, bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w', justify='left',
                         wraplength=ui.px(self.app, self.INFO_W)).pack(fill='x', pady=(9, 1))
                tk.Label(col, text=text, bg=P, fg=ui.FG, font=ui.FONT, anchor='w', justify='left',
                         wraplength=ui.px(self.app, self.INFO_W)).pack(fill='x')
        foot = tk.Frame(w, bg=P)
        foot.pack(fill='x', padx=14, pady=(14, 12))
        if note:
            tk.Label(foot, text=note, bg=P, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left',
                     wraplength=ui.px(self.app, self.INFO_W)).pack(side='left')
        ui.Btn(foot, 'Schließen', self.info_close, 'Schließen', self.app, padx=12, pady=5).pack(side='right')
        w.update_idletasks()
        ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
        x = self.win.winfo_rootx() + self.win.winfo_width() - ww - 24
        y = self.win.winfo_rooty() + 48
        x = min(x, w.winfo_screenwidth() - ww - 8)                   # ganz auf dem Bildschirm (Taskleiste unten frei)
        y = min(y, w.winfo_screenheight() - wh - 70)
        w.geometry('+%d+%d' % (max(0, x), max(0, y)))
        w.focus_force()
        return w

    def info_close(self):
        w, self._info_win = self._info_win, None
        if w is not None:
            try:
                w.destroy()
            except Exception:   # noqa - schon zu
                pass

    # ---- Zwischenspeicher (0.191.0)
    def merker(self, **leer):
        """Zwischenspeicher der App, die nur dieses Fenster braucht: Name -> Anfangswert (oder list/dict, die ihn liefern). Kurz nach dem
        Schliessen gehen sie darauf zurueck. Vorher blieben sie bis zum Programmende liegen, an einer Figur mit 1 Mio. Dreiecken
        0.2 GB (Gussform), 0.55 GB (flache) und 0.68 GB (negative Gussform)."""
        self._merker = leer

    def _weg(self, e):
        if str(e.widget) != str(self.win) or self not in _ToolWin.offen:      # auch jedes Kind meldet sich hier ab
            return
        _ToolWin.offen.remove(self)
        self._vergiss_bald()

    def _vergiss_bald(self):
        try:
            self.app.after(MERK_MS, self._vergiss)
        except tk.TclError:                                      # das Programm schliesst gerade
            pass

    def _vergiss(self):
        th = self.preview_thread()
        if th is not None and th.is_alive():                     # rechnet noch zu Ende und legt dabei wieder etwas ab
            self._vergiss_bald()
            return
        self.overlay = None
        if self.pv is not None:                                  # das Fenster-Objekt selbst haengt in Kreisen, die Python erst spaet aufraeumt
            self.renderer.release()
            self.pv.update(scene=None, cache={}, img=None)
        noch = {k for t in _ToolWin.offen for k in t._merker}
        for k, v in self._merker.items():
            if k not in noch:
                setattr(self.app, k, v() if callable(v) else v)
        if not _ToolWin.offen:
            hw.merken(False)

    # ---- Vorschau
    def preview_setup(self, modes, compute, start=None, job=None, cols=None):
        """modes = [(Schluessel, Text)]; compute() -> dict(build=Funktion(Modus, Blick-Winkel) -> [(Netz, Farbe)], info=Text)
        oder HollowError. Die Vorschau wird nach jeder Aenderung (preview_request) kurz verzoegert neu gerechnet.
        job (seit 0.145.0, lange Rechnungen) statt compute: job() im Hauptfaden -> (work, finish); work() rechnet in einem
        eigenen Faden (nur rechnen, nichts an Tk), finish(Ergebnis) baut danach im Hauptfaden die Szene wie compute (darf
        'cache' = {(Modus, Seite): Bild-Teile} mitbringen, 'warn' = Hinweis darunter und statt build 'hol' = Funktion((Modus, Seite)) ->
        (work, finish), die eine fehlende Ansicht nachholt: finish legt sie in 'cache' derselben Szene). work = None: es gibt nichts zu
        rechnen, gleich finish(None). Das Fenster bleibt dabei bedienbar - Groot (2 Mio. Dreiecke,
        Nutzer): 9 s am Stueck gerechnet, Windows ersetzte das haengende Fenster nach 5 s durch ein Geisterbild, danach lag es
        hinter dem Hauptfenster. Waehrend gerechnet wird, ist pv['job'] = 'bg' (wie ein wartender Auftrag)."""
        ui = self.ui
        self.pv = dict(modes=modes, compute=compute, mode=start or modes[0][0], yaw=-35.0, pitch=28.0, scene=None, cache={},
                       job=None, drag=None, img=None, count=0, error=None, btn={}, bg=None, again=False)
        self._pv_jobfn = job
        self.pv_frame.pack(fill='x', pady=(10, 0))
        self.pv_label.pack()
        self.pv_bar.pack(fill='x', pady=(4, 0))
        for i, (key, text) in enumerate(modes):
            b = ui.Btn(self.pv_bar, text, (lambda k=key: self.preview_mode(k)), 'Vorschau: ' + text, self.app, bg=ui.PANEL2, pady=3,
                       font=('Segoe UI', 9), highlightthickness=1, highlightbackground=ui.LINE)
            b.grid(row=i // (cols or len(modes)), column=i % (cols or len(modes)), sticky='ew', padx=2, pady=0 if not cols else 1)
            b.set_active(key == self.pv['mode'])
            self.pv_bar.grid_columnconfigure(i % (cols or len(modes)), weight=1, uniform='pv')
            self.pv['btn'][key] = b
        self.pv_info.pack(fill='x', pady=(2, 0))
        self.pv_label.bind('<Button-1>', self._pv_press)
        self.pv_label.bind('<B1-Motion>', self._pv_drag)
        self.renderer = p3.Preview(getattr(self.app, 'gpu', None))
        self._pv_show(None, 'Vorschau wird berechnet …')

    def preview_toggles(self, items):
        """Schalter unter den Ansichten (0.165.0): items = [(Schluessel, Text, Erklaerung, Modi, Farben)]. An = zu sehen; Farben =
        Teile dieser Farben verschwinden, wenn er aus ist (sofort, ohne neu zu rechnen). Gilt nur in den genannten Modi; der Stand
        wird gemerkt (Einstellung pv_show)."""
        ui = self.ui
        kept = self.app.settings.setdefault('pv_show', {})
        self._tog = {}
        for key, text, tip, modes, cols in items:
            var = self.show[key] = tk.BooleanVar(value=bool(kept.get(key, True)))
            self.hide[key] = [p3.rgb(c) for c in cols]
            cb = tk.Checkbutton(self.pv_tog, text=text, variable=var, command=lambda k=key: self._toggled(k), bg=ui.PANEL, fg=ui.FG,
                                selectcolor=ui.PANEL2, activebackground=ui.PANEL, activeforeground=ui.FG, font=ui.FONT_B, anchor='w')
            cb.pack(side='left', padx=(0, 16))
            cb.bind('<Enter>', lambda e, s=tip: self.app.hint(s), add='+')
            self._tog[key] = (cb, modes)
        self.pv_tog.pack(fill='x', pady=(4, 0), before=self.pv_info)
        self._tog_state()

    def _toggled(self, key):
        self.app.settings.setdefault('pv_show', {})[key] = bool(self.show[key].get())
        self.ui.save_settings(self.app.settings)
        self._pv_draw()

    def _tog_state(self):
        for cb, modes in getattr(self, '_tog', {}).values():
            cb.configure(state='normal' if self.pv['mode'] in modes else 'disabled')

    def shown(self, key):
        """Ist der Schalter key an (oder gibt es ihn nicht)?"""
        return key not in self.show or bool(self.show[key].get())

    def preview_mode(self, key):
        if self.pv is None:
            return
        self.pv['mode'] = key
        self._tog_state()
        for k, b in self.pv['btn'].items():
            b.set_active(k == key)
        self._pv_draw()

    def preview_request(self, delay=280):
        if self.pv is None or self._quiet:
            return
        if self.pv['bg'] is not None:                            # rechnet gerade im Hintergrund: danach gleich noch einmal
            self.pv['again'] = True
            return
        if self.pv['job'] is not None:
            try:
                self.win.after_cancel(self.pv['job'])
            except Exception:   # noqa
                pass
        self.pv['job'] = self.win.after(delay, self.preview_now)

    def preview_follow(self):
        """Wie preview_request, aber laufend, solange der Regler gezogen wird: Eine wartende Vorschau rechnet mit dem neuen Wert, statt
        neu zu warten. Zum Zeichnen geht dabei hoechstens ein Drittel der Zeit drauf."""
        if self.pv is not None and (self.pv['bg'] is not None or self.pv['job'] is None):
            self.preview_request(self._pv_pause())

    def _pv_pause(self):
        return int(max(20.0, 2000.0 * self.pv.get('malen', 0.0)))

    def preview_now(self):
        """Vorschau sofort neu rechnen und zeichnen. -> True, wenn es ein Ergebnis gibt"""
        pv = self.pv
        if pv is None:
            return False
        if pv['bg'] is not None:                                 # laeuft noch: danach gleich noch einmal
            pv['again'] = True
            return False
        if pv['job'] is not None:
            try:
                self.win.after_cancel(pv['job'])
            except Exception:   # noqa
                pass
            pv['job'] = None
        if self._pv_jobfn is not None:                           # lange Rechnung im Hintergrund (seit 0.145.0)
            return self._pv_start()
        self._pv_result(*self._pv_scene(pv['compute']))
        return pv['scene'] is not None

    @staticmethod
    def _pv_scene(f, *a):
        """-> (Szene, Meldung)"""
        try:
            return f(*a), None
        except hw.HollowError as ex:
            return None, str(ex)
        except Exception as ex:   # noqa
            return None, 'Vorschau nicht möglich (%s).' % (repr(ex)[:100])

    def _pv_result(self, scene, err):
        pv = self.pv
        pv['cache'] = dict((scene or {}).get('cache') or {})
        pv['scene'], pv['error'] = scene, err
        pv['count'] += 1
        self.error(err or (scene or {}).get('warn') or '')
        t0 = time.perf_counter()
        self._pv_draw()
        pv['malen'] = time.perf_counter() - t0

    def _pv_start(self, job=None):
        """Vorschau im Hintergrund beginnen (job aus preview_setup). -> False (das Ergebnis kommt spaeter, _pv_poll)"""
        import threading
        pv = self.pv
        try:
            work, finish = (job or self._pv_jobfn)()
        except hw.HollowError as ex:
            self._pv_result(None, str(ex))
            return False
        except Exception as ex:   # noqa
            self._pv_result(None, 'Vorschau nicht möglich (%s).' % (repr(ex)[:100]))
            return False
        if work is None:                                         # schon alles da: ohne Faden, sofort
            self._pv_result(*self._pv_scene(finish, None))
            return pv['scene'] is not None
        box = dict(res=None, exc=None)

        def run():
            try:
                box['res'] = work()
            except BaseException as ex:   # noqa - im Hauptfaden melden
                box['exc'] = ex
        th = threading.Thread(target=run, name='HoneyCAD-Vorschau', daemon=True)
        pv['bg'] = dict(th=th, box=box, finish=finish, t0=time.perf_counter(), info=self.pv_info.cget('text'), shown=-1)
        pv['job'] = 'bg'
        gc_hold()
        th.start()
        self._pv_busy()
        self.app.after(15, self._pv_poll)
        return False

    def _pv_busy(self):
        """Waehrend im Hintergrund gerechnet wird: das letzte Bild blasser, in der ersten Info-Zeile die Sekunden (gleich viele
        Zeilen - das Fenster springt nicht). Kurze Rechnungen bleiben unsichtbar (PV_STILL): sonst flackerte das Bild."""
        pv = self.pv
        b = pv['bg']
        s = time.perf_counter() - b['t0']
        if s < pv.get('still', PV_STILL) and pv['scene'] is not None:
            return
        s = int(s)
        if s == b['shown']:
            return
        if b['shown'] < 0 and pv.get('img') is not None:
            from PIL import Image
            try:
                veil = Image.new('RGB', pv['img'].size, PV_BG)
                from PIL import ImageTk
                self._pv_tk = ImageTk.PhotoImage(Image.blend(pv['img'].convert('RGB'), veil, 0.45))
                self.pv_label.configure(image=self._pv_tk)
            except Exception:   # noqa - nur Anzeige
                pass
        b['shown'] = s
        rest = b['info'].split(chr(10))[1:] if pv['scene'] is not None else []
        txt = i18n.T('Vorschau wird berechnet …') + ('  %d s' % s if s else '')
        self.pv_info.configure(text=chr(10).join([txt] + rest))

    def _pv_poll(self):
        pv = self.pv
        b = pv.get('bg') if pv is not None else None
        if b is None:
            return
        try:
            alive = bool(self.win.winfo_exists())
        except tk.TclError:
            alive = False
        if b['th'].is_alive():
            if alive:
                self._pv_busy()
            self.app.after(15, self._pv_poll)                    # auch bei geschlossenem Fenster bis zum Ende (gc_release)
            return
        gc_release()
        pv['bg'], pv['job'] = None, None
        if not alive:                                            # Fenster zu: das Ergebnis verfaellt
            return
        def ergebnis():
            if b['box']['exc'] is not None:
                raise b['box']['exc']
            return b['finish'](b['box']['res'])
        scene, err = self._pv_scene(ergebnis)
        if pv['again']:                                          # inzwischen geaendert: gleich noch einmal (vor dem Zeichnen
            pv['again'] = False                                  # angemeldet - wer wartet, sieht nie "fertig" dazwischen)
            self.preview_request(self._pv_pause())
        self._pv_result(scene, err)

    def preview_thread(self):
        """Faden der laufenden Hintergrund-Rechnung oder None"""
        b = self.pv.get('bg') if self.pv is not None else None
        return b['th'] if b is not None else None

    def _pv_press(self, e):
        self.pv['drag'] = (e.x, e.y, self.pv['yaw'], self.pv['pitch'])

    def _pv_drag(self, e):
        d = self.pv['drag']
        if d is None:
            return
        self.pv['yaw'] = d[2] - (e.x - d[0]) * 0.6
        self.pv['pitch'] = min(89.0, max(-89.0, d[3] + (e.y - d[1]) * 0.5))      # seit 0.116.0 auch von unten
        self._pv_draw()

    def _pv_blank(self):
        """Leeres Bild von Anfang an: ohne Bild zaehlt ein tk.Label seine Breite in Buchstaben - „Bild bearbeiten“ der Vase oeffnete
        dadurch fast so breit wie der Bildschirm (0.165.0)"""
        self._pv_tk = tk.PhotoImage(master=self.pv_label, width=1, height=1)
        self.pv_label.configure(image=self._pv_tk)

    def _pv_show(self, img, text=''):
        from PIL import Image, ImageTk
        if img is None:
            img = Image.new('RGB', (self.pv_w, self.pv_h), PV_BG)
        self.pv['img'] = img
        self._pv_tk = ImageTk.PhotoImage(img)
        self.pv_label.configure(image=self._pv_tk, height=img.size[1])
        changed = text != self.pv_info.cget('text')
        self.pv_info.configure(text=text)
        if changed:                                              # nur bei neuer Info (Drehen mit der Maus bleibt schnell)
            self._keep_on_screen()

    def _keep_on_screen(self):
        """Die rechte Spalte hat ihre Hoehe geaendert (laengere Info, Meldung): Vorschau an den Platz anpassen (seit 0.163.0 bestimmt
        die Fenstergroesse den Platz - vorher wurde die Vorschau flacher, wenn das Fenster unter den Bildschirmrand ragte)."""
        if self._placed:
            self._fit_preview()

    def _pv_draw(self):
        pv = self.pv
        if pv is None:
            return
        if pv['scene'] is None:
            self._pv_show(None, 'Keine Vorschau: mit diesen Einstellungen geht es nicht (Meldung darunter).' if pv['error'] else '')
            return
        if pv['scene'].get('bild') is not None:                  # diese Ansicht zeichnet ihr Bild selbst (Lithophane mit Licht, seit 0.193.0)
            im = pv['scene']['bild'](pv['mode'], self.renderer, self.pv_w, self.pv_h, pv['yaw'], pv['pitch'])
            if im is not None:
                self._pv_show(im, i18n.T(pv['scene'].get('info', '')) + i18n.T('   (mit der Maus drehen)'))
                return
        side = p3.camera_side(pv['yaw'])
        key = (pv['mode'], side if pv['mode'] == 'cut' else None)
        items = pv['cache'].get(key)
        hol = pv['scene'].get('hol')
        if items is None and hol is not None:                    # kommt aus dem Hintergrund; bis dahin bleibt, was zu sehen ist
            if pv['bg'] is None:
                self._pv_start(lambda: hol(key))
            items = next((v for k, v in pv['cache'].items() if k[0] == key[0]), None)      # (Schnitt gedreht: noch die andere Seite)
            if items is None:
                return
        if items is None:
            try:
                items = p3.items_of(pv['scene']['build'](pv['mode'], side), pv['scene'].get('edges', True))
            except Exception:   # noqa
                items = []
            pv['cache'][key] = items
        self._pv_show(self._pv_image(items), i18n.T(pv['scene'].get('info', '')) + i18n.T('   (mit der Maus drehen)'))

    def _pv_image(self, items):
        """Bild der Szene: ohne ausgeschaltete Teile, mit Trennebene, perspektivisch wie das Hauptfenster (0.165.0 - parallel
        gezeichnet wirkte die Vorschau verzerrt: hinten so gross wie vorn)"""
        pv = self.pv
        off = [c for k, cols in self.hide.items() if not self.shown(k) and pv['mode'] in self._tog[k][1] for c in cols]
        if off:
            items = [it for it in items if tuple(it[2]) not in off] or items
        over = None
        if self.overlay is not None:
            try:
                over = self.overlay(pv['mode'])
            except Exception:   # noqa - nur Anzeige
                over = None
        persp = not getattr(getattr(self.app, 'cam', None), 'ortho', False)
        return self.renderer.render(items, self.pv_w, self.pv_h, pv['yaw'], pv['pitch'], 1.0, p3.rgb(PV_BG), persp=persp, over=over)

    def preview_refresh(self):
        """Nur das Bild neu (Trennebene verschoben), mit den schon gerechneten Teilen; Info und Rechnung bleiben, wie sie sind"""
        pv = self.pv
        if pv is None or pv['scene'] is None:
            return
        items = pv['cache'].get((pv['mode'], p3.camera_side(pv['yaw']) if pv['mode'] == 'cut' else None))
        if items:
            self._pv_show(self._pv_image(items), self.pv_info.cget('text'))

    def _wheel(self, e):
        if self.sb.winfo_ismapped():
            aero.scroll_units(self.canvas, -1 if e.delta > 0 else 1)

    # ---- Einstellungen aufbauen: clear(), Bausteine (head, hint, chips, wide, check, slider), fit()
    def clear(self):
        """Ein neuer Aufbau beginnt. Bausteine, die er genauso wieder verlangt, bleiben stehen und bekommen nur ihre neuen Werte
        (_wieder); fit() nimmt den Rest weg und stellt die Reihenfolge her. Alles zu loeschen und neu zu bauen liess das Fenster bis
        0.190.1 nach jedem Klick 0.1 bis 0.25 s stehen."""
        ui = self.ui
        stil = (self.wrap, aero.ACTIVE, ui.PANEL, ui.PANEL2, ui.FG, ui.MUTED, ui.LINE, ui.ui_factor(self.app))
        da = set(self.body.winfo_children())
        alt = [r for r in self._bau + [r for L in self._da.values() for r in L] if da.issuperset(r[1])] if stil == self._stil else ()
        self._baut, self._stil, self._bau, self._da, self._reihe = True, stil, [], {}, []
        for r in alt:
            self._da.setdefault(r[0], []).append(r)
        self._kennt = {w for r in alt for w in r[1]}
        for w in da - self._kennt:                               # was ein Fenster selbst hineinsetzt (Textfeld, Farbzeile), kommt neu
            w.destroy()

    def _dazu(self):
        """Was seit dem letzten Aufruf in die Einstellungen kam, in die Reihenfolge aufnehmen -> diese Widgets"""
        neu = []
        for w in reversed(self._wurzel.children.values()):
            if w in self._kennt:
                break
            neu.append(w)
        neu.reverse()
        self._kennt.update(neu)
        self._reihe += neu
        return neu

    def _wieder(self, *wie):
        """Steht dieser Baustein (Art, Text ...) vom letzten Aufbau noch da? -> seine Funktion zum Nachfuehren, sonst None: neu bauen"""
        if self.body is not self._wurzel:                        # in einem eigenen Rahmen des Fensters (Wandlöcher): der entsteht jedes Mal neu
            return None
        self._dazu()
        L = self._da.get(wie)
        if not L:
            return None
        r = L.pop(0)
        self._bau.append(r)
        self._reihe += r[1]
        return r[2]

    def _merke(self, nach, *wie):
        """Den eben gebauten Baustein fuer den naechsten Aufbau merken; nach(...) fuehrt ihn nach"""
        if self.body is self._wurzel:
            self._bau.append((wie, self._dazu(), nach))

    def _fertig(self):
        """Ende des Aufbaus: weg mit dem, was keiner mehr verlangt hat, Neues an seine Stelle"""
        self._baut = False
        self._dazu()
        for L in self._da.values():
            for r in L:
                for w in r[1]:
                    w.destroy()
        self._da = {}
        ist = self._wurzel.pack_slaves()
        da = set(ist)
        for i, w in enumerate([w for w in self._reihe if w in da]):
            if ist[i] is not w:
                w.pack_configure(before=ist[i])
                ist.remove(w)
                ist.insert(i, w)

    def fit(self, keep=False):
        """Rollbereich an den Inhalt anpassen. Beim ersten Mal (0.163.0) bekommt das Fenster seine Groesse vom Bildschirm, auf dem
        HoneyCAD laeuft (oder die zuletzt gezogene) - Nutzer: „sollte es prozentual zum bildschirm wo honeycad gerade läuft
        aufgebaut werden“, „Anpassen kann man das fenster auch nicht“. Danach bestimmt die Fenstergroesse alles: links rollen die
        Einstellungen, rechts fuellt die Vorschau den Platz."""
        w = self.win
        if self._baut:
            self._fertig()
        w.update_idletasks()
        h = self.body.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, self.wrap + 28, h))
        if self._quiet:                                          # aus _rewrap: der Rest folgt dort
            return
        if not self._placed:
            self._placed = True
            f_ = self.ui.ui_factor(self.app)
            self.canvas.configure(height=1)                     # die Hoehe kommt vom Fenster
            self.pv_label.configure(width=int(220 * f_), height=self.pv_hmin)
            w.update_idletasks()
            min_w, min_h = w.winfo_reqwidth() - (self.wrap + 28 - self._col0), int(420 * f_)
            W, H, x, y = self.ui.tool_geometry(self.app, self._size_key, min_w, min_h, **self._size)
            w.minsize(min_w, min_h)
            w.geometry('%dx%d+%d+%d' % (W, H, x, y))
            w.update_idletasks()
            # Windows meldet die neue Groesse erst mit den naechsten Ereignissen - bis dahin war die Vorschau 0,1 s lang winzig und
            # sprang dann auf. Der Platz rechts steht aber schon fest: Fenster minus alles, was nicht rechte Spalte ist (0.165.0)
            if h > H - (w.winfo_reqheight() - self.right.winfo_reqheight()) + 1 and not self.sb.winfo_ismapped():
                self.sb.pack(side='right', fill='y')
                w.update_idletasks()
            room = (W - (w.winfo_reqwidth() - self.right.winfo_reqwidth()), H - (w.winfo_reqheight() - self.right.winfo_reqheight()))
            self._fit_preview(rewrap=False, room=room)
            return
        self._fit_preview()

    def _on_cfg(self, e):
        """Fenster vergroessert/verkleinert: Vorschau nachziehen (kurz verzoegert) und die Groesse merken"""
        if e.widget is not self.win or not self._placed:
            return
        if self._rs_job is not None:
            self.win.after_cancel(self._rs_job)
        self._rs_job = self.win.after(90, lambda: self._fit_preview(rewrap=False))
        if self._rw_job is not None:                             # Einstellungen neu umbrechen: erst, wenn das Ziehen ruht
            self.win.after_cancel(self._rw_job)
        self._rw_job = self.win.after(300, self._fit_preview)
        if self._sz_job is not None:
            self.win.after_cancel(self._sz_job)
        self._sz_job = self.win.after(900, self._remember_size)

    def _remember_size(self):
        self._sz_job = None
        try:
            if self.win.winfo_exists():
                self.ui.remember_tool_size(self.app, self._size_key, self.win)
        except tk.TclError:
            pass

    def _wrap_for(self, W):
        """Textbreite der Einstellungen in einem W breiten Fenster: ein fester Anteil, zwischen Mindestbreite und COL_MAX-mal so viel
        (0.165.0, Nutzer: „das menü mit den einstellungen wirkt gequetscht“ - vorher bekam die Vorschau jede zusaetzliche Breite)"""
        return int(min(self._col0 * COL_MAX, max(self._col0, COL_F * W))) - 28

    def _rewrap(self, wrap):
        """Einstellungen fuer eine andere Breite neu aufbauen (Umbrueche, Knopf-Raster); Rollstand bleibt, gerechnet wird nichts"""
        self.wrap = wrap
        self.canvas.configure(width=wrap + 28)
        self.canvas.itemconfigure(self._bw, width=wrap + 28)
        y = self.canvas.yview()[0]
        self._quiet = True
        try:
            self.on_rebuild()
        finally:
            self._quiet = False
        self.win.update_idletasks()
        self.canvas.configure(scrollregion=(0, 0, wrap + 28, self.body.winfo_reqheight()))
        self.canvas.yview_moveto(y)

    def _fit_preview(self, rewrap=True, room=None):
        """Vorschau so gross wie der Platz rechts (Breite der Spalte, Hoehe ohne Erklaerung, Knoepfe, Info, Meldung), im Verhaeltnis
        16:9 (pv_ratio); Umbruch der Texte mit; links die Rollleiste nur, wenn die Einstellungen nicht ganz hineinpassen.
        room = (Breite, Hoehe) der rechten Spalte, solange das neue Fenster seine Groesse noch nicht gemeldet hat."""
        self._rs_job = None
        if rewrap:
            self._rw_job = None
        w = self.win
        try:
            if not w.winfo_exists() or self._quiet:
                return
            w.update_idletasks()
            want = self._wrap_for(w.winfo_width())
            if rewrap and self.on_rebuild is not None and abs(want - self.wrap) > 8:
                self._rewrap(want)
            rw, rh = room or (self.right.winfo_width(), self.right.winfo_height())
            if rw < 80 or rh < 80:
                return
            nw = max(160, rw - 2)
            for lb, sub in self.wraps:
                if int(float(str(lb.cget('wraplength')) or 0)) != nw - sub:
                    lb.configure(wraplength=nw - sub)
            w.update_idletasks()
            used = sum(c.winfo_reqheight() for c in (self.right.winfo_children()) if c is not self.pv_frame and c.winfo_ismapped())
            used += 10 + 6 * int(self.err.winfo_ismapped())
            if self.pv is not None:
                used += self.pv_bar.winfo_reqheight() + 4 + self.pv_info.winfo_reqheight() + 2
                used += (self.pv_tog.winfo_reqheight() + 4) if self.show else 0
            nh = max(self.pv_hmin, rh - used - 4)
            if self.pv_ratio:                                    # groesstes 16:9-Bild, das hineinpasst (mittig)
                nw = max(160, min(nw, int(nh * self.pv_ratio)))
                nh = int(round(nw / self.pv_ratio))
            self.pv_hmax = max(self.pv_hmax, nh)
            ch = room[1] if room else self.canvas.winfo_height()
            if self.body.winfo_reqheight() > ch + 1:
                if not self.sb.winfo_ismapped():
                    self.sb.pack(side='right', fill='y')
            elif self.sb.winfo_ismapped():
                self.sb.pack_forget()
                self.canvas.yview_moveto(0)
            if abs(nw - self.pv_w) > 2 or abs(nh - self.pv_h) > 2:
                self.pv_w, self.pv_h = nw, nh
                self.pv_label.configure(width=nw, height=nh)
                if self.on_size is not None:
                    self.on_size()
                elif self.pv is not None and self.pv.get('scene') is not None:
                    self._pv_draw()
                elif self.pv is not None:
                    self._pv_show(self.pv.get('img_blank'), self.pv_info.cget('text'))
        except tk.TclError:
            return

    def error(self, text):
        if self._quiet:
            return
        changed = (text or '') != self.err.cget('text')
        self.err.configure(text=text or '')
        if text:
            self.err.pack(fill='x', pady=(6, 0))
        else:
            self.err.pack_forget()
        if changed and self._placed:                             # seit 0.145.0: eine Meldung macht die rechte Spalte hoeher
            self._keep_on_screen()                               # (Durchbruch-Warnung + Trennplatte: Knopf unter dem Rand)

    # ---- Bausteine
    def head(self, text):
        # flach wie bisher (gestreckt, padx 14, pady (8, 3), MUTED); im Aero-Design auf einem Aqua-Glanzband (Text dunkelblau,
        # Platz dort: WRAP + 28 - 2 * 8 - 2 * 6 = WRAP) - auch nach einem Designwechsel bei offenem Fenster (aero_head)
        if self._wieder('head', text) is None:
            aero_head(self.body, text, self.ui, padx=8, fit=lambda lb: _fit(lb, self.wrap), flat_padx=14, flat_pady=(8, 3))
            self._merke(bool, 'head', text)

    def hint(self, text):
        nach = self._wieder('hint', text)
        if nach is not None:
            return nach()
        lb = tk.Label(self.body, text=text, bg=self.ui.PANEL, fg=self.ui.MUTED, font=self.ui.FONT, anchor='w', justify='left',
                      wraplength=self.wrap)
        lb.configure(wraplength=self.wrap - _pad(lb))                 # die Umbruchbreite zaehlt ohne den Rand des Labels
        lb.pack(fill='x', padx=14, pady=(2, 4))
        steht = str(lb.cget('text')), str(lb.cget('fg'))

        def nach():                                              # manche Fenster schreiben spaeter etwas anderes hinein
            if (str(lb.cget('text')), str(lb.cget('fg'))) != steht:
                lb.configure(text=text, fg=self.ui.MUTED)
            return lb
        self._merke(nach, 'hint', text)
        return lb

    def chips(self, items, cols, active, cmd, hints=None):
        """Knoepfe im Raster. items = [(Schluessel, Text)], active = Menge der aktiven Schluessel. -> {Schluessel: Btn}"""
        ui = self.ui
        wie = 'chips', tuple((key, text, (hints or {}).get(key, text)) for key, text in items), cols
        nach = self._wieder(*wie)
        if nach is not None:
            return nach(active, cmd)
        fr = tk.Frame(self.body, bg=ui.PANEL)
        fr.pack(fill='x', padx=12, pady=(0, 2))
        out, ruf = {}, [cmd]
        bs = [ui.Btn(fr, text, (lambda k=key: ruf[0](k)), (hints or {}).get(key, text), self.app, bg=ui.PANEL2, pady=7,
                     font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE) for key, text in items]
        # jedes Wort muss in eine Spalte passen (Innenabstand 1 px, ohne Rahmen); sonst eine Spalte weniger (seit 0.115.1)
        word = max((max(_measure(b, w_) for w_ in str(b.cget('text')).split() or ['']) + 2 + 2 * int(float(str(_opt(b, 'highlightthickness'))))
                    for b in bs), default=0)
        while cols > 1 and (self.wrap + 4) // cols - 4 < word:
            cols -= 1
        colw = (self.wrap + 4) // cols - 4                            # Rahmen WRAP + 28 - 2 * 12, je Knopf 2 px Rand
        for i, ((key, _text), b) in enumerate(zip(items, bs)):
            _fit(b, colw, 'center')                              # zu lang: zweizeilig, die Nachbarn der Zeile werden gleich hoch
            b.grid(row=i // cols, column=i % cols, sticky='nsew', padx=2, pady=2)
            b.set_active(key in active)
            out[key] = b
        for c in range(cols):
            fr.grid_columnconfigure(c, weight=1, uniform='chip')

        def nach(active, cmd):
            ruf[0] = cmd
            for key, b in out.items():
                b.set_active(key in active)
            return out
        self._merke(nach, *wie)
        return out

    def wide(self, text, active, cmd, hint=''):
        ui = self.ui
        nach = self._wieder('wide', text, hint)
        if nach is not None:
            return nach(active, cmd)
        ruf = [cmd]
        b = ui.Btn(self.body, text, lambda: ruf[0](), hint or text, self.app, bg=ui.PANEL2, pady=7, font=('Segoe UI', 9, 'bold'),
                   highlightthickness=1, highlightbackground=ui.LINE)
        b.pack(fill='x', padx=14, pady=2)
        _fit(b, self.wrap, 'center')

        def nach(active, cmd):
            ruf[0] = cmd
            b.set_active(active)
            return b
        self._merke(nach, 'wide', text, hint)
        return nach(active, cmd)

    def check(self, text, value, cmd):
        ui = self.ui
        nach = self._wieder('check', text)
        if nach is not None:
            return nach(value, cmd)
        var, ruf = tk.BooleanVar(value=bool(value)), [cmd]
        cb = tk.Checkbutton(self.body, text=text, variable=var, command=lambda: ruf[0](var.get()), bg=ui.PANEL, fg=ui.FG,
                            selectcolor=ui.PANEL2, activebackground=ui.PANEL, activeforeground=ui.FG, font=ui.FONT_B, anchor='w')
        cb.pack(fill='x', padx=10, pady=(4, 0))
        _fit(cb, self.wrap + 8)

        def nach(value, cmd):
            ruf[0] = cmd
            var.set(bool(value))
            return var
        self._merke(nach, 'check', text)
        return var

    def slider(self, label, lo, hi, val, cmd, step=0.05, unit='mm', nd=2):
        """Zeile "Name ... [Zahl] mm" mit Regler darunter. cmd(Wert) bei jeder Aenderung. -> setzen(Wert, lo=None, hi=None)"""
        nach = self._wieder('slider', label, step, unit, nd)
        if nach is not None:
            return nach(lo, hi, val, cmd)
        ui = self.ui
        P = ui.PANEL
        row = tk.Frame(self.body, bg=P)
        row.pack(fill='x', padx=14, pady=(6, 0))
        lab = tk.Label(row, text=label, bg=P, fg=ui.FG, font=ui.FONT_B, anchor='w')
        room = self.wrap - 6                                          # Zahl und Einheit zuerst: ein langer Name bricht um, statt sie zu verdraengen
        if unit:
            ul = tk.Label(row, text=unit, bg=P, fg=ui.MUTED, font=ui.FONT)
            ul.pack(side='right')
            room -= ul.winfo_reqwidth()
        var = tk.StringVar(value=_num(val, nd))
        ent = tk.Entry(row, textvariable=var, width=7, justify='right', bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG,
                       relief='flat', font=('Segoe UI', 10, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
        ent.pack(side='right', padx=(0, 4), ipady=2)
        lab.pack(side='left')
        _fit(lab, room - ent.winfo_reqwidth() - 4)
        st = dict(lo=lo, hi=hi, busy=False, cmd=cmd, text=var.get())
        scale = ttk.Scale(self.body, from_=lo, to=hi, orient='horizontal')
        scale.pack(fill='x', padx=14, pady=(3, 2))

        def put(v, fire=True, from_scale=False):
            v = min(st['hi'], max(st['lo'], v))
            if from_scale and step:                              # gezogen: in Schritten
                v = round(round(v / step) * step, 4)
            else:                                                # getippt oder gesetzt: genau, so viele Stellen wie angezeigt (seit 0.116.3)
                v = round(v, nd)
            zeige(v, not from_scale)
            if fire:
                st['cmd'](v)

        def zeige(v, regler=True):
            st['busy'], st['text'] = True, _num(v, nd)
            var.set(st['text'])
            if regler:
                scale.set(v)
            st['busy'] = False

        def on_scale(v):
            if not st['busy']:
                put(float(v), from_scale=True)

        def on_entry(_e=None):
            if var.get() == st['text']:                          # nichts getippt: ein Wert mit mehr Stellen, als hier stehen, bleibt genau
                return
            try:
                put(float(var.get().replace(',', '.')))
            except ValueError:
                put(float(scale.get()), fire=False)

        def setter(v, lo=None, hi=None):
            if lo is not None:
                st['lo'] = lo
            if hi is not None:
                st['hi'] = hi
            scale.configure(from_=st['lo'], to=st['hi'])
            put(v, fire=False)
            return min(st['hi'], max(st['lo'], v))

        def nach(lo, hi, val, cmd):
            st.update(lo=lo, hi=hi, cmd=cmd, busy=True)
            scale.configure(from_=lo, to=hi)
            zeige(val)
            return setter

        scale.set(val)
        scale.configure(command=on_scale)
        ent.bind('<Return>', on_entry)
        ent.bind('<FocusOut>', on_entry)
        setter.entry, setter.var, setter.scale = ent, var, scale
        self._merke(nach, 'slider', label, step, unit, nd)
        return setter


class HollowMixin:
    """Aushoehlen und Deckel: Knoepfe in der Leiste, Fenster, Anwenden."""

    def _hollow_init(self):
        self._hw_win = None
        self._lid_win = None
        self._hw_state, self._lid_state = hw.hollow_norm({}), hw.lid_norm({})

    # ------------------------------------------------------------ gemeinsam
    def _hw_target(self, what):
        """Das eine gewaehlte Objekt (kein Loch) - sonst Hinweis und None."""
        if len(self.sel) != 1 or self.sel[0].hole:
            self.nein('%s: zuerst genau einen Körper wählen (kein Loch)' % what)
            return None
        return self.sel[0]

    def _hw_poll(self):
        """Solange ein Fenster offen ist: Name des gewaehlten Koerpers nachfuehren."""
        tw = [t for t in (self._hw_win, self._lid_win) if t is not None]
        if not tw:
            return
        o = self.sel[0] if len(self.sel) == 1 and not self.sel[0].hole else None
        for t in tw:
            t.name.configure(text=o.name if o is not None else 'Kein Körper gewählt')
        if self._hw_win is not None and o is not None and getattr(self, '_hw_for', None) != o.id:
            self._hw_for = o.id
            self._hw_limits()
        key = None if o is None else (o.id, tuple(o.size), tuple(o.pos), tuple(o.rot), id(o.base_polys()))
        if key != getattr(self, '_pv_key', None):               # anderer Koerper oder Koerper geaendert: Vorschau neu
            self._pv_key = key
            for t in tw:
                t.preview_request()
        self.after(350, self._hw_poll)

    def _pv_cut(self, pairs, M, side):
        """Schnittansicht durch die Mitte des Koerpers M"""
        return p3.cut_pairs(pairs, M.bounding_box(), side)

    def _hw_replace(self, o, M):
        """Objekt o durch das Netz M ersetzen (gleicher Name, gleiche Farbe, gleiche Stelle in der Liste)."""
        new = sc.mesh_from_array(hw.arrays_of(M), o.color, o.name)
        new.hidden, new.locked = o.hidden, o.locked
        old = o.base_polys()
        self.objs[self.objs.index(o)] = new
        if hasattr(self, '_gpu_forget'):
            self._gpu_forget(old)
        return new

    # ------------------------------------------------------------ Aushoehlen
    def cmd_hollow(self):
        if self._hw_win is not None:
            self._hollow_close()
            return
        if self._hw_target('Aushöhlen') is None:
            return
        self._lid_close()
        o = self.sel[0]
        self._hw_state = hw.hollow_norm({})                      # immer die Vorgaben (Nutzer, 0.190.0: kein Generator uebernimmt die letzten Werte)
        sh = o.params.get('shell')
        if sh:                                                   # schon ausgehoehlt: seine Einstellungen zeigen und aendern
            ws = hw.world_sides(o, sh[1])
            if ws is not None:
                self._hw_state.update(wall=sh[0], sides=ws, edges=sh[2], stack=bool(sh[3]), stack_h=sh[3] or self._hw_state['stack_h'])
        self._hw_win = _ToolWin(self, 'Körper aushöhlen', 'Wände gleicher Stärke', 'Aushöhlen', self._hollow_apply, self._hollow_close)
        self._hw_win.help.configure(text='Die Wände wachsen nach innen, außen bleibt alles, wie es ist.')
        self._hw_win.profile_setup('Aushoehlen', 'Körper aushöhlen', lambda: dict(self._hw_state), self._hollow_profile_apply,
                                   hw.hollow_defaults)
        self.b_hollow.set_active(True)
        self._hw_for = None
        self._pv_key = None
        self._hw_win.preview_setup([('full', 'Ganz'), ('cut', 'Schnitt')], self._hollow_scene, 'cut')
        self._hw_win.on_rebuild = self._hollow_build
        self._hollow_build()
        self._hw_poll()

    def _hollow_close(self):
        if self._hw_win is not None:
            self._hw_win.win.destroy()
            self._hw_win = None
            self.b_hollow.set_active(False)

    def _hw_size(self):
        o = self.sel[0] if len(self.sel) == 1 else None
        if o is None:
            return (40.0, 40.0, 40.0)
        mn, mx = o.aabb()
        return tuple(max(0.1, float(mx[i] - mn[i])) for i in range(3))

    def _hw_limits(self):
        """Regler der Wandstaerke auf die dickste moegliche Wand begrenzen (haengt von den offenen Seiten ab)."""
        st, t = self._hw_state, self._hw_win
        if t is None:
            return
        hi = max(hw.MIN_WALL + 0.05, round(hw.max_wall(self._hw_size(), st['sides']), 2))
        st['wall'] = t.w_wall(st['wall'], hw.MIN_WALL, hi)

    def _hollow_result(self, o):
        """Der Koerper o mit den Einstellungen aus self._hw_state ausgehoehlt, als Netz in der Welt (oder HollowError).
        -> (Netz, Merkmal oder None bei schraeg gedrehtem Koerper)"""
        st = self._hw_state
        loc = hw.local_sides(o, st['sides'])
        if loc is not None:
            shell = hw.norm_shell((st['wall'], loc, st['edges'], st['stack_h'] if st['stack'] else 0.0))
            probe = o.clone()
            probe.params = dict(o.params, shell=shell)
            probe.touch()
            hw.base_polys(probe, probe._base_formed(), strict=True)
            return hw.manifold_of(probe), shell
        plain = o.clone()
        plain.params = {k: v for k, v in o.params.items() if k != 'shell'}
        plain.touch()
        return hw.hollow(hw.manifold_of(plain), st['wall'], st['sides'], st['edges'], st['stack_h'] if st['stack'] else None), None

    def _hollow_scene(self):
        o = self.sel[0] if len(self.sel) == 1 and not self.sel[0].hole else None
        if o is None:
            raise hw.HollowError('Wähle zuerst den Körper, der ausgehöhlt werden soll.')
        M, _shell = self._hollow_result(o)
        col = o.color

        def build(mode, side):
            pairs = [(M, col)]
            return self._pv_cut(pairs, M, side) if mode == 'cut' else pairs

        st = self._hw_state
        return dict(build=build, info='Wand %s mm' % _num(st['wall']))

    def _hw_put(self, key):
        def f(v):
            self._hw_state[key] = v
            if self._hw_win is not None:
                self._hw_win.preview_request()
        return f

    def _hollow_build(self):
        t, st = self._hw_win, self._hw_state
        t.clear()
        t.w_wall = t.slider('Wandstärke', hw.MIN_WALL, 20.0, st['wall'], self._hw_put('wall'))
        t.head('Offene Seiten')
        t.w_sides = t.chips([(s, hw.SIDE_NAMES[s]) for s in hw.SIDES], 3, set(st['sides']), self._hollow_side,
                            {s: 'Seite „%s“ offen lassen' % hw.SIDE_NAMES[s] for s in hw.SIDES})
        t.w_closed = t.wide('Geschlossen (Hohlraum innen)', not st['sides'], lambda: self._hollow_side(None),
                            'Keine Seite offen: rundum geschlossen')
        t.hint('Mehrere Seiten lassen sich kombinieren.' if st['sides'] else 'Keine Seite offen: rundum geschlossen.')
        t.head('Innere Kanten')
        t.w_edges = t.chips([('round', 'Gerundet'), ('sharp', 'Scharfkantig')], 2, {st['edges']}, self._hollow_edges)
        t.hint('Gilt dort, wo Innenwände auseinanderlaufen, an einer Stufe oder Öffnung. Die Ecken eines einfachen Quaders '
               'bleiben innen scharf - runde zuerst seine Außenkanten, dann wird auch das Innere rund.')
        t.head('Stapelbar')
        t.w_stack = t.chips([('stack', 'Stapelbar')], 2, {'stack'} if st['stack'] else set(), lambda k: self._hollow_stack())
        if st['stack']:
            t.w_stack_h = t.slider('Höhe des Kragens', hw.STACK_MIN_H, hw.STACK_MAX_H, st['stack_h'],
                                   self._hw_put('stack_h'), step=0.1, nd=1)
            if st['wall'] < hw.STACK_MIN_WALL:
                t.hint('Die Wand ist zu dünn zum Stapeln: mindestens %s mm.' % _num(hw.STACK_MIN_WALL, 1))
        t.hint('Ein Kragen rund um den oberen Rand und eine Nut unter der Wand, damit eine Box auf der nächsten steht. '
               'Der Boden bleibt flach auf dem Druckbett.')
        o = self.sel[0] if len(self.sel) == 1 else None
        if o is not None and o.params.get('shell'):
            t.w_remove = t.wide('Aushöhlung entfernen', False, self._hollow_remove, 'Der Körper wird wieder voll')
        self._hw_limits()
        t.error('')
        t.fit()
        t.preview_request()

    def _hollow_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0)"""
        self._hw_state = hw.hollow_norm(d)
        if self._hw_win is not None:
            self._hollow_build()

    def _lid_profile_apply(self, d):
        """Profil uebernehmen (seit 0.133.0)"""
        self._lid_state = hw.lid_norm(d)
        t = self._lid_win
        if t is not None:
            y = t.canvas.yview()[0]
            self._lid_build()
            t.canvas.yview_moveto(y)
            t.preview_request()

    def _hollow_remove(self):
        o = self.sel[0] if len(self.sel) == 1 else None
        if o is None or not o.params.get('shell'):
            return
        self.push_undo()
        old = o.base_polys()
        o.params.pop('shell', None)
        o.touch()
        if hasattr(self, '_gpu_forget'):
            self._gpu_forget(old)
        self._hollow_close()
        self._selection_changed()
        self.request_redraw()
        self.hint('Aushöhlung entfernt - der Körper ist wieder voll')

    def _hollow_side(self, side):
        st = self._hw_state
        if side is None:
            st['sides'] = []
        elif side in st['sides']:
            st['sides'].remove(side)
        else:
            st['sides'] = [s for s in hw.SIDES if s in st['sides'] or s == side]
        if st['sides'] != ['top']:
            st['stack'] = False                                  # Stapeln geht nur, wenn nur oben offen ist
        self._hollow_build()

    def _hollow_edges(self, key):
        self._hw_state['edges'] = key
        self._hollow_build()

    def _hollow_stack(self):
        st = self._hw_state
        st['stack'] = not st['stack']
        if st['stack']:
            st['sides'] = ['top']
        self._hollow_build()

    def hollow_do(self, o, wall, sides, edges='round', stack_h=0.0, frame='world'):
        """Koerper o aushoehlen (ein Rueckgaengig-Schritt), auch fuer MCP. sides: offene Seiten - frame 'world' = wie man sie sieht,
        'object' = im System des Objekts (nur als Merkmal). -> (Objekt, als Merkmal?) oder HollowError."""
        from . import origin
        stack_h = float(stack_h or 0.0)
        if frame == 'object':
            shell = hw.norm_shell((wall, tuple(sides), edges, stack_h))
            if shell is None:
                raise hw.HollowError('Die Wand ist zu dünn (mindestens %s mm).' % _num(hw.MIN_WALL))
            probe = o.clone()
            probe.params = dict(o.params, shell=shell)
            probe.touch()
            hw.base_polys(probe, probe._base_formed(), strict=True)
            R = None
        else:
            keep = self._hw_state
            self._hw_state = dict(wall=float(wall), sides=[s for s in hw.SIDES if s in sides], edges=edges, stack=stack_h > 0,
                                  stack_h=stack_h or hw.STACK_H)
            try:
                R, shell = self._hollow_result(o)
            finally:
                self._hw_state = keep
        src = None
        if shell is None:                                        # festes Netz: festhalten, woraus es entstanden ist (Bauplan)
            plain = o.clone()
            plain.params = {k: v for k, v in o.params.items() if k != 'shell'}
            plain.touch()
            src = origin.source(plain)
        self.push_undo()
        if shell is not None:                                    # als Merkmal: die Form bleibt, die Wand bleibt beim Skalieren
            old = o.base_polys()
            o.params['shell'] = shell
            o.touch()
            if hasattr(self, '_gpu_forget'):
                self._gpu_forget(old)
            return o, True
        new = self._hw_replace(o, R)
        origin.stamp(new, origin.new_uid(), src, dict(tool='hollow_object', args=dict(
            wall=float(wall), open_sides=[s for s in hw.SIDES if s in sides], edges=edges, stack_height=stack_h)),
            'body', 'body', ['body'])
        return new, False

    def lid_do(self, o, opts):
        """Deckel fuer den Koerper o (ein Rueckgaengig-Schritt), auch fuer MCP. -> dict(lid, body, extra=[Objekte], notes) oder
        HollowError. Die neuen Netze merken sich ihre Herkunft (origin), damit der Bauplan sie nachbauen kann."""
        from . import origin
        opts = hw.lid_clean(opts)
        res = hw.lid(hw.manifold_of(o), opts)
        src = origin.source(o)
        uid = origin.new_uid()
        op = dict(tool='make_lid', args=dict(type=opts['type'], options={k: opts[k] for k in sorted(hw.LID_DEFAULTS)
                                                                         if k != 'type' and opts[k] != hw.LID_DEFAULTS[k]}))
        extra = list(res.get('extra') or ())
        roles = ['lid', 'body'] + ['extra%d' % (i + 1) for i in range(len(extra))]
        self.push_undo()
        body = o
        if res['body'] is not None:
            body = self._hw_replace(o, res['body'])
            origin.stamp(body, uid, src, op, 'body', 'lid', roles)
        lid = sc.mesh_from_array(hw.arrays_of(res['lid']), o.color, '%s Deckel' % o.name)
        origin.stamp(lid, uid, src, op, 'lid', 'lid', roles, None if body is not o else o.id)
        self.objs.append(lid)
        made = []
        for i, (name, m) in enumerate(extra):
            x = sc.mesh_from_array(hw.arrays_of(m), o.color, '%s %s' % (o.name, name))
            origin.stamp(x, uid, src, op, 'extra%d' % (i + 1), 'lid', roles, None if body is not o else o.id)
            self.objs.append(x)
            made.append(x)
        return dict(lid=lid, body=body, extra=made, notes=list(res['notes']), opts=opts)

    def _hollow_apply(self):
        """Den gewaehlten Koerper mit den Einstellungen aus self._hw_state aushoehlen (ein Rueckgaengig-Schritt). -> neues Objekt oder None"""
        import time
        o = self._hw_target('Aushöhlen')
        st, t = self._hw_state, self._hw_win
        if o is None:
            if t is not None:
                t.error('Wähle zuerst den Körper, der ausgehöhlt werden soll.')
            return None
        self.configure(cursor='watch')
        self.hint('Wird ausgehöhlt…')
        self.update_idletasks()
        t0 = time.time()
        try:
            new, _feat = self.hollow_do(o, st['wall'], st['sides'], st['edges'], st['stack_h'] if st['stack'] else 0.0)
            err = None
        except hw.HollowError as ex:
            new, err = None, str(ex)
        except Exception as ex:   # noqa
            new, err = None, 'Der Körper konnte nicht ausgehöhlt werden (%s).' % (repr(ex)[:120])
        finally:
            self.configure(cursor='')
        if new is None:
            self.hint('Aushöhlen: ' + err)
            if t is not None:
                t.error(err)
            return None
        self.sel = [new]
        self._hollow_close()
        self._selection_changed()
        self.request_redraw()
        open_ = ', '.join(i18n.T(hw.SIDE_NAMES[s]) for s in st['sides']) or 'rundum geschlossen'
        self.hint('Ausgehöhlt: Wand %s mm, offen: %s%s (%.1f s) - %s'
                  % (_num(st['wall']), open_, i18n.T(', stapelbar') if st['stack'] else '', time.time() - t0,
                     'die Wand bleibt beim Vergrößern und Verkleinern gleich; „Aushöhlen“ erneut anklicken zum Ändern'
                     if new is o else 'schräg gedrehter Körper: als festes Netz (die Wand skaliert mit)'))
        return new

    # ------------------------------------------------------------ Deckel
    def cmd_lid(self):
        if self._lid_win is not None:
            self._lid_close()
            return
        if self._hw_target('Deckel') is None:
            return
        self._hollow_close()
        self._lid_state = hw.lid_norm({})                        # immer die Vorgaben, Magnete aus (Nutzer 0.170.0, 0.190.0)
        self._lid_win = _ToolWin(self, 'Deckel', 'Ein Deckel für einen oben offenen Körper', 'Deckel machen', self._lid_apply, self._lid_close)
        self._lid_win.help.configure(text='Der Deckel folgt dem Umriss des Körpers und der Öffnung oben. Höhle den Körper vorher mit '
                                          'offener Oberseite aus. Der Deckel liegt danach daneben, umgedreht mit der Platte nach unten, '
                                          'fertig zum Drucken.')
        self._lid_win.profile_setup('Deckel', 'Deckel', lambda: dict(self._lid_state), self._lid_profile_apply,
                                    lambda: hw.lid_norm({}))
        self.b_lid.set_active(True)
        self._pv_key = None
        self._lid_win.preview_setup([('closed', 'Zu'), ('open', 'Offen'), ('cut', 'Schnitt'), ('print', 'Druck')], self._lid_scene)
        self._lid_win.on_rebuild = self._lid_build
        self._lid_build()
        self._hw_poll()

    def _lid_close(self):
        if self._lid_win is not None:
            self._lid_win.win.destroy()
            self._lid_win = None
            self.b_lid.set_active(False)

    def _lid_scene(self):
        """Vorschau des Deckels: zu, offen (angehoben, aufgeklappt oder herausgezogen), im Schnitt, und wie er zum Drucken liegt."""
        o = self.sel[0] if len(self.sel) == 1 and not self.sel[0].hole else None
        if o is None:
            raise hw.HollowError('Wähle zuerst den Körper, für den der Deckel sein soll.')
        M = hw.manifold_of(o)
        res = hw.lid(M, hw.lid_clean(self._lid_state))
        body = res['body'] if res['body'] is not None else M
        L, op, col = res['closed'], res['opts'], o.color
        bb = body.bounding_box()
        height = bb[5] - bb[2]

        def opened():
            if op.get('hinge_line') is not None:
                p, d = op['hinge_line']
                ang = 80.0 if op.get('hinge_style') == 'pivot' else 105.0
                best = None
                for sg in (1, -1):
                    X = L.translate((-p[0], -p[1], -p[2])).rotate((sg * ang * d[0], sg * ang * d[1], 0.0)).translate(p)
                    if best is None or X.bounding_box()[5] > best.bounding_box()[5]:
                        best = X
                return best
            if op['type'] == 'slide':
                v = {'front': (0, -1), 'right': (1, 0), 'back': (0, 1), 'left': (-1, 0)}[op['slide_side']]
                lb = L.bounding_box()
                far = 0.6 * ((lb[3] - lb[0]) if v[0] else (lb[4] - lb[1]))
                return L.translate((v[0] * far, v[1] * far, 0.0))
            lb = L.bounding_box()
            return L.translate((0.0, 0.0, max(6.0, 0.25 * height) + (bb[5] - lb[2])))

        def build(mode, side):
            if mode == 'print':
                return [(body, col), (res['lid'], LID_COL)] + [(m, EXTRA_COL) for _n, m in res['extra']]
            if mode == 'open':
                return [(body, col), (opened(), LID_COL)] + [(m, EXTRA_COL) for n, m in res['extra_closed'] if not n.startswith('Verschluss')]
            pairs = [(body, col), (L, LID_COL)] + [(m, EXTRA_COL) for _n, m in res['extra_closed']]
            return self._pv_cut(pairs, body, side) if mode == 'cut' else pairs

        return dict(build=build, info=hw.LID_TYPE_NAMES[op['type']] + (', nur der Deckel' if op.get('cap_only') else ''))

    def _lid_set(self, key, value, rebuild=True):
        self._lid_state[key] = value
        self._lid_state = hw.lid_norm(self._lid_state)
        if self._lid_win is not None:
            self._lid_win.preview_request()
        if rebuild:
            y = self._lid_win.canvas.yview()[0] if self._lid_win is not None else 0
            self._lid_build()
            if self._lid_win is not None:
                self._lid_win.canvas.yview_moveto(y)

    def _lid_build(self):
        t, st = self._lid_win, self._lid_state
        if t is None:
            return
        t.clear()
        typ = st['type']
        screw = typ in ('screw', 'screwin')
        put = lambda k: (lambda v: self._lid_set(k, v, rebuild=False))     # noqa
        t.head('Art')
        t.w_type = t.chips([(k, hw.LID_TYPE_NAMES[k]) for k in hw.LID_TYPES], 2, {typ}, lambda k: self._lid_set('type', k), hw.LID_TYPE_HINTS)
        t.hint(hw.LID_TYPE_HINTS[typ])
        t.w_th = t.slider('Deckeldicke', 0.4, 10.0, st['thickness'], put('thickness'), step=0.1)
        if typ != 'flat':
            t.head('Passung')
            fit = {'%g' % g for _n, g in hw.LID_FITS if abs(g - st['gap']) < 1e-6}
            t.w_fit = t.chips([('%g' % g, '%s %s' % (i18n.T(n), _num(g, 1))) for n, g in hw.LID_FITS], 2, fit,
                              lambda k: self._lid_set('gap', float(k)))
            t.w_gap = t.slider('Spalt je Seite', 0.0, 1.0, st['gap'], lambda v: self._lid_gap(v), step=0.01)
        if typ in ('plug', 'cap', 'both'):
            t.w_depth = t.slider({'plug': 'Lippentiefe', 'cap': 'Randtiefe', 'both': 'Tiefe von Lippe und Rand'}[typ], 1.0, 50.0,
                                 st['depth'], put('depth'), step=0.5, nd=1)
            t.w_wall = t.slider({'plug': 'Lippenwand', 'cap': 'Randwand', 'both': 'Wand von Lippe und Rand'}[typ], 0.4, 10.0,
                                st['wall'], put('wall'), step=0.1)
        if typ == 'bayonet':
            t.w_lugs = t.slider('Nocken', 2, 4, st['lugs'], put('lugs'), step=1, unit='', nd=0)
            t.w_bdepth = t.slider('Randtiefe', 3.0, 30.0, st['bdepth'], put('bdepth'), step=0.5, nd=1)
            t.w_wall = t.slider('Randwand', 0.4, 10.0, st['wall'], put('wall'), step=0.1)
            t.w_detent = t.slider('Höhe der Rastnase', 0.0, 0.5, st['detent'], put('detent'), step=0.05)
            t.hint('Nocken außen oben am Körper und für jede eine L-förmige Nut innen im Rand des Deckels. Deckel aufstecken und im '
                   'Uhrzeigersinn drehen. Nocken und Nuten sind unten 45° schräg, so drucken beide ohne Stützen. Hinter jeder '
                   'verriegelten Nocke sitzt eine kleine Rastnase, über die sie hinwegschnappt, damit der Deckel nicht von selbst '
                   'zurückdreht; 0 für keine, weniger, wenn er zu schwer dreht.')
        if typ == 'slide':
            t.head('Einschubseite')
            t.w_sside = t.chips(list(hw.SLIDE_SIDES), 4, {st['slide_side']}, lambda k: self._lid_set('slide_side', k))
            t.w_frame = t.slider('Rahmen über dem Deckel', 0.0, 5.0, st['slide_frame'], put('slide_frame'), step=0.1, nd=1)
            t.hint('Die Kanten des Deckels laufen in Nuten in drei Wänden; die vierte ist bis zur Unterseite des Deckels abgesenkt, '
                   'so gleitet er über sie hinein. Mit einem Rahmen liegt der Deckel so weit unter dem Rand, die Wände stehen um ihn '
                   'herum, und er wird durch einen Schlitz eingeschoben. Die Nuten sind oben um 45° geschrägt: die Kiste druckt '
                   'aufrecht, der Deckel auf seiner Oberseite, beide ohne Stützen.')
            t.w_bumps = t.check('Rastnoppe', st['bumps'], lambda v: self._lid_set('bumps', v))
            if st['bumps']:
                t.slider('Noppenhöhe', 0.2, 0.8, st['bump_h'], put('bump_h'), step=0.05)
                t.hint('Eine kleine Noppe unter dem Ende des Deckels rastet hinter der Innenkante der Wand an der Einschubseite ein, '
                       'damit der Deckel nicht von selbst herausrutscht.')
            t.w_grip = t.check('Griffrillen', st['handle'] == 'notch', lambda v: self._lid_set('handle', 'notch' if v else 'none'))
            if st['handle'] == 'notch':
                t.hint('Vier Rillen quer über die Oberseite nahe dem Ende, für den Daumen; 45° schräg, drucken ohne Stützen.')
        if screw:
            std = st['thread_std'] if typ == 'screw' else 'own'
            if typ == 'screw':
                t.head('Gewinde')
                t.w_std = t.chips(list(hw.THREAD_STD_NAMES), 3, {std}, lambda k: self._lid_set('thread_std', k),
                                  dict(hw.THREAD_STD_HINTS, own='eigenes Gewinde: Steigung und Umdrehungen frei wählbar'))
            if std == 'own':
                t.w_pitch = t.slider('Gewindesteigung', 2.0, 8.0, st['pitch'], lambda v: self._lid_set('pitch', v, rebuild=False), step=0.5, nd=1)
                t.w_turns = t.slider('Umdrehungen', 1.0, 8.0, st['turns'], put('turns'), step=0.5, unit='', nd=1)
            t.w_wall = t.slider('Randwand' if typ == 'screw' else 'Zapfenwand', 0.4, 10.0, st['wall'], put('wall'), step=0.1)
            if std == 'own':
                t.hint(i18n.T('Der Körper bekommt oben außen ein Gewinde, der Deckel dasselbe innen im Rand. '
                              if typ == 'screw' else
                              'Der Körper bekommt innen in der Öffnung ein Gewinde, der Deckel dasselbe an einem Zapfen unter der Platte. ')
                       + i18n.T('Die Flanken stehen 45° schräg, so drucken beide ohne Stützen. Tiefe und Höhe des Gewindes ergeben sich aus '
                                'Steigung und Umdrehungen.'))
            else:
                sp = hw.THREAD_STDS[std]
                t.hint('Der Deckel passt auf einen Hals nach %s (%s): %s mm über das Gewinde, %s mm Steigung; er reicht %s mm hinunter. '
                       'Ein Körper, der oben so breit ist wie der Hals unter dem Gewinde (%s bis %s mm), bekommt das Gewinde auch - '
                       'sonst wird nur der Deckel gemacht. Die Maße sind Näherungen: vor dem Gebrauch an einem echten Hals prüfen.'
                       % (sp[0], hw.THREAD_STD_HINTS[std], hw._de(sp[1]), hw._de(sp[4]), hw._de(sp[9]),
                          hw._de(sp[2] - hw.NECK_SMALLER), hw._de(sp[2] + hw.NECK_LARGER)))
        if typ in ('screw', 'bayonet'):
            t.w_tether = t.check('Halteband', st['tether'], lambda v: self._lid_set('tether', v))
            if st['tether']:
                t.hint('Hält den Deckel am Körper, wenn er offen ist, wie bei einer Getränkeflasche: zwei offene Ringe, verbunden '
                       'durch einen Steg, flach neben dem Deckel gedruckt, am besten aus PETG oder TPU. Der Körper bekommt dafür '
                       'einen Wulst unter dem Deckel, der Deckel einen Kragen.')
            t.w_flip = t.check('Klappverschluss', st['flip'], lambda v: self._lid_set('flip', v))
            if st['flip']:
                t.slider('Öffnung', 4.0, 40.0, st['flip_d'], put('flip_d'), step=0.5, nd=1)
                t.hint('Eine runde Öffnung in der Platte des Deckels, darin eine Klappe, bündig mit der Oberseite. Ein dünner Steg '
                       'hinten an der Klappe ist ihr Scharnier: der Deckel bleibt drauf, und die Klappe geht nie verloren.')
        if screw or typ in ('bayonet', 'slide'):
            pass
        else:
            hst = st['hinge_style'] if (st['hinge'] and typ in ('plug', 'flat')) else None
            pivot = hst == 'pivot'
            if hst is None or hst == 'outside':
                t.w_mag = t.check('Magnete in den Ecken', st['magnets'], lambda v: self._lid_set('magnets', v))
            if st['magnets'] and (hst is None or hst == 'outside'):
                act = {'%gx%g' % (d, h) for d, h in hw.MAGNET_SIZES if abs(d - st['magnet_d']) < 1e-6 and abs(h - st['magnet_h']) < 1e-6}
                t.chips([('%gx%g' % (d, h), '%g × %g' % (d, h)) for d, h in hw.MAGNET_SIZES], 3, act, self._lid_magnet)
                t.slider('Magnetdurchmesser', 2.0, 25.0, st['magnet_d'], put('magnet_d'), step=0.5, nd=1)
                t.slider('Magnethöhe', 0.5, 10.0, st['magnet_h'], put('magnet_h'), step=0.5, nd=1)
                t.slider('Spiel um den Magneten', 0.0, 0.5, st['magnet_gap'], put('magnet_gap'), step=0.01)
                t.hint('Taschen in den Ecken von Körper und Deckel, dazu ein Pfeiler in jeder Ecke des Hohlraums. '
                       '0.1 mm Spiel zum Einpressen, mehr zum Einkleben.')
            if typ != 'flat' and not pivot:
                t.w_bumps = t.check('Rastnoppen', st['bumps'], lambda v: self._lid_set('bumps', v))
                if st['bumps']:
                    t.slider('Noppenhöhe', 0.2, 0.8, st['bump_h'], put('bump_h'), step=0.05)
                    t.hint('Noppen an Lippe oder Rand und Mulden dafür im Körper, damit der Deckel einrastet.')
            if typ in ('plug', 'flat'):
                t.w_hinge = t.check('Scharnier', st['hinge'], lambda v: self._lid_set('hinge', v))
                if st['hinge']:
                    t.head('Scharnier-Art')
                    t.w_hstyle = t.chips(list(hw.HINGE_STYLES), 3, {st['hinge_style']}, lambda k: self._lid_set('hinge_style', k),
                                         hw.HINGE_STYLE_HINTS)
                    t.hint(hw.HINGE_STYLE_HINTS[st['hinge_style']])
                    t.head('Scharnierseite')
                    t.w_hside = t.chips(list(hw.HINGE_SIDES), 4, {st['hinge_side']}, lambda k: self._lid_set('hinge_side', k))
                    t.slider('Stiftdurchmesser', 1.0, 8.0, st['hinge_pin'], put('hinge_pin'), step=0.05)
                    t.hint('Knöchel abwechselnd an Körper und Deckel, durch alle ein Loch für den Stift. '
                           '1.75 mm passt für ein Stück Filament.' if st['hinge_style'] != 'pivot' else
                           'Je ein Stift von außen durch die Seitenwände in die Enden des Deckels. 1.75 mm passt für ein Stück Filament.')
                if not pivot:
                    t.w_latch = t.slider('Verschlüsse', 0, 4, st['latches'], lambda v: self._lid_latches(v), step=1, unit='', nd=0)
                if st['latches'] and not pivot:
                    t.hint('Ein Clip schnappt über einen Stift unter dem Rand und einen an der Deckelkante (vorn oder gegenüber dem '
                           'Scharnier). Die Clips liegen neben dem Deckel und werden auf der Seite gedruckt.')
                    if not st['hinge']:
                        t.w_lback = t.check('Auch hinten Verschlüsse', st['latch_back'], lambda v: self._lid_set('latch_back', v, rebuild=False))
            cl = hw.lid_clean(st)
            if pivot or cl['latches']:
                t.hint('Ein Deckel mit Drehzapfen liegt in der Öffnung: Rastnoppen, Verschlüsse und Griff gibt es dafür nicht.' if pivot
                       else 'Die Verschlüsse sitzen dort, wo der Griff wäre - mit Verschlüssen gibt es keinen Griff.')
            else:
                t.head('Griff')
                t.w_handle = t.chips([('none', 'Keiner'), ('tab', 'Grifflasche')] + ([] if typ in ('cap', 'both') else [('notch', 'Griffmulde')]),
                                     2, {cl['handle']}, lambda k: self._lid_set('handle', k))
            if pivot or cl['latches']:
                pass
            elif cl['handle'] == 'tab':
                t.hint('Eine Lasche so dick wie die Platte, 6 mm über ihre Kante hinaus, zum Aufziehen des Deckels.')
            elif cl['handle'] == 'notch':
                t.hint('Eine Mulde in der Wand des Körpers knapp unter der Deckelkante, damit ein Finger den Deckel anheben '
                       'kann; 0.8 mm der Wand bleiben immer stehen.')
        t.error('')
        t.fit()
        t.preview_request()

    def _lid_gap(self, v):
        self._lid_state['gap'] = v
        t = self._lid_win
        if t is not None:
            t.preview_request()
        if t is not None and getattr(t, 'w_fit', None):
            for k, b in t.w_fit.items():
                b.set_active(abs(float(k) - v) < 1e-6)

    def _lid_latches(self, v):
        was = self._lid_state['latches']
        self._lid_state['latches'] = int(round(v))
        if self._lid_win is not None:
            self._lid_win.preview_request()
        if bool(was) != bool(self._lid_state['latches']):
            self._lid_set('latches', int(round(v)))             # Hinweis ein-/ausblenden

    def _lid_magnet(self, key):
        d, h = key.split('x')
        self._lid_state['magnet_d'], self._lid_state['magnet_h'] = float(d), float(h)
        self._lid_set('magnets', True)

    def _lid_apply(self):
        """Deckel fuer den gewaehlten Koerper machen (self._lid_state); ein Rueckgaengig-Schritt. -> Deckel-Objekt oder None"""
        import time
        o = self._hw_target('Deckel')
        st, t = self._lid_state, self._lid_win
        if o is None:
            if t is not None:
                t.error('Wähle zuerst den Körper, für den der Deckel sein soll.')
            return None
        self.configure(cursor='watch')
        self.hint('Deckel entsteht…')
        self.update_idletasks()
        t0 = time.time()
        try:
            res = self.lid_do(o, st)
            err = None
        except hw.HollowError as ex:
            res, err = None, str(ex)
        except Exception as ex:   # noqa
            res, err = None, 'Der Deckel ließ sich nicht machen (%s).' % (repr(ex)[:120])
        finally:
            self.configure(cursor='')
        if res is None:
            self.hint('Deckel: ' + err)
            if t is not None:
                t.error(err)
            return None
        lid, body = res['lid'], res['body']
        self.sel = [lid]
        self._lid_close()
        self._selection_changed()
        self.request_redraw()
        msg = i18n.T('Deckel „%s“ liegt neben dem Körper, umgedreht mit der Platte nach unten') % i18n.T(hw.LID_TYPE_NAMES[st['type']])
        if body is not o:
            msg += i18n.T('; der Körper wurde angepasst (Gewinde, Mulden oder Taschen)')
        if res['notes']:
            msg += ' - ' + ' '.join(i18n.T(n) for n in res['notes'])
        self.hint(msg + ' (%.1f s)' % (time.time() - t0))
        return lid
