"""Commandes préfixées : « $list », « $history Alice#EUW »… comme les commandes slash."""

from __future__ import annotations

import types
from typing import Any

import discord
import pytest

from cogs.prefix import PrefixCog, split_arguments, usage

from .conftest import CHANNEL_ID, GUILD_ID, PA, USER_ID, FakeChannel, button_labels, embeds_of


class FakeGuild:
    def __init__(self, members: dict[int, Any] | None = None) -> None:
        self.id = GUILD_ID
        self.members = members or {}
        self.me = types.SimpleNamespace(id=0)

    def get_member(self, member_id: int) -> Any:
        return self.members.get(member_id)

    async def fetch_member(self, member_id: int) -> Any:
        raise discord.NotFound(types.SimpleNamespace(status=404, reason="Not Found"), "Unknown Member")

    def get_member_named(self, name: str) -> Any:
        return next((m for m in self.members.values() if m.name == name), None)


def member(member_id: int, name: str = "someone", manage_guild: bool = False) -> Any:
    return types.SimpleNamespace(
        id=member_id,
        name=name,
        bot=False,
        mention=f"<@{member_id}>",
        guild_permissions=discord.Permissions(manage_guild=manage_guild),
    )


def message(content: str, author: Any = None, guild: Any = None) -> Any:
    return types.SimpleNamespace(
        content=content,
        author=author or member(USER_ID),
        guild=guild if guild is not None else FakeGuild(),
        channel=PrefixChannel(),
    )


class PrefixChannel(FakeChannel):
    def __init__(self) -> None:
        super().__init__(CHANNEL_ID)
        self.bot_permissions = discord.Permissions.all()

    def permissions_for(self, _member: Any) -> discord.Permissions:
        return self.bot_permissions

    async def typing(self) -> None:
        pass


@pytest.fixture
async def prefix(tracked_bot):
    await tracked_bot.load_extension("cogs.commands")
    yield PrefixCog(tracked_bot)
    await tracked_bot.unload_extension("cogs.commands")


async def send(prefix: PrefixCog, content: str, **kwargs: Any) -> list[dict[str, Any]]:
    msg = message(content, **kwargs)
    await prefix.on_message(msg)
    return msg.channel.sent


async def test_list(prefix) -> None:
    (reply,) = await send(prefix, "$list")
    assert embeds_of(reply)[0].title == "📋  Joueurs surveillés"
    assert reply["mention_author"] is False and reply["reference"] is not None


async def test_history_avec_riot_id_complet(prefix, riot) -> None:
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    (reply,) = await send(prefix, "$history Alice#EUW")
    assert embeds_of(reply)[0].title.endswith("Alice#EUW")
    assert button_labels(reply["view"]) == ["DPM.LOL — Alice"]


async def test_tag_deduit_et_erreur_traduite(prefix, db) -> None:
    (reply,) = await send(prefix, "$remove Bob")
    assert reply["content"] == "🗑️ **Bob#EUW** a été retiré de la surveillance."
    db.set_language(GUILD_ID, "en")
    (reply,) = await send(prefix, "$history Nobody")
    assert reply["content"] == "❌ **Nobody** is not tracked on this server: please give their tag."


async def test_choix(prefix) -> None:
    (reply,) = await send(prefix, "$leaderboard last week")
    assert embeds_of(reply)[0].title == "📅  Classement de la semaine dernière"
    (reply,) = await send(prefix, "$leaderboard semaine dernière")
    assert embeds_of(reply)[0].title == "📅  Classement de la semaine dernière"
    (reply,) = await send(prefix, "$leaderboard demain")
    assert reply["content"].startswith("❌ Valeur invalide pour `week` : choisis parmi `0`, `1`.")


async def test_commande_reservee_aux_gestionnaires(prefix, db) -> None:
    (reply,) = await send(prefix, "$language en")
    assert reply["content"] == "❌ Il faut la permission « Gérer le serveur » pour cette commande."
    assert db.get_language(GUILD_ID) == "fr"

    (reply,) = await send(prefix, "$language English", author=member(USER_ID, manage_guild=True))
    assert reply["content"] == "🌐 The bot now speaks English."
    assert db.get_language(GUILD_ID) == "en"


async def test_setup_channel_verifie_les_permissions_du_bot(prefix, db) -> None:
    admin = member(USER_ID, manage_guild=True)
    db.set_channel(GUILD_ID, 999)
    msg = message("$setup_channel", author=admin)
    msg.channel.bot_permissions = discord.Permissions(view_channel=True, send_messages=True)
    await prefix.on_message(msg)
    (reply,) = msg.channel.sent
    assert "« Intégrer des liens », « Joindre des fichiers »" in reply["content"]
    assert db.get_channel(GUILD_ID) == 999  # salon précédent conservé

    (reply,) = await send(prefix, "$setup_channel", author=admin)
    assert reply["content"].startswith("📢")
    assert db.get_channel(GUILD_ID) == CHANNEL_ID


