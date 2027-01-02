"""Boîte à outils des cartes dessinées : police, couleurs, fond, textes, barres et icônes.

Toutes les cartes font 1000 unités de large et, sauf longue liste, 750 de haut au plus. Elles sont lisibles
jusqu'à 400 px de large, la place d'un téléphone : un texte de taille 30 y est affiché à 12 px.

Positions et tailles sont toutes en unités ; l'image, elle, a SCALE pixels par unité, pour rester nette sur les
écrans HiDPI et en plein écran. Seules les fonctions de ce fichier convertissent.
"""

from __future__ import annotations

import asyncio
import ctypes
import io
import logging
import threading
from collections.abc import Callable
from functools import lru_cache
from itertools import groupby
from pathlib import Path

import discord
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

logger = logging.getLogger("botdiff.embeds.draw")

SCALE = 2  # pixels par unité
WIDTH = 1000
MARGIN = 44
EDGE = 8  # barre de couleur au bord gauche
SHARPEN = ImageFilter.UnsharpMask(radius=1.5 * SCALE, percent=40, threshold=2)
SMOOTH = 2  # formes dessinées plus grandes puis réduites, pour lisser les bords

Color = tuple[int, int, int]

INK: Color = (13, 15, 23)
INK_TOP: Color = (25, 29, 43)
PANEL: Color = (255, 255, 255)  # posé avec peu d'opacité
WHITE: Color = (247, 248, 252)
MUTED: Color = (180, 188, 206)
WIN: Color = (70, 217, 130)
LOSS: Color = (255, 92, 92)
AMBER: Color = (255, 196, 84)
BLUE: Color = (84, 156, 255)
RED: Color = (255, 84, 92)
GOLD: Color = (255, 205, 96)
SILVER: Color = (202, 212, 226)
BRONZE: Color = (222, 142, 92)
PODIUM = (GOLD, SILVER, BRONZE)
# Plus clair que RANK_COLORS (bord des messages), pour rester lisible sur fond sombre.
TIER_COLORS: dict[str, Color] = {
    "IRON": (150, 138, 130),
    "BRONZE": (205, 112, 58),
    "SILVER": (200, 210, 218),
    "GOLD": (240, 185, 58),
    "PLATINUM": (63, 184, 169),
    "EMERALD": (53, 196, 111),
    "DIAMOND": (86, 156, 255),
    "MASTER": (205, 110, 235),
    "GRANDMASTER": (240, 88, 88),
    "CHALLENGER": (120, 205, 255),
}

# ── Police ──────────────────────────────────────────────────
FONTS_DIR = Path(__file__).parent.parent / "assets" / "fonts"
TITLE, BOLD, TEXT = "ExtraBoldItalic", "Bold", "SemiBold"
# Pseudos hors alphabet latin (cyrillique, grec, coréen, chinois, japonais) : polices du système.
FALLBACK_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
)
FALLBACK_SCALE = 0.8  # ces polices ne sont pas étroites : un peu plus petites à côté de l'autre

Font = ImageFont.FreeTypeFont


@lru_cache(maxsize=256)
def _font(path: str, size: int) -> Font | None:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return None


@lru_cache(maxsize=4096)
def _covers(path: str, char: str) -> bool:
    """La police a-t-elle ce caractère ? Sinon elle dessine le même carré que pour un code invalide."""
    font = _font(path, 40)
    return font is not None and (char.isspace() or bytes(font.getmask(char)) != bytes(font.getmask("\uffff")))


def _runs(text: str, size: int, weight: str) -> list[tuple[str, Font]]:
    """Le texte découpé en morceaux, chacun avec la première police qui le couvre."""
    main = str(FONTS_DIR / f"BarlowCondensed-{weight}.ttf")

    def pick(char: str) -> str:
        return next((path for path in (main, *FALLBACK_FONTS) if _covers(path, char)), main)

    runs = []
    for path, chars in groupby(text, pick):
        font = _font(path, size if path == main else round(size * FALLBACK_SCALE))
        assert font is not None
        runs.append(("".join(chars), font))
    return runs


def text_width(text: str, size: int, weight: str = TEXT) -> float:
    return sum(font.getlength(run) for run, font in _runs(text, size * SCALE, weight)) / SCALE


def fit(text: str, size: int, weight: str, max_width: float) -> tuple[str, int]:
    """Texte et taille qui tiennent dans la largeur : réduit jusqu'aux deux tiers, puis coupé (« … »)."""
    smallest = size * 2 // 3
    while size > smallest and text_width(text, size, weight) > max_width:
        size -= 1
    if text_width(text, size, weight) > max_width:
        while text and text_width(text + "…", size, weight) > max_width:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, size


