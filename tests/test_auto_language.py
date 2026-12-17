"""Langue choisie automatiquement tant que le serveur n'en a pas enregistré une."""

from __future__ import annotations

import discord
import pytest
from discord import app_commands

from embeds.views import MatchDetailsButton

from .conftest import CHANNEL_ID, GUILD_ID, USER_ID, FakeInteraction, invoke
from .test_prefix import member, prefix, send  # noqa: F401  (fixture)

FR, EN, DE = discord.Locale.french, discord.Locale.american_english, discord.Locale.german


@pytest.mark.parametrize(("locale", "start"), [(FR, "📋 Aucun"), (EN, "📋 No"), (DE, "📋 No")])
async def test_reponse_dans_la_langue_de_l_utilisateur(bot, cmds, db, locale, start) -> None:
    it = FakeInteraction(bot, locale=locale)
    await invoke(cmds, cmds.list_players, it)
    assert it.sent[0]["content"].startswith(start)
    assert db.saved_language(GUILD_ID) is None  # une simple commande n'enregistre rien


async def test_erreurs_et_boutons_aussi(bot, cmds) -> None:
    it = FakeInteraction(bot, locale=EN)
    await invoke(cmds, cmds.history, it, "Nobody")
    assert "is not tracked on this server" in it.sent[0]["content"]

    it = FakeInteraction(bot, locale=EN)
    await MatchDetailsButton("EUW1_999").callback(it)
    assert "not found" in it.sent[0]["content"]


async def test_preferred_locale_ignoree(bot, cmds) -> None:
    it = FakeInteraction(bot, locale=FR)
    it.guild.preferred_locale = EN
    it.guild_locale = EN
    await invoke(cmds, cmds.list_players, it)
    assert it.sent[0]["content"].startswith("📋 Aucun")


@pytest.mark.parametrize(("locale", "lang"), [(FR, "fr"), (EN, "en"), (DE, "en")])
async def test_premier_setup_channel_enregistre_la_langue(bot, cmds, db, locale, lang) -> None:
    await invoke(cmds, cmds.setup_channel, FakeInteraction(bot, locale=locale))
    assert db.saved_language(GUILD_ID) == lang
    assert db.get_language(GUILD_ID) == lang  # lue par les alertes automatiques

    # Ensuite, la langue du serveur l'emporte sur celle de chacun, même en relançant la commande.
    other = EN if lang == "fr" else FR
    await invoke(cmds, cmds.setup_channel, FakeInteraction(bot, locale=other))
    assert db.saved_language(GUILD_ID) == lang


async def test_setup_channel_refuse_n_enregistre_rien(bot, cmds, db) -> None:
    it = FakeInteraction(bot, locale=EN)
    it.app_permissions = discord.Permissions.none()
    await invoke(cmds, cmds.setup_channel, it)
    assert "I can't post alerts" in it.sent[0]["content"]
    assert db.saved_language(GUILD_ID) is None


async def test_language_l_emporte_sur_la_locale(bot, cmds, db) -> None:
    it = FakeInteraction(bot, locale=EN)
    await invoke(cmds, cmds.language, it, app_commands.Choice(name="Français", value="fr"))
    await invoke(cmds, cmds.setup_channel, FakeInteraction(bot, locale=EN))
    assert db.saved_language(GUILD_ID) == "fr"


async def test_prefixe_sans_locale_en_francais(prefix, db) -> None:  # noqa: F811
    with db.conn:
        db.conn.execute("DELETE FROM config")
    (reply,) = await send(prefix, "$setup_channel", author=member(USER_ID, manage_guild=True))
    assert reply["content"] == f"📢 Les alertes de fin de partie seront envoyées dans <#{CHANNEL_ID}>."
    assert db.saved_language(GUILD_ID) == "fr"
