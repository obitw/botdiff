"""Changement de tier et objectif atteint : un emblème explose, un autre prend sa place.

Montée : l'emblème tremble, se charge de lumière, puis éclate ; le champion joué passe du gris à la couleur.
Descente : il se fissure et tombe en morceaux, et le champion finit en gris, comme sur l'écran de mort.
Objectif : la barre se remplit devant l'emblème éteint, qui s'allume à 100 %.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageEnhance, ImageOps

from . import animation as fx
from . import draw
from .draw import INK, LOSS, MUTED, WHITE, Color

WIDTH, HEIGHT = 1000, 400
CENTER = (232, 200)
EMBLEM = 296
TEXT_X, TEXT_WIDTH = 700, 540
BLOOD: Color = (226, 38, 50)  # le rouge des défaites, plus profond : en lumière, il virerait au rose
CHARGE, BREAK, END = 8, 32, 76  # battements : début de la charge, rupture, fin


@dataclass(frozen=True)
class Side:
    label: str
    emblem: Image.Image
    color: Color


class _Champion:
    """Illustration du champion à droite, fondue vers la gauche et vers le bas, où passent les textes."""

    LEFT = 330
    ZOOM = 1.14

    def __init__(self, art: Image.Image) -> None:
        self.size = fx.px(WIDTH - self.LEFT, HEIGHT)
        ready = (round(self.size[0] * self.ZOOM), round(self.size[1] * self.ZOOM))
        self.color = ImageOps.fit(art.convert("RGB"), ready, Image.LANCZOS, centering=(0.5, 0.1))
        grey = ImageOps.grayscale(self.color).convert("RGB")
        self.grey = Image.blend(grey, Image.new("RGB", ready, INK), 0.45)
        across = Image.linear_gradient("L").rotate(90).resize(self.size, Image.BICUBIC)
        down = Image.linear_gradient("L").resize(self.size, Image.BICUBIC)
        self.mask = ImageChops.multiply(
            across.point([round(min(v * 1.9, 255)) for v in range(256)]),
            down.point([round(255 * min(max(1.12 - v / 255, 0) * 1.5, 1) ** 1.2) for v in range(256)]),
        )

    def paste(self, img: Image.Image, color: float, zoom: float, shake: fx.Point = (0, 0)) -> None:
        """`color` : du gris (0) à la couleur (1). `zoom` : de près (1) à l'image entière (0)."""
        full = self.color.size
        share = 1 - (1 - 1 / self.ZOOM) * fx.clamp(zoom)
        width, height = full[0] * share, full[1] * share
        # Le visage est en haut de l'illustration : on se rapproche de lui, pas du milieu.
        left = min(max((full[0] - width) / 2 - shake[0], 0), full[0] - width)
        top = min(max((full[1] - height) * 0.3 - shake[1], 0), full[1] - height)
        box = (left, top, left + width, top + height)
        if color <= 0 or color >= 1:
            view = (self.color if color >= 1 else self.grey).resize(self.size, Image.BILINEAR, box)
        else:
            view = Image.blend(self.grey, self.color, color).resize(self.size, Image.BILINEAR, box)
        img.paste(view, (img.width - self.size[0], 0), self.mask)


