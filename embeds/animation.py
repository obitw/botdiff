"""Effets des cartes animées (rang, objectif, pentakill, tilt, classement) : lumière, étincelles, fissures…

Une animation est un WebP : Discord le lit dans un message, sans les 256 couleurs d'un GIF. Sa première image
est l'état final, la seule visible quand les animations sont coupées. Un pixel par unité de draw.py : Discord
affiche les cartes en 550 px, et elles doivent rester légères.

À garder pour les moments rares : quelques secondes de dessin, et tout ce qui bouge en permanence lasse.
"""

from __future__ import annotations

import asyncio
import io
import logging
import math
import random
from collections.abc import Callable
from dataclasses import dataclass

import discord
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import draw
from .draw import INK, TITLE, WHITE, Color

logger = logging.getLogger("botdiff.embeds.animation")

FRAME = 40  # ms
HOLD = 6000  # ms sur l'état final avant de rejouer

type Point = tuple[float, float]


class _Film(Image.Image):
    """Animation dont chaque image est dessinée au moment d'être encodée, puis oubliée.

    Toutes ensemble, elles prendraient plus de 100 Mo : le conteneur du bot n'en a que 256.
    """

    def __init__(self, frame: Callable[[int], Image.Image], count: int) -> None:
        super().__init__()
        self.n_frames = count
        self._frame = frame
        self._shown = -1
        self.seek(0)

    def seek(self, n: int) -> None:
        if n != self._shown:
            shown = self._frame(n)
            self.im, self._mode, self._size = shown.im, shown.mode, shown.size
            self._shown = n

    def tell(self) -> int:
        return self._shown


def play(frame: Callable[[int], Image.Image], end: int, hold: int = HOLD, quality: int = 90) -> io.BytesIO:
    """WebP de `frame(0)` à `frame(end)`, l'état final, montré aussi en premier."""
    final, fade = frame(end), (0.35, 0.7)

    def shown(i: int) -> Image.Image:
        n = i - 1 - len(fade)  # image de l'animation, après l'état final et son fondu
        if i == 0 or n >= end:
            return final
        return Image.blend(final, frame(0), fade[i - 1]) if n < 0 else frame(n)

    count = 2 + len(fade) + end
    buf = io.BytesIO()
    _Film(shown, count).save(
        buf,
        "WEBP",
        save_all=True,
        duration=[FRAME] * (count - 1) + [hold],
        loop=0,
        quality=quality,
        method=2,
    )
    buf.seek(0)
    return buf


async def animated_card(
    text: str, name: str, render: Callable[[], io.BytesIO]
) -> tuple[list[discord.Embed], list[discord.File]]:
    """Phrase et animation, pour card_message. Rien si le dessin échoue : la phrase part alors seule."""
    try:
        # Dans un fil à part : le bot doit continuer à répondre pendant le dessin.
        data = await asyncio.to_thread(draw.draw_animation, render)
    except Exception:
        logger.exception("Animation %s impossible à dessiner : texte seul envoyé", name)
        return [], []
    embed = discord.Embed(description=text)
    embed.set_image(url=f"attachment://{name}.webp")
    return [embed], [discord.File(data, filename=f"{name}.webp")]


def quake(rng: random.Random, force: float) -> Point:
    """Décalage de l'image pendant un choc."""
    return rng.uniform(-force, force), rng.uniform(-force, force)


@dataclass(frozen=True)
class Spark:
    angle: float
    speed: float
    size: float
    life: float
    white: bool