async def test_argument_manquant_affiche_l_usage(prefix) -> None:
    (reply,) = await send(prefix, "$add")
    assert reply["content"] == "Utilisation : `$add <Pseudo#TAG> [member]`"


async def test_lier_un_membre_par_mention(prefix, db) -> None:
    friend = member(99, "friend")
    guild = FakeGuild({99: friend})
    author = member(USER_ID, manage_guild=True)
    (reply,) = await send(prefix, "$link Alice#EUW <@99>", author=author, guild=guild)
    assert reply["content"] == "🔗 **Alice#EUW** est maintenant lié à <@99>."
    assert db.find_player("Alice", "EUW", GUILD_ID).discord_id == 99


async def test_messages_ignores(prefix) -> None:
    assert await send(prefix, "$inconnue") == []
    assert await send(prefix, "salut $list") == []
    assert await send(prefix, "$list", author=types.SimpleNamespace(bot=True)) == []


def test_decoupage_des_arguments(prefix) -> None:
    history = prefix.bot.tree.get_command("history")
    assert split_arguments(history, "Hide on bush#KR1") == {"riot_id": "Hide on bush", "tag": "KR1"}
    assert split_arguments(history, '"Hide on bush" KR1') == {"riot_id": "Hide on bush", "tag": "KR1"}
    assert split_arguments(history, "Faker T1") == {"riot_id": "Faker", "tag": "T1"}
    goal = prefix.bot.tree.get_command("goal")
    assert split_arguments(goal, "set gold II Faker#T1") == {
        "action": "set",
        "rang": "gold",
        "division": "II",
        "riot_id": "Faker",
        "tag": "T1",
    }
    assert usage(goal) == "$goal <action> [rank] [division] [deadline] [Pseudo#TAG]"
    assert usage(prefix.bot.tree.get_command("link")) == "$link <Pseudo#TAG> [member]"
    assert usage(prefix.bot.tree.get_command("history")) == "$history [Pseudo#TAG]"


async def test_sous_commandes_goal(prefix, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)  # Alice : Gold I 50 LP chez Riot
    (reply,) = await send(prefix, "$goal set platinum III 31/12/2099")
    assert reply["content"].startswith(
        "🎯 Objectif fixé pour **Alice#EUW** : **Platinum III** avant le 31 décembre."
    )

    (reply,) = await send(prefix, "$goal remove")
    assert reply["content"].startswith("🏳️ **Alice#EUW** abandonne son objectif **Platinum III**")

    (reply,) = await send(prefix, "$goal")
    assert reply["content"] == "Utilisation : `$goal <action> [rank] [division] [deadline] [Pseudo#TAG]`"

    (reply,) = await send(prefix, "$goal nimporte")
    assert "`set`, `show`, `all`, `remove`" in reply["content"]

    (reply,) = await send(prefix, "$goal all")
    assert reply["content"].startswith("🎯 Aucun objectif")


async def test_test_alert_session_en_prefixe(prefix, riot) -> None:
    riot.match_ids[PA] = ["EUW1_100"]  # partie sans horodatage : pas de session
    admin = member(USER_ID, manage_guild=True)
    (reply,) = await send(prefix, "$test_alert Alice#EUW session", author=admin)
    assert reply["content"].startswith("🧪 Aucune partie récente pour **Alice#EUW**")
    assert embeds_of(reply)[0].title == "🌙  Fin de session pour BotDiff#DEMO"


@pytest.mark.parametrize("text", ["session", "Session recap", "récap de session"])
async def test_test_alert_session_sans_joueur(prefix, text) -> None:
    admin = member(USER_ID, manage_guild=True)
    (reply,) = await send(prefix, f"$test_alert {text}", author=admin)
    assert reply["content"].startswith("🧪 Exemple")
    assert embeds_of(reply)[0].title == "🌙  Fin de session pour BotDiff#DEMO"


async def test_test_alert_sans_argument(prefix) -> None:
    (reply,) = await send(prefix, "$test_alert", author=member(USER_ID, manage_guild=True))
    assert reply["content"].startswith("🧪 Exemple")
    assert button_labels(reply["view"]) == ["Détails"]
    assert usage(prefix.bot.tree.get_command("test_alert")) == "$test_alert [Pseudo#TAG] [alert]"
