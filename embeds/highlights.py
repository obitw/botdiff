"""Animations des autres temps forts : pentakill, tilt et podium de la semaine."""

from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import animation as fx
from . import draw
from .draw import GOLD, LOSS, MUTED, WHITE, Color
from .pictures import podium_row_area


def _shrink(card: Image.Image) -> Image.Image:
    """Carte de draw.py ramenée à un pixel par unité, un peu accentuée comme dans draw.to_png."""
    size = (card.width // draw.SCALE, card.height // draw.SCALE)
    return card.convert("RGB").resize(size, Image.LANCZOS).filter(ImageFilter.UnsharpMask(1, 40, 2))


# ── Pentakill ───────────────────────────────────────────────
SLASHES = (-24, 31, -47, 12, -8)  # angle de chaque coup, en degrés
FIRST_KILL, KILL = 3, 7  # images
PENTA_HOLD, CARD_IN = 27, 8


def animate_penta(card: Image.Image, art: Image.Image | None, names: list[str], color: Color) -> io.BytesIO:
    """Cinq coups sur l'illustration du champion, « PENTA », puis la carte de fin de partie.

    `names` : du doublé au penta.
    """
    final = _shrink(card)
    size, center = final.size, (final.width / 2, final.height / 2)
    back = Image.new("RGB", size, draw.INK)
    if art is not None:
        back = ImageOps.fit(art.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.22))
    back = Image.blend(back, Image.new("RGB", size, draw.INK), 0.38)
    # À chaque kill, l'image se rapproche et rougit.
    zooms = []
    for i in range(6):
        cut = (round(size[0] * 0.035 * i), round(size[1] * 0.03 * i))
        view = back.crop((cut[0], cut[1], size[0] - cut[0], size[1] - cut[1])).resize(size, Image.BICUBIC)
        zooms.append(Image.blend(view, Image.new("RGB", size, (110, 12, 20)), 0.07 * i))
    labels = [fx.label(name, 120 + 26 * i, WHITE if i < 3 else color, 4) for i, name in enumerate(names)]
    big = fx.label(names[-1], 300, color, 6)
    halo, rays = fx.halo(520), fx.rays(560, 18)
    bursts = [fx.sparks(26, seed) for seed in range(4)] + [fx.sparks(130, 9)]
    fifth = FIRST_KILL + 4 * KILL
    end = fifth + PENTA_HOLD + CARD_IN

    def frame(n: int) -> Image.Image:
        if n >= end:
            return final
        kill = min((n - FIRST_KILL) // KILL, 4) if n >= FIRST_KILL else -1
        age = n - FIRST_KILL - kill * KILL if kill >= 0 else 0
        rng = random.Random(n)
        img = zooms[kill + 1].copy()
        if kill < 0:
            return img
        dx, dy = fx.quake(rng, (12 + 4 * kill) * max(1 - age / 6, 0))
        img = ImageChops.offset(img, round(dx), round(dy))
        if kill == 4:
            fx.light(img, fx.dim(halo, 0.42), color, center)
            fx.light(img, fx.dim(rays.rotate(-age * 0.7, Image.BILINEAR), 0.4), color, center)
            for start, width in ((0, 40), (5, 16)):
                grown = fx.out((age - start) / 18)
                if 0 < grown < 1:
                    fx.draw_ring(img, center, 60 + 720 * grown, width * (1.2 - grown), color, 1 - grown)
        _slash(img, SLASHES[kill], age)
        fx.draw_sparks(img, center, bursts[kill], age, color if kill == 4 else LOSS, 0.2)
        if kill == 4:
            hit = fx.pop(age / 8)
            at = (center[0] + dx, center[1] + dy)
            fx.put(img, big, at, 1.9 - 0.9 * hit, alpha=(age + 1) / 3, white=1 - age / 10)
        elif kill >= 1:
            hit = fx.pop(age / 5)
            fx.put(
                img, labels[kill - 1], (center[0] + dx, center[1] + dy), 1.7 - 0.7 * hit, alpha=(age + 1) / 2
            )
        if age < 4:
            fx.light(img, fx.dim(halo, 0.7 * (1 - age / 4)), WHITE, center)
        leaving = (n - (end - CARD_IN)) / CARD_IN
        return Image.blend(img, final, leaving) if leaving > 0 else img

    # Une illustration pèse lourd : un peu plus compressée que les autres.
    return fx.play(frame, end, hold=9000, quality=78)


def _slash(img: Image.Image, angle: float, age: int) -> None:
    """Coup d'épée en travers de la carte, qui s'affine en disparaissant."""
    if age >= 6:
        return
    x, y = img.width / 2, img.height / 2
    reach, half = img.width * 0.62 * fx.out((age + 1) / 2), 13 * (1 - age / 6)
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    blade = [
        (x - cos * reach, y - sin * reach),
        (x - sin * half, y + cos * half),
        (x + cos * reach, y + sin * reach),
        (x + sin * half, y - cos * half),
    ]
    mask = Image.new("L", img.size)
    ImageDraw.Draw(mask).polygon(blade, fill=255)
    fx.light(img, mask.filter(ImageFilter.GaussianBlur(9)), LOSS, (x, y))
    fx.light(img, mask.filter(ImageFilter.GaussianBlur(1)), WHITE, (x, y))


# ── Tilt ────────────────────────────────────────────────────
TILT_SIZE = (1000, 340)
FIRST_LOSS, LOSS_EVERY = 3, 8


def animate_tilt(letter: str, caption: str, count: int, edge: Color) -> io.BytesIO:
    """Les défaites tombent une par une, tout se fissure, puis « TILT ». `letter` : une défaite."""
    size, center = TILT_SIZE, (TILT_SIZE[0] / 2 + draw.EDGE / 2, 152)
    back = draw.canvas(size[1]).resize(size, Image.LANCZOS)
    halo = fx.halo(480)
    side, gap = 168, 196
    tile = Image.new("L", (side * 2, side * 2))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, side * 2 - 1, side * 2 - 1), 44, fill=255)
    tile = tile.resize((side, side), Image.LANCZOS)
    box = Image.new("RGBA", (side, side), (118, 24, 34, 0))
    box.putalpha(tile)
    fx.put(box, fx.label(letter, 150, WHITE), (side / 2, side / 2))
    box.putalpha(tile)
    spots = [(center[0] + (i - (count - 1) / 2) * gap, size[1] / 2) for i in range(count)]
    # Toutes les défaites d'un bloc, à casser.
    wall = Image.new("RGBA", size)
    for x, y in spots:
        wall.alpha_composite(box, (round(x - side / 2), round(y - side / 2)))
    full = Image.new("RGBA", size, (0, 0, 0, 255))
    cracks = fx.cracks(full, 11)
    shards = fx.shards(wall, 13)
    word = fx.label("TILT", 250, LOSS, 5)
    ghosts = [fx.label("TILT", 250, tint) for tint in ((60, 220, 255), (255, 40, 90))]
    small = fx.label(caption, 46, MUTED)
    dust = [fx.sparks(16, seed) for seed in range(count)]
    burst = fx.sparks(80, 40)
    last = FIRST_LOSS + (count - 1) * LOSS_EVERY
    smash = last + 15
    end = smash + 36

    def frame(n: int) -> Image.Image:
        img, rng = back.copy(), random.Random(n)
        down = min((n - FIRST_LOSS) // LOSS_EVERY, count - 1) if n >= FIRST_LOSS else -1
        since = n - FIRST_LOSS - down * LOSS_EVERY
        if n < smash:
            fx.light(img, fx.dim(halo, 0.2 * (down + 1)), LOSS, center)
            strain = fx.clamp((n - last - 5) / 10)
            dx, dy = fx.quake(rng, (9 + 3 * down) * max(1 - since / 5, 0) * (down >= 0) + 9 * strain)
            for i in range(down + 1):
                age = n - FIRST_LOSS - i * LOSS_EVERY
                at = (spots[i][0] + dx, spots[i][1] + dy)
                fx.draw_sparks(img, spots[i], dust[i], age, LOSS, 0.5)
                fx.put(img, box, at, 2.1 - 1.1 * fx.pop(age / 5), alpha=(age + 1) / 2, white=0.8 - age / 5)
            if strain > 0:
                crack = cracks[min(int(strain * len(cracks)), len(cracks) - 1)]
                img.paste((255, 214, 208), (round(dx), round(dy)), crack)
        else:
            age = n - smash
            dx, dy = fx.quake(rng, 17 * max(1 - age / 10, 0))
            fx.light(img, fx.dim(halo, 0.95 - 0.3 * fx.out(age / 30)), LOSS, center)
            img.paste((255, 120, 120), (0, 0), fx.dim(cracks[-1], 0.16))
            for s in shards if age < 18 else ():
                x = size[0] / 2 + s.offset[0] + math.cos(s.angle) * 20 * age
                y = size[1] / 2 + s.offset[1] + math.sin(s.angle) * 11 * age - 3 * age + 1.2 * age**2
                fx.put(img, s.image, (x, y), alpha=1 - age / 18, angle=s.spin * age * 0.6)
            fx.draw_sparks(img, center, burst, age, LOSS, 0.4)
            scale, shown = 1.8 - 0.8 * fx.pop(age / 8), (age + 1) / 3
            glitch = 22 * max(1 - age / 16, 0) + (13 if age in (22, 23, 27) else 0)
            for ghost, way in zip(ghosts, (-1, 1), strict=True):
                if glitch:
                    at = (center[0] + way * glitch + dx, center[1] + dy + way * glitch / 5)
                    fx.put(img, ghost, at, scale, alpha=min(shown, 0.75))
            fx.put(img, word, (center[0] + dx, center[1] + dy), scale, alpha=shown, white=0.9 - age / 7)
            fx.put(img, small, (center[0], 296), alpha=(age - 10) / 8)
        img.paste(edge, (0, 0, draw.EDGE, size[1]))
        return img

    return fx.play(frame, end)


# ── Podium de la semaine ────────────────────────────────────
REVEALS = (30, 17, 5)  # image où apparaît chaque place : la première en dernier


def animate_podium(card: Image.Image, empty: Image.Image, rows: list[int]) -> io.BytesIO:
    """Le podium se dévoile de la 3e à la 1re place. `rows` : lignes de chaque colonne, `empty` : sans elles."""
    final, base = _shrink(card), _shrink(empty)
    burst, halo = fx.sparks(46, 3), fx.halo(230)
    left, top, right, bottom = podium_row_area(0, 0)
    flash = Image.new("L", (round(right - left), round(bottom - top)))
    fx.pill(flash)
    flash = flash.filter(ImageFilter.GaussianBlur(9))
    end = REVEALS[0] + 34

    def frame(n: int) -> Image.Image:
        if n >= end:
            return final
        img, rng = base.copy(), random.Random(n)
        for column, count in enumerate(rows):
            for place in reversed(range(count)):
                age = n - REVEALS[place]
                if age < 0:
                    continue
                left, top, right, bottom = (round(v) for v in podium_row_area(column, place))
                row, color = final.crop((left, top, right, bottom)), draw.PODIUM[place]
                middle = ((left + right) / 2, (top + bottom) / 2)
                dx, dy = fx.quake(rng, 7 * max(1 - age / 7, 0)) if place == 0 else (0, 0)
                shift = -70 * (1 - fx.pop(age / 8))
                mask = Image.new("L", row.size, round(255 * fx.clamp((age + 1) / 5)))
                img.paste(row, (round(left + min(shift, 0) + dx), round(top + dy)), mask)
                if age < 8:
                    fx.light(img, fx.dim(flash, 0.45 * (1 - age / 8)), color, middle)
                if place == 0:
                    fx.light(img, fx.dim(halo, 0.8 * max(1 - age / 26, 0)), GOLD, middle)
                    grown = fx.out(age / 15)
                    if grown < 1:
                        fx.draw_ring(img, middle, 70 + 300 * grown, 14 * (1.2 - grown), GOLD, 1 - grown)
                    fx.draw_sparks(img, middle, burst, age, GOLD, 0.25)
        leaving = (n - end + 5) / 5
        return Image.blend(img, final, leaving) if leaving > 0 else img

    return fx.play(frame, end, hold=9000)
