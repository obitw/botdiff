"""Génération d'images (bandeaux d'objets, champions, bannière de rang).

Les icônes téléchargées sont gardées en mémoire (LRU) et sur disque (après un redémarrage, plus
besoin de les retélécharger), et récupérées en parallèle.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import pathlib
import time
from collections import OrderedDict
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

import audit

from . import utils
from .utils import (
    CD_POSITION_ICON,
    DDRAGON_CHAMPION_ICON,
    DDRAGON_ITEM_ICON,
    DDRAGON_SPELL_ICON,
    RANK_COLORS,
)

if TYPE_CHECKING:
    from models import Participant
    from ranks import Rank

logger = logging.getLogger("botdiff.embeds.images")

ASSETS_RANK_DIR = pathlib.Path(__file__).parent.parent / "assets" / "rank"

SUMMONER_SPELL_DDRAGON = {
    1: "SummonerBoost",
    3: "SummonerExhaust",
    4: "SummonerFlash",
    6: "SummonerHaste",
    7: "SummonerHeal",
    11: "SummonerSmite",
    12: "SummonerTeleport",
    13: "SummonerMana",
    14: "SummonerDot",
    21: "SummonerBarrier",
    30: "SummonerPoroRecall",
    31: "SummonerPoroThrow",
    32: "SummonerSnowball",
}

POSITIONS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")  # teamPosition de Riot

ITEM_ICON_SIZE = 48
SPELL_ICON_SIZE = 32
CHAMP_ICON_SIZE = 64
ICON_SPACING = 4
STACKED_ICON_SIZE = 130
STACK_SPACING = 24
SEPARATOR_WIDTH = 8
# Zone du poste, au bout du bandeau : Discord affiche le bandeau sur 400 px et la vignette du champion
# sur 80 px, alignés à droite. Un cinquième de la largeur totale = la zone pile sous le champion.
POSITION_ZONE_RATIO = 80 / 400
STRIP_BACKGROUND = (47, 49, 54, 255)

# ── Téléchargement avec cache ───────────────────────────────
IMAGE_CACHE_SIZE = 512
_image_cache: OrderedDict[str, Image.Image] = OrderedDict()

# Cache disque : désactivé tant que configure_disk_cache() n'a pas été appelé (tests).
_disk_dir: pathlib.Path | None = None
# Les URL Data Dragon contiennent la version du jeu (/cdn/14.6.1/) : leur contenu ne change jamais.
# Les autres (CommunityDragon « latest ») sont rafraîchies au bout d'une semaine.
UNVERSIONED_MAX_AGE_S = 7 * 24 * 3600
DISK_MAX_AGE_S = 90 * 24 * 3600  # icônes d'anciennes versions du jeu supprimées au démarrage
PREFETCH_CONCURRENCY = 8


def configure_disk_cache(directory: pathlib.Path | None) -> None:
    """Active le cache disque des images dans `directory` et supprime les fichiers très anciens."""
    global _disk_dir
    _disk_dir = directory
    if directory is None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    limit = time.time() - DISK_MAX_AGE_S
    for path in directory.glob("*.img"):
        try:
            if path.stat().st_mtime < limit:
                path.unlink()
        except OSError:
            pass


def _disk_path(url: str) -> pathlib.Path | None:
    if _disk_dir is None:
        return None
    return _disk_dir / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".img")


def _read_disk(url: str) -> bytes | None:
    path = _disk_path(url)
    if path is None:
        return None
    try:
        if "/cdn/" not in url and time.time() - path.stat().st_mtime > UNVERSIONED_MAX_AGE_S:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _write_disk(url: str, data: bytes) -> None:
    path = _disk_path(url)
    if path is None:
        return
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # écriture atomique : jamais de fichier à moitié écrit
    except OSError as exc:
        logger.warning("Image non gardée sur disque (%s) : %s", url, exc)


def _remember(url: str, img: Image.Image) -> None:
    _image_cache[url] = img
    if len(_image_cache) > IMAGE_CACHE_SIZE:
        _image_cache.popitem(last=False)


async def _fetch_bytes(url: str) -> bytes | None:
    with audit.waiting("ddragon"):
        async with utils.get_session().get(url) as resp:
            if resp.status != 200:
                logger.warning("Image introuvable (%s) : %s", resp.status, url)
                return None
            return await resp.read()


async def download_image(url: str) -> Image.Image | None:
    """Image en RGBA : mémoire, sinon disque, sinon téléchargement. Les succès sont gardés."""
    cached = _image_cache.get(url)
    if cached is not None:
        _image_cache.move_to_end(url)
        return cached
    data = _read_disk(url)
    if data is not None:
        try:
            img = Image.open(io.BytesIO(data)).convert("RGBA")
        except Exception:
            img = None  # fichier abîmé : on le retélécharge
        if img is not None:
            _remember(url, img)
            return img
    try:
        data = await _fetch_bytes(url)
        if data is None:
            return None
        img = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception as exc:
        logger.warning("Impossible de télécharger l'image %s : %s", url, exc)
        return None
    _write_disk(url, data)
    _remember(url, img)
    return img


async def prefetch_icons() -> int:
    """Met sur disque les icônes de la version actuelle : champions, objets, sorts d'invocateur.

    Lancé en tâche de fond au démarrage : les commandes et les alertes n'attendent plus Data Dragon,
    même juste après un patch. Renvoie le nombre d'icônes téléchargées (celles déjà sur disque sont sautées).
    """
    if _disk_dir is None:
        return 0
    version = await utils.get_ddragon_version()
    champions, item_ids = await asyncio.gather(utils.get_champions(), utils.get_item_ids(version))
    urls = (
        [DDRAGON_CHAMPION_ICON.format(version=version, champion=c.key) for c in champions.values()]
        + [DDRAGON_ITEM_ICON.format(version=version, item_id=i) for i in item_ids]
        + [DDRAGON_SPELL_ICON.format(version=version, spell=n) for n in SUMMONER_SPELL_DDRAGON.values()]
    )
    missing = [u for u in urls if not (p := _disk_path(u)) or not p.exists()]
    gate = asyncio.Semaphore(PREFETCH_CONCURRENCY)

    async def fetch(url: str) -> bool:
        async with gate:
            try:
                data = await _fetch_bytes(url)
            except Exception as exc:
                logger.debug("Préchargement de %s impossible : %s", url, exc)
                return False
            if data:
                _write_disk(url, data)
            return bool(data)

    done = sum(await asyncio.gather(*(fetch(u) for u in missing)))
    if done:
        logger.info("Icônes mises en cache : %d sur %d (version %s).", done, len(urls), version)
    return done


async def download_icons(urls: list[str], size: int) -> list[Image.Image]:
    """Télécharge plusieurs icônes en parallèle et les redimensionne (les échecs sont ignorés)."""
    images = await asyncio.gather(*(download_image(u) for u in urls))
    return [img.resize((size, size), Image.LANCZOS) for img in images if img is not None]


def to_png(img: Image.Image) -> io.BytesIO:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def rank_emblem(tier: str) -> Image.Image | None:
    """Emblème d'un tier (assets/rank), sans ses marges transparentes."""
    path = ASSETS_RANK_DIR / f"{tier.lower()}.png"
    if not path.exists():
        logger.warning("Emblème introuvable : %s", path)
        return None
    emblem = Image.open(path).convert("RGBA")
    return emblem.crop(emblem.getbbox())


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


