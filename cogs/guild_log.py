"""Serveurs du bot : arrivées, départs, et liste à chaque démarrage, postés dans un salon privé.

L'envoi passe par un webhook (serveur de dev), comme les sauvegardes. Sans la variable GUILDS_WEBHOOK, rien
n'est envoyé.
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import commands

from embeds import utils as embed_utils
from i18n import LANGUAGES

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.guild_log")

MAX_MESSAGE = 2000  # limite de Discord


def _name(guild: discord.Guild) -> str:
    return f"**{discord.utils.escape_markdown(guild.name or '?')}** (`{guild.id}`)"


def _pages(lines: list[str]) -> list[str]:
    """Les lignes regroupées en messages assez courts pour Discord."""
    pages = [""]
    for line in lines:
        if len(pages[-1]) + len(line) + 1 > MAX_MESSAGE:
            pages.append("")
        pages[-1] += f"{line}\n"
    return [page.rstrip() for page in pages]


class GuildLogCog(commands.Cog):
    def __init__(self, bot: BotDiff, webhook_url: str | None = None) -> None:
        self.bot = bot
        self.webhook_url = webhook_url if webhook_url is not None else os.getenv("GUILDS_WEBHOOK", "")
        self._startup_done = False

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._send([self._event("📥 Ajouté à", guild)])

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        await self._send([self._event("📤 Retiré de", guild)])

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # Discord rappelle on_ready après une longue coupure : une seule liste par démarrage.
        if not self._startup_done:
            self._startup_done = True
            await self._send(_pages(self._summary()))

    def _event(self, what: str, guild: discord.Guild) -> str:
        members = "?" if guild.member_count is None else guild.member_count
        return (
            f"{what} {_name(guild)}\n"
            f"{members} membre(s) · {self._language(guild)} · {len(self.bot.guilds)} serveur(s) au total"
        )

    def _language(self, guild: discord.Guild) -> str:
        """Langue choisie pour le bot ; sinon celle du serveur Discord (anglais si personne ne l'a réglée)."""
        saved = self.bot.db.saved_language(guild.id)
        return LANGUAGES.get(saved, saved) if saved else f"{guild.preferred_locale} (Discord)"

    def _summary(self) -> list[str]:
        players = Counter(p.guild_id for p in self.bot.db.get_all_players())
        guilds = sorted(self.bot.guilds, key=lambda g: (-players[g.id], (g.name or "").lower()))
        total = sum(players[g.id] for g in guilds)
        return [
            f"🚀 Démarrage · {len(guilds)} serveur(s), {total} joueur(s) suivi(s)",
            *(f"{_name(g)} · {players[g.id]} joueur(s)" for g in guilds),
        ]

    async def _send(self, messages: list[str]) -> None:
        if not self.webhook_url:
            return
        try:
            webhook = discord.Webhook.from_url(self.webhook_url, session=embed_utils.get_session())
            for message in messages:
                await webhook.send(message, allowed_mentions=discord.AllowedMentions.none())
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, ValueError) as exc:
            logger.error("Impossible d'écrire dans le salon des serveurs : %s", exc)


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(GuildLogCog(bot))