def write(
    img: Image.Image,
    xy: tuple[float, float],
    text: str,
    size: int,
    color: Color = WHITE,
    weight: str = TEXT,
    align: str = "l",
    max_width: float | None = None,
    stroke: int = 0,
    scale: int = SCALE,
) -> float:
    """Écrit sur une ligne ; `xy` : point sur la ligne de base, `align` : l, m ou r. Renvoie la largeur.

    `scale` : pixels par unité de `img`, si ce n'est pas une carte (courbe des LP).
    """
    if max_width is not None:
        text, size = fit(text, size, weight, max_width)
    width = text_width(text, size, weight)
    x = (xy[0] - {"l": 0, "m": width / 2, "r": width}[align]) * scale
    y = xy[1] * scale
    draw = ImageDraw.Draw(img)
    for run, font in _runs(text, size * scale, weight):
        draw.text((x, y), run, color, font, anchor="ls", stroke_width=stroke * scale, stroke_fill=INK)
        x += font.getlength(run)
    return width


# ── Formes ──────────────────────────────────────────────────
def _rounded_mask(size: tuple[int, int], radius: float) -> Image.Image:
    """En pixels."""
    big = Image.new("L", (size[0] * SMOOTH, size[1] * SMOOTH))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * SMOOTH, fill=255)
    return big.resize(size, Image.LANCZOS)


def box(
    img: Image.Image,
    area: tuple[float, float, float, float],
    color: Color = PANEL,
    opacity: float = 1.0,
    radius: float = 14,
) -> None:
    """Rectangle arrondi (gauche, haut, droite, bas)."""
    left, top, right, bottom = (round(v * SCALE) for v in area)
    size = (right - left, bottom - top)
    if size[0] <= 0 or size[1] <= 0:
        return
    mask = _rounded_mask(size, min(radius * SCALE, size[0] / 2, size[1] / 2))
    img.paste(color, (left, top), mask.point(lambda v: round(v * opacity)))


def bar(
    img: Image.Image, area: tuple[float, float, float, float], share: float, color: Color, track: float = 0.1
) -> None:
    """Barre remplie de gauche à droite, sur une piste plus sombre."""
    left, top, right, bottom = area
    radius = (bottom - top) / 2
    box(img, area, PANEL, track, radius)
    if share > 0:
        filled = max((right - left) * min(share, 1), bottom - top)
        box(img, (left, top, left + filled, bottom), color, 1, radius)


def paste_icon(
    img: Image.Image, icon: Image.Image | None, xy: tuple[float, float], size: int, radius: float = 10
) -> None:
    """Icône carrée aux coins arrondis ; case vide si elle manque."""
    if icon is None:
        box(img, (xy[0], xy[1], xy[0] + size, xy[1] + size), PANEL, 0.07, radius)
        return
    x, y, size = round(xy[0] * SCALE), round(xy[1] * SCALE), size * SCALE
    icon = icon.convert("RGBA").resize((size, size), Image.LANCZOS)
    tile = img.crop((x, y, x + size, y + size)).convert("RGBA")
    tile.alpha_composite(icon)
    img.paste(tile.convert("RGB"), (x, y), _rounded_mask((size, size), radius * SCALE))


def paste_emblem(
    img: Image.Image, emblem: Image.Image | None, center: tuple[float, float], size: int
) -> None:
    """Emblème de rang, centré sur un point."""
    if emblem is None:
        return
    emblem = ImageOps.contain(emblem, (size * SCALE, size * SCALE), Image.LANCZOS)
    img.paste(
        emblem.convert("RGB"),
        (round(center[0] * SCALE - emblem.width / 2), round(center[1] * SCALE - emblem.height / 2)),
        emblem.getchannel("A"),
    )


def pill_width(text: str, size: int = 32) -> float:
    return text_width(text, size, BOLD) + size * 1.1


def pill(
    img: Image.Image, xy: tuple[float, float], text: str, color: Color, size: int = 32, align: str = "l"
) -> float:
    """Étiquette arrondie ; `xy` : ligne de base du texte. Renvoie sa largeur."""
    width = pill_width(text, size)
    left = xy[0] - {"l": 0, "m": width / 2, "r": width}[align]
    area = (left, xy[1] - size * 1.05, left + width, xy[1] + size * 0.42)
    box(img, area, INK, 0.72, size)
    box(img, area, color, 0.22, size)
    write(img, (left + size * 0.55, xy[1]), text, size, color, BOLD)
    return width


# ── Fonds ───────────────────────────────────────────────────
def _tinted(img: Image.Image, color: Color, mask: Image.Image) -> None:
    img.paste(color, (0, 0, img.width, img.height), mask.resize(img.size, Image.BICUBIC))


def glow(img: Image.Image, center: tuple[float, float], radius: int, color: Color, opacity: float) -> None:
    """Halo de couleur, fondu dans le fond."""
    x, y, radius = center[0] * SCALE, center[1] * SCALE, radius * SCALE
    mask = ImageOps.invert(Image.radial_gradient("L")).resize((2 * radius, 2 * radius), Image.BICUBIC)
    # Le dégradé de Pillow n'est pas nul dans les coins : on coupe la partie la plus faible.
    mask = mask.point(lambda v: round(max(v - 75, 0) / 180 * 255 * opacity))
    img.paste(color, (round(x - radius), round(y - radius)), mask)


