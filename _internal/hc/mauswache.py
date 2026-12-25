# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Mauswache: Anklicken bleibt Anklicken, auch wenn das Programm in diesem Moment kurz haengt (0.181.0).

Nach einem Haenger fragt Tk unter Windows die Mausstelle selbst ab (alle 250 ms) und meldet sie als Bewegung MIT gedrueckter Taste,
obwohl das Loslassen schon in der Warteschlange liegt: das gerade angeklickte Objekt sprang dann zur neuen Mausstelle (nachgestellt mit
0,35 s Haenger). Darum: Ist in Wirklichkeit keine Maustaste mehr unten, wird eine Bewegung zurueckgestellt; beim Loslassen zaehlt die
Stelle, an der wirklich losgelassen wurde. Ein schnelles Ziehen geht dabei nicht verloren - es endet genau an der Loslass-Stelle.

Nur echte Mausklicks werden so geprueft (Tests und Fernsteuerung erzeugen Ereignisse ohne Taste). Kommen viele Bewegungen an, obwohl
angeblich keine Taste unten ist (Stift, Fernwartung), gilt die Meldung von Windows fuer diesen Zug nicht.

Klick-Schutz (Nutzer: auch ein unbemerkter Millimeter ist zu viel, "denn dann passen bauteile evtl. nicht mehr da der benutzer garnichts
davon mitbekommt"): Beim Anklicken wackelt die Hand um ein paar Bildpunkte. Ein Objekt, das mit diesem Klick erst gewaehlt wurde, ruht
darum, bis die Maus deutlich weiter ist (KLICK_PX); ein schon gewaehltes und die Griffe ruhen so waehrend der Dauer eines Klicks
(KLICK_S). Danach folgt alles genau der Maus - auch zurueck auf jeden kleinen Weg, es ist also jede Lage erreichbar. Gemessen wird die
Zeit an der Hand (Zeitstempel der Mausnachrichten), nicht im Programm: ein Haenger macht aus einem Klick kein Ziehen. Beim Loslassen
wird noch einmal geprueft (_mw_rueck): war es doch nur ein Klick, wird die Bewegung samt Rueckgaengig-Schritt zurueckgenommen."""
import math
import os
import time

VIELE, LANG = 4, 0.3        # so viele zurueckgestellte Bewegungen ueber so viele Sekunden: die Taste ist doch unten
KLICK_S = 0.3               # so lange dauert ein Klick hoechstens
KLICK_PX = 9                # so weit wackelt die Hand dabei hoechstens (Bildpunkte, waechst mit der Icon-/Bildschirmgroesse)

try:
    import ctypes
    _U32 = ctypes.windll.user32 if os.name == 'nt' else None
except Exception:   # noqa
    _U32 = None


def taste_gemeldet():
    """Hat dieses Fenster eine echte Maustaste als gedrueckt gemeldet bekommen? (Stand der gerade verarbeiteten Nachricht)"""
    return _U32 is not None and any(_U32.GetKeyState(k) & 0x8000 for k in (1, 2, 4))


def taste_unten():
    """Ist in diesem Augenblick wirklich eine Maustaste unten? (links, rechts, Mitte - vertauschte Tasten sind so egal)"""
    return _U32 is None or any(_U32.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 4))


def zeit_hand():
    """Zeitstempel (ms) der gerade verarbeiteten Mausnachricht: wann es an der Maus geschah, nicht wann das Programm dazu kam"""
    return _U32.GetMessageTime() & 0xffffffff


class MausWacheMixin:
    def _mw_init(self):
        self._mw = dict(unten=False, echt=False, spaet=0, t=0.0, fertig=0.0, hand=None, undo=None, redo=[])

    def _mw_druck(self):
        """Vor der Verarbeitung eines Klicks: die Kamera bleibt stehen, wo man sie gerade sieht (sie glitt nach dem Zoomen noch - der
        Anfasspunkt gehoerte dann zu einer anderen Ansicht als die Bewegung, und das Objekt sprang)."""
        echt = taste_gemeldet()
        self._mw = dict(unten=True, echt=echt, spaet=0, t=0.0, fertig=0.0, hand=zeit_hand() if echt else None,
                        undo=self.undo_stack[-1] if self.undo_stack else None, redo=list(self.redo_stack), dirty=bool(getattr(self, 'dirty', False)))
        if getattr(self, '_sc_goal', None) is not None:
            self._sc_stop()
            self._end_interact_later()

    def _mw_fertig(self, e):
        """Nach der Verarbeitung des Klicks: wurde waehrenddessen (Fortschrittsanzeige) schon losgelassen, ist der Zug zu Ende."""
        self._mw['fertig'] = time.perf_counter()
        if not self._mw['unten'] and self.drag is not None:
            self._release(e)

    def _mw_spaet(self):
        """Bewegung, die erst nach dem wirklichen Loslassen ankommt? -> True: zurueckstellen (_mw_los holt sie noetigenfalls nach)"""
        w = self._mw
        if not w['echt'] or taste_unten():
            w['spaet'] = 0
            return False
        jetzt = time.perf_counter()
        if not w['spaet']:
            w['t'] = jetzt
        w['spaet'] += 1
        if w['spaet'] >= VIELE and jetzt - w['t'] > LANG:
            w['echt'] = False
            return False
        return True

    def _mw_los(self):
        """Losgelassen -> True, wenn vorher Bewegungen zurueckgestellt wurden: dann zaehlt noch die Loslass-Stelle."""
        w = self._mw
        w['unten'] = False
        spaet, w['spaet'] = w['spaet'], 0
        return bool(spaet)

    def _mw_dauer(self):
        """Sekunden seit dem Druecken - an der Hand gemessen; ohne echte Taste (Tests, Fernsteuerung) seit der Verarbeitung des Klicks"""
        w = self._mw
        if w['hand'] is not None:
            return ((zeit_hand() - w['hand']) & 0xffffffff) / 1000.0
        return time.perf_counter() - w['fertig']

    @staticmethod
    def _mw_nah(e, d):
        """Ist die Maus noch so nah an der Klickstelle, wie die Hand beim Klicken wackelt?"""
        from . import ui
        return math.hypot(e.x - d['x'], e.y - d['y']) <= KLICK_PX * ui.OV

    def _mw_ruht(self, e, d):
        """Ist das noch ein Klick und kein Ziehen? Dann bleibt alles, wie es ist. d['neu']: das Objekt wurde mit diesem Klick erst gewaehlt."""
        return self._mw_nah(e, d) and (bool(d.get('neu')) or self._mw_dauer() < KLICK_S)

    def _mw_rueck(self, e, d):
        """Letzte Pruefung beim Loslassen: hat sich etwas bewegt, obwohl es nur ein Klick war (kurz, und losgelassen an der Klickstelle)?
        Dann den Stand davor wiederherstellen, als waere nichts gewesen -> True"""
        w = self._mw
        if not d.get('pushed') or not self._mw_nah(e, d) or self._mw_dauer() >= KLICK_S:
            return False
        if not self.undo_stack or self.undo_stack[-1] is w['undo']:
            return False
        self._restore(self.undo_stack.pop())
        self.redo_stack[:] = w['redo']
        self._set_dirty(w.get('dirty', True))
        self.hint('Nur angeklickt - die ungewollte Bewegung wurde zurückgenommen')
        self.request_redraw()
        return True