class _Scene:
    """Le nouvel emblème qui surgit, commun à la montée et à l'objectif."""

    def __init__(self, new: Side, small: str, edge: Color, art: Image.Image | None) -> None:
        self.new, self.edge = new, edge
        self.back = fx.backdrop(HEIGHT)
        self.champion = _Champion(art) if art is not None else None
        # Avec un champion, les textes laissent la place à son visage.
        self.small_y, self.big_y, self.old_y = (236, 322, 312) if art is not None else (118, 222, 200)
        self.new_emblem = _emblem(new.emblem)
        self.small = fx.label(small, 44, MUTED, 2, TEXT_WIDTH)
        self.big = fx.label(new.label, 124, new.color, 3, TEXT_WIDTH)
        self.halo, self.rays = fx.halo(430), fx.rays(400)
        self.emblem_aura, self.text_aura = fx.aura(self.new_emblem, 16), fx.aura(self.big, 14)
        self.sparks, self.charge = fx.sparks(90, 1), fx.sparks(46, 2)

    def frame(self, n: float) -> Image.Image:
        img = self.back.copy()
        if n < BREAK:
            self.before(img, n)
        else:
            self.after(img, n - BREAK)
        fx.paint_edge(img, self.edge)
        return img

    def before(self, img: Image.Image, n: float) -> None:
        raise NotImplementedError

    def backlight(self, img: Image.Image, color: float, zoom: float, shake: fx.Point = (0, 0)) -> None:
        if self.champion is not None:
            self.champion.paste(img, color, zoom, shake)

    def after(self, img: Image.Image, age: float) -> None:
        dx, dy = fx.quake(age, 16 * max(1 - age / 10, 0) ** 1.5)
        settle, color = fx.out(age / (END - BREAK)), self.new.color
        self.backlight(img, fx.out((age + 1) / 7), 1 - fx.out(age / 26), (dx, dy))
        fx.light(img, self.halo, color, CENTER, 0.95 - 0.45 * settle)
        fx.light(img, self.rays.at(34 * settle), color, CENTER, 0.85 - 0.45 * settle)
        for start, width in ((0, 30), (4, 12)):
            grown = fx.out((age - start) / 18)
            if 0 < grown < 1:
                fx.draw_ring(img, CENTER, 50 + 800 * grown, width * (1.2 - grown), color, (1 - grown) ** 0.8)
        fx.draw_sparks(img, CENTER, self.sparks, age, color, 0.16)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        fx.light(img, self.emblem_aura, color, at, 0.75 * fx.clamp((age - 5) / 8))
        fx.put(img, self.new_emblem, at, 2 - fx.pop(age / 10), alpha=age / 2 + 0.4, white=1 - age / 11)
        fx.shine(img, self.new_emblem, at, (age - 19) / 13)
        if age >= 6:
            hit = fx.pop((age - 6) / 7)
            text = (TEXT_X + dx, self.big_y + dy)
            fx.light(img, self.text_aura, color, text, 0.5 * fx.clamp((age - 12) / 6))
            fx.put(img, self.big, text, 1.7 - 0.7 * hit, alpha=(age - 5) / 4, white=1 - (age - 8) / 8)
            fx.shine(img, self.big, text, (age - 23) / 13, 0.6)
        fx.put(
            img, self.small, (TEXT_X, self.small_y + 14 * (1 - fx.out((age - 14) / 9))), alpha=(age - 14) / 7
        )
        if age < 7:  # éclair autour de l'emblème seulement : toute la carte éblouirait en thème sombre
            fx.light(img, self.halo, WHITE, CENTER, (1 - age / 7) ** 1.3)


def _emblem(emblem: Image.Image) -> Image.Image:
    size = fx.px(EMBLEM, EMBLEM)
    return ImageOps.contain(emblem, (size[0], size[1]), Image.LANCZOS)


class _RankUp(_Scene):
    def __init__(self, old: Side, new: Side, edge: Color, art: Image.Image | None) -> None:
        super().__init__(new, old.label, edge, art)
        self.old = old
        self.old_emblem = _emblem(old.emblem)
        self.old_big = fx.label(old.label, 112, old.color, 3, TEXT_WIDTH)

    def before(self, img: Image.Image, n: float) -> None:
        power = fx.clamp((n - CHARGE) / (BREAK - CHARGE)) ** 1.5
        dx, dy = fx.quake(n, 10 * power)
        self.backlight(img, 0, power)
        fx.light(img, self.halo, self.old.color, CENTER, 0.5 * (1 - power))
        fx.light(img, self.halo, self.new.color, CENTER, power)
        fx.draw_charge(img, CENTER, self.charge, power, self.new.color)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        fx.light(img, self.emblem_aura, self.new.color, at, power)
        fx.put(img, self.old_emblem, at, 1 - 0.14 * power, white=0.95 * power)
        fx.put(img, self.old_big, (TEXT_X + dy / 2, self.old_y), alpha=1 - power, white=power)


