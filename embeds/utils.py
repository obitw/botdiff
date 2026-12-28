"""Constantes d'affichage, session HTTP partagée et version de Data Dragon."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import aiohttp

from i18n import DEFAULT_LANGUAGE, has, t

logger = logging.getLogger("botdiff.embeds.utils")

# ── URLs ────────────────────────────────────────────────────
DDRAGON_VERSION_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
DDRAGON_CHAMPIONS_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion.json"
DDRAGON_CHAMPION_ICON = "https://ddragon.leagueoflegends.com/cdn/{version}/img/champion/{champion}.png"
# Illustration du champion, cadrée sur lui (1280 × 720).
DDRAGON_CHAMPION_ART = "https://ddragon.leagueoflegends.com/cdn/img/champion/centered/{champion}_0.jpg"
DDRAGON_PROFILE_ICON = "https://ddragon.leagueoflegends.com/cdn/{version}/img/profileicon/{icon_id}.png"
DDRAGON_ITEMS_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/item.json"
DDRAGON_ITEM_ICON = "https://ddragon.leagueoflegends.com/cdn/{version}/img/item/{item_id}.png"
DDRAGON_SPELL_ICON = "https://ddragon.leagueoflegends.com/cdn/{version}/img/spell/{spell}.png"
# Icône d'un poste (teamPosition de Riot en minuscules : top, jungle, middle, bottom, utility).
CD_POSITION_ICON = "https://raw.communitydragon.org/latest/plugins/rcp-fe-lol-clash/global/default/assets/images/position-selector/positions/icon-position-{position}.png"
DPM_PROFILE_URL = "https://dpm.lol/{riot_id}-{tag}"

# ── Couleurs ────────────────────────────────────────────────
COLOR_WIN = 0x2ECC71
COLOR_LOSS = 0xE74C3C
COLOR_REMAKE = 0x95A5A6
COLOR_INFO = 0x3498DB
COLOR_NEUTRAL = 0x34495E

RANK_COLORS = {
    "IRON": 0x514A44,
    "BRONZE": 0x8C523A,
    "SILVER": 0x80989D,
    "GOLD": 0xCD8837,
    "PLATINUM": 0x4E9996,
    "EMERALD": 0x27B366,
    "DIAMOND": 0x576BCE,
    "MASTER": 0x9D5ADE,
    "GRANDMASTER": 0xCD4545,
    "CHALLENGER": 0xF4C066,
    "UNRANKED": 0x34495E,
}

# Noms des files (liste officielle : queues.json de Riot). Celles dont le nom change en français
# (classées, Coop vs IA, Arène, ARAM du chaos) sont traduites dans i18n.
QUEUE_NAMES = {
    400: "Normal Draft",
    430: "Normal Blind",
    450: "ARAM",
    480: "Swiftplay",
    490: "Normal (Quickplay)",
    700: "Clash",
    720: "ARAM Clash",
    900: "URF",
    1020: "One for All",
    1300: "Nexus Blitz",
    1400: "Ultimate Spellbook",
    1700: "Arena",
    1810: "Swarm",
    1820: "Swarm",
    1830: "Swarm",
    1840: "Swarm",
    1900: "URF",
    2300: "Brawl",
}

TEAM_CONFIG = {
    100: {"icon": "🔹", "bar": "🟦"},
    200: {"icon": "🔸", "bar": "🟥"},
    0: {"icon": "◽", "bar": "⬜"},
}


def queue_name(queue_id: int, lang: str = DEFAULT_LANGUAGE) -> str:
    if has(f"queue_{queue_id}"):
        return t(lang, f"queue_{queue_id}")
    return QUEUE_NAMES.get(queue_id, f"Queue {queue_id}")


def signed_lp(lp: int) -> str:
    """« +21 LP », « −18 LP », « 0 LP »."""
    return f"+{lp} LP" if lp > 0 else f"−{-lp} LP" if lp < 0 else "0 LP"


def format_duration(seconds: int) -> str:
    m, s = divmod(seconds, 60)
    return f"{m}m {s:02d}s"


def dpm_url(riot_id: str, tag: str) -> str:
    return DPM_PROFILE_URL.format(riot_id=riot_id.replace(" ", ""), tag=tag)


# ── Session HTTP partagée (Data Dragon / CommunityDragon) ──
_session: aiohttp.ClientSession | None = None


def get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
    return _session


async def close_session() -> None:
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None


# ── Version Data Dragon (rafraîchie toutes les heures) ─────
_ddragon_version = "14.6.1"
_last_version_check = 0.0
VERSION_CHECK_INTERVAL = 3600


async def get_ddragon_version() -> str:
    global _ddragon_version, _last_version_check
    now = time.time()
    if now - _last_version_check < VERSION_CHECK_INTERVAL:
        return _ddragon_version
    _last_version_check = now  # même en cas d'échec, on ne réessaie pas à chaque appel
    try:
        async with get_session().get(DDRAGON_VERSION_URL) as resp:
            if resp.status == 200:
                versions = await resp.json()
                if versions and isinstance(versions, list):
                    _ddragon_version = str(versions[0])
    except Exception as exc:
        logger.warning("Impossible de récupérer la version Data Dragon : %s", exc)
    return _ddragon_version


# ── Champions par identifiant numérique (Spectator-V5 ne donne que championId) ──
@dataclass(frozen=True)
class Champion:
    key: str  # nom de fichier Data Dragon (ex : MonkeyKing)
    name: str  # nom affiché (ex : Wukong)


_champions: dict[int, Champion] = {}
_champions_version = ""


async def get_champions() -> dict[int, Champion]:
    """Table championId → champion, rechargée quand la version Data Dragon change."""
    global _champions, _champions_version
    version = await get_ddragon_version()
    if _champions and version == _champions_version:
        return _champions
    try:
        async with get_session().get(DDRAGON_CHAMPIONS_URL.format(version=version)) as resp:
            if resp.status == 200:
                data = (await resp.json()).get("data", {})
                _champions = {int(c["key"]): Champion(c["id"], c["name"]) for c in data.values()}
                _champions_version = version
    except Exception as exc:
        logger.warning("Impossible de récupérer la liste des champions : %s", exc)
    return _champions


def _normalize(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def find_champion(query: str, champions: dict[int, Champion]) -> Champion | None:
    """Champion d'après son nom, sans tenir compte des majuscules, espaces et apostrophes.

    « wukong » et « monkeyking », « lee sin » et « leesin », « kogmaw » : nom exact d'abord,
    sinon début de nom s'il est le seul à correspondre (« lee » → Lee Sin).
    """
    wanted = _normalize(query)
    if not wanted:
        return None
    for champion in champions.values():
        if wanted in (_normalize(champion.name), _normalize(champion.key)):
            return champion
    starts = [c for c in champions.values() if _normalize(c.name).startswith(wanted)]
    return starts[0] if len(starts) == 1 else None


async def champion_name(key: str) -> str:
    """« Lee Sin » pour LeeSin."""
    champion = find_champion(key, await get_champions())
    return champion.name if champion else key


def champion_choices(query: str, champions: dict[int, Champion], limit: int) -> list[Champion]:
    """Champions dont le nom contient la saisie, par ordre alphabétique (autocomplétion)."""
    wanted = _normalize(query)
    found = sorted((c for c in champions.values() if wanted in _normalize(c.name)), key=lambda c: c.name)
    return found[:limit]


async def get_item_ids(version: str) -> list[int]:
    """Identifiants de tous les objets d'une version (préchargement des icônes). Liste vide en cas d'échec."""
    try:
        async with get_session().get(DDRAGON_ITEMS_URL.format(version=version)) as resp:
            if resp.status != 200:
                return []
            data = (await resp.json()).get("data", {})
    except Exception as exc:
        logger.warning("Impossible de récupérer la liste des objets : %s", exc)
        return []
    return sorted(int(key) for key in data if key.isdigit())
