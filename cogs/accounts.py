"""Compte LoL dont parle une commande : pseudo et tag tapés, joueur suivi, compte lié à l'utilisateur."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord.app_commands import locale_str as _

from database import TrackedPlayer
from models import PlayerRef, name_key, split_riot_id
from services import UserFacingError

if TYPE_CHECKING:
    from bot import BotDiff

RIOT_ID_OR_SELF_DESC = _("Riot name of the player (empty: your linked account)")
TAG_OPTIONAL_DESC = _("Tagline (optional if the name is tracked and unique on the server)")


def can_manage_guild(interaction: discord.Interaction) -> bool:
    permissions = getattr(interaction, "permissions", None)
    return bool(permissions and permissions.manage_guild)


class AccountLookup:
    """Base des commandes slash : langue de la réponse et recherche du compte."""

    bot: BotDiff

    def lang(self, interaction: discord.Interaction) -> str:
        return self.bot.language_for(interaction)

    def _account(
        self, interaction: discord.Interaction, riot_id: str | None, tag: str | None
    ) -> PlayerRef | tuple[str, str]:
        """Compte demandé : lié à l'utilisateur (sans pseudo) ou suivi ici, sinon (pseudo, tag) à demander à Riot."""
        assert interaction.guild_id is not None
        if not riot_id:
            return self._own_account(interaction, "no_linked_account").ref
        riot_id, tag = self._full_riot_id(interaction.guild_id, riot_id, tag)
        tracked = self.bot.db.find_player(riot_id, tag, interaction.guild_id)
        return tracked.ref if tracked else (riot_id, tag)

    async def _player(self, account: PlayerRef | tuple[str, str]) -> PlayerRef:
        """Joueur d'un compte trouvé par _account : demandé à Riot seulement s'il n'est pas suivi ici."""
        return account if isinstance(account, PlayerRef) else await self.bot.riot.get_player(*account)

    def _own_account(self, interaction: discord.Interaction, missing: str) -> TrackedPlayer:
        """Le seul compte lié à l'utilisateur ; `missing` : message s'il n'y en a pas."""
        assert interaction.guild_id is not None
        accounts = self.bot.db.players_linked_to(interaction.guild_id, interaction.user.id)
        if not accounts:
            raise UserFacingError(missing)
        if len(accounts) > 1:
            raise UserFacingError(
                "several_linked_accounts", players=", ".join(f"**{p.ref.display}**" for p in accounts)
            )
        return accounts[0]

    def _tracked_player(self, guild_id: int, riot_id: str, tag: str | None) -> TrackedPlayer:
        riot_id, tag = self._full_riot_id(guild_id, riot_id, tag)
        player = self.bot.db.find_player(riot_id, tag, guild_id)
        if player is None:
            raise UserFacingError("not_tracked", player=f"{riot_id}#{tag}")
        return player

    def _full_riot_id(self, guild_id: int, riot_id: str, tag: str | None) -> tuple[str, str]:
        """(pseudo, tag). Sans tag, ni dans « Pseudo#TAG » : celui du joueur suivi de ce pseudo s'il est le seul."""
        riot_id, tag = split_riot_id(riot_id, tag)
        if tag:
            return riot_id, tag
        tags = list(
            dict.fromkeys(
                p.tag for p in self.bot.db.list_players(guild_id) if name_key(p.riot_id) == name_key(riot_id)
            )
        )
        if len(tags) == 1:
            return riot_id, tags[0]
        if not tags:
            raise UserFacingError("tag_unknown", name=riot_id)
        raise UserFacingError("tag_ambiguous", name=riot_id, tags=", ".join(f"#{tag}" for tag in tags))