class _RankDown(_RankUp):
    LAND = 17  # le nouvel emblème touche le sol

    def __init__(self, old: Side, new: Side, edge: Color, art: Image.Image | None) -> None:
        super().__init__(old, new, edge, art)
        self.sparks = fx.sparks(44, 1)
        self.dust = fx.sparks(26, 6)
        self.cracks = fx.cracks(self.old_emblem)
        self.shards = fx.shards(self.old_emblem, 15)

    def before(self, img: Image.Image, n: float) -> None:
        power = fx.clamp((n - CHARGE) / (BREAK - CHARGE)) ** 1.5
        dx, dy = fx.quake(n, 10 * power)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        self.backlight(img, 1 - 0.35 * power, 0.6 * power)
        fx.light(img, self.halo, self.old.color, CENTER, 0.5 * (1 - power))
        fx.light(img, self.halo, BLOOD, CENTER, power)
        fx.put(img, self.old_emblem, at)
        if power > 0:
            crack = self.cracks[min(int(power * len(self.cracks) * 1.3), len(self.cracks) - 1)]
            fx.light(img, crack, (255, 210, 190), at)
        fx.put(img, self.old_big, (TEXT_X + dy / 2, self.old_y), alpha=1 - 0.6 * power)

    def after(self, img: Image.Image, age: float) -> None:
        since = age - self.LAND
        landed = since >= 0
        dx, dy = fx.quake(age, 9 * max(1 - age / 5, 0) + 13 * max(1 - since / 7, 0) * landed)
        self.backlight(img, 0.65 * (1 - fx.out(age / 12)), 0.6 * (1 - fx.out(age / 26)), (dx, dy))
        fx.light(img, self.halo, BLOOD, CENTER, 0.95 * max(1 - age / 16, 0))
        fx.light(img, self.halo, self.new.color, CENTER, 0.5 * fx.clamp(since / 10))
        for s in self.shards:
            x = CENTER[0] + s.offset[0] + math.cos(s.angle) * 9 * age
            y = CENTER[1] + s.offset[1] + math.sin(s.angle) * 5 * age - 3 * age + 1.15 * age**2
            if y < HEIGHT + 150:
                fx.put(img, s.image, (x, y), alpha=1 - age / 26, angle=s.spin * age)
        fx.draw_sparks(img, CENTER, self.sparks, age, LOSS, 0.7)
        if age >= 9:
            fall = fx.clamp((age - 9) / (self.LAND - 9))
            bounce = 22 * abs(math.sin(since / 5 * math.pi)) * max(1 - since / 10, 0) * landed
            # Flou de vitesse : des copies pâles au-dessus, tant que ça tombe.
            for late in (0.16, 0.08, 0.0) if fall < 1 else (0.0,):
                above, alpha = 1 - max(fall - late, 0) ** 2, 0.25 if late else 1.0
                emblem = (CENTER[0] + dx / 2, CENTER[1] - 460 * above - bounce + dy)
                fx.put(img, self.new_emblem, emblem, alpha=alpha)
                text = (TEXT_X + dx / 2, self.big_y - 460 * above - bounce / 2 + dy)
                fx.put(img, self.big, text, alpha=alpha)
            if landed:  # poussière soulevée par le choc
                fx.draw_sparks(img, (CENTER[0], CENTER[1] + 120), self.dust, since, self.new.color, 0.12)
        else:
            fx.put(img, self.old_big, (TEXT_X, self.old_y + age**2 * 3), alpha=0.4 - age / 20, angle=-age)
        fx.put(img, self.small, (TEXT_X, self.small_y), alpha=(since - 5) / 8)


