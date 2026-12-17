"""Suppression automatique des données qui n'ont plus à être gardées, chaque jour et au démarrage.

  • serveur que le bot a quitté : ses données, 30 jours après le départ (annulé s'il est réinvité) ;
  • cache des parties : 90 jours après leur téléchargement ;
  • sauvegardes : après 30 jours, sauf les 7 plus récentes (voir BackupCog.prune).

Ces durées sont annoncées dans la politique de confidentialité (docs/privacy.md) : à changer ensemble.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from datetime import time as dtime
from enum import Enum
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import commands, tasks

from audit import log_event
from leaderboard import TIMEZONE

from .backup import BackupCog

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.retention")

RETENTION_TIME = dtime(hour=5, tzinfo=TIMEZONE)  # après la sauvegarde de 4 h
DAY_S = 24 * 3600
LEFT_GUILD_DAYS = 30
MATCH_CACHE_DAYS = 90

UNKNOWN_GUILD, MISSING_ACCESS = 10004, 50001  # codes d'erreur de l'API Discord


class Presence(Enum):
    MEMBER = "member"
    GONE = "gone"
    UNSURE = "unsure"  # panne de Discord : on ne conclut rien


class RetentionCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self._startup_done = False

    async def cog_load(self) -> None:
        self.daily.start()

    async def cog_unload(self) -> None:
        self.daily.cancel()

    @tasks.loop(time=RETENTION_TIME)
    async def daily(self) -> None:
        await self.run()

    @daily.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # Aussi au démarrage : un départ ou un retour a pu avoir lieu pendant que le bot était arrêté.
        if not self._startup_done:
            self._startup_done = True
            await self.run()

    async def run(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        try:
            await self.check_guilds(now)
        except Exception:  # chaque nettoyage est indépendant des autres
            logger.exception("Suppression des serveurs quittés en échec")
        if self.bot.disk is not None and (n := self.bot.disk.prune_matches(now - MATCH_CACHE_DAYS * DAY_S)):
            logger.info("Cache : %d partie(s) de plus de %d jours supprimée(s).", n, MATCH_CACHE_DAYS)
        try:
            await BackupCog(self.bot).prune(datetime.fromtimestamp(now, TIMEZONE))
        except Exception:
            logger.exception("Suppression des anciennes sauvegardes en échec")

    # ── Serveurs quittés ────────────────────────────────────
    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        # discord.py n'envoie pas cet événement pendant une panne (c'est on_guild_unavailable).
        if guild.id in self.bot.db.guild_ids():
            self._mark_left(guild.id, time.time())

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        self._mark_present(guild.id)

    def _mark_left(self, guild_id: int, now: float) -> None:
        if self.bot.db.mark_guild_left(guild_id, int(now)):
            logger.info(
                "Serveur %s quitté : données supprimées dans %d jours, sauf retour.",
                guild_id,
                LEFT_GUILD_DAYS,
            )
            log_event("guild_left", guild_id=guild_id)

    def _mark_present(self, guild_id: int) -> None:
        if self.bot.db.unmark_guild_left(guild_id):
            logger.info("Serveur %s retrouvé : suppression annulée.", guild_id)
            log_event("guild_back", guild_id=guild_id)

    async def check_guilds(self, now: float) -> None:
        """Note les départs et les retours, puis supprime les données des serveurs quittés depuis 30 jours.

        L'absence est confirmée par Discord à chaque passage, donc aussi juste avant de supprimer.
        """
        for guild_id in self.bot.db.guild_ids():
            presence = await self._presence(guild_id)
            if presence is Presence.MEMBER:
                self._mark_present(guild_id)
            elif presence is Presence.GONE:
                self._mark_left(guild_id, now)
                left_at = self.bot.db.guild_left_at(guild_id)
                if left_at is not None and now - left_at >= LEFT_GUILD_DAYS * DAY_S:
                    players = self.bot.db.delete_guild(guild_id)
                    logger.info(
                        "Serveur %s quitté depuis %d jours : données supprimées.", guild_id, LEFT_GUILD_DAYS
                    )
                    log_event("guild_deleted", guild_id=guild_id, players=players)

    async def _presence(self, guild_id: int) -> Presence:
        if self.bot.get_guild(guild_id) is not None:  # y compris un serveur indisponible (panne)
            return Presence.MEMBER
        try:
            await self.bot.fetch_guild(guild_id, with_counts=False)
        except (discord.NotFound, discord.Forbidden) as exc:
            if exc.code in (UNKNOWN_GUILD, MISSING_ACCESS):
                return Presence.GONE
            logger.warning("Présence sur le serveur %s inconnue : %s", guild_id, exc)
            return Presence.UNSURE
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, OSError) as exc:
            logger.warning("Présence sur le serveur %s inconnue : %s", guild_id, exc)
            return Presence.UNSURE
        return Presence.MEMBER


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(RetentionCog(bot))
