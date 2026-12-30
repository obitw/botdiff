"""Alertes envoyées au nom du joueur : son Riot ID et son icône de profil, via un webhook du salon.

Le webhook est créé par le bot (permission « Gérer les webhooks ») : ses messages gardent leurs boutons.
Sans cette permission, les alertes partent sous le nom du bot, comme avant.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import discord

from embeds import utils
from models import PlayerRef
from riot_api import RiotAPIError

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.webhooks")

WEBHOOK_NAME = "BotDiff"
ICON_MAX_AGE_S = (
    3600  # une icône de profil change rarement : au plus une requête Riot par heure et par joueur
)
MAX_USERNAME = 80  # limite de Discord
FORBIDDEN_NAME = re.compile("discord|clyde", re.IGNORECASE)  # refusés par Discord dans le nom d'un webhook


def sender_name(players: list[PlayerRef]) -> str:
    """« Kaido#3626 », ou « Kaido#3626 & Lux#EUW » ; sans les tags si c'est trop long."""
    name = " & ".join(p.display for p in players)
    if len(name) > MAX_USERNAME:
        name = " & ".join(p.riot_id for p in players)
    return name if len(name) <= MAX_USERNAME else f"{name[: MAX_USERNAME - 1]}…"


@dataclass(frozen=True)
class Sender:
    """Un webhook, et le joueur au nom de qui il envoie."""

    webhook: discord.Webhook
    username: str
    avatar_url: str | None
    thread: discord.Thread | None = None

    async def send(self, **message: Any) -> discord.Message:
        if self.avatar_url:
            message["avatar_url"] = self.avatar_url
        if self.thread is not None:
            message["thread"] = self.thread
        return await self.webhook.send(username=self.username, wait=True, **message)


class PlayerSenders:
    """Webhooks du bot, un par salon d'alerte (retrouvés chez Discord après un redémarrage)."""

    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self._webhooks: dict[int, discord.Webhook] = {}

    async def get(self, channel: Any, players: list[PlayerRef], icon_id: int | None = None) -> Sender | None:
        """De quoi envoyer au nom de ces joueurs (icône du premier, demandée à Riot si elle n'est pas donnée).
        None : c'est le bot qui envoie."""
        username = sender_name(players)
        if FORBIDDEN_NAME.search(username):
            return None
        thread = channel if isinstance(channel, discord.Thread) else None
        webhook = await self._webhook(channel, thread.parent if thread else channel)
        if webhook is None:
            return None
        avatar_url = await self._icon_url(icon_id) if icon_id else await self._avatar_url(players[0])
        return Sender(webhook, username, avatar_url, thread)

    async def send(self, sender: Sender, what: str, **message: Any) -> discord.Message | None:
        """Envoie au nom du joueur. None si Discord refuse le webhook : `message` peut alors partir autrement.

        Panne de Discord : DiscordServerError, car le message a peut-être été envoyé quand même.
        """
        try:
            return await sender.send(**message)
        except discord.DiscordServerError:
            raise
        except discord.HTTPException as exc:
            logger.warning("Webhook refusé pour %s, envoi sous le nom du bot : %s", what, exc)
        self._forget(sender)
        for file in message.get("files", ()):
            file.reset()  # déjà lu par le premier envoi
        return None

    def _forget(self, sender: Sender) -> None:
        """Webhook refusé (supprimé dans Discord…) : il sera cherché ou recréé à la prochaine alerte."""
        self._webhooks = {cid: w for cid, w in self._webhooks.items() if w.id != sender.webhook.id}

    async def _webhook(self, channel: Any, parent: Any) -> discord.Webhook | None:
        me = channel.guild.me
        if me is None or parent is None or not channel.permissions_for(me).manage_webhooks:
            return None
        if (known := self._webhooks.get(parent.id)) is not None:
            return known
        try:
            own = [w for w in await parent.webhooks() if w.token and w.user and w.user.id == me.id]
            webhook = own[0] if own else await parent.create_webhook(name=WEBHOOK_NAME)
        except (discord.HTTPException, OSError) as exc:
            logger.warning(
                "Webhook indisponible dans le salon %s, le bot enverra lui-même : %s", parent.id, exc
            )
            return None
        self._webhooks[parent.id] = webhook
        return webhook

    async def _avatar_url(self, player: PlayerRef) -> str | None:
        """Icône de profil LoL du joueur ; celle du bot si Riot ne la donne pas."""
        try:
            icon_id = (await self.bot.riot.summoner(player.puuid, ICON_MAX_AGE_S)).get("profileIconId")
        except RiotAPIError as exc:
            logger.warning("Icône de profil inconnue pour %s : %s", player.display, exc)
            icon_id = None
        if icon_id is None:
            return self.bot.user.display_avatar.url if self.bot.user else None
        return await self._icon_url(icon_id)

    @staticmethod
    async def _icon_url(icon_id: int) -> str:
        return utils.DDRAGON_PROFILE_ICON.format(version=await utils.get_ddragon_version(), icon_id=icon_id)
