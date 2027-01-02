"""Petites icônes dans le texte des messages : les emojis de l'application Discord du bot.

Chaque icône est ajoutée à l'application la première fois qu'on en a besoin, puis réutilisée partout (2000 au
plus chez Discord). Sans elle, le texte part sans icône.
"""

from __future__ import annotations

import asyncio
import io
import logging
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

import discord
from PIL import Image, ImageOps

from embeds import images

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.emojis")

SIZE = 128  # taille conseillée par Discord
# discord.py attend tout seul quand Discord limite les ajouts. On n'attend pas plus, et on laisse passer un moment
# avant les icônes qui restent : chaque panneau attendrait à son tour, et les alertes avec.
TIMEOUT_S = 20
PAUSE_S = 300


def _png(icon: Image.Image) -> bytes:
    """Icône carrée, centrée sur un fond transparent."""
    buf = io.BytesIO()
    ImageOps.pad(icon.convert("RGBA"), (SIZE, SIZE), Image.LANCZOS, color=(0, 0, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


class Emojis:
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self._known: dict[str, str] = {}  # nom → « <:nom:id> »
        self._loaded = False  # sinon : liste à demander à Discord
        self._paused_until = 0.0  # time.monotonic()
        self._refused: set[str] = set()  # pas de nouvel essai avant le redémarrage
        self._lock = asyncio.Lock()

    async def load(self, champions: Iterable[str], tiers: Iterable[str]) -> dict[str, str]:
        """Emojis de ces champions (clé Data Dragon) et de ces rangs (voir tier_emoji), par nom."""
        names = {name: name for name in champions} | {tier_emoji(tier): None for tier in tiers}
        async with self._lock:
            if time.monotonic() < self._paused_until:
                return self._known
            try:
                async with asyncio.timeout(TIMEOUT_S):
                    await self._add_missing(names)
            except (TimeoutError, discord.DiscordException) as exc:
                logger.warning("Emojis en pause : %s", str(exc) or "Discord trop lent")
                self._loaded = False  # le dernier a pu être ajouté quand même
                self._paused_until = time.monotonic() + PAUSE_S
            return self._known

    async def _add_missing(self, names: dict[str, str | None]) -> None:
        if not self._loaded:
            self._known = {e.name: str(e) for e in await self.bot.fetch_application_emojis()}
            self._loaded = True
        for name, champion in names.items():
            if name in self._known or name in self._refused:
                continue
            icon = (
                await images.champion_icon(champion)
                if champion
                else images.rank_emblem(name.removeprefix(TIER_PREFIX))
            )
            if icon is None:
                continue
            try:
                emoji = await self.bot.create_application_emoji(name=name, image=_png(icon))
            except discord.DiscordServerError:  # panne passagère : nouvel essai après la pause (voir load)
                raise
            except discord.HTTPException as exc:
                logger.warning("Emoji %s refusé par Discord : %s", name, exc)
                self._refused.add(name)
                continue
            self._known[name] = str(emoji)


TIER_PREFIX = "rank_"


def tier_emoji(tier: str) -> str:
    return f"{TIER_PREFIX}{tier.lower()}"
