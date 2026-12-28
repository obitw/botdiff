"""Réponse à une simple mention du bot (« @BotDiff ») : elle renvoie vers /help.

Discord transmet le contenu des messages qui mentionnent le bot sans l'intent « Message Content » :
le contenu des autres messages n'est pas reçu.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from i18n import LANGUAGES, t

if TYPE_CHECKING:
    from bot import BotDiff

MENTION = re.compile(r"<@!?(\d+)>")


class MentionCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None or not self._is_bare_mention(message.content):
            return
        # Langue du serveur pas encore enregistrée : un message n'indique pas celle de son auteur, on répond dans toutes.
        saved = self.bot.db.saved_language(message.guild.id)
        text = "\n".join(t(lang, "help_mention") for lang in ([saved] if saved else LANGUAGES))
        await message.channel.send(text, reference=message, mention_author=False)

    def _is_bare_mention(self, content: str) -> bool:
        """« @BotDiff » seul, ou « @BotDiff help »."""
        content = content.strip()
        match = MENTION.match(content)
        if match is None or self.bot.user is None or int(match[1]) != self.bot.user.id:
            return False
        return content[match.end() :].strip().lower() in ("", "help")


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(MentionCog(bot))
