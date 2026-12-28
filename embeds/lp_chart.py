"""Courbe des LP dessinée avec PIL : une ligne par tier, à la couleur du tier."""

from __future__ import annotations

import math
from itertools import pairwise

from PIL import Image, ImageDraw

from lp_history import LpPoint
from ranks import APEX_LP, LP_PER_TIER, rank_from_total

from . import draw, images

# Partie basse de la carte de /profile : même largeur qu'elle, et dessinée deux fois plus grande pour
# lisser les traits.
WIDTH, HEIGHT = draw.WIDTH, 264
SCALE = 2 * draw.SCALE  # pixels par unité, avant réduction
LEFT, RIGHT, TOP, BOTTOM = 118, draw.MARGIN, 26, 58
ICON_SIZE = 46
LINE_WIDTH = 6
DOT_RADIUS = 11
DASH, GAP = 12, 11  # pointillés des LP estimés
MIN_TIERS = 3  # tiers visibles au minimum

GRID = (74, 80, 100, 255)


def grid_levels(low: int, high: int) -> list[int]:
    """Une ligne par tier, de celle sous la courbe à celle au-dessus, avec au moins MIN_TIERS tiers :
    une variation de 80 LP ne doit pas avoir l'air d'une chute."""
    start = low // LP_PER_TIER * LP_PER_TIER
    end = max(-(-high // LP_PER_TIER) * LP_PER_TIER, start + LP_PER_TIER)
    while end - start < MIN_TIERS * LP_PER_TIER:
        # On agrandit du côté où la courbe est la plus proche du bord.
        if start > 0 and low - start <= end - high:
            start -= LP_PER_TIER
        else:
            end += LP_PER_TIER
    return list(range(start, end + 1, LP_PER_TIER))


def _split_by_tier(a: LpPoint, b: LpPoint) -> list[tuple[float, float, float, float, int]]:
    """Segment a→b coupé à chaque limite de tier : (t0, lp0, t1, lp1, LP du tier traversé)."""
    low, high = sorted((a.total, b.total))
    limits = [x for x in range(LP_PER_TIER, APEX_LP + 1, LP_PER_TIER) if low < x < high]
    if b.total < a.total:
        limits.reverse()
    values = [a.total, *limits, b.total]
    span = b.total - a.total
    pieces = []
    for start, end in pairwise(values):
        t0 = a.at + (b.at - a.at) * ((start - a.total) / span if span else 0)
        t1 = a.at + (b.at - a.at) * ((end - a.total) / span if span else 1)
        pieces.append((t0, start, t1, end, (start + end) // 2))
    return pieces


def _dashes(
    a: tuple[float, float], b: tuple[float, float], done: float
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Traits du segment a→b. `done` : longueur déjà tracée, pour que les pointillés suivent la courbe."""
    length, period = math.dist(a, b), (DASH + GAP) * SCALE

    def at(distance: float) -> tuple[float, float]:
        share = distance / length
        return a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share

    pieces = []
    start = -(done % period)
    while start < length:
        low, high = max(start, 0), min(start + DASH * SCALE, length)
        if high > low:
            pieces.append((at(low), at(high)))
        start += period
    return pieces


def draw_lp_chart(points: list[LpPoint], first_label: str, last_label: str, note: str = "") -> Image.Image:
    """Les LP estimés sont en pointillés ; `note` les explique, entre les deux dates."""
    # Un cran par classée et non par heure : sinon chaque pause fait un long trait droit et chaque
    # soirée de jeu un trait vertical.
    points = [LpPoint(i, p.total, p.estimated) for i, p in enumerate(points)]
    levels = grid_levels(min(p.total for p in points), max(p.total for p in points))
    low, high = levels[0], levels[-1]
    start, end = points[0].at, points[-1].at

    def x(at: float) -> float:
        return (LEFT + (at - start) / max(end - start, 1) * (WIDTH - LEFT - RIGHT)) * SCALE

    def y(total: float) -> float:
        return (HEIGHT - BOTTOM - (total - low) / (high - low) * (HEIGHT - TOP - BOTTOM)) * SCALE

    img = Image.new("RGBA", (WIDTH * SCALE, HEIGHT * SCALE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(img)
    icon_size = min(ICON_SIZE, (HEIGHT - TOP - BOTTOM) // (len(levels) - 1)) * SCALE

    for level in levels:
        line_y = y(level)
        for dash in range(LEFT * SCALE, (WIDTH - RIGHT) * SCALE, 22 * SCALE):
            pen.line((dash, line_y, dash + 12 * SCALE, line_y), fill=GRID, width=2 * SCALE)
        rank = rank_from_total(level)
        emblem = images.rank_emblem(rank.tier)
        if emblem is not None:
            emblem.thumbnail((icon_size, icon_size), Image.LANCZOS)
            img.alpha_composite(emblem, (int(66 * SCALE - emblem.width / 2), int(line_y - emblem.height / 2)))
        if level > APEX_LP:  # au-dessus de Master 0 LP : plus de tiers à LP fixes, seulement des LP
            label = str(level - APEX_LP)
            draw.write(img, (104, line_y / SCALE + 9), label, 26, draw.MUTED, align="m", scale=SCALE)

    width = LINE_WIDTH * SCALE
    done = 0.0
    for a, b in pairwise(points):
        for t0, lp0, t1, lp1, middle in _split_by_tier(a, b):
            color = draw.TIER_COLORS[rank_from_total(middle).tier]
            line = ((x(t0), y(lp0)), (x(t1), y(lp1)))
            for piece in _dashes(*line, done) if a.estimated else [line]:
                pen.line(piece, fill=color, width=width)
                for px, py in piece:  # bouts ronds : pas de trou aux angles
                    r = width / 2 - 1
                    pen.ellipse((px - r, py - r, px + r, py + r), fill=color)
            done += math.dist(*line)

    px, py = x(end), y(points[-1].total)
    for radius, color in (
        (DOT_RADIUS + 4, draw.INK),
        (DOT_RADIUS, draw.TIER_COLORS[rank_from_total(points[-1].total).tier]),
    ):
        r = radius * SCALE
        pen.ellipse((px - r, py - r, px + r, py + r), fill=color)

    text_y = HEIGHT - 16
    draw.write(img, (LEFT, text_y), first_label, 30, draw.MUTED, scale=SCALE)
    if last_label != first_label:
        draw.write(img, (WIDTH - RIGHT, text_y), last_label, 30, draw.MUTED, align="r", scale=SCALE)
    if note:
        draw.write(img, ((LEFT + WIDTH - RIGHT) / 2, text_y), note, 30, draw.MUTED, align="m", scale=SCALE)
    return img.resize((WIDTH * draw.SCALE, HEIGHT * draw.SCALE), Image.LANCZOS)
