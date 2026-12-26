"""Commandes préfixées : « $list », « $history Faker#T1 »… font comme les commandes slash.

Le message est converti en appel de la commande slash du même nom : même code, mêmes
réponses (postées dans le salon), mêmes erreurs. Nécessite l'intent « Message Content ».

Une simple mention du bot renvoie vers /help.

Riot ID : « $history Hide on bush#KR1 » ou « $history Faker T1 ». Les guillemets
regroupent un argument : « $add "Hide on bush" KR1 ».
"""

from __future__ import annotations

import logging
import re
import shlex
import time
import types
from typing import TYPE_CHECKING, Any

import discord
from discord import AppCommandOptionType, app_commands
from discord.ext import commands

from i18n import COMMAND_TEXTS_FR, LANGUAGES, t

if TYPE_CHECKING:
    from bot import BotDiff

from audit import RECEIVED, command_name, log_command, start_phases  # noqa: E402

logger = logging.getLogger("botdiff.prefix")

PREFIX = "$"
MENTION = re.compile(r"<@!?(\d+)>")


class PrefixError(Exception):
    """Message mal formé : la réponse explique comment utiliser la commande."""

    def __init__(self, key: str, **params: Any) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


class MessageInteraction:
    """Ce qu'utilisent les commandes slash d'une Interaction, construit à partir d'un message."""

    def __init__(self, bot: BotDiff, message: discord.Message, command: app_commands.Command) -> None:
        assert message.guild is not None
        self.client = bot
        self.message = message
        self.guild = message.guild
        self.guild_id = message.guild.id
        self.channel = message.channel
        self.channel_id = message.channel.id
        self.user = message.author
        self.permissions = getattr(message.author, "guild_permissions", discord.Permissions.none())
        self.command = command
        self.namespace = types.SimpleNamespace()
        self.extras: dict[str, Any] = {}
        self._replied = False
        self._deferred = False
        self.response = _Response(self)
        self.followup = _Followup(self)

    @property
    def app_permissions(self) -> discord.Permissions:
        """Permissions du bot dans le salon du message (comme Interaction.app_permissions)."""
        return self.channel.permissions_for(self.guild.me)

    async def send(self, content: str | None = None, **kwargs: Any) -> None:
        kwargs.pop("ephemeral", None)  # pas d'éphémère hors des commandes slash
        kwargs.setdefault("reference", self.message)
        kwargs.setdefault("mention_author", False)
        self._replied = True
        await self.channel.send(content, **kwargs)


class _Response:
    def __init__(self, interaction: MessageInteraction) -> None:
        self._it = interaction

    def is_done(self) -> bool:
        return self._it._replied or self._it._deferred

    async def defer(self, **_: Any) -> None:
        self._it._deferred = True
        try:
            await self._it.channel.typing()
        except (discord.HTTPException, AttributeError, TypeError):
            pass

    async def send_message(self, content: str | None = None, **kwargs: Any) -> None:
        await self._it.send(content, **kwargs)


class _Followup:
    def __init__(self, interaction: MessageInteraction) -> None:
        self._it = interaction

    async def send(self, content: str | None = None, **kwargs: Any) -> None:
        await self._it.send(content, **kwargs)


# ── Analyse des arguments ───────────────────────────────────
RIOT_PARAMS = ("riot_id", "tag")


def _has_riot_id(command: app_commands.Command) -> bool:
    names = [p.name for p in command.parameters]
    return all(name in names for name in RIOT_PARAMS)


def usage(command: app_commands.Command) -> str:
    parts = [f"{PREFIX}{command.qualified_name}"]
    for p in command.parameters:
        if p.name == "tag" and _has_riot_id(command):
            continue
        if p.name == "riot_id" and _has_riot_id(command):
            parts.append("<Pseudo#TAG>" if p.required else "[Pseudo#TAG]")
        else:
            parts.append(f"<{p.display_name}>" if p.required else f"[{p.display_name}]")
    return " ".join(parts)


