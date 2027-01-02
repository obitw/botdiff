"""Historique de l'année : récupéré en tâche de fond, la nuit (voir year_history.py)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from discord.ext import commands, tasks

from year_history import YearHistory, is_night

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.year")

CHECK_MINUTES = 10


class YearCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self.history = YearHistory(bot.riot, bot.db)

    async def cog_load(self) -> None:
        self.collect.start()

    async def cog_unload(self) -> None:
        self.collect.cancel()

    @tasks.loop(minutes=CHECK_MINUTES)
    async def collect(self) -> None:
        if not is_night():
            return
        try:
            await self.history.run()
        except Exception:  # reprise au prochain passage
            logger.exception("Récupération de l'historique interrompue")

    @collect.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(YearCog(bot))
