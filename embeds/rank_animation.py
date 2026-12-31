"""Animation d'un changement de tier : l'ancien emblème explose et le nouveau prend sa place.

Montée : l'emblème tremble, se charge de lumière, puis éclate. Descente : il se fissure et tombe en morceaux.
WebP animé : Discord le lit dans un embed, sans les 256 couleurs d'un GIF. La première image est l'état final,
la seule visible quand les animations sont coupées.

Un pixel par unité de draw.py : Discord affiche la carte en 550 px, et elle doit rester légère.
"""

from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import draw
from .draw import INK, LOSS, MUTED, TITLE, WHITE, Color

SIZE = (1000, 400)
CENTER = (264, 200)
EMBLEM = 300
TEXT_X, TEXT_WIDTH = 694, 560
FRAME = 40  # ms
CHARGE, BREAK, END = 8, 32, 74  # images : début de la charge, rupture, fin
HOLD = 6000  # ms sur l'état final avant de rejouer


@dataclass(frozen=True)
class Side:
    label: str
    emblem: Image.Image
    color: Color


@dataclass(frozen=True)
class Spark:
    angle: float
    speed: float
    size: float
    life: float
    white: bool


def _clamp(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def _out(x: float) -> float:
    return 1 - (1 - _clamp(x)) ** 3


def _pop(x: float) -> float:
    """De 0 à 1, en dépassant un peu avant de se poser."""
    x = _clamp(x) - 1
    return 1 + 2.7 * x**3 + 1.7 * x**2


def _dim(img: Image.Image, share: float) -> Image.Image:
    return img.point(lambda v: round(v * _clamp(share)))


def _light(frame: Image.Image, mask: Image.Image, color: Color, xy: tuple[float, float]) -> None:
    """Ajoute de la lumière colorée : `mask` (L) dit où, `xy` est son centre."""
    left, top = round(xy[0] - mask.width / 2), round(xy[1] - mask.height / 2)
    area = (max(left, 0), max(top, 0), min(left + mask.width, SIZE[0]), min(top + mask.height, SIZE[1]))
    if area[0] >= area[2] or area[1] >= area[3]:
        return
    part = mask.crop((area[0] - left, area[1] - top, area[2] - left, area[3] - top))
    tint = Image.merge("RGB", [_dim(part, channel / 255) for channel in color])
    frame.paste(ImageChops.screen(frame.crop(area), tint), area[:2])


def _put(
    frame: Image.Image,
    sprite: Image.Image,
    xy: tuple[float, float],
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
        colors = Image.blend(colors, Image.new("RGB", colors.size, WHITE), _clamp(white))
    if alpha < 1:
        mask = _dim(mask, alpha)
    frame.paste(colors, (round(xy[0] - sprite.width / 2), round(xy[1] - sprite.height / 2)), mask)


def _halo(radius: int) -> Image.Image:
    mask = ImageOps.invert(Image.radial_gradient("L")).point(lambda v: round(max(v - 75, 0) / 180 * 255))
    return mask.resize((2 * radius, 2 * radius), Image.BICUBIC)


def _rays(radius: int, count: int = 14) -> Image.Image:
    """Rayons de lumière, éteints vers l'extérieur."""
    mask = Image.new("L", (2 * radius, 2 * radius))
    pen, rng = ImageDraw.Draw(mask), random.Random(3)
    for i in range(count):
        middle, half = 360 * i / count, rng.uniform(3, 8)
        pen.pieslice((-radius, -radius, 3 * radius, 3 * radius), middle - half, middle + half, fill=255)
    return ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(4)), _halo(radius))


def _label(text: str, size: int, color: Color, stroke: int = 0) -> Image.Image:
    """Texte seul, sur fond transparent, prêt à être agrandi."""
    text, size = draw.fit(text.upper(), size, TITLE, TEXT_WIDTH)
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


def _cracks(emblem: Image.Image) -> list[Image.Image]:
    """Fissures de plus en plus longues, limitées à l'emblème."""
    rng, steps = random.Random(5), 5
    paths = []
    for i in range(7):
        angle, x, y = i * math.tau / 7 + rng.uniform(-0.3, 0.3), emblem.width / 2, emblem.height / 2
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


def _shards(emblem: Image.Image, count: int = 11) -> list[tuple[Image.Image, float, float]]:
    """L'emblème coupé en parts : (morceau, angle de départ, vitesse de rotation)."""
    rng, out = random.Random(9), []
    cuts = [360 * (i + rng.uniform(-0.3, 0.3)) / count for i in range(count)]
    for start, end in zip(cuts, [*cuts[1:], cuts[0] + 360], strict=True):
        mask = Image.new("L", emblem.size)
        far = emblem.width
        box = (
            emblem.width / 2 - far,
            emblem.height / 2 - far,
            emblem.width / 2 + far,
            emblem.height / 2 + far,
        )
        ImageDraw.Draw(mask).pieslice(box, start, end, fill=255)
        piece = emblem.copy()
        piece.putalpha(ImageChops.multiply(mask, emblem.getchannel("A")))
        out.append((piece, math.radians((start + end) / 2), rng.uniform(-9, 9)))
    return out