def clamp(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def out(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 3


def pop(x: float) -> float:
    """De 0 à 1, en dépassant un peu avant de se poser."""
    x = clamp(x) - 1
    return 1 + 2.7 * x**3 + 1.7 * x**2


def dim(img: Image.Image, share: float) -> Image.Image:
    return img.point(lambda v: round(v * clamp(share)))


def light(frame: Image.Image, mask: Image.Image, color: Color, xy: Point) -> None:
    """Ajoute de la lumière colorée : `mask` (L) dit où, `xy` est son centre."""
    left, top = round(xy[0] - mask.width / 2), round(xy[1] - mask.height / 2)
    area = (
        max(left, 0),
        max(top, 0),
        min(left + mask.width, frame.width),
        min(top + mask.height, frame.height),
    )
    if area[0] >= area[2] or area[1] >= area[3]:
        return
    part = mask.crop((area[0] - left, area[1] - top, area[2] - left, area[3] - top))
    tint = Image.merge("RGB", [dim(part, channel / 255) for channel in color])
    frame.paste(ImageChops.screen(frame.crop(area), tint), area[:2])


def put(
    frame: Image.Image,
    sprite: Image.Image,
    xy: Point,
    scale: float = 1.0,
    alpha: float = 1.0,
    white: float = 0.0,
    angle: float = 0.0,
) -> None:
    """Pose une image RGBA centrée sur `xy`. `white` : part de blanc, de 0 à 1."""
    if alpha <= 0 or scale <= 0:
        return
    if scale != 1:
        size = (max(round(sprite.width * scale), 1), max(round(sprite.height * scale), 1))
        sprite = sprite.resize(size, Image.BICUBIC)
    if angle:
        sprite = sprite.rotate(angle, Image.BICUBIC, expand=True)
    colors, mask = sprite.convert("RGB"), sprite.getchannel("A")
    if white > 0:
        colors = Image.blend(colors, Image.new("RGB", colors.size, WHITE), clamp(white))
    if alpha < 1:
        mask = dim(mask, alpha)
    frame.paste(colors, (round(xy[0] - sprite.width / 2), round(xy[1] - sprite.height / 2)), mask)


def halo(radius: int) -> Image.Image:
    mask = ImageOps.invert(Image.radial_gradient("L")).point(lambda v: round(max(v - 75, 0) / 180 * 255))
    return mask.resize((2 * radius, 2 * radius), Image.BICUBIC)


def rays(radius: int, count: int = 14) -> Image.Image:
    """Rayons de lumière, éteints vers l'extérieur."""
    mask = Image.new("L", (2 * radius, 2 * radius))
    pen, rng = ImageDraw.Draw(mask), random.Random(3)
    for i in range(count):
        middle, half = 360 * i / count, rng.uniform(3, 8)
        pen.pieslice((-radius, -radius, 3 * radius, 3 * radius), middle - half, middle + half, fill=255)
    return ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(4)), halo(radius))


