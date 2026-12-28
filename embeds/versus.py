"""Affiche « VS » de /compare : le champion le plus joué de chacun, puis leurs stats en barres de duel."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageOps

from ranks import Rank

from . import draw, images

# Discord affiche l'image sur 400 px de large et 300 de haut au plus : 1000 × 750 remplit ce cadre.
WIDTH, HEIGHT = draw.WIDTH, 379  # partie haute, avec les champions
ROW_HEIGHT, PANEL_PADDING = 51, 7
BAR_HEIGHT = 6
SLANT = 60  # décalage de la diagonale de part et d'autre du milieu
MARGIN = 36
EMBLEM_SIZE = 116
NAME_WIDTH = 400  # largeur maximale d'un pseudo, réduit au-delà
SMOOTH = 4  # diagonale dessinée plus grande, pour la lisser

LEFT_COLOR, RIGHT_COLOR = draw.BLUE, draw.RED


@dataclass(frozen=True)
class Side:
    """Un des deux joueurs : textes déjà traduits."""

    name: str
    champion: str  # clé Data Dragon (ex : MonkeyKing)
    caption: str  # « Wukong · 7 parties »
    rank: Rank | None
    points: int


@dataclass(frozen=True)
class Duel:
    """Une stat des deux joueurs."""

    label: str
    left: str
    right: str
    winner: int  # 1 : à gauche, -1 : à droite, 0 : égalité
    share: float  # part de la barre à gauche, de 0 à 1


def _background(art: Image.Image | None, color: tuple[int, int, int]) -> Image.Image:
    """Moitié d'affiche : l'illustration cadrée sur le champion, ou un fond uni si elle manque."""
    size = (WIDTH // 2 + SLANT, HEIGHT)
    if art is None:
        return Image.new("RGB", size, tuple(c // 3 for c in color))
    return ImageOps.fit(art.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.2))


def _shade(canvas: Image.Image) -> Image.Image:
    """Assombrit le bas et le haut, pour lire les textes."""
    shade = Image.new("L", (1, HEIGHT))
    for y in range(HEIGHT):
        bottom = max((y / HEIGHT - 0.4) / 0.6, 0) * 235
        top = max(1 - y / (HEIGHT * 0.35), 0) * 130
        shade.putpixel((0, y), int(max(bottom, top)))
    return Image.composite(Image.new("RGB", canvas.size, draw.INK), canvas, shade.resize(canvas.size))


def draw_versus(left: Side, right: Side, arts: tuple[Image.Image | None, Image.Image | None]) -> Image.Image:
    right_half = _background(arts[1], RIGHT_COLOR)
    if left.champion == right.champion:
        right_half = ImageOps.mirror(right_half)  # même champion : face à lui-même
    canvas = Image.new("RGB", (WIDTH, HEIGHT))
    canvas.paste(right_half, (WIDTH - right_half.width, 0))
    mask = Image.new("L", (WIDTH * SMOOTH, HEIGHT * SMOOTH))
    top, bottom = WIDTH // 2 + SLANT, WIDTH // 2 - SLANT
    corners = [(0, 0), (top, 0), (bottom, HEIGHT), (0, HEIGHT)]
    ImageDraw.Draw(mask).polygon([(x * SMOOTH, y * SMOOTH) for x, y in corners], fill=255)
    left_half = Image.new("RGB", (WIDTH, HEIGHT))
    left_half.paste(_background(arts[0], LEFT_COLOR), (0, 0))
    canvas.paste(left_half, (0, 0), mask.resize((WIDTH, HEIGHT), Image.LANCZOS))
    canvas = _shade(canvas)

    # Diagonale : un trait à la couleur de chaque joueur.
    lines = Image.new("RGBA", (WIDTH * SMOOTH, HEIGHT * SMOOTH), (0, 0, 0, 0))
    pen = ImageDraw.Draw(lines)
    for shift, color in ((-4, LEFT_COLOR), (4, RIGHT_COLOR)):
        ends = [((top + shift) * SMOOTH, -20), ((bottom + shift) * SMOOTH, HEIGHT * SMOOTH + 20)]
        pen.line(ends, fill=color, width=8 * SMOOTH)
    lines = lines.resize((WIDTH, HEIGHT), Image.LANCZOS)
    canvas.paste(lines, (0, 0), lines)

    center, middle = WIDTH // 2, HEIGHT // 2
    draw.write(canvas, (center - 6, middle + 40), "VS", 190, draw.WHITE, draw.TITLE, "m", stroke=9)
    for x, text, align, color in (
        (center - 26, str(left.points), "r", LEFT_COLOR),
        (center, "–", "m", draw.WHITE),
        (center + 26, str(right.points), "l", RIGHT_COLOR),
    ):
        draw.write(canvas, (x, middle + 124), text, 84, color, draw.BOLD, align, stroke=6)
    _draw_side(canvas, left, MARGIN, "l")
    _draw_side(canvas, right, WIDTH - MARGIN, "r")
    return canvas


def _draw_side(canvas: Image.Image, side: Side, x: int, align: str) -> None:
    """Emblème en haut, pseudo et champion en bas, alignés sur le bord du joueur."""
    if side.rank is not None:
        half = EMBLEM_SIZE // 2
        center = (x + half if align == "l" else x - half, 24 + half)
        draw.paste_emblem(canvas, images.rank_emblem(side.rank.tier), center, EMBLEM_SIZE)
    draw.write(canvas, (x, HEIGHT - 22), side.caption, 36, (208, 214, 228), align=align, stroke=2)
    draw.write(
        canvas, (x, HEIGHT - 66), side.name, 70, draw.WHITE, draw.TITLE, align,
        max_width=NAME_WIDTH, stroke=3,
    )  # fmt: skip


def _draw_duels(duels: list[Duel]) -> Image.Image:
    """Une ligne par stat : les deux valeurs, et une barre partagée entre les deux couleurs."""
    panel = draw.canvas(2 * PANEL_PADDING + ROW_HEIGHT * len(duels))
    for i, duel in enumerate(duels):
        base = PANEL_PADDING + i * ROW_HEIGHT + 32
        left_color, right_color = (draw.MUTED if duel.winner == side else draw.WHITE for side in (-1, 1))
        draw.write(panel, (MARGIN, base), duel.left, 37, left_color, draw.BOLD)
        draw.write(panel, (WIDTH - MARGIN, base), duel.right, 37, right_color, draw.BOLD, "r")
        draw.write(panel, (WIDTH // 2, base - 2), duel.label.upper(), 29, draw.MUTED, align="m")
        # Même écrasé, chacun garde un bout de barre.
        split = MARGIN + round((WIDTH - 2 * MARGIN) * min(max(duel.share, 0.04), 0.96))
        top, bottom = base + 8, base + 8 + BAR_HEIGHT
        for start, end, color, lost in (
            (MARGIN, split - 3, LEFT_COLOR, duel.winner < 0),
            (split + 3, WIDTH - MARGIN, RIGHT_COLOR, duel.winner > 0),
        ):
            draw.box(panel, (start, top, end, bottom), color, 0.35 if lost else 1, BAR_HEIGHT / 2)
    return panel


def draw_poster(
    left: Side, right: Side, duels: list[Duel], arts: tuple[Image.Image | None, Image.Image | None]
) -> Image.Image:
    panel = _draw_duels(duels)
    poster = Image.new("RGB", (WIDTH, HEIGHT + panel.height))
    poster.paste(draw_versus(left, right, arts), (0, 0))
    poster.paste(panel, (0, HEIGHT))
    return poster


async def load_arts(left: Side, right: Side) -> tuple[Image.Image | None, Image.Image | None]:
    return await asyncio.gather(images.champion_art(left.champion), images.champion_art(right.champion))