def canvas(height: int, accent: Color | None = None) -> Image.Image:
    """Fond commun à toutes les cartes : dégradé sombre, avec un halo de la couleur du message."""
    img = Image.new("RGB", (WIDTH * SCALE, height * SCALE), INK_TOP)
    _tinted(img, INK, Image.linear_gradient("L"))
    if accent is not None:
        glow(img, (0, 0), 620, accent, 0.2)
    return img


def paste_art(
    img: Image.Image,
    art: Image.Image | None,
    area: tuple[int, int, int, int] | None = None,
    opacity: float = 1.0,
    fade_right: bool = False,
) -> None:
    """Illustration du champion à droite, fondue vers la gauche (ou la droite) et vers le bas."""
    if art is None:
        return
    left, top, right, bottom = (v * SCALE for v in area or (WIDTH * 3 // 10, 0, WIDTH, img.height // SCALE))
    size = (right - left, bottom - top)
    art = ImageOps.fit(art.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.22))
    across = Image.linear_gradient("L").rotate(-90 if fade_right else 90).resize(size, Image.BICUBIC)
    across = across.point(lambda v: round(min(v * 1.5, 255) * opacity))
    # Vers le bas, il n'en reste rien : ni bord visible, ni détail sous les textes.
    down = Image.linear_gradient("L").resize(size, Image.BICUBIC)
    down = down.point(lambda v: round(min((255 - v) * 1.7, 255)))
    img.paste(art, (left, top), ImageChops.multiply(across, down))


def paint_edge(img: Image.Image, color: Color) -> None:
    """Barre de couleur au bord gauche, comme celle d'un embed (les cartes sont envoyées sans cadre)."""
    img.paste(color, (0, 0, EDGE * SCALE, img.height))


# ── De l'image au message ───────────────────────────────────
def to_png(img: Image.Image) -> io.BytesIO:
    """Un peu accentuée : Discord l'affiche en 600 px sur un ordinateur, ce qui l'adoucit.

    PNG et pas JPEG : l'aperçu de Discord est alors bien plus net (testé dans Discord).
    """
    buf = io.BytesIO()
    img.convert("RGB").filter(SHARPEN).save(buf, format="PNG")
    buf.seek(0)
    return buf


# Le conteneur du bot n'a que 256 Mo : une seule carte et une seule animation se dessinent à la fois. Deux
# verrous, pour qu'une carte n'attende pas la fin d'une animation (plusieurs secondes).
_drawing = threading.Lock()
_animating = threading.Lock()


def draw_animation(render: Callable[[], io.BytesIO]) -> io.BytesIO:
    """Dessine une animation : une seule à la fois, et la mémoire est rendue au système juste après."""
    with _animating:
        try:
            return render()
        finally:
            _release_memory()


def _release_memory() -> None:
    """Python garde pour lui la mémoire des images effacées ; la glibc sait la rendre (rien à faire ailleurs)."""
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError, TypeError):
        pass


async def illustrate(
    embed: discord.Embed,
    name: str,
    render: Callable[[], Image.Image],
    text: str | None = None,
    animate: Callable[[Image.Image], io.BytesIO] | None = None,
) -> tuple[discord.Embed, list[discord.File]]:
    """Remplace le contenu d'une carte par une image, bordée de sa couleur, et la phrase `text`.

    Si le dessin échoue, la version texte est envoyée : une alerte sans image vaut mieux que pas d'alerte.
    `animate` : fait une animation (WebP) de la carte terminée, au lieu d'un PNG.
    Pas de texte de remplacement : Discord afficherait un badge « ALT » sur l'image.
    """

    def draw_card() -> tuple[io.BytesIO, str]:
        with _drawing:
            img = render()
            if embed.color is not None:
                paint_edge(img, embed.color.to_rgb())
            if not animate:
                return to_png(img), "png"
        try:
            return draw_animation(lambda: animate(img)), "webp"
        except Exception:
            logger.exception("Animation %s impossible à dessiner : carte fixe envoyée", name)
        with _drawing:
            return to_png(img), "png"

    def draw_and_release() -> tuple[io.BytesIO, str]:
        try:
            return draw_card()
        finally:
            _release_memory()  # ici, l'image de la carte est déjà effacée

    try:
        # Dans un fil à part : le dessin prend un moment, et le bot doit continuer à répondre.
        data, extension = await asyncio.to_thread(draw_and_release)
    except Exception:
        logger.exception("Carte %s impossible à dessiner : version texte envoyée", name)
        if text and text not in (embed.title, (embed.description or "").split("\n")[0]):
            embed.description = f"{text}\n\n{embed.description or ''}".strip()
        return embed, []
    file = f"{name}.{extension}"
    picture = discord.Embed(description=text, color=embed.color)
    picture.set_image(url=f"attachment://{file}")
    return picture, [discord.File(data, filename=file)]