def group_usage(group: app_commands.Group) -> str:
    return " · ".join(f"`{usage(c)}`" for c in group.commands if isinstance(c, app_commands.Command))


def split_arguments(command: app_commands.Command, text: str) -> dict[str, str]:
    """Texte brut de chaque paramètre, par nom.

    Un Riot ID s'écrit « Pseudo#TAG » (n'importe où, espaces permis s'il vient en premier)
    ou « Pseudo TAG » ; les autres arguments se lisent dans l'ordre des paramètres.
    Un choix facultatif placé après le Riot ID (« $champion Ahri gold ») se reconnaît à sa valeur, en dernier.
    """
    params = [p.name for p in command.parameters]
    values: dict[str, str] = {}
    if _has_riot_id(command) and params[0] == "riot_id" and not command.parameters[0].required:
        # Sans joueur : « $test_alert session » est le choix d'alerte, pas un pseudo.
        for p in command.parameters:
            if any(text.strip().lower() in _choice_labels(choice) for choice in p.choices):
                return {p.name: text.strip()}
    if _has_riot_id(command) and "#" in text:
        if params[0] == "riot_id":
            name, _, rest = text.partition("#")
            rest_tokens = rest.split()
            values = {"riot_id": name.strip(), "tag": rest_tokens[0] if rest_tokens else ""}
            tokens = _tokens(" ".join(rest_tokens[1:]))
        else:
            tokens = _tokens(text)
            riot = next(tok for tok in tokens if "#" in tok) if any("#" in tok for tok in tokens) else None
            if riot is not None:
                tokens.remove(riot)
                name, _, tag = riot.partition("#")
                values = {"riot_id": name, "tag": tag}
        params = [name for name in params if name not in values]
    else:
        tokens = _tokens(text)
    if _has_riot_id(command) and command.parameters[0].name != "riot_id":
        # Jamais lu par position : « $champion Lee Sin Faker#T1 » ne doit pas prendre « Sin » pour un rang.
        names = [p.name for p in command.parameters]
        for p in command.parameters[names.index("tag") + 1 :]:
            if p.required or not p.choices:
                continue
            params.remove(p.name)
            if len(tokens) > 1 and any(tokens[-1].lower() in _choice_labels(c) for c in p.choices):
                values[p.name] = tokens.pop()
    if len(tokens) > len(params) and params:
        # Trop de mots : le dernier paramètre prend le reste (« $leaderboard last week »).
        keep = len(params) - 1
        tokens = [*tokens[:keep], " ".join(tokens[keep:])]
    values.update(zip(params, tokens, strict=False))
    return {name: raw for name, raw in values.items() if raw}


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:  # guillemet non fermé
        return text.split()


def _choice_labels(choice: app_commands.Choice) -> set[str]:
    name = choice._locale_name.message if choice._locale_name else choice.name
    labels = {str(choice.value), choice.name, name, COMMAND_TEXTS_FR.get(name, name)}
    return {label.lower() for label in labels}


async def convert(guild: discord.Guild, param: app_commands.Parameter, raw: str) -> Any:
    if param.choices:
        for choice in param.choices:
            if raw.lower() in _choice_labels(choice):
                return choice
        options = ", ".join(f"`{c.value}`" for c in param.choices)
        raise PrefixError("prefix_bad_choice", param=param.display_name, choices=options)
    if param.type in (AppCommandOptionType.user, AppCommandOptionType.mentionable):
        member = None
        if match := MENTION.fullmatch(raw) or re.fullmatch(r"(\d+)", raw):
            member_id = int(match[1])
            member = guild.get_member(member_id)
            if member is None:
                try:
                    member = await guild.fetch_member(member_id)
                except discord.HTTPException:
                    member = None
        else:
            member = guild.get_member_named(raw)
        if member is None:
            raise PrefixError("prefix_bad_member", member=raw)
        return member
    if param.type is AppCommandOptionType.integer:
        try:
            return int(raw)
        except ValueError:
            raise PrefixError("prefix_bad_value", param=param.display_name) from None
    return raw


