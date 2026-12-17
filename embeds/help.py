"""/help : présentation du bot, démarrage et liste des commandes."""

from __future__ import annotations

from collections.abc import Iterable

import discord
from discord import app_commands

from i18n import command_text, t

from .utils import COLOR_INFO

DOCS_URL = "https://obitw.github.io/botdiff/"

# Commandes par groupe (clé i18n du titre), dans l'ordre d'affichage. Un test vérifie qu'il n'en manque pas.
COMMAND_GROUPS: dict[str, tuple[str, ...]] = {
    "help_group_players": ("add", "remove", "list", "link", "unlink"),
    "help_group_stats": ("history", "profile", "champion", "leaderboard", "goal"),
    "help_group_admin": ("setup_channel", "language", "settings", "test_alert"),
}


def build_help_embed(commands: Iterable[app_commands.Command], lang: str) -> discord.Embed:
    """Les descriptions sont celles des commandes slash, dans la langue `lang`."""
    descriptions = {c.name: command_text(lang, c.description) for c in commands}
    embed = discord.Embed(
        title=t(lang, "help_title"), url=DOCS_URL, description=t(lang, "help_about"), color=COLOR_INFO
    )
    embed.add_field(name=t(lang, "help_start_title"), value=t(lang, "help_start"), inline=False)
    for group, names in COMMAND_GROUPS.items():
        lines = [f"`/{name}` · {descriptions[name]}" for name in names]
        embed.add_field(name=t(lang, group), value="\n".join(lines), inline=False)
    embed.add_field(name=t(lang, "help_more_title"), value=t(lang, "help_more", docs=DOCS_URL), inline=False)
    return embed
