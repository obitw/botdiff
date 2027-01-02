"""Historique d'une année (/recap) : parties de chaque joueur suivi, récupérées la nuit chez Riot.

D'abord la liste des parties de chaque compte, puis le détail de chaque partie. Ce qui reste à faire est dans la
base (year_pending) : après un redémarrage, la récupération reprend où elle en était. Seuls les chiffres du
récap sont gardés : le détail complet d'une année de parties prendrait des centaines de Mo.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from audit import log_event
from leaderboard import COUNTED_QUEUES, TIMEZONE
from models import Match
from riot_api import RateLimiter, RiotAPI, RiotAPIError

if TYPE_CHECKING:
    from database import Database

logger = logging.getLogger("botdiff.year_history")

YEAR = 2026
YEAR_START = int(datetime(YEAR, 1, 1, tzinfo=TIMEZONE).timestamp())
YEAR_END = int(datetime(YEAR + 1, 1, 1, tzinfo=TIMEZONE).timestamp())

NIGHT_HOURS = range(1, 8)  # de 1 h à 8 h
PAGE = 100  # maximum de Riot
QUOTA_SHARE = 2  # la moitié du quota de la clé
BUSY = 0.95  # au-delà, le suivi en direct a besoin de ce qui reste (80 joueurs en prennent déjà 80 %)
BUSY_PAUSE_S = 2
MAX_ATTEMPTS = 5  # partie que Riot n'arrive pas à donner : abandonnée
ERROR_PAUSE_S = 60
REFUSED_PAUSE_S = 600  # clé refusée ou expirée


def is_night(now: datetime | None = None) -> bool:
    return (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).hour in NIGHT_HOURS


class HalfQuota:
    """Au plus la moitié du quota Riot, et moins si le suivi en direct en consomme déjà beaucoup."""

    def __init__(self, limiter: RateLimiter) -> None:
        self.shared = limiter
        self.own = RateLimiter([(max(count // QUOTA_SHARE, 1), window) for count, window in limiter.limits])

    async def wait(self) -> None:
        while self.shared.load() >= BUSY:
            await asyncio.sleep(BUSY_PAUSE_S)
        await self.own.acquire()


class YearHistory:
    def __init__(self, riot: RiotAPI, db: Database) -> None:
        self.riot = riot
        self.db = db
        self.quota = HalfQuota(riot.limiter)

    async def run(self, allowed: Callable[[], bool] = is_night) -> None:
        """Avance tant que c'est permis et qu'il reste du travail."""
        # Changement de clé Riot en cours : les parties porteraient d'autres PUUID que ceux de la base.
        if None in self.db.stale_puuids().values():
            return
        for puuid in self.db.year_unlisted(YEAR):
            if not allowed():
                return
            await self._list_games(puuid)
        fetched = 0
        while allowed() and (match_id := self.db.year_next_match()) is not None:
            fetched += await self._fetch(match_id)
        if fetched:
            logger.info("Historique %d : %d partie(s) récupérée(s).", YEAR, fetched)
            log_event("year_history", fetched=fetched, pending=self.db.year_pending_count())

    async def _list_games(self, puuid: str) -> None:
        found: list[str] = []
        try:
            for queue in sorted(COUNTED_QUEUES):
                start, page = 0, [""] * PAGE
                while len(page) == PAGE:
                    await self.quota.wait()
                    page = await self.riot.get_match_ids(
                        puuid, PAGE, start, queue, start_time=YEAR_START, end_time=YEAR_END
                    )
                    found += page
                    start += PAGE
        except RiotAPIError as exc:
            logger.warning("Historique %d de %s à reprendre : %s", YEAR, puuid, exc)
            await self._pause(exc)
            return
        self.db.year_listed(YEAR, puuid, found)

    async def _fetch(self, match_id: str) -> bool:
        """Enregistre une partie pour tous les joueurs suivis qui y étaient. False si elle n'a pas pu l'être."""
        try:
            match = self.riot.known_match(match_id)
            if match is None:
                await self.quota.wait()
                match = Match.from_api(await self.riot.get_match_detail(match_id))
        except RiotAPIError as exc:
            if exc.status == 404:
                self.db.year_drop(match_id)
                return False
            logger.warning("Partie %s (historique) à reprendre : %s", match_id, exc)
            # Réseau, clé ou quota : la partie n'y est pour rien, elle garde tous ses essais.
            if exc.status not in (0, 401, 403, 429) and self.db.year_failed(match_id) >= MAX_ATTEMPTS:
                self.db.year_drop(match_id)
            await self._pause(exc)
            return False
        except (KeyError, TypeError, ValueError):
            logger.warning("Partie %s (historique) illisible, ignorée.", match_id)
            self.db.year_drop(match_id)
            return False
        self.db.year_save(match)
        return True

    async def _pause(self, exc: RiotAPIError) -> None:
        await asyncio.sleep(REFUSED_PAUSE_S if exc.status in (401, 403) else ERROR_PAUSE_S)
