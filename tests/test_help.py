"""/help, $help et réponse à une simple mention du bot."""

from __future__ import annotations

import types

import pytest

from cogs.commands import CommandsCog
from embeds.help import COMMAND_GROUPS, DOCS_URL, VOTE_URL, build_help_embed
from i18n import COMMAND_TEXTS_FR, LANGUAGES, MESSAGES

from .conftest import GUILD_ID, FakeInteraction, embeds_of, invoke
from .test_prefix import message, prefix, send  # noqa: F401  (fixture)

BOT_ID = 777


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
    assert f"`/add` · {COMMAND_TEXTS_FR['Track a LoL player.']}" in text


async def test_help_en_anglais(bot, cmds, db) -> None:
    db.set_language(GUILD_ID, "en")
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.help, it)
    text = _text(embeds_of(it.sent[0])[0])
    assert "Getting started" in text and "`/add` · Track a LoL player." in text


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


async def test_help_avec_le_prefixe(prefix) -> None:  # noqa: F811
    (reply,) = await send(prefix, "$help")
    assert DOCS_URL in _text(embeds_of(reply)[0])
    assert reply["view"].children[0].url == VOTE_URL
    assert "ephemeral" not in reply  # n'existe pas pour un message normal


@pytest.mark.parametrize("content", [f"<@{BOT_ID}>", f" <@!{BOT_ID}> ", f"<@{BOT_ID}> help"])
async def test_mention_du_bot(prefix, content) -> None:  # noqa: F811
    prefix.bot._connection.user = types.SimpleNamespace(id=BOT_ID)
    (reply,) = await send(prefix, content)
    assert "`/help`" in reply["content"]
    assert reply["reference"] is not None and reply["mention_author"] is False


@pytest.mark.parametrize("content", ["<@123>", f"<@{BOT_ID}> t'es nul", f"salut <@{BOT_ID}>"])
async def test_autres_mentions_ignorees(prefix, content) -> None:  # noqa: F811
    prefix.bot._connection.user = types.SimpleNamespace(id=BOT_ID)
    assert await send(prefix, content) == []


async def test_aide_integree_de_discord_py_desactivee(bot, monkeypatch) -> None:
    """« @BotDiff help » ne doit recevoir que notre réponse."""
    processed = []

    async def process_commands(message) -> None:
        processed.append(message)

    monkeypatch.setattr(bot, "process_commands", process_commands)
    await bot.on_message(message(f"<@{BOT_ID}> help"))
    assert processed == []


async def test_mention_bilingue_tant_que_la_langue_n_est_pas_enregistree(prefix, db) -> None:  # noqa: F811
    prefix.bot._connection.user = types.SimpleNamespace(id=BOT_ID)
    fr, en = MESSAGES["help_mention"]["fr"], MESSAGES["help_mention"]["en"]
    (reply,) = await send(prefix, f"<@{BOT_ID}>")
    assert reply["content"] == f"{fr}\n{en}"
    for lang, expected in (("fr", fr), ("en", en)):
        db.set_language(GUILD_ID, lang)
        (reply,) = await send(prefix, f"<@{BOT_ID}>")
        assert reply["content"] == expected