def _sparks(count: int, seed: int) -> list[Spark]:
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


def _draw_sparks(frame: Image.Image, sparks: list[Spark], age: float, color: Color, gravity: float) -> None:
    """Éclats projetés depuis l'emblème : un trait dans le sens du mouvement."""
    layer = Image.new("RGB", SIZE)
    pen = ImageDraw.Draw(layer)
    for s in sparks:
        left = 1 - age / s.life
        if left <= 0:
            continue

        def at(when: float, s: Spark = s) -> tuple[float, float]:
            reach = s.speed * 11 * (1 - math.exp(-when / 11))
            fall = gravity * when**2
            return CENTER[0] + math.cos(s.angle) * reach * 1.25, CENTER[1] + math.sin(s.angle) * reach + fall

        tint = tuple(round(v * left) for v in (WHITE if s.white else color))
        pen.line((at(max(age - 1.6, 0)), at(age)), fill=tint, width=max(round(s.size * (0.5 + left)), 1))
    soft = (
        layer.resize((SIZE[0] // 4, SIZE[1] // 4))
        .filter(ImageFilter.GaussianBlur(3))
        .resize(SIZE, Image.BILINEAR)
    )
    frame.paste(ImageChops.screen(ImageChops.add(layer, soft), frame))


def _draw_charge(frame: Image.Image, sparks: list[Spark], power: float, color: Color) -> None:
    """Lumière aspirée vers l'emblème."""
    layer = Image.new("RGB", SIZE)
    pen = ImageDraw.Draw(layer)
    for i, s in enumerate(sparks):
        way = (power * 2.2 + i / len(sparks)) % 1  # 0 : au loin, 1 : au centre
        far, near = 330 * (1 - way) + 40, 330 * (1 - way) + 40 + 34 * way
        tint = tuple(round(v * math.sin(way * math.pi) * power) for v in (WHITE if s.white else color))
        ends = [(CENTER[0] + math.cos(s.angle) * r, CENTER[1] + math.sin(s.angle) * r) for r in (far, near)]
        pen.line(ends, fill=tint, width=round(s.size))
    frame.paste(ImageChops.screen(layer, frame))


def _draw_ring(frame: Image.Image, radius: float, width: float, color: Color, power: float) -> None:
    """Onde de choc, dessinée deux fois plus petite : elle est floue de toute façon."""
    mask = Image.new("L", (SIZE[0] // 2, SIZE[1] // 2))
    x, y, radius = CENTER[0] / 2, CENTER[1] / 2, radius / 2
    pen = ImageDraw.Draw(mask)
    pen.ellipse(
        (x - radius, y - radius, x + radius, y + radius), outline=round(255 * power), width=round(width / 2)
    )
    mask = mask.filter(ImageFilter.GaussianBlur(max(width / 10, 1))).resize(SIZE, Image.BILINEAR)
    _light(frame, mask, color, (SIZE[0] / 2, SIZE[1] / 2))


class _Scene:
    def __init__(self, old: Side, new: Side, promoted: bool, edge: Color) -> None:
        self.old, self.new, self.promoted, self.edge = old, new, promoted, edge
        self.back = draw.canvas(400).resize(SIZE, Image.LANCZOS)
        side = EMBLEM
        self.old_emblem = ImageOps.contain(old.emblem, (side, side), Image.LANCZOS)
        self.new_emblem = ImageOps.contain(new.emblem, (side, side), Image.LANCZOS)
        self.old_big = _label(old.label, 118, old.color, 3)
        self.old_small = _label(old.label, 46, MUTED)
        self.new_big = _label(new.label, 128, new.color, 3)
        self.halo, self.rays = _halo(385), _rays(360)
        self.sparks, self.charge = _sparks(90 if promoted else 34, 1), _sparks(46, 2)
        self.cracks = [] if promoted else _cracks(self.old_emblem)
        self.shards = [] if promoted else _shards(self.old_emblem)

    def frame(self, n: int) -> Image.Image:
        img = self.back.copy()
        rng = random.Random(n)
        if n < BREAK:
            self._before(img, n, rng)
        elif self.promoted:
            self._rise(img, n - BREAK, rng)
        else:
            self._fall(img, n - BREAK, rng)
        img.paste(self.edge, (0, 0, draw.EDGE, SIZE[1]))
        return img

    def _before(self, img: Image.Image, n: int, rng: random.Random) -> None:
        power = _clamp((n - CHARGE) / (BREAK - CHARGE)) ** 1.5
        shake = 11 * power
        at = (CENTER[0] + rng.uniform(-shake, shake), CENTER[1] + rng.uniform(-shake, shake))
        light = self.new.color if self.promoted else LOSS
        _light(img, _dim(self.halo, 0.4 * (1 - power)), self.old.color, CENTER)
        _light(img, _dim(self.halo, 0.9 * power), light, CENTER)
        text = (TEXT_X + rng.uniform(-shake, shake) / 2, 200)
        if self.promoted:
            _draw_charge(img, self.charge, power, light)
            _put(img, self.old_emblem, at, 1 - 0.14 * power, white=0.9 * power)
            _put(img, self.old_big, text, alpha=1 - power, white=power)
            return
        _put(img, self.old_emblem, at)
        if power > 0:
            crack = self.cracks[min(int(power * len(self.cracks) * 1.3), len(self.cracks) - 1)]
            img.paste(
                (255, 226, 214), (round(at[0] - crack.width / 2), round(at[1] - crack.height / 2)), crack
            )
        _put(img, self.old_big, text, alpha=1 - 0.6 * power)

    def _rise(self, img: Image.Image, age: int, rng: random.Random) -> None:
        shake = 16 * max(1 - age / 9, 0) + (7 if age in (9, 10) else 0)
        jolt = (rng.uniform(-shake, shake), rng.uniform(-shake, shake))
        at = (CENTER[0] + jolt[0], CENTER[1] + jolt[1])
        settle = _out(age / (END - BREAK))
        _light(img, _dim(self.halo, 1 - 0.4 * settle), self.new.color, CENTER)
        _light(
            img,
            _dim(self.rays.rotate(-26 * settle, Image.BILINEAR), 1 - 0.55 * settle),
            self.new.color,
            CENTER,
        )
        for start, width in ((0, 34), (4, 14)):
            grown = _out((age - start) / 17)
            if 0 < grown < 1:
                _draw_ring(img, 50 + 700 * grown, width * (1.2 - grown), self.new.color, 1 - grown)
        _draw_sparks(img, self.sparks, age, self.new.color, 0.16)
        _put(img, self.new_emblem, at, 2.1 - 1.1 * _pop(age / 10), alpha=age / 2 + 0.4, white=1 - age / 12)
        if age >= 6:
            hit = _pop((age - 6) / 7)
            text = (TEXT_X + jolt[0], 222 + jolt[1])
            _put(img, self.new_big, text, 1.7 - 0.7 * hit, alpha=(age - 5) / 4, white=1 - (age - 8) / 9)
        _put(img, self.old_small, (TEXT_X, 118), alpha=(age - 14) / 8)
        if (
            age < 7
        ):  # éclair autour de l'emblème seulement : toute la carte en blanc éblouirait en thème sombre
            _light(img, _dim(self.halo, 1 - age / 7), WHITE, CENTER)

    def _fall(self, img: Image.Image, age: int, rng: random.Random) -> None:
        land = 17  # le nouvel emblème touche le sol
        shake = 9 * max(1 - age / 5, 0) + 12 * max(1 - (age - land) / 6, 0) * (age >= land)
        jolt = (rng.uniform(-shake, shake) / 2, rng.uniform(-shake, shake))
        _light(img, _dim(self.halo, 0.9 * max(1 - age / 14, 0)), LOSS, CENTER)
        _light(img, _dim(self.halo, 0.45 * _clamp((age - land) / 10)), self.new.color, CENTER)
        for piece, angle, spin in self.shards:
            x = CENTER[0] + math.cos(angle) * 9 * age
            y = CENTER[1] + math.sin(angle) * 5 * age - 3 * age + 1.15 * age**2
            if y < SIZE[1] + 300:
                _put(img, piece, (x, y), alpha=1 - age / 26, angle=spin * age)
        _draw_sparks(img, self.sparks, age, LOSS, 0.7)
        if age >= 9:
            drop = _clamp((age - 9) / (land - 9)) ** 2
            bounce = (
                22 * abs(math.sin((age - land) / 5 * math.pi)) * max(1 - (age - land) / 10, 0) * (age >= land)
            )
            at = (CENTER[0] + jolt[0], CENTER[1] - 460 * (1 - drop) - bounce + jolt[1])
            _put(img, self.new_emblem, at)
            _put(img, self.new_big, (TEXT_X + jolt[0], 222 - 400 * (1 - drop) - bounce / 2 + jolt[1]))
        else:
            slip = age**2 * 3
            _put(img, self.old_big, (TEXT_X, 200 + slip), alpha=0.4 - age / 20, angle=-age)
        _put(img, self.old_small, (TEXT_X, 118), alpha=(age - land - 5) / 8)


def render_frames(old: Side, new: Side, promoted: bool, edge: Color) -> tuple[list[Image.Image], list[int]]:
    """Les images et leur durée en ms, l'état final en premier."""
    scene = _Scene(old, new, promoted, edge)
    final = scene.frame(END)
    start = scene.frame(0)
    fade = [Image.blend(final, start, share) for share in (0.35, 0.7)]
    frames = [final, *fade, *(scene.frame(n) for n in range(END)), final]
    return frames, [FRAME] * (len(frames) - 1) + [HOLD]


def animate(old: Side, new: Side, promoted: bool, edge: Color) -> io.BytesIO:
    frames, durations = render_frames(old, new, promoted, edge)
    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        quality=82,
        method=2,
    )
    buf.seek(0)
    return buf
