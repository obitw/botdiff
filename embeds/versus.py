"""Carte de /compare : le champion le plus joué de chacun, le score, puis leurs stats face à face."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from PIL import Image, ImageOps

from . import draw, images
from .draw import BOLD, MARGIN, MUTED, TITLE, WHITE, WIDTH, WIN, write

RIGHT, CENTER = WIDTH - MARGIN, WIDTH // 2
ART_WIDTH, ART_HEIGHT = 520, 330  # les deux illustrations se fondent l'une dans l'autre au milieu
TOP, ROW_HEIGHT = 268, 64  # stats
BAR_REACH = 170  # longueur d'une demi-barre
VALUE_WIDTH = 270


@dataclass(frozen=True)
class Side:
    """Un des deux joueurs : textes déjà traduits."""

    name: str
    champion: str  # clé Data Dragon (ex : MonkeyKing)
    caption: str  # « Wukong · 7 parties »
    points: int


@dataclass(frozen=True)
class Duel:
    """Une stat des deux joueurs."""

    label: str
    left: str
    right: str
    winner: int  # 1 : à gauche, -1 : à droite, 0 : égalité
    share: float  # part du joueur de gauche, 0.5 à égalité


def _draw_names(img: Image.Image, left: str, right: str) -> None:
    """Un pseudo long prend la place que l'autre laisse libre."""
    room = RIGHT - MARGIN - 30
    widths = [draw.text_width(name, 62, TITLE) for name in (left, right)]
    write(img, (MARGIN, 200), left, 62, WHITE, TITLE, max_width=max(room / 2, room - widths[1]), stroke=2)
    write(img, (RIGHT, 200), right, 62, WHITE, TITLE, "r", max(room / 2, room - widths[0]), stroke=2)


def _draw_score(img: Image.Image, left: int, right: int) -> None:
    """Score au centre, celui du gagnant en vert."""
    parts = (
        (str(left), WIN if left > right else WHITE),
        (" – ", MUTED),
        (str(right), WIN if right > left else WHITE),
    )
    x = CENTER - sum(draw.text_width(text, 92, BOLD) for text, _ in parts) / 2
    for text, color in parts:
        x += write(img, (x, 130), text, 92, color, BOLD, stroke=2)


def _draw_duel(img: Image.Image, duel: Duel, base: float) -> None:
    """Les deux valeurs, et une barre qui part du centre vers le gagnant."""
    left, right = (WHITE if not duel.winner else WIN if duel.winner == side else MUTED for side in (1, -1))
    write(img, (MARGIN + 6, base), duel.left, 40, left, BOLD, max_width=VALUE_WIDTH)
    write(img, (RIGHT - 6, base), duel.right, 40, right, BOLD, "r", VALUE_WIDTH)
    write(img, (CENTER, base - 8), duel.label.upper(), 27, MUTED, align="m")
    top, bottom = base + 4, base + 12
    draw.box(img, (CENTER - BAR_REACH, top, CENTER + BAR_REACH, bottom), draw.PANEL, 0.08, 4)
    if duel.winner:
        # Même un petit écart se voit.
        reach = max(min(abs(duel.share - 0.5) * 4, 1) * BAR_REACH, 8)
        end = CENTER - duel.winner * reach
        draw.box(img, (min(CENTER, end), top, max(CENTER, end), bottom), WIN, 1, 4)


def draw_versus(
    left: Side, right: Side, duels: list[Duel], arts: tuple[Image.Image | None, Image.Image | None]
) -> Image.Image:
    height = TOP + ROW_HEIGHT * len(duels) + 26
    img = draw.canvas(height, draw.BLUE)
    left_art, right_art = arts
    if right_art is not None and left.champion == right.champion:
        right_art = ImageOps.mirror(right_art)  # même champion : face à lui-même
    draw.paste_art(img, left_art, (0, 0, ART_WIDTH, ART_HEIGHT), 0.95, fade_right=True)
    draw.paste_art(img, right_art, (WIDTH - ART_WIDTH, 0, WIDTH, ART_HEIGHT), 0.95)
    _draw_names(img, left.name, right.name)
    write(img, (MARGIN, 240), left.caption, 32, WHITE, stroke=2)
    write(img, (RIGHT, 240), right.caption, 32, WHITE, align="r", stroke=2)
    _draw_score(img, left.points, right.points)
    panel = (MARGIN - 18, TOP - 8, RIGHT + 18, height - 14)
    draw.box(img, panel, draw.INK, 0.6, 20)
    draw.box(img, panel, draw.PANEL, 0.05, 20)
    for i, duel in enumerate(duels):
        _draw_duel(img, duel, TOP + i * ROW_HEIGHT + 42)
    return img


async def load_arts(left: Side, right: Side) -> tuple[Image.Image | None, Image.Image | None]:
    return await asyncio.gather(images.champion_art(left.champion), images.champion_art(right.champion))
