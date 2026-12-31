"""Changement de tier et objectif atteint : un emblème explose, un autre prend sa place.

Montée : l'emblème tremble, se charge de lumière, puis éclate. Descente : il se fissure et tombe en morceaux.
Objectif : la barre se remplit devant l'emblème éteint, qui s'allume à 100 %.
"""

from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass

from PIL import Image, ImageOps

from . import animation as fx
from . import draw
from .draw import LOSS, MUTED, WHITE, Color

SIZE = (1000, 400)
CENTER = (264, 200)
EMBLEM = 300
TEXT_X, TEXT_WIDTH = 694, 560
CHARGE, BREAK, END = 8, 32, 74  # images : début de la charge, rupture, fin


@dataclass(frozen=True)
class Side:
    label: str
    emblem: Image.Image
    color: Color


class _Scene:
    """Le nouvel emblème qui surgit, commun à la montée et à l'objectif."""

    small_y, big_y = 118, 222

    def __init__(self, new: Side, small: str, edge: Color) -> None:
        self.new, self.edge = new, edge
        self.back = draw.canvas(400).resize(SIZE, Image.LANCZOS)
        self.new_emblem = ImageOps.contain(new.emblem, (EMBLEM, EMBLEM), Image.LANCZOS)
        self.small = fx.label(small, 46, MUTED, max_width=TEXT_WIDTH)
        self.big = fx.label(new.label, 128, new.color, 3, TEXT_WIDTH)
        self.halo, self.rays = fx.halo(385), fx.rays(360)
        self.sparks, self.charge = fx.sparks(90, 1), fx.sparks(46, 2)

    def frame(self, n: int) -> Image.Image:
        img = self.back.copy()
        rng = random.Random(n)
        if n < BREAK:
            self.before(img, n, rng)
        else:
            self.after(img, n - BREAK, rng)
        img.paste(self.edge, (0, 0, draw.EDGE, SIZE[1]))
        return img

    def before(self, img: Image.Image, n: int, rng: random.Random) -> None:
        raise NotImplementedError

    def after(self, img: Image.Image, age: int, rng: random.Random) -> None:
        dx, dy = fx.quake(rng, 16 * max(1 - age / 9, 0) + (7 if age in (9, 10) else 0))
        settle, color = fx.out(age / (END - BREAK)), self.new.color
        fx.light(img, fx.dim(self.halo, 1 - 0.4 * settle), color, CENTER)
        fx.light(
            img, fx.dim(self.rays.rotate(-26 * settle, Image.BILINEAR), 1 - 0.55 * settle), color, CENTER
        )
        for start, width in ((0, 34), (4, 14)):
            grown = fx.out((age - start) / 17)
            if 0 < grown < 1:
                fx.draw_ring(img, CENTER, 50 + 700 * grown, width * (1.2 - grown), color, 1 - grown)
        fx.draw_sparks(img, CENTER, self.sparks, age, color, 0.16)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        fx.put(
            img, self.new_emblem, at, 2.1 - 1.1 * fx.pop(age / 10), alpha=age / 2 + 0.4, white=1 - age / 12
        )
        if age >= 6:
            hit = fx.pop((age - 6) / 7)
            text = (TEXT_X + dx, self.big_y + dy)
            fx.put(img, self.big, text, 1.7 - 0.7 * hit, alpha=(age - 5) / 4, white=1 - (age - 8) / 9)
        fx.put(img, self.small, (TEXT_X, self.small_y), alpha=(age - 14) / 8)
        if age < 7:  # éclair autour de l'emblème seulement : toute la carte éblouirait en thème sombre
            fx.light(img, fx.dim(self.halo, 1 - age / 7), WHITE, CENTER)


class _RankUp(_Scene):
    def __init__(self, old: Side, new: Side, edge: Color) -> None:
        super().__init__(new, old.label, edge)
        self.old = old
        self.old_emblem = ImageOps.contain(old.emblem, (EMBLEM, EMBLEM), Image.LANCZOS)
        self.old_big = fx.label(old.label, 118, old.color, 3, TEXT_WIDTH)

    def before(self, img: Image.Image, n: int, rng: random.Random) -> None:
        power = fx.clamp((n - CHARGE) / (BREAK - CHARGE)) ** 1.5
        dx, dy = fx.quake(rng, 11 * power)
        fx.light(img, fx.dim(self.halo, 0.4 * (1 - power)), self.old.color, CENTER)
        fx.light(img, fx.dim(self.halo, 0.9 * power), self.new.color, CENTER)
        fx.draw_charge(img, CENTER, self.charge, power, self.new.color)
        fx.put(img, self.old_emblem, (CENTER[0] + dx, CENTER[1] + dy), 1 - 0.14 * power, white=0.9 * power)
        fx.put(img, self.old_big, (TEXT_X + dy / 2, 200), alpha=1 - power, white=power)


