"""Effets des cartes animées (rang, objectif, pentakill, tilt, classement) : lumière, étincelles, fissures…

Une animation est un WebP : Discord le lit dans un message, sans les 256 couleurs d'un GIF. Sa première image
est l'état final, la seule visible quand les animations sont coupées.

Positions et tailles sont en unités de draw.py, le temps en battements de 40 ms (avec des décimales). Seules les
fonctions de ce fichier convertissent : SHARP pixels par unité, une image tous les STEP battements.

À garder pour les moments rares : quelques secondes de dessin, et tout ce qui bouge en permanence lasse.
"""

from __future__ import annotations

import asyncio
import io
import logging
import math
import random
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache

import discord
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import draw
from .draw import INK, TITLE, WHITE, Color

logger = logging.getLogger("botdiff.embeds.animation")

BEAT = 40  # ms
STEP = 0.75  # battements entre deux images : 33 images par seconde
SHARP = 1.5  # pixels par unité : net sur un écran HiDPI, où Discord affiche les cartes sur 1100 px
HOLD = 6000  # ms sur l'état final avant de rejouer

type Point = tuple[float, float]


def px(*units: float) -> tuple[int, ...]:
    return tuple(round(v * SHARP) for v in units)


def backdrop(height: float) -> Image.Image:
    return draw.canvas(round(height)).resize(px(draw.WIDTH, height), Image.LANCZOS)


def paint_edge(img: Image.Image, color: Color) -> None:
    img.paste(color, (0, 0, *px(draw.EDGE), img.height))


def shrink(card: Image.Image) -> Image.Image:
    """Carte de draw.py à la taille d'une animation, un peu accentuée comme dans draw.to_png."""
    size = px(card.width / draw.SCALE, card.height / draw.SCALE)
    return card.convert("RGB").resize(size, Image.LANCZOS).filter(ImageFilter.UnsharpMask(1, 40, 2))


class _Film(Image.Image):
    """Animation dont chaque image est dessinée au moment d'être encodée, puis oubliée.

    Toutes ensemble, elles prendraient plus de 100 Mo : le conteneur du bot n'en a que 256.
    """

    def __init__(self, frame: Callable[[int], Image.Image], count: int, ahead: Executor) -> None:
        super().__init__()
        self.n_frames = count
        self._frame = frame
        self._shown = -1
        self._ahead = ahead  # dessine l'image suivante pendant que celle-ci est encodée
        self._next: tuple[int, Future[Image.Image]] | None = None
        self.seek(0)

    def seek(self, n: int) -> None:
        if n != self._shown:
            ready, self._next = self._next, None
            shown = ready[1].result() if ready and ready[0] == n else self._frame(n)
            if n + 1 < self.n_frames:
                self._next = n + 1, self._ahead.submit(self._frame, n + 1)
            self.im, self._mode, self._size = shown.im, shown.mode, shown.size
            self._shown = n

    def tell(self) -> int:
        return self._shown