class _Goal(_Scene):
    def __init__(self, target: Side, title: str, edge: Color, art: Image.Image | None) -> None:
        super().__init__(target, title, edge, art)
        if art is not None:
            self.small_y, self.big_y, bar, self.name_y, self.share_y = 200, 274, 346, 184, 306
        else:
            self.small_y, self.big_y, bar, self.name_y, self.share_y = 92, 190, 296, 82, 250
        self.big = fx.label(target.label, 112, target.color, 3, TEXT_WIDTH)
        self.text_aura = fx.aura(self.big, 14)
        self.bar = (TEXT_X - 262, bar, TEXT_X + 262, bar + 24)
        # L'emblème visé, éteint tant que l'objectif n'est pas atteint.
        grey = ImageOps.grayscale(self.new_emblem.convert("RGB"))
        dark = ImageEnhance.Brightness(grey).enhance(0.45)
        self.locked = Image.merge("RGBA", (dark, dark, dark, self.new_emblem.getchannel("A")))
        self.name = fx.label(target.label, 54, MUTED, 2, TEXT_WIDTH)
        self.tip = fx.halo(80)

    def _bar(self, img: Image.Image, share: float) -> float:
        """Barre de progression ; renvoie le bout de la partie remplie."""
        left, top, right, bottom = self.bar
        color, tip = self.new.color, left + max((right - left) * share, bottom - top)
        for end, tint, opacity in ((right, draw.PANEL, 0.16), (tip, color, 1.0)):
            width, height = fx.px(end - left, bottom - top)
            mask = Image.new("L", (width * 2, height * 2))
            fx.pill(mask)
            mask = mask.resize((width, height), Image.LANCZOS)
            fill = Image.new("RGB", mask.size, tint)
            if opacity == 1:  # un reflet sur le haut de la partie remplie
                shade = Image.linear_gradient("L").resize(mask.size, Image.BILINEAR)
                fill = Image.composite(fill, Image.new("RGB", mask.size, fx.mix(color, WHITE, 0.5)), shade)
            x, y = fx.px(left, top)
            img.paste(fill, (x, y), fx.dim(mask, opacity))
        return tip

    def before(self, img: Image.Image, n: float) -> None:
        way = fx.clamp(n / (BREAK - 4))
        share = way**2 * (3 - 2 * way)
        dx, dy = fx.quake(n, 9 * way**4)
        self.backlight(img, 0.35 * share, share)
        fx.light(img, self.halo, self.new.color, CENTER, 0.85 * share**2)
        fx.draw_charge(img, CENTER, self.charge, share**2, self.new.color)
        at = (CENTER[0] + dx, CENTER[1] + dy)
        fx.light(img, self.emblem_aura, self.new.color, at, share**3)
        fx.put(img, self.locked, at, white=0.8 * way**8)
        fx.put(img, self.name, (TEXT_X, self.name_y))
        # Change à chaque image.
        draw.write(img, (TEXT_X * fx.SHARP, self.share_y * fx.SHARP), f"{share:.0%}", *self._digits, scale=1)
        tip = self._bar(img, share)
        fx.light(img, self.tip, self.new.color, (tip, (self.bar[1] + self.bar[3]) / 2))

    _digits = (round(112 * fx.SHARP), WHITE, draw.TITLE, "m")

    def after(self, img: Image.Image, age: float) -> None:
        super().after(img, age)
        self._bar(img, 1)


def animate_rank_change(
    old: Side, new: Side, promoted: bool, edge: Color, art: Image.Image | None = None
) -> io.BytesIO:
    """`art` : illustration du champion joué."""
    scene = (_RankUp if promoted else _RankDown)(old, new, edge, art)
    return fx.play(scene.frame, END)


def animate_goal(target: Side, title: str, edge: Color, art: Image.Image | None = None) -> io.BytesIO:
    """`title` : « Objectif atteint »."""
    return fx.play(_Goal(target, title, edge, art).frame, END)