# ── Bandeaux ────────────────────────────────────────────────
async def build_game_strip(participant: Participant) -> io.BytesIO | None:
    """Sorts d'invocateur + objets d'un joueur sur une seule ligne, puis l'icône du poste joué,
    centrée sous la vignette du champion (rien si le poste est inconnu : ARAM, Arène…)."""
    spell_names = [SUMMONER_SPELL_DDRAGON[s] for s in participant.spells if s in SUMMONER_SPELL_DDRAGON]
    if not participant.items and not spell_names:
        return None
    version = await utils.get_ddragon_version()
    position_urls = (
        [CD_POSITION_ICON.format(position=participant.position.lower())]
        if participant.position in POSITIONS
        else []
    )
    spell_images, item_images, position_images = await asyncio.gather(
        download_icons(
            [DDRAGON_SPELL_ICON.format(version=version, spell=n) for n in spell_names],
            SPELL_ICON_SIZE,
        ),
        download_icons(
            [DDRAGON_ITEM_ICON.format(version=version, item_id=i) for i in participant.items],
            ITEM_ICON_SIZE,
        ),
        download_icons(position_urls, ITEM_ICON_SIZE),
    )

    spells_width = 2 * (SPELL_ICON_SIZE + ICON_SPACING)
    items_width = 7 * (ITEM_ICON_SIZE + ICON_SPACING) - ICON_SPACING
    strip_width = spells_width + SEPARATOR_WIDTH + items_width
    strip = Image.new("RGBA", (strip_width, ITEM_ICON_SIZE), STRIP_BACKGROUND)
    x = 0
    spell_y = (ITEM_ICON_SIZE - SPELL_ICON_SIZE) // 2
    for img in spell_images:
        strip.paste(img, (x, spell_y))
        x += SPELL_ICON_SIZE + ICON_SPACING
    x = spells_width + SEPARATOR_WIDTH
    for img in item_images:
        strip.paste(img, (x, 0))
        x += ITEM_ICON_SIZE + ICON_SPACING
    if position_images:
        icon = position_images[0]
        zone = round(strip_width * POSITION_ZONE_RATIO / (1 - POSITION_ZONE_RATIO))
        wide = Image.new("RGBA", (strip_width + zone, ITEM_ICON_SIZE), (0, 0, 0, 0))
        wide.paste(strip, (0, 0))
        wide.paste(icon, (strip_width + (zone - icon.width) // 2, 0))
        strip = wide
    return to_png(strip)


async def build_champions_strip(champions: list[str]) -> Image.Image | None:
    """Icônes de champions côte à côte."""
    if not champions:
        return None
    version = await utils.get_ddragon_version()
    images = await download_icons(
        [DDRAGON_CHAMPION_ICON.format(version=version, champion=c) for c in champions],
        CHAMP_ICON_SIZE,
    )
    if not images:
        return None
    spacing = 10
    width = len(images) * CHAMP_ICON_SIZE + (len(images) - 1) * spacing
    strip = Image.new("RGBA", (width, CHAMP_ICON_SIZE), (0, 0, 0, 0))
    for i, img in enumerate(images):
        strip.paste(img, (i * (CHAMP_ICON_SIZE + spacing), 0))
    return strip


def stack_over_chart(strip: Image.Image | None, chart: Image.Image) -> Image.Image:
    """Icônes de champions au-dessus de la courbe, alignées à gauche."""
    if strip is None:
        return chart
    # Discord réduit l'image à 400 px de large : icônes agrandies pour garder à peu près leur taille.
    scale = STACKED_ICON_SIZE / strip.height
    strip = strip.resize((round(strip.width * scale), STACKED_ICON_SIZE), Image.LANCZOS)
    stacked = Image.new("RGBA", (chart.width, strip.height + STACK_SPACING + chart.height), (0, 0, 0, 0))
    stacked.paste(strip, (0, 0))
    stacked.paste(chart, (0, strip.height + STACK_SPACING))
    return stacked


# ── Bannière de changement de rang ──────────────────────────
def build_rank_change_image(old: Rank, new: Rank, promoted: bool) -> io.BytesIO | None:
    """Compose une bannière pour un changement de tier (ex : Silver → Gold).

    Retourne un PNG, ou None si les emblèmes sont introuvables.
    """
    old_tier, new_tier = old.tier, new.tier
    is_promotion = promoted
    old_path = ASSETS_RANK_DIR / f"{old_tier.lower()}.png"
    new_path = ASSETS_RANK_DIR / f"{new_tier.lower()}.png"

    if not old_path.exists() or not new_path.exists():
        logger.warning("Assets rank introuvables : %s ou %s", old_path, new_path)
        return None

    EMBLEM_SIZE = 200
    ARROW_ZONE = 110
    PADDING_X = 40
    PADDING_TOP = 20
    LABEL_HEIGHT = 60
    WIDTH = EMBLEM_SIZE * 2 + ARROW_ZONE + PADDING_X * 2
    HEIGHT = EMBLEM_SIZE + LABEL_HEIGHT + PADDING_TOP + 20

    # ── Dégradé horizontal : couleur ancien rang → couleur nouveau rang (assombries)
    def _hex_to_dark_rgb(hex_color: int, factor: float = 0.25) -> tuple[int, int, int]:
        r = int(((hex_color >> 16) & 0xFF) * factor)
        g = int(((hex_color >> 8) & 0xFF) * factor)
        b = int((hex_color & 0xFF) * factor)
        return (max(r, 18), max(g, 18), max(b, 18))

    old_rgb = _hex_to_dark_rgb(RANK_COLORS.get(old_tier.upper(), 0x2C2F33))
    new_rgb = _hex_to_dark_rgb(RANK_COLORS.get(new_tier.upper(), 0x2C2F33))

    bg = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 255))
    draw_bg = ImageDraw.Draw(bg)
    for x in range(WIDTH):
        t = x / (WIDTH - 1)
        r = int(old_rgb[0] + (new_rgb[0] - old_rgb[0]) * t)
        g = int(old_rgb[1] + (new_rgb[1] - old_rgb[1]) * t)
        b = int(old_rgb[2] + (new_rgb[2] - old_rgb[2]) * t)
        draw_bg.line([(x, 0), (x, HEIGHT)], fill=(r, g, b, 255))

    # Charger et coller les emblèmes
    old_img = Image.open(old_path).convert("RGBA").resize((EMBLEM_SIZE, EMBLEM_SIZE), Image.LANCZOS)
    new_img = Image.open(new_path).convert("RGBA").resize((EMBLEM_SIZE, EMBLEM_SIZE), Image.LANCZOS)

    old_x = PADDING_X
    new_x = PADDING_X + EMBLEM_SIZE + ARROW_ZONE
    emblem_y = PADDING_TOP

    bg.paste(old_img, (old_x, emblem_y), old_img)
    bg.paste(new_img, (new_x, emblem_y), new_img)

    draw = ImageDraw.Draw(bg)

    # ── Flèche dessinée avec PIL (pas d'unicode) ──────────────
    arrow_color = (80, 230, 110) if is_promotion else (230, 70, 70)
    cx = PADDING_X + EMBLEM_SIZE + ARROW_ZONE // 2
    cy = PADDING_TOP + EMBLEM_SIZE // 2

    if is_promotion:
        # Flèche horizontale →
        lw = 5  # épaisseur trait
        body_len = 36  # longueur du corps
        head_w = 18  # demi-hauteur de la tête
        head_len = 18  # longueur de la tête

        x0 = cx - (body_len + head_len) // 2
        x_mid = x0 + body_len
        x1 = x_mid + head_len

        # Corps
        draw.rectangle([x0, cy - lw // 2, x_mid, cy + lw // 2], fill=arrow_color)
        # Tête (triangle)
        draw.polygon(
            [
                (x_mid, cy - head_w),
                (x1, cy),
                (x_mid, cy + head_w),
            ],
            fill=arrow_color,
        )
    else:
        # Flèche vers le bas ↓
        lw = 5
        body_len = 36
        head_w = 18
        head_len = 18

        y0 = cy - (body_len + head_len) // 2
        y_mid = y0 + body_len
        y1 = y_mid + head_len

        # Corps
        draw.rectangle([cx - lw // 2, y0, cx + lw // 2, y_mid], fill=arrow_color)
        # Tête (triangle)
        draw.polygon(
            [
                (cx - head_w, y_mid),
                (cx, y1),
                (cx + head_w, y_mid),
            ],
            fill=arrow_color,
        )

    # ── Labels sous les emblèmes ──────────────────────────────
    font_label = load_font(26)

    label_y = PADDING_TOP + EMBLEM_SIZE + 8
    old_label = old.label
    new_label = new.label

    label_color = (220, 220, 220, 255)

    bbox_old = draw.textbbox((0, 0), old_label, font=font_label)
    tw_old = bbox_old[2] - bbox_old[0]
    draw.text(
        (old_x + (EMBLEM_SIZE - tw_old) // 2, label_y),
        old_label,
        font=font_label,
        fill=label_color,
    )

    bbox_new = draw.textbbox((0, 0), new_label, font=font_label)
    tw_new = bbox_new[2] - bbox_new[0]
    draw.text(
        (new_x + (EMBLEM_SIZE - tw_new) // 2, label_y),
        new_label,
        font=font_label,
        fill=label_color,
    )

    return to_png(bg)