def play(frame: Callable[[float], Image.Image], end: int, hold: int = HOLD, quality: int = 86) -> io.BytesIO:
    """WebP de `frame(0)` à `frame(end)` (en battements), l'état final, montré aussi en premier."""
    final, fade = frame(end), (0.2, 0.45, 0.75)
    moving = math.ceil(end / STEP)

    def shown(i: int) -> Image.Image:
        n = i - 1 - len(fade)  # image de l'animation, après l'état final et son fondu
        if i == 0 or n >= moving:
            return final
        return Image.blend(final, frame(0), fade[i - 1]) if n < 0 else frame(n * STEP)

    count = 2 + len(fade) + moving
    buf = io.BytesIO()
    with ThreadPoolExecutor(1) as ahead:
        _Film(shown, count, ahead).save(
            buf,
            "WEBP",
            save_all=True,
            duration=[round(BEAT * STEP)] * (count - 1) + [hold],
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


def quake(n: float, force: float) -> Point:
    """Décalage de l'image pendant un choc : un tremblement rapide, mais sans saut d'une image à l'autre."""
    return (
        force * (0.65 * math.sin(2.3 * n) + 0.35 * math.sin(4.1 * n + 1)),
        force * (0.65 * math.sin(2.7 * n + 2) + 0.35 * math.sin(3.7 * n)),
    )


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


@lru_cache(maxsize=256)
def _dimmer(level: int) -> list[int]:
    return [round(v * level / 255) for v in range(256)]


def dim(img: Image.Image, share: float) -> Image.Image:
    return img.point(_dimmer(round(clamp(share) * 255)) * len(img.getbands()))


def mix(color: Color, other: Color, share: float) -> Color:
    red, green, blue = (round(a + (b - a) * share) for a, b in zip(color, other, strict=True))
    return red, green, blue


def light(frame: Image.Image, mask: Image.Image, color: Color, xy: Point, power: float = 1.0) -> None:
    """Ajoute de la lumière colorée : `mask` (L) dit où, `xy` est son centre."""
    if power <= 0:
        return
    left, top = round(xy[0] * SHARP - mask.width / 2), round(xy[1] * SHARP - mask.height / 2)
    area = (
        max(left, 0),
        max(top, 0),
        min(left + mask.width, frame.width),
        min(top + mask.height, frame.height),
    )
    if area[0] >= area[2] or area[1] >= area[3]:
        return
    part = mask.crop((area[0] - left, area[1] - top, area[2] - left, area[3] - top))
    tint = Image.merge("RGB", [dim(part, channel / 255 * clamp(power)) for channel in color])
    frame.paste(ImageChops.screen(frame.crop(area), tint), area[:2])


# Le contour sombre d'un texte ne doit pas blanchir avec lui.
_BRIGHT = [min(max(v - 24, 0) * 5, 255) for v in range(256)]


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
        colors.paste(WHITE, (0, 0), dim(colors.convert("L").point(_BRIGHT), white))
    if alpha < 1:
        mask = dim(mask, alpha)
    corner = (round(xy[0] * SHARP - sprite.width / 2), round(xy[1] * SHARP - sprite.height / 2))
    frame.paste(colors, corner, mask)


def shine(frame: Image.Image, sprite: Image.Image, xy: Point, way: float, power: float = 0.75) -> None:
    """Reflet qui traverse une image posée en `xy`, de gauche (0) à droite (1)."""
    if not 0 < way < 1:
        return
    width, height = sprite.size
    band = Image.new("L", (width // 4, height // 4))
    x, slant, half = (way * 1.5 - 0.25) * band.width, band.height * 0.25, band.width * 0.055
    ImageDraw.Draw(band).polygon(
        [
            (x + slant - half, 0),
            (x + slant + half, 0),
            (x - slant + half, band.height),
            (x - slant - half, band.height),
        ],
        fill=255,
    )
    band = band.filter(ImageFilter.GaussianBlur(half / 2)).resize(sprite.size, Image.BILINEAR)
    light(frame, ImageChops.multiply(band, sprite.getchannel("A")), WHITE, xy, power)


def aura(sprite: Image.Image, blur: float) -> Image.Image:
    """Lueur de la forme d'une image, pour `light` : elle déborde tout autour."""
    pad = round(blur * SHARP * 2.5)
    mask = Image.new("L", (sprite.width + 2 * pad, sprite.height + 2 * pad))
    mask.paste(sprite.getchannel("A"), (pad, pad))
    small = mask.resize((mask.width // 4, mask.height // 4), Image.BOX)
    return small.filter(ImageFilter.GaussianBlur(blur * SHARP / 4)).resize(mask.size, Image.BICUBIC)


def halo(radius: float) -> Image.Image:
    """Lumière qui s'éteint en douceur, sans bord visible."""
    # radial_gradient vaut 0 au centre et 181 au bord du cercle inscrit.
    falloff = [round(255 * max(1 - v / 181, 0) ** 2.1) for v in range(256)]
    size = 2 * px(radius)[0]
    return Image.radial_gradient("L").point(falloff).resize((size, size), Image.BICUBIC)


@dataclass(frozen=True)
class Rays:
    """Deux couronnes de rayons, qui tournent en sens inverse. Gardées petites : elles sont floues."""

    layers: tuple[Image.Image, Image.Image]
    fade: Image.Image

    def at(self, angle: float) -> Image.Image:
        wide, thin = self.layers
        turned = ImageChops.lighter(
            wide.rotate(-angle, Image.BILINEAR), dim(thin.rotate(angle * 0.7, Image.BILINEAR), 0.6)
        )
        return ImageChops.multiply(turned, self.fade).resize(
            (self.fade.width * 3, self.fade.height * 3), Image.BILINEAR
        )


def rays(radius: float, count: int = 12) -> Rays:
    """Rayons de lumière, éteints vers l'extérieur."""
    small, layers = px(radius)[0] // 3, []
    for number, (low, high), blur, seed in ((count, (3, 7), 3, 3), (count + 7, (1, 2.5), 1.5, 8)):
        mask = Image.new("L", (2 * small, 2 * small))
        pen, rng = ImageDraw.Draw(mask), random.Random(seed)
        for i in range(number):
            middle, half = 360 * (i + rng.uniform(-0.25, 0.25)) / number, rng.uniform(low, high)
            box = (-small, -small, 3 * small, 3 * small)
            pen.pieslice(box, middle - half, middle + half, fill=round(rng.uniform(150, 255)))
        layers.append(mask.filter(ImageFilter.GaussianBlur(blur)))
    fade = halo(radius).resize((2 * small, 2 * small), Image.BILINEAR)
    return Rays((layers[0], layers[1]), fade)


def label(text: str, size: int, color: Color, stroke: int = 0, max_width: float = 960) -> Image.Image:
    """Texte seul, sur fond transparent, prêt à être agrandi. Avec contour : dégradé clair vers le haut."""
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
    fill = Image.new("RGB", area, color)
    if stroke:
        box = mask.getbbox() or (0, 0, *area)
        size_px = (area[0], max(box[3] - box[1], 1))
        shading = Image.linear_gradient("L").resize(size_px, Image.BILINEAR)
        tint = Image.composite(
            Image.new("RGB", size_px, mix(color, INK, 0.16)),
            Image.new("RGB", size_px, mix(color, WHITE, 0.36)),
            shading,
        )
        fill.paste(tint, (0, box[1]))
    out.paste(fill, (0, 0), mask.getchannel(0))
    return out.resize((round(area[0] * SHARP / scale), round(area[1] * SHARP / scale)), Image.LANCZOS)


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
            ImageDraw.Draw(mask).line(path[: step + 1], fill=255, width=px(3.4)[0], joint="curve")
        out.append(ImageChops.multiply(mask, emblem.getchannel("A")))
    return out


@dataclass(frozen=True)
class Shard:
    image: Image.Image
    offset: Point  # depuis le centre de l'image entière
    angle: float  # direction où il part
    spin: float  # degrés par battement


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
            offset = (((box[0] + box[2]) / 2 - x) / SHARP, ((box[1] + box[3]) / 2 - y) / SHARP)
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


@lru_cache(maxsize=1)
def _streak() -> Image.Image:
    """Trait de lumière horizontal : tête vive à droite, traîne effilée à gauche."""
    img = Image.new("L", (128, 32))
    pen = ImageDraw.Draw(img)
    for x in range(6, 116):
        way = (x - 6) / 110
        half = 1 + 4 * way
        pen.line((x, 16 - half, x, 16 + half), fill=round(255 * way**1.6))
    pen.ellipse((110, 11, 120, 21), fill=255)
    return img.filter(ImageFilter.GaussianBlur(2.2))


def _beam(frame: Image.Image, tail: Point, head: Point, size: float, color: Color, power: float) -> None:
    """Un trait de `tail` à `head`, avec un cœur presque blanc."""
    if power <= 0.02:
        return
    dx, dy = head[0] - tail[0], head[1] - tail[1]
    long, thick = max(px(math.hypot(dx, dy) + 2 * size)[0], 3), max(px(size * 3)[0], 3)
    mask = _streak().resize((long, thick), Image.BILINEAR)
    mask = mask.rotate(-math.degrees(math.atan2(dy, dx)), Image.BICUBIC, expand=True)
    light(frame, mask, mix(color, WHITE, 0.35), ((tail[0] + head[0]) / 2, (tail[1] + head[1]) / 2), power)


def draw_sparks(
    frame: Image.Image, center: Point, sparks: list[Spark], age: float, color: Color, gravity: float
) -> None:
    """Éclats projetés depuis `center` : un trait dans le sens du mouvement."""
    for s in sparks:
        left = 1 - age / s.life
        if left <= 0 or age <= 0.5:  # tous au même endroit : une tache blanche
            continue

        def at(when: float, s: Spark = s) -> Point:
            reach = s.speed * 11 * (1 - math.exp(-when / 11))
            fall = gravity * when**2
            return center[0] + math.cos(s.angle) * reach * 1.25, center[1] + math.sin(s.angle) * reach + fall

        tint = WHITE if s.white else color
        _beam(frame, at(max(age - 1.8, 0)), at(age), s.size * (0.6 + left), tint, left**0.7)


def draw_charge(frame: Image.Image, center: Point, sparks: list[Spark], power: float, color: Color) -> None:
    """Lumière aspirée vers `center`."""
    for i, s in enumerate(sparks):
        way = (power * 2.2 + i / len(sparks)) % 1  # 0 : au loin, 1 : au centre
        near = 330 * (1 - way) + 40
        far = near + 20 + 50 * way
        tail, head = (
            (center[0] + math.cos(s.angle) * r, center[1] + math.sin(s.angle) * r) for r in (far, near)
        )
        _beam(frame, tail, head, s.size, WHITE if s.white else color, math.sin(way * math.pi) * power)


def draw_ring(
    frame: Image.Image, center: Point, radius: float, width: float, color: Color, power: float
) -> None:
    """Onde de choc : un bord net et une lueur, dessinés plus petits puis agrandis."""
    small = 3
    mask = Image.new("L", (frame.width // small, frame.height // small))
    x, y, reach = (v * SHARP / small for v in (*center, radius))
    pen = ImageDraw.Draw(mask)
    thick = max(round(width * SHARP / small), 1)
    pen.ellipse((x - reach, y - reach, x + reach, y + reach), outline=150, width=thick)
    mask = mask.filter(ImageFilter.GaussianBlur(max(thick / 2, 1)))
    core = Image.new("L", mask.size)
    ImageDraw.Draw(core).ellipse((x - reach, y - reach, x + reach, y + reach), outline=255, width=2)
    mask = ImageChops.lighter(mask, core.filter(ImageFilter.GaussianBlur(1.1)))
    middle = (frame.width / SHARP / 2, frame.height / SHARP / 2)
    light(frame, mask.resize(frame.size, Image.BICUBIC), mix(color, WHITE, 0.25), middle, power)


def pill(mask: Image.Image) -> None:
    """Remplit un masque L d'une forme aux bouts ronds."""
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), mask.height / 2, fill=255)
