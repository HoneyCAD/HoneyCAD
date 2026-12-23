# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Sanfte Kamera: Drehen, Schieben und Zoomen laufen nicht mehr ruckartig von Mausereignis zu Mausereignis, sondern gleiten
zeitbasiert (exponentielles Nachziehen) auf den Zielwert; nach dem Loslassen des Drehens gleitet die Ansicht kurz aus (Traegheit).
Als Mixin fuer die App. Aus (Ansicht-Menue) = bisheriges direktes Verhalten.

Prinzip: self._sc_goal = Zielzustand der Kamera (yaw, pitch, dist, target). Aenderungen werden auf den Zielzustand angewendet,
ein Timer zieht die echte Kamera nach. Aendert jemand anderes die Kamera (Ansicht-Tasten, Einpassen ...), wird die Animation verworfen."""
import math
import time

from .render import pivot_target

TAU_FAST = 0.010      # nach dem Loslassen: Rest schnell nachziehen (kein spuerbares Nachlaufen)
TAU = 0.055            # Zeitkonstante des Nachziehens in Sekunden (kleiner = direkter)
COAST = 0.14           # Ausgleiten nach dem Loslassen (Sekunden * Geschwindigkeit)
COAST_WINDOW = 0.10    # Zeitfenster (s), ueber das die Wischgeschwindigkeit gemessen wird
COAST_MIN_SPEED = 90.0 # Grad/s: langsamer = kein Ausgleiten
COAST_MAX = 45.0       # hoechstens so viele Grad Ausgleiten
TICK_MS = 8


def _state(cam):
    return (cam.yaw, cam.pitch, cam.dist, cam.target[0], cam.target[1], cam.target[2])


def _set(cam, st):
    cam.yaw, cam.pitch, cam.dist = st[0], st[1], st[2]
    cam.target = [st[3], st[4], st[5]]
    cam.update()


class SmoothCamMixin:
    def _sc_init(self):
        self._sc_goal = None
        self._sc_last = None
        self._sc_job = None
        self._sc_t = 0.0
        self._sc_hist = []
        self._sc_cum = [0.0, 0.0]
        self._sc_tm = 0.0
        self._sc_tau = TAU
        self._sc_pivot = None      # (Punkt, Sichtkoordinaten): beim Drehen bleibt dieser Punkt an seiner Stelle im Bild

    def _sc_enabled(self):
        try:
            return bool(self.smooth_cam_var.get())
        except Exception:   # noqa
            return False

    # ---- Zielzustand
    def _sc_goal_state(self):
        cam = self.cam
        cur = _state(cam)
        if self._sc_goal is None or (self._sc_last is not None and cur != self._sc_last):
            self._sc_goal = cur                  # Kamera wurde sonstwie veraendert: neu ansetzen
        return self._sc_goal

    def _sc_apply(self, fn):
        """fn() veraendert die Kamera wie bisher (Zoom, Schieben ...); das Ergebnis wird Ziel, die Kamera gleitet hin."""
        cam = self.cam
        cur = _state(cam)
        self._sc_tau = TAU
        self._sc_pivot = None                    # Zoomen/Schieben: kein Drehpunkt mehr festzuhalten
        goal = self._sc_goal_state()
        _set(cam, goal)
        try:
            fn()
        finally:
            self._sc_goal = _state(cam)
            _set(cam, cur)
        self._sc_last = _state(cam)
        self._sc_kick()

    def _sc_coast_on(self):
        try:
            return bool(self.smooth_coast_var.get())
        except Exception:   # noqa
            return False

    def _sc_orbit(self, dx, dy):
        self._sc_tau = TAU
        g = list(self._sc_goal_state())
        dyaw, dpit = -dx * 0.4, dy * 0.4
        g[0] += dyaw
        g[1] = max(-89.0, min(89.0, g[1] + dpit))
        self._sc_goal = self._sc_pivoted(g)
        now = time.perf_counter()
        if not self._sc_hist or now - self._sc_hist[-1][0] > 0.12:
            self._sc_hist = []                  # neue Bewegung: Verlauf neu beginnen
            self._sc_cum = [0.0, 0.0]
        self._sc_cum[0] += dyaw
        self._sc_cum[1] += dpit
        self._sc_hist.append((now, self._sc_cum[0], self._sc_cum[1]))
        self._sc_hist = [h for h in self._sc_hist if now - h[0] <= COAST_WINDOW]
        self._sc_tm = now
        self._sc_kick()

    def _sc_release(self):
        """Nach dem Loslassen des Drehens: nur bei einer deutlichen, zuegigen Wischbewegung noch ein Stueck weitergleiten
        (Geschwindigkeit ueber ein Zeitfenster gemessen); bei kleinen oder langsamen Bewegungen und wenn die Maus vor dem
        Loslassen stand, bleibt die Ansicht einfach stehen."""
        hist = self._sc_hist
        self._sc_hist = []
        self._sc_tau = TAU_FAST                  # Restweg nach dem Loslassen zuegig beenden
        if not self._sc_coast_on():
            return
        if self._sc_goal is None or len(hist) < 3 or time.perf_counter() - hist[-1][0] > 0.05:
            return
        span = hist[-1][0] - hist[0][0]
        if span < 0.04:
            return
        vy = (hist[-1][1] - hist[0][1]) / span
        vp = (hist[-1][2] - hist[0][2]) / span
        if math.hypot(vy, vp) < COAST_MIN_SPEED:
            return
        cy, cp = vy * COAST, vp * COAST
        n = math.hypot(cy, cp)
        if n > COAST_MAX:
            cy, cp = cy * COAST_MAX / n, cp * COAST_MAX / n
        g = list(self._sc_goal)
        g[0] += cy
        g[1] = max(-89.0, min(89.0, g[1] + cp))
        self._sc_goal = self._sc_pivoted(g)
        self._sc_kick()

    def _sc_pivoted(self, st):
        """Zustand (yaw, pitch, dist, Ziel) so, dass der Drehpunkt an seiner Stelle im Bild bleibt (siehe render.pivot_target)."""
        pv = self._sc_pivot
        if not pv:
            return tuple(st)
        return (st[0], st[1], st[2]) + pivot_target(st[0], st[1], st[2], pv[0], pv[1])

    def _sc_stop(self):
        self._sc_goal = None
        self._sc_last = None
        if self._sc_job is not None:
            try:
                self.after_cancel(self._sc_job)
            except Exception:   # noqa
                pass
            self._sc_job = None

    # ---- Animation
    def _sc_kick(self):
        if self._sc_job is None:
            self._sc_t = time.perf_counter()
            self._sc_last = _state(self.cam)
            self._begin_interact()
            self._sc_job = self.after(TICK_MS, self._sc_tick)

    def _sc_tick(self):
        self._sc_job = None
        g = self._sc_goal
        cam = self.cam
        if g is None:
            return
        cur = _state(cam)
        if self._sc_last is not None and cur != self._sc_last:
            self._sc_goal = None                 # jemand anderes hat die Kamera gesetzt
            self._end_interact_later(200)
            return
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._sc_t))
        self._sc_t = now
        a = 1.0 - math.exp(-dt / self._sc_tau)
        new = self._sc_pivoted(tuple(c + (t - c) * a for c, t in zip(cur, g)))
        done = (abs(g[0] - new[0]) < 0.02 and abs(g[1] - new[1]) < 0.02 and abs(g[2] - new[2]) < max(0.01, 1e-3 * g[2])
                and max(abs(g[3 + i] - new[3 + i]) for i in range(3)) < 0.01)
        if done:
            new = g
        _set(cam, new)
        self._sc_last = _state(cam)
        self.request_redraw()
        if done:
            self._sc_goal = None
            self._sc_last = None
            self._end_interact_later(250)
        else:
            self._sc_job = self.after(TICK_MS, self._sc_tick)
