"""Panneau d'un serveur (/setup_panel) : un seul message, modifié à chaque cycle de suivi.

Aucune requête Riot : les parties en cours sont celles que le cycle vient de demander, les rangs et les LP du
jour viennent de la base.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

import discord

from audit import log_event
from daily_lp import compute_day, day_bounds
from embeds.panel import build_panel_embeds
from leaderboard import TIMEZONE
from models import LiveGame

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.panel")

NO_PING = discord.AllowedMentions.none()

# discord.py attend tout seul quand Discord limite les modifications : sans maximum, un panneau retiendrait
# les alertes du cycle suivant.
EDIT_TIMEOUT_S = 15


class Panels:
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        # Partie en cours de chaque joueur au dernier cycle, None s'il ne joue pas. Absent : on ne sait pas.
        self.games: dict[str, LiveGame | None] = {}
        self._failing: set[int] = set()  # serveurs en erreur : une ligne de log, pas une par cycle

    async def update_all(self, games: dict[str, LiveGame | None], now: float) -> None:
        """À la fin de chaque cycle."""
        self.games = games
        for guild_id in self.bot.db.guilds_with_panel():
            # Sans salon d'alerte, le serveur n'est pas suivi : rien de neuf à afficher.
            alerts = self.bot.db.get_channel(guild_id)
            if alerts is None or self.bot.get_channel(alerts) is None:
                continue
            try:
                await self._update(guild_id, now)
                self._failing.discard(guild_id)
            except (discord.HTTPException, TimeoutError) as exc:
                if guild_id not in self._failing:
                    logger.error(
                        "Panneau du serveur %s pas à jour : %s", guild_id, str(exc) or "délai dépassé"
                    )
                self._failing.add(guild_id)
            except Exception:
                logger.exception("Erreur inattendue (panneau) pour le serveur %s", guild_id)

    async def post(self, guild_id: int, channel: Any, now: float | None = None) -> None:
        """Poste un nouveau panneau et supprime l'ancien : un seul par serveur."""
        message = await self._send(guild_id, channel, time.time() if now is None else now)
        # Relu après l'envoi, qui peut durer : un autre /setup_panel a pu passer entre-temps.
        old = self.bot.db.get_panel(guild_id)
        self.bot.db.save_panel(guild_id, channel.id, message.id)
        if old is not None:
            await self.delete(old)

    async def _repost(self, guild_id: int, place: tuple[int, int], channel: Any, now: float) -> None:
        """Remplace un panneau supprimé à la main, sauf si /setup_panel l'a déplacé ou retiré entre-temps."""
        if self.bot.db.get_panel(guild_id) != place:
            return
        message = await self._send(guild_id, channel, now)
        if self.bot.db.get_panel(guild_id) != place:
            await self.delete((channel.id, message.id))
            return
        self.bot.db.save_panel(guild_id, channel.id, message.id)

    async def _send(self, guild_id: int, channel: Any, now: float) -> discord.Message:
        message = await channel.send(embeds=await self._embeds(guild_id, now), allowed_mentions=NO_PING)
        log_event("panel", guild_id=guild_id)
        return message

    async def delete(self, panel: tuple[int, int]) -> bool:
        """Supprime le message d'un panneau. False si Discord refuse."""
        channel_id, message_id = panel
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            return False
        try:
            await channel.get_partial_message(message_id).delete()
        except discord.NotFound:
            pass  # déjà supprimé
        except discord.HTTPException as exc:
            logger.warning("Ancien panneau %s pas supprimé : %s", message_id, exc)
            return False
        return True

    async def _update(self, guild_id: int, now: float) -> None:
        place = self.bot.db.get_panel(guild_id)
        channel = self.bot.get_channel(place[0]) if place else None
        if place is None or channel is None:
            return
        embeds = await self._embeds(guild_id, now)
        try:
            async with asyncio.timeout(EDIT_TIMEOUT_S):
                await channel.get_partial_message(place[1]).edit(embeds=embeds, allowed_mentions=NO_PING)
        except discord.NotFound:
            await self._repost(guild_id, place, channel, now)

    async def _embeds(self, guild_id: int, now: float) -> list[discord.Embed]:
        db = self.bot.db
        players, stale = db.list_players(guild_id), db.stale_puuids()
        today = datetime.fromtimestamp(now, TIMEZONE).date()
        days = compute_day(db.games_between(guild_id, *day_bounds(today)))
        return await build_panel_embeds(
            players,
            {p.puuid: game for p in players if (game := self.games.get(p.puuid)) is not None},
            {day.ref.puuid: day.lp for day in days},
            now,
            self.bot.icons,
            db.get_language(guild_id),
            # Spectator en panne, ou bot qui vient de démarrer. Un compte introuvable (avec une raison) ne compte pas.
            incomplete=any(p.puuid not in self.games for p in players if not stale.get(p.puuid)),
        )
