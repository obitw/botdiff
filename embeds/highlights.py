"""Animations des autres temps forts : pentakill, tilt et podium de la semaine."""

from __future__ import annotations

import io
import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import animation as fx
from . import draw
from .draw import GOLD, LOSS, MUTED, WHITE, Color
from .pictures import podium_row_area
from .rank_animation import BLOOD


def _art_backdrop(art: Image.Image | None, size: tuple[int, int], dark: float) -> Image.Image:
    """Illustration du champion sur toute la carte, assombrie de `dark` (0 à 1)."""
    ink = Image.new("RGB", size, draw.INK)
    if art is None:
        return ink
    return Image.blend(
        ImageOps.fit(art.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.22)), ink, dark
    )


# ── Pentakill ───────────────────────────────────────────────
SLASHES = (-24, 31, -47, 12, -8)  # angle de chaque coup, en degrés
FIRST_KILL, KILL = 3, 7  # images
PENTA_HOLD, CARD_IN = 27, 8


def animate_penta(card: Image.Image, art: Image.Image | None, names: list[str], color: Color) -> io.BytesIO:
    """Cinq coups sur l'illustration du champion, « PENTA », puis la carte de fin de partie.

    `names` : du doublé au penta.
    """
    final = fx.shrink(card)
    size = final.size
    center = (size[0] / fx.SHARP / 2, size[1] / fx.SHARP / 2)
    back = _art_backdrop(art, size, 0.38)

    # À chaque kill, l'image se rapproche et rougit.
    @lru_cache(maxsize=1)
    def zoom(i: int) -> Image.Image:
        cut = (round(size[0] * 0.035 * i), round(size[1] * 0.03 * i))
        view = back.crop((cut[0], cut[1], size[0] - cut[0], size[1] - cut[1])).resize(size, Image.BICUBIC)
        return Image.blend(view, Image.new("RGB", size, (110, 12, 20)), 0.07 * i)

    labels = [fx.label(name, 120 + 26 * i, WHITE if i < 3 else color, 4) for i, name in enumerate(names)]
    big = fx.label(names[-1], 300, color, 6)
    big_aura = fx.aura(big, 20)
    halo, rays = fx.halo(620), fx.rays(600, 16)
    bursts = [fx.sparks(26, seed) for seed in range(4)] + [fx.sparks(130, 9)]
    fifth = FIRST_KILL + 4 * KILL
    end = fifth + PENTA_HOLD + CARD_IN

    def frame(n: float) -> Image.Image:
        if n >= end:
            return final
        kill = min(int((n - FIRST_KILL) // KILL), 4) if n >= FIRST_KILL else -1
        age = n - FIRST_KILL - kill * KILL if kill >= 0 else 0
        img = zoom(kill + 1).copy()
        if kill < 0:
            return img
        dx, dy = fx.quake(age, (12 + 4 * kill) * max(1 - age / 6, 0))
        img.paste(zoom(kill + 1), fx.px(dx, dy))
        if kill == 4:
            fx.light(img, halo, color, center, 0.28)
            fx.light(img, rays.at(age), color, center, 0.4)
            for start, width in ((0, 40), (5, 16)):
                grown = fx.out((age - start) / 18)
                if 0 < grown < 1:
                    fx.draw_ring(img, center, 60 + 720 * grown, width * (1.2 - grown), color, 1 - grown)
        _slash(img, SLASHES[kill], age)
        fx.draw_sparks(img, center, bursts[kill], age, color if kill == 4 else LOSS, 0.2)
        if kill == 4:
            hit = fx.pop(age / 8)
            at = (center[0] + dx, center[1] + dy)
            fx.light(img, big_aura, color, at, 0.6 * fx.clamp((age - 5) / 6))
            fx.put(img, big, at, 1.9 - 0.9 * hit, alpha=(age + 1) / 3, white=1 - age / 9)
            fx.shine(img, big, at, (age - 11) / 12, 0.6)
        elif kill >= 1:
            hit = fx.pop(age / 5)
            fx.put(
                img, labels[kill - 1], (center[0] + dx, center[1] + dy), 1.7 - 0.7 * hit, alpha=(age + 1) / 2
            )
        if age < 4:
            fx.light(img, halo, WHITE, center, 0.8 * (1 - age / 4))
        leaving = (n - (end - CARD_IN)) / CARD_IN
        return Image.blend(img, final, leaving) if leaving > 0 else img

    # Une illustration pèse lourd : un peu plus compressée que les autres.
    return fx.play(frame, end, hold=9000, quality=74)


def _slash(img: Image.Image, angle: float, age: float) -> None:
    """Coup d'épée en travers de la carte, qui s'affine en disparaissant."""
    if age >= 6:
        return
    x, y = img.width / 2, img.height / 2
    reach, half = img.width * 0.62 * fx.out((age + 1) / 2), 13 * fx.SHARP * (1 - age / 6)
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    blade = [
        (x - cos * reach, y - sin * reach),
        (x - sin * half, y + cos * half),
        (x + cos * reach, y + sin * reach),
        (x + sin * half, y - cos * half),
    ]
    mask = Image.new("L", img.size)
    ImageDraw.Draw(mask).polygon(blade, fill=255)
    small = mask.resize((img.width // 4, img.height // 4), Image.BOX)
    soft = small.filter(ImageFilter.GaussianBlur(4)).resize(img.size, Image.BICUBIC)
    middle = (x / fx.SHARP, y / fx.SHARP)
    fx.light(img, soft, LOSS, middle)
    fx.light(img, mask.filter(ImageFilter.GaussianBlur(1)), WHITE, middle)


# ── Tilt ────────────────────────────────────────────────────
FIRST_LOSS, LOSS_EVERY = 3, 8
TILT_HOLD = 30


def animate_tilt(
    card: Image.Image, art: Image.Image | None, letter: str, caption: str, count: int
) -> io.BytesIO:
    """Les défaites tombent une par une, tout se fissure, « TILT », puis la carte de fin de partie.

    `letter` : une défaite. Le champion est en gris derrière, comme sur l'écran de mort.
    """
    final = fx.shrink(card)
    back = ImageOps.grayscale(_art_backdrop(art, final.size, 0.62)).convert("RGB")
    size = (back.width / fx.SHARP, back.height / fx.SHARP)
    center = (size[0] / 2, size[1] / 2 - 24)
    halo = fx.halo(600)
    side, gap = 168, 196
    (edges,) = fx.px(side)
    tile = Image.new("L", (edges * 2, edges * 2))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, edges * 2 - 1, edges * 2 - 1), edges * 0.26, fill=255)
    tile = tile.resize((edges, edges), Image.LANCZOS)
    shade = Image.linear_gradient("L").resize((edges, edges))
    box = Image.composite(
        Image.new("RGBA", tile.size, (92, 16, 28, 0)), Image.new("RGBA", tile.size, (158, 36, 46, 0)), shade
    )
    box.putalpha(tile)
    fx.put(box, fx.label(letter, 142, WHITE, 2), (side / 2, side / 2))
    box.putalpha(tile)
    spots = [(center[0] + (i - (count - 1) / 2) * gap, size[1] / 2) for i in range(count)]
    # Toutes les défaites d'un bloc, à casser.
    wall = Image.new("RGBA", back.size)
    for x, y in spots:
        wall.alpha_composite(box, fx.px(x - side / 2, y - side / 2))
    full = Image.new("RGBA", back.size, (0, 0, 0, 255))
    cracks = fx.cracks(full, 11)
    shards = fx.shards(wall, 13)
    word = fx.label("TILT", 250, LOSS, 5)
    ghosts = [fx.label("TILT", 250, tint) for tint in ((60, 220, 255), (255, 40, 90))]
    word_aura = fx.aura(word, 20)
    small = fx.label(caption, 46, MUTED, 2)
    dust = [fx.sparks(16, seed) for seed in range(count)]
    burst = fx.sparks(80, 40)
    last = FIRST_LOSS + (count - 1) * LOSS_EVERY
    smash = last + 15
    end = smash + TILT_HOLD + CARD_IN

    def frame(n: float) -> Image.Image:
        if n >= end:
            return final
        img = back.copy()
        down = min(int((n - FIRST_LOSS) // LOSS_EVERY), count - 1) if n >= FIRST_LOSS else -1
        since = n - FIRST_LOSS - down * LOSS_EVERY
        if n < smash:
            fx.light(img, halo, BLOOD, center, 0.2 * (down + 1))
            strain = fx.clamp((n - last - 5) / 10)
            dx, dy = fx.quake(n, (9 + 3 * down) * max(1 - since / 5, 0) * (down >= 0) + 9 * strain)
            for i in range(down + 1):
                age = n - FIRST_LOSS - i * LOSS_EVERY
                at = (spots[i][0] + dx, spots[i][1] + dy)
                fx.draw_sparks(img, spots[i], dust[i], age, LOSS, 0.5)
                fx.put(img, box, at, 2.1 - 1.1 * fx.pop(age / 5), alpha=(age + 1) / 2, white=0.8 - age / 5)
            if strain > 0:
                crack = cracks[min(int(strain * len(cracks)), len(cracks) - 1)]
                fx.light(img, crack, (255, 214, 208), (size[0] / 2 + dx, size[1] / 2 + dy))
        else:
            age = n - smash
            dx, dy = fx.quake(age, 17 * max(1 - age / 10, 0))
            fx.light(img, halo, BLOOD, center, 0.9 - 0.35 * fx.out(age / 30))
            fx.light(img, cracks[-1], (255, 120, 120), (size[0] / 2, size[1] / 2), 0.2)
            for s in shards if age < 18 else ():
                x = size[0] / 2 + s.offset[0] + math.cos(s.angle) * 20 * age
                y = size[1] / 2 + s.offset[1] + math.sin(s.angle) * 11 * age - 3 * age + 1.2 * age**2
                fx.put(img, s.image, (x, y), alpha=1 - age / 18, angle=s.spin * age * 0.6)
            fx.draw_sparks(img, center, burst, age, LOSS, 0.4)
            scale, shown = 1.8 - 0.8 * fx.pop(age / 8), (age + 1) / 3
            glitch = 22 * max(1 - age / 16, 0) + (13 if int(age) in (22, 23, 27) else 0)
            for ghost, way in zip(ghosts, (-1, 1), strict=True):
                if glitch:
                    at = (center[0] + way * glitch + dx, center[1] + dy + way * glitch / 5)
                    fx.put(img, ghost, at, scale, alpha=min(shown, 0.75))
            at = (center[0] + dx, center[1] + dy)
            fx.put(img, word, at, scale, alpha=shown, white=0.9 - age / 7)
            fx.light(img, word_aura, LOSS, at, 0.3 * fx.clamp((age - 8) / 6))
            fx.put(img, small, (center[0], center[1] + 150), alpha=(age - 10) / 8)
        leaving = (n - (end - CARD_IN)) / CARD_IN
        return Image.blend(img, final, leaving) if leaving > 0 else img

    return fx.play(frame, end, hold=9000, quality=78)


# ── Podium de la semaine ────────────────────────────────────
REVEALS = (30, 17, 5)  # image où apparaît chaque place : la première en dernier


def animate_podium(card: Image.Image, empty: Image.Image, rows: list[int]) -> io.BytesIO:
    """Le podium se dévoile de la 3e à la 1re place. `rows` : lignes de chaque colonne, `empty` : sans elles."""
    final, base = fx.shrink(card), fx.shrink(empty)
    burst, halo = fx.sparks(46, 3), fx.halo(270)
    left, top, right, bottom = podium_row_area(0, 0)
    flash = Image.new("L", fx.px(right - left, bottom - top))
    fx.pill(flash)
    flash = flash.filter(ImageFilter.GaussianBlur(13))
    end = REVEALS[0] + 34

    def frame(n: float) -> Image.Image:
        if n >= end:
            return final
        img = base.copy()
        for column, count in enumerate(rows):
            for place in reversed(range(count)):
                age = n - REVEALS[place]
                if age < 0:
                    continue
                left, top, right, bottom = podium_row_area(column, place)
                row, color = final.crop(fx.px(left, top, right, bottom)), draw.PODIUM[place]
                middle = ((left + right) / 2, (top + bottom) / 2)
                dx, dy = fx.quake(age, 7 * max(1 - age / 7, 0)) if place == 0 else (0, 0)
                shift = -70 * (1 - fx.pop(age / 8))
                mask = Image.new("L", row.size, round(255 * fx.clamp((age + 1) / 5)))
                img.paste(row, fx.px(left + min(shift, 0) + dx, top + dy), mask)
                if age < 8:
                    fx.light(img, flash, color, middle, 0.45 * (1 - age / 8))
                if place == 0:
                    fx.light(img, halo, GOLD, middle, 0.9 * max(1 - age / 26, 0))
                    grown = fx.out(age / 15)
                    if grown < 1:
                        fx.draw_ring(img, middle, 70 + 300 * grown, 14 * (1.2 - grown), GOLD, 1 - grown)
                    fx.draw_sparks(img, middle, burst, age, GOLD, 0.25)
        leaving = (n - end + 5) / 5
        return Image.blend(img, final, leaving) if leaving > 0 else img

    return fx.play(frame, end, hold=9000)
