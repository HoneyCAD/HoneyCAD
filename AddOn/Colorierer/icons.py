# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Werkzeug-Symbole (selbst gezeichnet, mit Kantenglaettung)"""
from PIL import Image, ImageDraw

SS = 6


def icon(name, size=22, fg='#e7e9ee', ac='#f5a623'):
    if name == 'redo':
        return icon('undo', size, fg, ac).transpose(Image.FLIP_LEFT_RIGHT)
    W = size * SS
    im = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = W / 22.0
    lw = int(1.7 * u)

    def P(*xy):
        return [(x * u, y * u) for x, y in xy]

    def line(pts, col=fg, w=None, close=False):
        pts = P(*pts)
        if close:
            pts = pts + [pts[0]]
        d.line(pts, fill=col, width=w or lw, joint='curve')
        r = (w or lw) / 2.0
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)

    def dot(x, y, r, col=fg):
        d.ellipse(((x - r) * u, (y - r) * u, (x + r) * u, (y + r) * u), fill=col)
    if name == 'brush':
        line([(19, 3), (11.5, 10.5)], w=int(3.2 * u))
        d.polygon(P((10.2, 9.2), (13.0, 12.0), (11.2, 15.2), (7.5, 18.2), (2.6, 19.4), (4.2, 16.6), (5.6, 12.6)), fill=ac)
    elif name == 'fill':
        d.polygon(P((4.4, 11.6), (15.6, 11.6), (9.5, 17.0)), fill=ac)
        line([(9.5, 3.5), (17, 11), (9.5, 18), (2.8, 11.3)], close=True)
        line([(9.8, 8.2), (6.8, 2.6)])
        d.polygon(P((19.0, 12.6), (20.9, 16.6), (19.0, 18.8), (17.1, 16.6)), fill=ac)
    elif name == 'same':
        for x, y, c in ((7, 7, ac), (15, 7, ac), (7, 15, ac), (15, 15, None)):
            d.rounded_rectangle(((x - 3.2) * u, (y - 3.2) * u, (x + 3.2) * u, (y + 3.2) * u), radius=1.2 * u, fill=c, outline=fg, width=int(1.3 * u))
    elif name == 'lasso':
        d.ellipse((3 * u, 3 * u, 19 * u, 13.5 * u), outline=fg, width=lw)
        line([(7.0, 12.6), (5.2, 15.0), (7.4, 17.0), (5.4, 19.6)])
        dot(7.0, 12.6, 1.9, ac)
    elif name == 'band':
        line([(5, 2.8), (17, 2.8)], w=int(1.2 * u))
        line([(5, 19.2), (17, 19.2)], w=int(1.2 * u))
        d.rectangle((3 * u, 8 * u, 19 * u, 14 * u), fill=ac)
        line([(11, 4.5), (11, 6.8)], w=int(1.2 * u))
        line([(11, 15.2), (11, 17.5)], w=int(1.2 * u))
    elif name == 'erase':
        d.polygon(P((12.2, 3.6), (18.6, 10.0), (14.6, 14.0), (8.2, 7.6)), fill=ac)
        line([(12.2, 3.6), (18.6, 10.0), (10.2, 18.2), (6.4, 18.2), (3.0, 14.8), (3.0, 12.8)], close=True)
        line([(10.2, 18.2), (19, 18.2)])
    elif name == 'pick':
        line([(4.0, 18.2), (5.0, 14.8), (12.2, 7.6), (14.4, 9.8), (7.2, 17.0)], close=True)
        line([(10.8, 6.2), (15.8, 11.2)], w=int(2.6 * u))
        dot(16.4, 5.6, 2.9, ac)
    elif name == 'undo':
        d.arc((4.5 * u, 5.5 * u, 18.5 * u, 18.5 * u), 200, 75, fill=fg, width=lw)
        d.polygon(P((1.6, 10.8), (8.6, 12.2), (4.2, 5.2)), fill=fg)
    return im.resize((size, size), Image.LANCZOS)