def label(text: str, size: int, color: Color, stroke: int = 0, max_width: float = 960) -> Image.Image:
    """Texte seul, sur fond transparent, prêt à être agrandi."""
    text, size = draw.fit(text.upper(), size, TITLE, max_width)
    width = draw.text_width(text, size, TITLE)
    pad, scale = 14, draw.SCALE
    area = (round((width + 2 * pad) * scale), round((size * 1.1 + 2 * pad) * scale))
    mask = Image.new("RGB", area)
    at = (pad, pad + size * 0.92)
    draw.write(mask, at, text, size, (255, 255, 255), TITLE)
    shade = mask.copy()
    if stroke:  # contour : INK n'est jamais tout à fait noir, donc visible sur le masque
        draw.write(shade, at, text, size, (255, 255, 255), TITLE, stroke=stroke)
        shade = shade.point(lambda v: 255 if v else 0)
    out = Image.new("RGBA", area, (*INK, 0))
    out.putalpha(shade.getchannel(0))
    out.paste((*color, 255), (0, 0), mask.getchannel(0))
    return out.resize((area[0] // scale, area[1] // scale), Image.LANCZOS)


def cracks(emblem: Image.Image, count: int = 7) -> list[Image.Image]:
    """Fissures de plus en plus longues, limitées à la forme de l'image."""
    rng, steps = random.Random(5), 5
    paths = []
    for i in range(count):
        angle, x, y = i * math.tau / count + rng.uniform(-0.3, 0.3), emblem.width / 2, emblem.height / 2
        path = [(x, y)]
        for _ in range(steps):
            angle += rng.uniform(-0.7, 0.7)
            x, y = x + math.cos(angle) * emblem.width / 9, y + math.sin(angle) * emblem.width / 9
            path.append((x, y))
        paths.append(path)
    out = []
    for step in range(1, steps + 1):
        mask = Image.new("L", emblem.size)
        for path in paths:
            ImageDraw.Draw(mask).line(path[: step + 1], fill=255, width=4, joint="curve")
        out.append(ImageChops.multiply(mask, emblem.getchannel("A")))
    return out


@dataclass(frozen=True)
class Shard:
    image: Image.Image
    offset: Point  # depuis le centre de l'image entière
    angle: float  # direction où il part
    spin: float  # degrés par image


def shards(img: Image.Image, count: int = 11) -> list[Shard]:
    """L'image coupée en parts depuis son centre."""
    rng, out = random.Random(9), []
    x, y, far = img.width / 2, img.height / 2, max(img.size)
    cuts = [360 * (i + rng.uniform(-0.3, 0.3)) / count for i in range(count)]
    for start, end in zip(cuts, [*cuts[1:], cuts[0] + 360], strict=True):
        mask = Image.new("L", img.size)
        ImageDraw.Draw(mask).pieslice((x - far, y - far, x + far, y + far), start, end, fill=255)
        piece = img.copy()
        piece.putalpha(ImageChops.multiply(mask, img.getchannel("A")))
        spin = rng.uniform(-9, 9)
        if box := piece.getchannel("A").getbbox():
            offset = ((box[0] + box[2]) / 2 - x, (box[1] + box[3]) / 2 - y)
            out.append(Shard(piece.crop(box), offset, math.radians((start + end) / 2), spin))
    return out


def sparks(count: int, seed: int) -> list[Spark]:
    rng = random.Random(seed)
    return [
        Spark(
            rng.uniform(0, math.tau),
            rng.uniform(7, 34),
            rng.uniform(1.5, 5),
            rng.uniform(14, 34),
            rng.random() < 0.3,
        )
        for _ in range(count)
    ]


def draw_sparks(
    frame: Image.Image, center: Point, sparks: list[Spark], age: float, color: Color, gravity: float
) -> None:
    """Éclats projetés depuis `center` : un trait dans le sens du mouvement."""
    layer = Image.new("RGB", frame.size)
    pen = ImageDraw.Draw(layer)
    for s in sparks:
        left = 1 - age / s.life
        if left <= 0:
            continue

        def at(when: float, s: Spark = s) -> tuple[float, float]:
            reach = s.speed * 11 * (1 - math.exp(-when / 11))
            fall = gravity * when**2
            return center[0] + math.cos(s.angle) * reach * 1.25, center[1] + math.sin(s.angle) * reach + fall

        tint = tuple(round(v * left) for v in (WHITE if s.white else color))
        pen.line((at(max(age - 1.6, 0)), at(age)), fill=tint, width=max(round(s.size * (0.5 + left)), 1))
    soft = (
        layer.resize((frame.width // 4, frame.height // 4))
        .filter(ImageFilter.GaussianBlur(3))
        .resize(frame.size, Image.BILINEAR)
    )
    frame.paste(ImageChops.screen(ImageChops.add(layer, soft), frame))


def draw_charge(frame: Image.Image, center: Point, sparks: list[Spark], power: float, color: Color) -> None:
    """Lumière aspirée vers `center`."""
    layer = Image.new("RGB", frame.size)
    pen = ImageDraw.Draw(layer)
    for i, s in enumerate(sparks):
        way = (power * 2.2 + i / len(sparks)) % 1  # 0 : au loin, 1 : au centre
        far, near = 330 * (1 - way) + 40, 330 * (1 - way) + 40 + 34 * way
        tint = tuple(round(v * math.sin(way * math.pi) * power) for v in (WHITE if s.white else color))
        ends = [(center[0] + math.cos(s.angle) * r, center[1] + math.sin(s.angle) * r) for r in (far, near)]
        pen.line(ends, fill=tint, width=round(s.size))
    frame.paste(ImageChops.screen(layer, frame))


def draw_ring(
    frame: Image.Image, center: Point, radius: float, width: float, color: Color, power: float
) -> None:
    """Onde de choc, dessinée deux fois plus petite : elle est floue de toute façon."""
    mask = Image.new("L", (frame.width // 2, frame.height // 2))
    x, y, radius = center[0] / 2, center[1] / 2, radius / 2
    pen = ImageDraw.Draw(mask)
    pen.ellipse(
        (x - radius, y - radius, x + radius, y + radius), outline=round(255 * power), width=round(width / 2)
    )
    mask = mask.filter(ImageFilter.GaussianBlur(max(width / 10, 1))).resize(frame.size, Image.BILINEAR)
    light(frame, mask, color, (frame.width / 2, frame.height / 2))


def pill(mask: Image.Image) -> None:
    """Remplit un masque L d'une forme aux bouts ronds."""
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), mask.height / 2, fill=255)
