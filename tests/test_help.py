"""/help et réponse à une simple mention du bot."""

from __future__ import annotations

import types
from typing import Any

import pytest

from cogs.commands import CommandsCog
from cogs.mention import MentionCog
from embeds.help import COMMAND_GROUPS, DOCS_URL, VOTE_URL, build_help_embed
from i18n import COMMAND_TEXTS_FR, LANGUAGES, MESSAGES

from .conftest import CHANNEL_ID, GUILD_ID, USER_ID, FakeChannel, FakeInteraction, embeds_of, invoke

BOT_ID = 777

ADD_TEXT = "Track a LoL player, and link them to a Discord member."


def message(content: str, from_bot: bool = False) -> Any:
    return types.SimpleNamespace(
        content=content,
        author=types.SimpleNamespace(id=USER_ID, bot=from_bot),
        guild=types.SimpleNamespace(id=GUILD_ID),
        channel=FakeChannel(CHANNEL_ID),
    )


@pytest.fixture
def mention(tracked_bot) -> MentionCog:
    tracked_bot._connection.user = types.SimpleNamespace(id=BOT_ID)
    return MentionCog(tracked_bot)


async def send(mention: MentionCog, content: str, **kwargs: Any) -> list[dict[str, Any]]:
    msg = message(content, **kwargs)
    await mention.on_message(msg)
    return msg.channel.sent


def _text(embed) -> str:
    return "\n".join([embed.title, embed.description, *(f"{f.name}\n{f.value}" for f in embed.fields)])


def test_toutes_les_commandes_sont_dans_l_aide() -> None:
    grouped = [name for names in COMMAND_GROUPS.values() for name in names]
    assert sorted(grouped) == sorted(c.name for c in CommandsCog.__cog_app_commands__ if c.name != "help")


def test_le_groupe_reglages_est_celui_des_commandes_reservees() -> None:
    restricted = {c.name for c in CommandsCog.__cog_app_commands__ if c.default_permissions is not None}
    assert set(COMMAND_GROUPS["help_group_admin"]) == restricted


@pytest.mark.parametrize("lang", LANGUAGES)
def test_limites_de_discord(lang) -> None:
    embed = build_help_embed(CommandsCog.__cog_app_commands__, lang)
    assert len(embed) <= 6000
    assert all(len(f.name) <= 256 and len(f.value) <= 1024 for f in embed.fields)


async def test_help_sans_configuration(bot, cmds) -> None:
    it = FakeInteraction(bot)  # ni salon, ni joueur, ni permission
    await invoke(cmds, cmds.help, it)
    (reply,) = it.sent
    assert reply["ephemeral"] is True
    text = _text(embeds_of(reply)[0])
    assert "Pour commencer" in text and DOCS_URL in text and "`/language`" in text
    assert f"`/add` · {COMMAND_TEXTS_FR[ADD_TEXT]}" in text


async def test_help_en_anglais(bot, cmds, db) -> None:
    db.set_language(GUILD_ID, "en")
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.help, it)
    text = _text(embeds_of(it.sent[0])[0])
    assert "Getting started" in text and f"`/add` · {ADD_TEXT}" in text


@pytest.mark.parametrize(("lang", "label"), [("fr", "Voter sur Top.gg"), ("en", "Vote on Top.gg")])
async def test_bouton_de_vote(bot, cmds, db, lang, label) -> None:
    db.set_language(GUILD_ID, lang)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.help, it)
    (button,) = it.sent[0]["view"].children
    assert (button.label, button.url) == (label, VOTE_URL)


async def test_help_en_message_prive(bot, cmds) -> None:
    it = FakeInteraction(bot, guild_id=None)
    await invoke(cmds, cmds.help, it)
    assert embeds_of(it.sent[0])


@pytest.mark.parametrize("content", [f"<@{BOT_ID}>", f" <@!{BOT_ID}> ", f"<@{BOT_ID}> help"])
async def test_mention_du_bot(mention, content) -> None:
    (reply,) = await send(mention, content)
    assert "`/help`" in reply["content"]
    assert reply["reference"] is not None and reply["mention_author"] is False


@pytest.mark.parametrize("content", ["<@123>", f"<@{BOT_ID}> t'es nul", f"salut <@{BOT_ID}>", "", "$list"])
async def test_autres_mentions_ignorees(mention, content) -> None:
    assert await send(mention, content) == []


async def test_mention_par_un_bot_ignoree(mention) -> None:
    assert await send(mention, f"<@{BOT_ID}>", from_bot=True) == []


async def test_aide_integree_de_discord_py_desactivee(bot, monkeypatch) -> None:
    """« @BotDiff help » ne doit recevoir que notre réponse."""
    processed = []

    async def process_commands(message) -> None:
        processed.append(message)

    monkeypatch.setattr(bot, "process_commands", process_commands)
    await bot.on_message(message(f"<@{BOT_ID}> help"))
    assert processed == []


async def test_mention_bilingue_tant_que_la_langue_n_est_pas_enregistree(mention, db) -> None:
    fr, en = MESSAGES["help_mention"]["fr"], MESSAGES["help_mention"]["en"]
    (reply,) = await send(mention, f"<@{BOT_ID}>")
    assert reply["content"] == f"{fr}\n{en}"
    for lang, expected in (("fr", fr), ("en", en)):
        db.set_language(GUILD_ID, lang)
        (reply,) = await send(mention, f"<@{BOT_ID}>")
        assert reply["content"] == expected