async def parse_arguments(guild: discord.Guild, command: app_commands.Command, text: str) -> dict[str, Any]:
    """Arguments de la commande, par nom de paramètre Python."""
    raw = split_arguments(command, text)
    if any(p.required and p.name not in raw for p in command.parameters):
        raise PrefixError("prefix_usage")
    return {p.name: await convert(guild, p, raw[p.name]) for p in command.parameters if p.name in raw}


def required_permissions(command: app_commands.Command) -> discord.Permissions | None:
    """Permissions par défaut de la commande, ou de son groupe."""
    if command.default_permissions is not None:
        return command.default_permissions
    parent = command.root_parent
    return parent.default_permissions if parent is not None else None


class PrefixCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        if self._is_bare_mention(message.content):
            # Langue du serveur pas encore enregistrée : un message n'indique pas celle de son auteur, on répond dans toutes.
            saved = self.bot.db.saved_language(message.guild.id)
            text = "\n".join(t(lang, "help_mention") for lang in ([saved] if saved else LANGUAGES))
            await message.channel.send(text, reference=message, mention_author=False)
            return
        if not message.content.startswith(PREFIX):
            return
        name, _, text = message.content[len(PREFIX) :].strip().partition(" ")
        command = self.bot.tree.get_command(name.lower())
        if isinstance(command, app_commands.Group):
            # « $goal set … » : la sous-commande est le mot suivant.
            sub, _, text = text.strip().partition(" ")
            subcommand = command.get_command(sub.lower()) if sub else None
            if not isinstance(subcommand, app_commands.Command):
                lang = self.bot.db.get_language(message.guild.id)
                await message.channel.send(
                    t(lang, "prefix_usage_group", usage=group_usage(command)),
                    reference=message,
                    mention_author=False,
                )
                return
            command = subcommand
        if not isinstance(command, app_commands.Command):
            return  # pas une commande du bot (ou un « $ » sans rapport)
        await self.run(message, command, text.strip())

    def _is_bare_mention(self, content: str) -> bool:
        """« @BotDiff » seul, ou « @BotDiff help » : on renvoie vers /help.

        Discord transmet le contenu de ces messages même sans l'intent « Message Content ».
        """
        match = MENTION.match(content.strip())
        if match is None or self.bot.user is None or int(match[1]) != self.bot.user.id:
            return False
        return content.strip()[match.end() :].strip().lower() in ("", "help")

    async def run(self, message: discord.Message, command: app_commands.Command, text: str) -> None:
        interaction = MessageInteraction(self.bot, message, command)
        lang = self.bot.db.get_language(interaction.guild_id)
        required = required_permissions(command)
        if required is not None and not interaction.permissions.is_superset(required):
            await interaction.send(t(lang, "prefix_forbidden"))
            return
        try:
            kwargs = await parse_arguments(interaction.guild, command, text)
        except PrefixError as exc:
            message_text = t(lang, exc.key, **exc.params) if exc.key != "prefix_usage" else ""
            hint = t(lang, "prefix_usage", usage=usage(command))
            await interaction.send(f"{message_text}\n{hint}".strip())
            return

        cog = command.binding
        started = time.monotonic()
        interaction.extras[RECEIVED] = started  # mesure aussi la durée des commandes en erreur
        start_phases(interaction)
        try:
            await command.callback(cog, interaction, **kwargs)  # type: ignore[arg-type]
            log_command(interaction, command_name(command), source="prefix", started=started, options=kwargs)
        except Exception as exc:
            handler = getattr(cog, "cog_app_command_error", None)
            if handler is None:
                logger.exception("Erreur dans %s%s", PREFIX, command.qualified_name)
                return
            await handler(interaction, app_commands.CommandInvokeError(command, exc))


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(PrefixCog(bot))
