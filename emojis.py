"""Petites icônes dans le texte des messages : les emojis de l'application Discord du bot.

Chaque icône est ajoutée à l'application la première fois qu'on en a besoin, puis réutilisée partout (2000 au
plus chez Discord). Sans elle, le texte part sans icône.
"""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING

import discord
from PIL import Image, ImageOps

from embeds import images

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.emojis")

SIZE = 128  # taille conseillée par Discord
# discord.py attend tout seul quand Discord limite les ajouts : les icônes qui restent attendront la prochaine fois.
TIMEOUT_S = 20


def _png(icon: Image.Image) -> bytes:
    """Icône carrée, centrée sur un fond transparent."""
    buf = io.BytesIO()
    ImageOps.pad(icon.convert("RGBA"), (SIZE, SIZE), Image.LANCZOS, color=(0, 0, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


class Emojis:
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self._known: dict[str, str] | None = None  # nom → « <:nom:id> » ; None : à demander à Discord
        self._refused: set[str] = set()  # pas de nouvel essai avant le redémarrage
        self._lock = asyncio.Lock()

    async def load(self, champions: Iterable[str], tiers: Iterable[str]) -> dict[str, str]:
        """Emojis de ces champions (clé Data Dragon) et de ces rangs (voir tier_emoji), par nom."""
        names = {name: name for name in champions} | {tier_emoji(tier): None for tier in tiers}
        async with self._lock:
            try:
                async with asyncio.timeout(TIMEOUT_S):
                    await self._add_missing(names)
            except TimeoutError:
                logger.warning("Emojis : Discord trop lent, la suite au prochain cycle")
                self._known, known = None, self._known or {}  # le dernier a pu être ajouté quand même
                return known
            except discord.DiscordException as exc:
                logger.warning("Emojis indisponibles : %s", exc)
            return self._known or {}

    async def _add_missing(self, names: dict[str, str | None]) -> None:
        if self._known is None:
            self._known = {e.name: str(e) for e in await self.bot.fetch_application_emojis()}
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
            except discord.HTTPException as exc:
                logger.warning("Emoji %s refusé par Discord : %s", name, exc)
                self._refused.add(name)
                continue
            self._known[name] = str(emoji)


TIER_PREFIX = "rank_"


def tier_emoji(tier: str) -> str:
    return f"{TIER_PREFIX}{tier.lower()}"
