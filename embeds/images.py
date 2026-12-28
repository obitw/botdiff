"""Icônes, illustrations et emblèmes utilisés par les cartes (dessinées dans draw.py et pictures.py).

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
from collections.abc import Iterable
from typing import TYPE_CHECKING

from PIL import Image

import audit

from . import utils
from .utils import (
    CD_POSITION_ICON,
    DDRAGON_CHAMPION_ART,
    DDRAGON_CHAMPION_ICON,
    DDRAGON_ITEM_ICON,
    DDRAGON_SPELL_ICON,
)

if TYPE_CHECKING:
    from models import Participant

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


# ── Téléchargement avec cache ───────────────────────────────
IMAGE_CACHE_SIZE = 512
# Les illustrations (1280 × 720) pèsent 3,5 Mo décompressées : relues sur disque plutôt que gardées en mémoire.
MAX_REMEMBERED_WIDTH = 512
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
    if img.width > MAX_REMEMBERED_WIDTH:
        return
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


def rank_emblem(tier: str) -> Image.Image | None:
    """Emblème d'un tier (assets/rank), sans ses marges transparentes."""
    path = ASSETS_RANK_DIR / f"{tier.lower()}.png"
    if not path.exists():
        logger.warning("Emblème introuvable : %s", path)
        return None
    emblem = Image.open(path).convert("RGBA")
    return emblem.crop(emblem.getbbox())


# ── Images des cartes ───────────────────────────────────────
async def _champion_key(champion: str) -> str:
    """Clé Data Dragon : Riot écrit parfois un champion autrement (FiddleSticks pour Fiddlesticks)."""
    found = utils.find_champion(champion, await utils.get_champions())
    return found.key if found else champion


async def champion_art(champion: str | None) -> Image.Image | None:
    """Illustration du champion, pour le fond d'une carte."""
    if not champion:
        return None
    return await download_image(DDRAGON_CHAMPION_ART.format(champion=await _champion_key(champion)))


async def champion_icon(champion: str | None) -> Image.Image | None:
    if not champion:
        return None
    version = await utils.get_ddragon_version()
    return await download_image(
        DDRAGON_CHAMPION_ICON.format(version=version, champion=await _champion_key(champion))
    )


async def champion_icons(champions: Iterable[str | None]) -> dict[str | None, Image.Image | None]:
    """Icône de chaque champion, chacune téléchargée une seule fois."""
    keys = list(dict.fromkeys(champions))
    return dict(zip(keys, await asyncio.gather(*(champion_icon(c) for c in keys)), strict=True))


async def game_icons(
    participant: Participant,
) -> tuple[list[Image.Image], list[Image.Image], Image.Image | None]:
    """Sorts d'invocateur, objets et poste joué (None s'il est inconnu : ARAM, Arène…)."""
    version = await utils.get_ddragon_version()
    spells = [SUMMONER_SPELL_DDRAGON[s] for s in participant.spells if s in SUMMONER_SPELL_DDRAGON]

    async def load(urls: list[str]) -> list[Image.Image]:
        return [img for img in await asyncio.gather(*(download_image(u) for u in urls)) if img is not None]

    position = participant.position if participant.position in POSITIONS else None
    spell_images, item_images, position_images = await asyncio.gather(
        load([DDRAGON_SPELL_ICON.format(version=version, spell=n) for n in spells]),
        load([DDRAGON_ITEM_ICON.format(version=version, item_id=i) for i in participant.items]),
        load([CD_POSITION_ICON.format(position=position.lower())] if position else []),
    )
    return spell_images, item_images, position_images[0] if position_images else None
