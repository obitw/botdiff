"""Affiche « VS » de /compare : le champion le plus joué de chacun, séparés par une diagonale."""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageOps

from ranks import APEX_TIERS, Rank

from . import images
from .utils import DDRAGON_CHAMPION_ART

WIDTH, HEIGHT = 1000, 460
SLANT = 60  # décalage de la diagonale de part et d'autre du milieu
MARGIN = 32
EMBLEM_SIZE = 112
NAME_WIDTH = 390  # largeur maximale d'un pseudo, réduit au-delà
SMOOTH = 4  # diagonale dessinée plus grande, pour la lisser

LEFT_COLOR, RIGHT_COLOR = (64, 140, 255), (240, 72, 72)
WHITE, GREY, BLACK = (255, 255, 255), (208, 212, 220), (12, 13, 18)


@dataclass(frozen=True)
class Side:
    """Un des deux joueurs : textes déjà traduits."""

    name: str
    champion: str  # clé Data Dragon (ex : MonkeyKing)
    caption: str  # « Wukong · 7 parties »
    rank: Rank | None
    rank_text: str
    points: int


def _drawable(text: str) -> bool:
    """La police couvre les alphabets latin, grec et cyrillique ; le reste donnerait des carrés vides."""
    return all(ord(ch) < 0x530 for ch in text)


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
    return Image.composite(Image.new("RGB", canvas.size, BLACK), canvas, shade.resize(canvas.size))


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
    draw = ImageDraw.Draw(lines)
    for shift, color in ((-4, LEFT_COLOR), (4, RIGHT_COLOR)):
        ends = [((top + shift) * SMOOTH, -20), ((bottom + shift) * SMOOTH, HEIGHT * SMOOTH + 20)]
        draw.line(ends, fill=color, width=8 * SMOOTH)
    lines = lines.resize((WIDTH, HEIGHT), Image.LANCZOS)
    canvas.paste(lines, (0, 0), lines)

    draw = ImageDraw.Draw(canvas)
    center, middle = WIDTH // 2, HEIGHT // 2
    draw.text(
        (center, middle - 24), "VS", WHITE, images.load_font(140),
        anchor="mm", stroke_width=9, stroke_fill=BLACK,
    )  # fmt: skip
    score = images.load_font(52)
    for x, text, anchor, color in (
        (center - 22, str(left.points), "rm", LEFT_COLOR),
        (center, "-", "mm", WHITE),
        (center + 22, str(right.points), "lm", RIGHT_COLOR),
    ):
        draw.text((x, middle + 84), text, color, score, anchor=anchor, stroke_width=6, stroke_fill=BLACK)
    _draw_side(canvas, left, MARGIN, "l")
    _draw_side(canvas, right, WIDTH - MARGIN, "r")
    return canvas


def _draw_side(canvas: Image.Image, side: Side, x: int, align: str) -> None:
    """Rang en haut, pseudo et champion en bas, alignés sur le bord du joueur."""
    draw = ImageDraw.Draw(canvas)
    style = {"stroke_width": 3, "stroke_fill": BLACK}
    text_x = x
    emblem = images.rank_emblem(side.rank.tier) if side.rank else None
    if emblem is not None:
        emblem.thumbnail((EMBLEM_SIZE, EMBLEM_SIZE), Image.LANCZOS)
        canvas.paste(emblem, (x if align == "l" else x - emblem.width, 24), emblem)
        text_x += (emblem.width + 14) * (1 if align == "l" else -1)
    y = 24 + (emblem.height // 2 if emblem is not None else 20)
    draw.text((text_x, y), side.rank_text, WHITE, images.load_font(28), anchor=f"{align}m", **style)

    draw.text((x, HEIGHT - 28), side.caption, GREY, images.load_font(26), anchor=f"{align}s", **style)
    if _drawable(side.name):  # sinon le titre du message suffit
        size = 44
        while size > 20 and images.load_font(size).getlength(side.name) > NAME_WIDTH:
            size -= 2
        draw.text((x, HEIGHT - 66), side.name, WHITE, images.load_font(size), anchor=f"{align}s", **style)


def rank_label(rank: Rank) -> str:
    """« Gold II », sans division à partir de Master."""
    return rank.tier.title() if rank.tier.upper() in APEX_TIERS else rank.label


async def build_versus_image(left: Side, right: Side) -> io.BytesIO:
    arts = await asyncio.gather(
        *(images.download_image(DDRAGON_CHAMPION_ART.format(champion=s.champion)) for s in (left, right))
    )

    def render() -> io.BytesIO:
        buf = io.BytesIO()
        draw_versus(left, right, (arts[0], arts[1])).save(buf, format="JPEG", quality=90)
        buf.seek(0)
        return buf

    # Dans un fil à part : le dessin prend un moment, et le bot doit continuer à répondre.
    return await asyncio.to_thread(render)
