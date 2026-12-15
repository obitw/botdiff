"""Courbe des LP dessinée avec PIL : une ligne par tier, à la couleur du tier."""

from __future__ import annotations

from itertools import pairwise

from PIL import Image, ImageDraw

from lp_history import LpPoint
from ranks import APEX_LP, LP_PER_TIER, rank_from_total

from . import images

# Discord affiche l'image sur 400 px de large : elle est dessinée 2,5 fois plus grande (écrans HiDPI),
# et encore deux fois plus pour lisser les traits.
WIDTH, HEIGHT = 1000, 440
SCALE = 2
LEFT, RIGHT, TOP, BOTTOM = 130, 36, 40, 66
ICON_SIZE = 56
LINE_WIDTH = 6
DOT_RADIUS = 11
MIN_TIERS = 3  # tiers visibles au minimum

BACKGROUND = (30, 31, 36, 255)
GRID = (74, 76, 84, 255)
TEXT = (181, 186, 193, 255)
# Plus clair que RANK_COLORS, pour rester lisible en trait fin sur fond sombre.
TIER_COLORS = {
    "IRON": (150, 138, 130),
    "BRONZE": (205, 112, 58),
    "SILVER": (200, 210, 218),
    "GOLD": (240, 185, 58),
    "PLATINUM": (63, 184, 169),
    "EMERALD": (53, 196, 111),
    "DIAMOND": (86, 156, 255),
    "MASTER": (205, 110, 235),
}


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


def draw_lp_chart(points: list[LpPoint], first_label: str, last_label: str) -> Image.Image:
    # Un cran par classée et non par heure : sinon chaque pause fait un long trait droit et chaque
    # soirée de jeu un trait vertical.
    points = [LpPoint(i, p.total) for i, p in enumerate(points)]
    levels = grid_levels(min(p.total for p in points), max(p.total for p in points))
    low, high = levels[0], levels[-1]
    start, end = points[0].at, points[-1].at

    def x(at: float) -> float:
        return (LEFT + (at - start) / max(end - start, 1) * (WIDTH - LEFT - RIGHT)) * SCALE

    def y(total: float) -> float:
        return (HEIGHT - BOTTOM - (total - low) / (high - low) * (HEIGHT - TOP - BOTTOM)) * SCALE

    img = Image.new("RGBA", (WIDTH * SCALE, HEIGHT * SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, img.width - 1, img.height - 1), 20 * SCALE, fill=BACKGROUND)
    font = images.load_font(26 * SCALE)

    for level in levels:
        line_y = y(level)
        for dash in range(LEFT * SCALE, (WIDTH - RIGHT) * SCALE, 22 * SCALE):
            draw.line((dash, line_y, dash + 12 * SCALE, line_y), fill=GRID, width=2 * SCALE)
        rank = rank_from_total(level)
        emblem = images.rank_emblem(rank.tier)
        if emblem is not None:
            emblem.thumbnail((ICON_SIZE * SCALE, ICON_SIZE * SCALE), Image.LANCZOS)
            img.alpha_composite(emblem, (int(44 * SCALE - emblem.width / 2), int(line_y - emblem.height / 2)))
        if level > APEX_LP:  # au-dessus de Master 0 LP : plus de tiers à LP fixes, seulement des LP
            label = str(level - APEX_LP)
            draw.text((98 * SCALE, line_y), label, font=font, fill=TEXT, anchor="mm")

    width = LINE_WIDTH * SCALE
    for a, b in pairwise(points):
        for t0, lp0, t1, lp1, middle in _split_by_tier(a, b):
            color = TIER_COLORS[rank_from_total(middle).tier]
            draw.line((x(t0), y(lp0), x(t1), y(lp1)), fill=color, width=width)
            for px, py in ((x(t0), y(lp0)), (x(t1), y(lp1))):  # bouts ronds : pas de trou aux angles
                r = width / 2 - 1
                draw.ellipse((px - r, py - r, px + r, py + r), fill=color)

    px, py = x(end), y(points[-1].total)
    for radius, color in (
        (DOT_RADIUS + 4, BACKGROUND),
        (DOT_RADIUS, TIER_COLORS[rank_from_total(points[-1].total).tier]),
    ):
        r = radius * SCALE
        draw.ellipse((px - r, py - r, px + r, py + r), fill=color)

    text_y = (HEIGHT - 22) * SCALE
    draw.text((LEFT * SCALE, text_y), first_label, font=font, fill=TEXT, anchor="lm")
    if last_label != first_label:
        draw.text(((WIDTH - RIGHT) * SCALE, text_y), last_label, font=font, fill=TEXT, anchor="rm")
    return img.resize((WIDTH, HEIGHT), Image.LANCZOS)