class _RankDown(_RankUp):
    LAND = 17  # le nouvel emblème touche le sol

    def __init__(self, old: Side, new: Side, edge: Color) -> None:
        super().__init__(old, new, edge)
        self.sparks = fx.sparks(34, 1)
        self.cracks = fx.cracks(self.old_emblem)
        self.shards = fx.shards(self.old_emblem)

    def before(self, img: Image.Image, n: int, rng: random.Random) -> None:
        power = fx.clamp((n - CHARGE) / (BREAK - CHARGE)) ** 1.5
        dx, dy = fx.quake(rng, 11 * power)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        fx.light(img, fx.dim(self.halo, 0.4 * (1 - power)), self.old.color, CENTER)
        fx.light(img, fx.dim(self.halo, 0.9 * power), LOSS, CENTER)
        fx.put(img, self.old_emblem, at)
        if power > 0:
            crack = self.cracks[min(int(power * len(self.cracks) * 1.3), len(self.cracks) - 1)]
            corner = (round(at[0] - crack.width / 2), round(at[1] - crack.height / 2))
            img.paste((255, 226, 214), corner, crack)
        fx.put(img, self.old_big, (TEXT_X + dy / 2, 200), alpha=1 - 0.6 * power)

    def after(self, img: Image.Image, age: int, rng: random.Random) -> None:
        since = age - self.LAND
        landed = since >= 0
        dx, dy = fx.quake(rng, 9 * max(1 - age / 5, 0) + 12 * max(1 - since / 6, 0) * landed)
        fx.light(img, fx.dim(self.halo, 0.9 * max(1 - age / 14, 0)), LOSS, CENTER)
        fx.light(img, fx.dim(self.halo, 0.45 * fx.clamp(since / 10)), self.new.color, CENTER)
        for s in self.shards:
            x = CENTER[0] + s.offset[0] + math.cos(s.angle) * 9 * age
            y = CENTER[1] + s.offset[1] + math.sin(s.angle) * 5 * age - 3 * age + 1.15 * age**2
            if y < SIZE[1] + 150:
                fx.put(img, s.image, (x, y), alpha=1 - age / 26, angle=s.spin * age)
        fx.draw_sparks(img, CENTER, self.sparks, age, LOSS, 0.7)
        if age >= 9:
            above = 1 - fx.clamp((age - 9) / (self.LAND - 9)) ** 2
            bounce = 22 * abs(math.sin(since / 5 * math.pi)) * max(1 - since / 10, 0) * landed
            fx.put(img, self.new_emblem, (CENTER[0] + dx / 2, CENTER[1] - 460 * above - bounce + dy))
            fx.put(img, self.big, (TEXT_X + dx / 2, self.big_y - 400 * above - bounce / 2 + dy))
        else:
            fx.put(img, self.old_big, (TEXT_X, 200 + age**2 * 3), alpha=0.4 - age / 20, angle=-age)
        fx.put(img, self.small, (TEXT_X, self.small_y), alpha=(since - 5) / 8)


class _Goal(_Scene):
    small_y, big_y = 92, 190
    BAR = (434, 296, 954, 322)

    def __init__(self, target: Side, title: str, edge: Color) -> None:
        super().__init__(target, title, edge)
        # L'emblème visé, éteint tant que l'objectif n'est pas atteint.
        grey = ImageOps.grayscale(self.new_emblem.convert("RGB")).point(lambda v: round(v * 0.42))
        self.locked = Image.merge("RGBA", (grey, grey, grey, self.new_emblem.getchannel("A")))
        self.name = fx.label(target.label, 60, MUTED, max_width=TEXT_WIDTH)

    def _bar(self, img: Image.Image, share: float, color: Color) -> float:
        """Barre de progression ; renvoie le bout de la partie remplie."""
        left, top, right, bottom = self.BAR
        tip = left + max((right - left) * share, bottom - top)
        for end, tint, opacity in ((right, draw.PANEL, 0.12), (tip, color, 1.0)):
            mask = Image.new("L", (round(end - left) * 2, (bottom - top) * 2))
            fx.pill(mask)
            mask = mask.resize((mask.width // 2, mask.height // 2), Image.LANCZOS)
            img.paste(tint, (left, top), fx.dim(mask, opacity))
        return tip

    def before(self, img: Image.Image, n: int, rng: random.Random) -> None:
        way = fx.clamp(n / (BREAK - 4))
        share = way**2 * (3 - 2 * way)
        dx, dy = fx.quake(rng, 9 * way**4)
        fx.light(img, fx.dim(self.halo, 0.7 * share**2), self.new.color, CENTER)
        fx.draw_charge(img, CENTER, self.charge, share**2, self.new.color)
        fx.put(img, self.locked, (CENTER[0] + dx, CENTER[1] + dy), white=0.75 * way**8)
        fx.put(img, self.name, (TEXT_X, 82))
        draw.write(
            img, (TEXT_X, 250), f"{share:.0%}", 130, WHITE, draw.TITLE, "m", scale=1
        )  # change à chaque image
        tip = self._bar(img, share, self.new.color)
        fx.light(img, fx.dim(fx.halo(70), 0.9), self.new.color, (tip, (self.BAR[1] + self.BAR[3]) / 2))

    def after(self, img: Image.Image, age: int, rng: random.Random) -> None:
        super().after(img, age, rng)
        self._bar(img, 1, self.new.color)


def animate_rank_change(old: Side, new: Side, promoted: bool, edge: Color) -> io.BytesIO:
    scene = (_RankUp if promoted else _RankDown)(old, new, edge)
    return fx.play(scene.frame, END)


def animate_goal(target: Side, title: str, edge: Color) -> io.BytesIO:
    """`title` : « Objectif atteint »."""
    return fx.play(_Goal(target, title, edge).frame, END)
