# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Vase: Bild wählen und bearbeiten (Fenster "Bild bearbeiten" mit Abwicklung der Wand als Vorschau).

Die Vase selbst laeuft ueber das Fenster der Generatoren (hc.mechmode, Einstellungen in hc.mechgen.FIELDS['vase']). Hier sitzt, was
nur das Bild braucht: Datei waehlen, und ein zweites Fenster mit den Bearbeitungen (hc.mechgen.EXTRA['vase']) und einer Vorschau
der abgewickelten Wand - so sieht man, wie das Bild rundum laeuft und ob es an der Naht schliesst."""
import os
import tkinter as tk

from . import aero, i18n
from . import mechgen as mg
from . import vasecalc as vc
from .hollowmode import PV_BG, PV_H, PV_W, _ToolWin

IMG_TYPES = '*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff'


def _glass_card(w, h, on, hot, back):
    """Design Frutiger Aero (0.140.0): Grund einer Zelle der Musterauswahl (PIL RGB) - Glaskarte wie die Kacheln (gerundet, Glanz
    oben, weicher Schatten; unter der Maus blauer Rand), gewaehlt als gelbes Gel mit demselben Schatten."""
    from PIL import Image, ImageFilter

    from . import aero
    if not on:
        return aero.tile_img(w, h, int(h * 0.62), hot, back)
    r = min(9.0, h / 4.0)
    out = Image.new('RGB', (w, h), tuple(back))
    sh = Image.new('L', (w, h), 0)
    sh.paste(aero.rmask(w - 2, h - 3, r), (1, 2))
    sh = sh.filter(ImageFilter.GaussianBlur(1.6)).point(lambda v: int(v * 0.42))
    out.paste(aero.hx('#6f9dc4'), (0, 0, w, h), sh)
    out.paste(aero.button_img(w - 2, h - 3, 'honey_hot' if hot else 'honey', back, r=r), (1, 0), aero.rmask(w - 2, h - 3, r))
    return out


def unrolled(d, w, h, seam_mid=False):
    """Die Verzierung der abgewickelten Wand als Feld (h, w): Zeile 0 = oben; Spalten = einmal rundum, in der Mitte liegt vorn
    (bei einem Bild dessen Mitte). seam_mid: stattdessen liegt die Rueckseite in der Mitte - dort stossen Ende und Anfang aneinander.
    -> (D in mm, mittlerer Umfang in mm)"""
    import numpy as np
    H = float(d['height'])
    mid = vc.FRONT + (np.radians(float(d['im_turn'])) if d.get('deco') == 'image' else 0.0) + (np.pi if seam_mid else 0.0)
    th = mid + ((np.arange(w) + 0.5) / w - 0.5) * 2.0 * np.pi
    z = np.linspace(H, 0.0, h)
    TH, Z = np.meshgrid(th, z)
    R0, dR0 = vc.base_radius(d, TH, Z)
    # "Druckbar halten" rechnet von unten nach oben: dafuer das Raster umdrehen und zurueck
    D, _n = vc.decor(d, TH[::-1], Z[::-1], R0[::-1], dR0[::-1])
    return D[::-1], float(2.0 * np.pi * np.mean(R0))


def unrolled_image(d, seam_mid=False, lit=False, box=(PV_W, PV_H)):
    """Bild der abgewickelten Wand, massstaeblich in den Kasten eingepasst (hell = hoch; lit: als beleuchtetes Relief)"""
    import numpy as np
    from PIL import Image
    H = float(d['height'])
    probe, circ = unrolled(d, 8, 8, seam_mid)
    k = min(box[0] / circ, box[1] / H)
    w, h = max(40, int(circ * k)), max(30, int(H * k))
    D, _c = unrolled(d, w, h, seam_mid)
    lo, hi = float(D.min()), float(D.max())
    span = max(hi - lo, 1e-6)
    if lit:
        gy, gx = np.gradient(D * (w / circ) * 2.2)
        nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
        shade = np.clip(0.30 + 0.80 * np.clip((0.55 * gx + 0.6 * gy + 0.58) * nz, 0.0, 1.0) + 0.08 * (D - lo) / span, 0.0, 1.0)
        rgb = np.stack([shade * 232, shade * 224, shade * 210], -1)
    else:
        g = (D - lo) / span if hi - lo > 1e-6 else np.zeros_like(D) + 0.5
        rgb = np.stack([g * 255.0] * 3, -1)
    img = Image.new('RGB', box, PV_BG)
    img.paste(Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB'), ((box[0] - w) // 2, (box[1] - h) // 2))
    return img, (lo, hi, circ)


class VaseMixin:
    def _vase_init(self):
        self._vimg_win = None
        self._vimg_job = None
        self._vimg_view = dict(seam=False, lit=False)
        self._vpat_pop = None                  # offene Musterauswahl
        self._vpat_imgs = {}                   # Vorschaubilder der Muster (Schluessel, Breite) -> PhotoImage

    # ------------------------------------------------------------ Muster waehlen (Liste mit Vorschaubildern, in Ordnern)
    def _vpat_img(self, key, w=66, h=44):
        im = self._vpat_imgs.get((key, w))
        if im is None:
            from PIL import ImageTk
            im = self._vpat_imgs[(key, w)] = ImageTk.PhotoImage(vc.pattern_preview(key, w, h))
        return im

    def vase_pattern_row(self, t, f, d, setter):
        """Zeile im Fenster der Vase: Vorschaubild und Name des gewaehlten Musters; ein Klick oeffnet die Auswahl."""
        from . import ui
        key = d['pattern']
        fr = tk.Frame(t.body, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE, cursor='hand2')
        fr.pack(fill='x', padx=14, pady=(2, 4))
        kw = dict(bg=ui.PANEL2, cursor='hand2')
        try:
            il = tk.Label(fr, image=self._vpat_img(key, 88, 58), **kw)
        except Exception:   # noqa
            il = tk.Label(fr, text='', width=12, **kw)
        il.pack(side='left', padx=4, pady=4)
        tx = tk.Frame(fr, **kw)
        tx.pack(side='left', fill='x', expand=True, padx=(6, 4))
        nl = tk.Label(tx, text=vc.pattern_name(key), fg=ui.FG, font=ui.FONT_B, anchor='w', **kw)
        nl.pack(fill='x')
        ol = tk.Label(tx, text=vc.pattern_folder(key), fg=ui.MUTED, font=('Segoe UI', 8), anchor='w', **kw)
        ol.pack(fill='x')
        al = tk.Label(tx, text=i18n.T('Anderes Muster wählen') + '  \u25be', fg=ui.ACCTXT, font=('Segoe UI', 9, 'bold'), anchor='w', **kw)
        al.pack(fill='x')
        fr.key, fr.pick = key, (lambda: self.vase_pattern_pick(fr, setter))
        for x in (fr, il, tx, nl, ol, al):
            x.bind('<Button-1>', lambda e: fr.pick())
        return fr

    def _vpat_close(self):
        w, self._vpat_pop = self._vpat_pop, None
        if w is not None:
            try:
                w.destroy()
            except tk.TclError:
                pass

    def vase_pattern_pick(self, anchor, setter, folder=None):
        """Auswahl der Muster: zuerst die Ordner (Grundmuster, Griechisch, Aegyptisch ...), darin die Muster mit Vorschaubild.
        Das Suchfeld durchsucht alle Ordner."""
        from . import ui
        self._vpat_close()
        cur = self._mech_def.get('pattern')
        w = tk.Toplevel(self)
        self._vpat_pop = w
        w.overrideredirect(True)
        w.configure(bg=ui.LINE)
        box = tk.Frame(w, bg=ui.PANEL, padx=6, pady=6)
        box.pack(padx=1, pady=1)
        qv = tk.StringVar()
        q = tk.Entry(box, textvariable=qv, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat', font=ui.FONT, highlightthickness=1,
                     highlightbackground=ui.LINE, highlightcolor=ui.HONEY)
        q.grid(row=0, column=0, sticky='ew', pady=(0, 6))
        head = tk.Frame(box, bg=ui.PANEL)
        head.grid(row=1, column=0, sticky='ew')
        grid = tk.Frame(box, bg=ui.PANEL)
        grid.grid(row=2, column=0, sticky='w')
        state = dict(folder=folder if folder is not None else next((fk for fk, _n, ks in vc.PATTERN_FOLDERS if cur in ks), None), shown=[])

        def choose(key):
            self._vpat_close()
            setter('pattern', key, True)

        glass = []                                               # Aero: Zellen, die nach dem Auslegen eine Glaskarte bekommen

        def cell(r, c, img, title, sub, on, cmd):
            f = tk.Frame(grid, bg=ui.SEL if on else ui.PANEL2, highlightthickness=1, highlightbackground=ui.HONEY if on else ui.LINE, cursor='hand2')
            f.grid(row=r, column=c, sticky='ew', padx=2, pady=2)
            kw = dict(bg=f.cget('bg'), cursor='hand2')
            il = tk.Label(f, image=img, **kw)
            il.pack(side='left', padx=3, pady=3)
            tx = tk.Frame(f, **kw)
            tx.pack(side='left', padx=(4, 6))
            tl = tk.Label(tx, text=title, fg=ui.FG, font=ui.FONT_B if on else ui.FONT, anchor='w', width=21, **kw)
            tl.pack(fill='x')
            parts = [f, il, tx, tl]
            sl = None
            if sub:
                sl = tk.Label(tx, text=sub, fg=ui.MUTED, font=('Segoe UI', 8), anchor='w', **kw)
                sl.pack(fill='x')
                parts.append(sl)
            for x in parts:
                x.bind('<Button-1>', lambda e: cmd())
            if aero.ACTIVE:
                glass.append((f, il, tl, sl, img, on, cmd))

        def open_folder(fk):
            state['folder'] = fk
            if qv.get():
                qv.set('')                                       # (loest fill aus)
            else:
                fill()

        def fill(*_a):
            for fr in (head, grid):
                for ch in fr.winfo_children():
                    ch.destroy()
            del glass[:]
            text = qv.get().strip().lower()
            state['shown'] = []
            if text:                                             # Suche: in allen Ordnern, nach Name und Ordner
                tk.Label(head, text=i18n.T('Treffer in allen Ordnern'), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT_B, anchor='w').pack(side='left', pady=(0, 4))
                hits = [(k, nm) for _fk, nm, ks in vc.PATTERN_FOLDERS for k in ks
                        if text in i18n.T(vc.pattern_name(k)).lower() or text in vc.pattern_name(k).lower() or text in i18n.T(nm).lower() or text in nm.lower()]
                for i, (k, nm) in enumerate(hits):
                    cell(i // 2, i % 2, self._vpat_img(k), vc.pattern_name(k), nm, k == cur, lambda k=k: choose(k))
                state['shown'] = [k for k, _n in hits]
                if not hits:
                    tk.Label(grid, text=i18n.T('kein Muster gefunden'), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).grid(row=0, column=0, padx=8, pady=8)
            elif state['folder'] is None:                        # Ordner
                tk.Label(head, text=i18n.T('Ordner'), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT_B, anchor='w').pack(side='left', pady=(0, 4))
                for i, (fk, nm, ks) in enumerate(vc.PATTERN_FOLDERS):
                    cell(i // 2, i % 2, self._vpat_img(ks[0]), nm, i18n.T('%d Muster') % len(ks), cur in ks, lambda fk=fk: open_folder(fk))
                state['shown'] = [fk for fk, _n, _k in vc.PATTERN_FOLDERS]
            else:                                                # Muster eines Ordners
                fk, nm, ks = next(x for x in vc.PATTERN_FOLDERS if x[0] == state['folder'])
                b = ui.Btn(head, '\u25c2  ' + i18n.T('Alle Ordner'), lambda: open_folder(None), 'Zurück zur Liste der Ordner', self, bg=ui.PANEL2, pady=3,
                           font=('Segoe UI', 9, 'bold'), highlightthickness=1, highlightbackground=ui.LINE)
                b.pack(side='left', pady=(0, 4))
                tk.Label(head, text=nm, bg=ui.PANEL, fg=ui.FG, font=ui.FONT_B, anchor='w').pack(side='left', padx=10, pady=(0, 4))
                for i, k in enumerate(ks):
                    cell(i // 2, i % 2, self._vpat_img(k), vc.pattern_name(k), '', k == cur, lambda k=k: choose(k))
                state['shown'] = list(ks)
            w.update_idletasks()
            for g in glass:                                      # Aero: Lage und Groesse der Zellen stehen jetzt fest
                self._vpat_glass(*g)
            place()

        def place():
            try:
                bx, by = anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height() + 2
            except tk.TclError:
                return
            hh, ww = w.winfo_reqheight(), w.winfo_reqwidth()
            by = max(4, min(by, self.winfo_screenheight() - hh - 50))
            bx = max(4, min(bx, self.winfo_screenwidth() - ww - 8))
            w.geometry('+%d+%d' % (bx, by))
        qv.trace_add('write', fill)
        fill()
        from .hollowmode import theme_follow
        theme_follow(self, box, fill)                            # Designwechsel bei offener Auswahl: Zellen neu (flach bzw. Glas)
        w.bind('<Escape>', lambda e: self._vpat_close())
        w.bind('<FocusOut>', lambda e: self.after(150, lambda: (self._vpat_pop is w and self.focus_get() is None) and self._vpat_close()))
        q.focus_set()
        w.pick_choose, w.pick_folder, w.pick_state, w.pick_query = choose, open_folder, state, qv      # (fuer Tests)
        return w

    def _vpat_glass(self, f, il, tl, sl, img, on, cmd):
        """Aero: Zelle der Musterauswahl als Glaskarte (gewaehlt: gelbes Gel). Eine Zeichenflaeche ueber der flachen Zelle (gleiche
        Groesse), Vorschaubild und Texte an der Stelle der Labels darunter - gerechnet aus den angefragten Groessen so, wie pack sie
        legt (Rand 1, Bild padx/pady 3, Text padx (4, 6), beides senkrecht mittig): beim Bau sind die Kinder der Zelle noch nicht
        ausgelegt. Klick wie bisher, unter der Maus heller."""
        from . import aero, ui
        from .hollowmode import AERO_MUTED
        try:
            W, H = f.winfo_width(), f.winfo_height()
            if W < 8 or H < 8:
                W, H = f.winfo_reqwidth(), f.winfo_reqheight()
            if W < 8 or H < 8 or not (aero.HAVE_PIL and aero.ImageTk is not None):
                return
            back = aero.hx(ui.PANEL)
            cv = tk.Canvas(f, width=W, height=H, bg=ui.PANEL, highlightthickness=0, bd=0, cursor='hand2')
            st = {'hot': False}

            def draw(_e=None):
                try:
                    w_, h_ = cv.winfo_width(), cv.winfo_height()
                    if w_ < 8 or h_ < 8:
                        w_, h_ = W, H
                    hot = st['hot']
                    ph = aero.photo(cv, ('vpat_card', w_, h_, on, hot, back), lambda: _glass_card(w_, h_, on, hot, back))
                    cv._card_ph = ph
                    cv.itemconfigure('card', image=ph)
                except tk.TclError:
                    pass

            def hot(on_):
                st['hot'] = on_
                draw()
            cv.create_image(0, 0, anchor='nw', tags='card')
            H = f.winfo_reqheight()
            iw, ih = il.winfo_reqwidth(), il.winfo_reqheight()
            cv.create_image(4 + iw // 2, 4 + (H - 8 - ih) // 2 + ih // 2, image=img)
            hs = [lab.winfo_reqheight() if lab is not None else 0 for lab in (tl, sl)]
            x, y = 1 + iw + 6 + 4, 1 + (H - 2 - sum(hs)) // 2
            for lab, col, h in ((tl, ui.FG, hs[0]), (sl, AERO_MUTED, hs[1])):
                if lab is None:
                    continue
                off = sum(int(float(str(lab.cget(k)))) for k in ('borderwidth', 'highlightthickness', 'padx'))
                cv.create_text(x + off, y + h // 2, text=lab.cget('text'), anchor='w', font=lab.cget('font'), fill=col)
                y += h
            draw()
            cv.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')
            cv.bind('<Configure>', draw)
            cv.bind('<Button-1>', lambda e: cmd())
            cv.bind('<Enter>', lambda e: hot(True))
            cv.bind('<Leave>', lambda e: hot(False))
        except tk.TclError:
            pass

    # ------------------------------------------------------------ Bild waehlen
    def vase_img_pick(self):
        """Knopf "Bild wählen ...": Datei lesen, in Graustufen in die Einstellungen legen, Bearbeitung oeffnen"""
        t = self._mech_win
        if t is None:
            return
        p = self._img_ask(t.win, self._mech_def['style'])
        if not p or not self._img_take(t, p):
            return
        self._mech_touch(True)
        if self._mech_def['style'] == 'vase':
            self.vase_img_edit()
        elif self._vimg_win is not None:                         # Relief: das offene Fenster zeigt gleich das neue Bild
            self._vimg_win.name.configure(text=self._mech_def['img_name'])
            self._vimg_build()
            self._vimg_draw()

    def _img_ask(self, parent, style):
        from tkinter import filedialog
        return filedialog.askopenfilename(parent=parent, title=i18n.T('Bild für die Vase wählen' if style == 'vase' else 'Bild für das Relief wählen'),
                                          initialdir=self._work_dir() if hasattr(self, '_work_dir') else None,
                                          filetypes=[(i18n.T('Bilder'), IMG_TYPES), (i18n.T('Alle Dateien'), '*.*')])

    def _img_take(self, t, p):
        """Bilddatei in die Einstellungen des offenen Generators legen (Vase oder Relief aus Bild) -> geklappt?"""
        try:
            self._mech_def = mg.with_image(self._mech_def, p)
        except mg.MechError as ex:
            t.error(i18n.T(str(ex)))
            return False
        return True

    def relief_fit(self):
        """Knopf "Details an die Breite anpassen" (Relief aus Bild)"""
        from . import reliefcalc
        if self._mech_win is None:
            return
        self._mech_def = mg.norm(dict(self._mech_def, **reliefcalc.size_fit(self._mech_def)))
        self._mech_touch(True)

    def relief_trim(self):
        """Knopf "Leeren Rand abschneiden" (Relief aus Bild): Zuschnitt auf das Motiv mit etwas Rand"""
        from . import reliefcalc
        t = self._mech_win
        if t is None:
            return
        try:
            c = reliefcalc.trim(self._mech_def)
        except mg.MechError as ex:
            return t.error(i18n.T(str(ex)))
        if c is None:
            return t.error(i18n.T('Rund um das Motiv ist kein leerer Rand.'))
        self._mech_def = mg.norm(dict(self._mech_def, **c))
        self._mech_touch(True)
        for k, v in c.items():
            self._vimg_follow(k, v)

    # ------------------------------------------------------------ Fenster "Bild bearbeiten"
    def vase_img_edit(self):
        if self._mech_win is None or 'img' not in self._mech_def:
            return
        vase = self._mech_def['style'] == 'vase'
        fremd = mg.EXTERN.get(self._mech_def['style'])
        if not self._mech_def.get('img') and not fremd:
            return self.vase_img_pick()
        if self._vimg_win is not None:
            self._vimg_win.win.lift()
            return
        self._vimg_orig = {k: self._mech_def[k] for k in self._vimg_keys()}
        t = self._vimg_win = _ToolWin(self, 'Bild bearbeiten', 'Hell wird hoch, dunkel bleibt tief - die Vorschau zeigt die abgewickelte Wand' if vase else
                                      'Zuschneiden, drehen, heller oder dunkler - die Vorschau zeigt das Bild',
                                      'Fertig', lambda: self._vimg_close(True), lambda: self._vimg_close(False))
        t.name.configure(text=self._mech_def.get('img_name') or ('Beispielbild' if fremd else 'Bild'))
        t.help.configure(text='Wirkt auf das Leuchtbild: Helles lässt später Licht durch, Dunkles bleibt dunkel.' if fremd else 'Die KI bekommt immer den Ausschnitt, der hier zu sehen ist. Helligkeit und Kontrast ändern nur die Details und das flache Relief.'
                         if not vase else
                         'Die Vorschau zeigt die Wand einmal rundum, flach ausgebreitet, die Bildmitte in der Mitte. Der linke und der rechte '
                              'Rand stoßen auf der Vase hinten aneinander - „Naht zeigen“ legt diese Stelle in die Mitte.')
        t.pv_frame.pack(fill='x', pady=(10, 0))
        t.pv_label.configure(cursor='arrow')
        t.pv_label.pack()
        t.pv_bar.pack(fill='x', pady=(4, 0))
        self._vimg_btn = {}
        for i, (key, text, tip) in enumerate((('lit', 'Als Relief', 'Vorschau als beleuchtetes Relief statt als Helligkeit'),
                                              ('seam', 'Naht zeigen', 'Die Stelle, an der Ende und Anfang aneinanderstoßen, in die Mitte legen'))
                                             if vase else ()):
            b = self.ui_btn(t.pv_bar, text, (lambda k=key: self._vimg_toggle(k)), tip)
            b.grid(row=0, column=i, sticky='ew', padx=2)
            b.set_active(self._vimg_view[key])
            t.pv_bar.grid_columnconfigure(i, weight=1, uniform='pv')
            self._vimg_btn[key] = b
        t.pv_info.pack(fill='x', pady=(2, 0))
        t.on_rebuild, t.on_size = self._vimg_build, self._vimg_draw
        self._vimg_build()
        self._vimg_draw()

    def ui_btn(self, parent, text, cmd, tip):
        from . import ui
        return ui.Btn(parent, text, cmd, tip, self, bg=ui.PANEL2, pady=3, font=('Segoe UI', 9), highlightthickness=1, highlightbackground=ui.LINE)

    def _vimg_fields(self):
        return mg.EXTRA.get(self._mech_def.get('style'), [])

    def _vimg_keys(self):
        return sorted({f['k'] for f in self._vimg_fields() if f.get('k')})

    def _vimg_toggle(self, key):
        self._vimg_view[key] = not self._vimg_view[key]
        self._vimg_btn[key].set_active(self._vimg_view[key])
        self._vimg_draw()

    def _vimg_close(self, keep=True):
        t = self._vimg_win
        if t is None:
            return
        if self._vimg_job is not None:
            try:
                self.after_cancel(self._vimg_job)
            except Exception:   # noqa
                pass
            self._vimg_job = None
        self._vimg_win = None
        t.win.destroy()
        if not keep and self._mech_win is not None and any(self._mech_def.get(k) != v for k, v in self._vimg_orig.items()):
            self._mech_def = mg.norm(dict(self._mech_def, **self._vimg_orig))       # Abbrechen: Bearbeitung wie beim Oeffnen
            self._mech_touch(True)                               # (Tiefe, Erhaben/Vertieft, Umkehren stehen auch im Hauptfenster)

    def _vimg_visible(self, d):
        return tuple(bool(f['when'](d)) if f.get('when') else True for f in self._vimg_fields())

    @staticmethod
    def _win_show(t, key, value):
        """Ein Feld eines Werkzeug-Fensters auf einen Wert stellen, ohne dass es eine Aenderung meldet"""
        wd = getattr(t, 'w', {}).get(key)
        try:
            if isinstance(wd, dict):                             # Knoepfe
                for k, b in wd.items():
                    b.set_active(k == value)
            elif isinstance(wd, tk.Variable):                    # Haken
                wd.set(value)
            elif callable(wd):                                   # Regler
                wd(value)
        except Exception:   # noqa
            pass

    def _vimg_follow(self, key, value):
        """Im Hauptfenster wurde etwas geaendert: das Fenster "Bild bearbeiten" zeigt denselben Wert und zeichnet seine Vorschau neu"""
        t = self._vimg_win
        if t is None:
            return
        self._win_show(t, key, value)
        if self._vimg_job is not None:
            try:
                self.after_cancel(self._vimg_job)
            except Exception:   # noqa
                pass
        self._vimg_job = self.after(160, self._vimg_draw)

    def _vimg_set(self, key, value, rebuild=False):
        if self._mech_win is None:
            return self._vimg_close(True)
        d, _again = mg.on_change(self._mech_def, key, value)
        self._mech_def = d
        self._mech_touch(False)
        self._win_show(self._mech_win, key, d.get(key))          # dieselbe Einstellung im Hauptfenster (Tiefe, Erhaben/Vertieft, Umkehren)
        t = self._vimg_win
        if t is not None and (rebuild or self._vimg_visible(d) != self._vimg_sig):
            y = t.canvas.yview()[0]
            self._vimg_build()
            t.canvas.yview_moveto(y)
        if self._vimg_job is not None:
            try:
                self.after_cancel(self._vimg_job)
            except Exception:   # noqa
                pass
        self._vimg_job = self.after(120, self._vimg_draw)

    def _vimg_build(self):
        t, d = self._vimg_win, self._mech_def
        if t is None:
            return
        t.clear()
        t.w = {}
        t.wide('Anderes Bild wählen …', False, self._vimg_other, 'Eine andere Bilddatei laden; die Bearbeitung bleibt')
        self._vimg_sig = self._mech_put(t, self._vimg_fields(), d, self._vimg_set)
        t.error('')
        t.fit()

    def _vimg_other(self):
        t = self._vimg_win
        p = self._img_ask(t.win, self._mech_def['style'])
        if not p or not self._img_take(t, p):
            return
        t.name.configure(text=self._mech_def['img_name'])
        self._mech_touch(True)
        self._vimg_draw()

    def _vimg_draw(self):
        """Vorschau der abgewickelten Wand neu zeichnen"""
        from PIL import ImageTk
        self._vimg_job = None
        t = self._vimg_win
        if t is None:
            return
        if self._mech_win is None:
            return self._vimg_close(True)
        d = self._mech_def
        if d['style'] != 'vase':
            return self._vimg_flat(t, d)
        try:
            img, (lo, hi, circ) = unrolled_image(d, self._vimg_view['seam'], self._vimg_view['lit'], box=(t.pv_w, t.pv_h))
        except Exception as ex:   # noqa
            t.error(i18n.T('Vorschau nicht möglich (%s).') % repr(ex)[:100])
            return
        t.error('')
        self._vimg_pil = img
        self._vimg_tk = ImageTk.PhotoImage(img)
        t.pv_label.configure(image=self._vimg_tk)
        A = vc.image_edit(d)
        txt = i18n.T('Wand rundum %s mm × Höhe %s mm') % (vc._num(circ, 0), vc._num(float(d['height']), 0))
        if A is not None:
            zone = float(d['height']) * (float(d['zone_hi']) - float(d['zone_lo'])) / 100.0
            n, rows, _m = vc.image_cells(d, A, circ, zone)
            txt += chr(10) + i18n.T('Bild %d × %d Punkte; rundum %d-mal, %d Reihe(n): je Feld %s × %s mm') % (
                A.shape[1], A.shape[0], n, rows, vc._num(circ / n, 0), vc._num(zone / rows, 0))
            if d['im_mode'] == 'mirror' and int(d['im_n']) % 2:
                txt += chr(10) + i18n.T('Spiegeln braucht rundum eine gerade Zahl - es sind %d Felder.') % n
        txt += chr(10) + i18n.T('Relief von %s bis %s mm') % (vc._num(lo, 2), vc._num(hi, 2))
        t.pv_info.configure(text=txt)

    def _vimg_flat(self, t, d):
        """Vorschau fuer "Relief aus Bild": das bearbeitete Bild selbst"""
        import numpy as np
        from PIL import Image, ImageTk
        from . import reliefcalc
        fremd = (mg.EXTERN.get(d['style']) or {}).get('picture')
        if fremd is not None:                                    # Bild aus dem Add-on, auch in Farbe
            try:
                q = fremd(d)
            except Exception as ex:   # noqa
                return t.error(i18n.T('Vorschau nicht möglich (%s).') % repr(ex)[:100])
            t.error('')
            k = min((t.pv_w - 8) / q.size[0], (t.pv_h - 8) / q.size[1])
            klein = q.resize((max(1, int(q.size[0] * k)), max(1, int(q.size[1] * k))), Image.LANCZOS)
            img = Image.new('RGB', (t.pv_w, t.pv_h), PV_BG)
            img.paste(klein, ((t.pv_w - klein.size[0]) // 2, (t.pv_h - klein.size[1]) // 2))
            self._vimg_pil, self._vimg_tk = img, ImageTk.PhotoImage(img)
            t.pv_label.configure(image=self._vimg_tk)
            t.pv_info.configure(text=i18n.T('Ausschnitt %d × %d Punkte') % q.size)
            return
        try:
            A, al = reliefcalc.picture(d)
            G = vc.image_tone(A, d, None if al is None or not (al > 0.5).any() else al > 0.5)
        except Exception as ex:   # noqa
            t.error(i18n.T('Vorschau nicht möglich (%s).') % repr(ex)[:100])
            return
        t.error('')
        img = Image.new('RGB', (t.pv_w, t.pv_h), PV_BG)
        k = min((t.pv_w - 8) / G.shape[1], (t.pv_h - 8) / G.shape[0])
        size = (max(1, int(G.shape[1] * k)), max(1, int(G.shape[0] * k)))
        q = Image.fromarray(np.uint8(np.clip(G, 0.0, 1.0) * 255.0 + 0.5)).resize(size, Image.LANCZOS).convert('RGB')
        img.paste(q, ((t.pv_w - size[0]) // 2, (t.pv_h - size[1]) // 2),
                  None if al is None else Image.fromarray(np.uint8(al * 255.0)).resize(size, Image.LANCZOS))
        self._vimg_pil = img
        self._vimg_tk = ImageTk.PhotoImage(img)
        t.pv_label.configure(image=self._vimg_tk)
        w = float(d['width'])
        t.pv_info.configure(text=i18n.T('Ausschnitt %d × %d Punkte, wird %s × %s mm groß') % (
            G.shape[1], G.shape[0], vc._num(w, 1), vc._num(w * G.shape[0] / G.shape[1], 1)))
