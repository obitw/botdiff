"""Moyennes d'un champion par rang et par poste, lues sur lolalytics.com.

Riot ne publie pas de moyennes : on les prend sur la page « build » de lolalytics
(https://lolalytics.com/lol/ahri/build/?tier=bronze&lane=middle). Le site n'a pas d'API
publique : on lit les chiffres affichés dans le bloc « Ahri Stats » de la page.
Si lolalytics change sa page, `parse_averages` ne trouve plus rien et la commande
le dit à l'utilisateur au lieu d'afficher des chiffres faux.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass

import aiohttp

from disk_cache import DiskCache

logger = logging.getLogger("botdiff.lolalytics")

BUILD_URL = "https://lolalytics.com/lol/{slug}/build/"
CACHE_TTL_S = 6 * 3600  # les moyennes bougent peu dans la journée
TIMEOUT = aiohttp.ClientTimeout(total=15)
# Pas de Brotli : son décodage dépend de bibliothèques installées à part ; gzip est toujours disponible.
HEADERS = {"Accept-Encoding": "gzip, deflate"}

# Nom de fichier Data Dragon → nom dans l'URL lolalytics, quand ce n'est pas juste la minuscule.
SLUG_EXCEPTIONS = {"MonkeyKing": "wukong"}
# Poste Riot (teamPosition) → paramètre « lane » de lolalytics.
LANES = {"TOP": "top", "JUNGLE": "jungle", "MIDDLE": "middle", "BOTTOM": "bottom", "UTILITY": "support"}
# Rang Riot → paramètre « tier » de lolalytics ; sans rang : tous les rangs.
TIERS = {
    tier: tier.lower()
    for tier in (
        "IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER"
    )
}  # fmt: skip
ALL_TIERS = "all"

# Libellés du bloc de stats de la page.
_LABELS = {
    "kills": "Kills",
    "deaths": "Deaths",
    "assists": "Assists",
    "minions": "Minions Killed",
    "jungle_cs": "Jungle CS",
    "damage": "Total Damage",
    "gold": "Gold",
}
_NUMBER = r"([\d][\d.,]*)"


class LolalyticsError(Exception):
    """lolalytics injoignable, ou page qu'on ne sait plus lire."""


@dataclass(frozen=True)
class ChampionAverages:
    """Moyennes par partie d'un champion, pour un rang et un poste."""

    kills: float
    deaths: float
    assists: float
    cs: float
    damage: float
    gold: float
    games: int | None  # parties analysées par lolalytics

    @property
    def kda(self) -> float:
        return (self.kills + self.assists) / max(self.deaths, 1)


def champion_slug(champion_key: str) -> str:
    return SLUG_EXCEPTIONS.get(champion_key, champion_key.lower())


def tier_param(tier: str | None) -> str:
    return TIERS.get((tier or "").upper(), ALL_TIERS)


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def parse_averages(html: str) -> ChampionAverages:
    values: dict[str, float] = {}
    for field, label in _LABELS.items():
        found = re.search(rf">{re.escape(label)}:</div>.{{0,400}}?font-bold[^>]*>{_NUMBER}<", html, re.S)
        if found is None:
            raise LolalyticsError(f"« {label} » introuvable sur la page")
        values[field] = _number(found[1])
    games = re.search(rf'font-bold">{_NUMBER}</div><div[^>]*>Games<', html)
    return ChampionAverages(
        kills=values["kills"],
        deaths=values["deaths"],
        assists=values["assists"],
        cs=values["minions"] + values["jungle_cs"],
        damage=values["damage"],
        gold=values["gold"],
        games=int(_number(games[1])) if games else None,
    )


class Lolalytics:
    def __init__(self, disk: DiskCache | None = None) -> None:
        self.disk = disk  # moyennes gardées aussi sur disque : conservées après un redémarrage
        self._session: aiohttp.ClientSession | None = None
        self._cache: dict[tuple[str, str, str], tuple[float, ChampionAverages]] = {}

    async def _fetch(self, url: str, params: dict[str, str]) -> str:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=TIMEOUT)
        try:
            async with self._session.get(url, params=params, headers=HEADERS) as resp:
                if resp.status != 200:
                    raise LolalyticsError(f"HTTP {resp.status}")
                return await resp.text()
        except (TimeoutError, aiohttp.ClientError) as exc:
            raise LolalyticsError(repr(exc)) from exc

    async def averages(self, champion_key: str, tier: str | None, lane: str | None) -> ChampionAverages:
        """Moyennes du champion au rang donné (tous rangs si None) et au poste donné (poste principal si None)."""
        params = {"tier": tier_param(tier)}
        if lane in LANES:
            params["lane"] = LANES[lane]
        key = (champion_key, params["tier"], params.get("lane", ""))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] <= CACHE_TTL_S:
            return hit[1]
        disk_key = "lolalytics:" + ":".join(key)
        if self.disk and (stored := self.disk.get(disk_key)):
            try:
                result = ChampionAverages(**stored)
            except TypeError:
                pass  # format d'une ancienne version : on relit la page
            else:
                self._cache[key] = (time.monotonic(), result)
                return result
        html = await self._fetch(BUILD_URL.format(slug=champion_slug(champion_key)), params)
        try:
            result = parse_averages(html)
        except LolalyticsError:
            logger.error("Page lolalytics illisible pour %s %s", champion_key, params)
            raise
        self._cache[key] = (time.monotonic(), result)
        if self.disk:
            self.disk.put(disk_key, asdict(result), CACHE_TTL_S)
        return result

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
