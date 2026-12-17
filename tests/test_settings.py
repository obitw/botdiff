"""/settings : réglages oui/non de chaque serveur."""

from __future__ import annotations

import pytest
from discord import app_commands

from cogs.commands import SETTING_NAMES
from database import GUILD_OPTIONS
from i18n import MESSAGES

from .conftest import GUILD_2, GUILD_ID, USER_ID, FakeInteraction, invoke
from .test_prefix import member, prefix, send  # noqa: F401  (fixture)

REFUSED = "❌ Sur ce serveur, il faut la permission « Gérer le serveur » pour ajouter ou retirer un joueur."


def choice(value: str) -> app_commands.Choice[str]:
    return app_commands.Choice(name=value, value=value)


def test_chaque_reglage_a_son_nom_et_son_texte() -> None:
    assert set(SETTING_NAMES) == set(GUILD_OPTIONS)
    assert all(f"setting_{name}" in MESSAGES for name in GUILD_OPTIONS)


def test_valeurs_par_serveur(db) -> None:
    for name, default in GUILD_OPTIONS.items():
        assert db.get_option(GUILD_ID, name) is default
        db.set_option(GUILD_ID, name, not default)
        assert db.get_option(GUILD_ID, name) is not default
        assert db.get_option(GUILD_2, name) is default
        db.set_option(GUILD_ID, name, default)
        assert db.get_option(GUILD_ID, name) is default
    with pytest.raises(ValueError):
        db.set_option(GUILD_ID, "inconnu", True)


async def test_afficher_puis_changer(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.settings, it)
    (reply,) = it.sent
    assert reply["ephemeral"] is True
    assert "« Gérer le serveur » : **désactivé**" in reply["content"]

    it = FakeInteraction(bot)
    await invoke(cmds, cmds.settings, it, choice("managers_only"), choice("on"))
    assert it.sent[0]["content"].startswith("✅ `/add` et `/remove`")
    assert it.sent[0]["content"].endswith("**activé**")
    assert db.get_option(GUILD_ID, "managers_only") is True


async def test_reglage_sans_valeur_ne_change_rien(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.settings, it, choice("managers_only"))
    assert it.sent[0]["content"].startswith("⚙️")
    assert db.get_option(GUILD_ID, "managers_only") is False


async def test_add_et_remove_ouverts_par_defaut(bot, cmds, db) -> None:
    await invoke(cmds, cmds.add, FakeInteraction(bot), "Alice", "EUW")
    assert len(db.list_players(GUILD_ID)) == 1
    await invoke(cmds, cmds.remove, FakeInteraction(bot), "Alice", "EUW")
    assert db.list_players(GUILD_ID) == []


async def test_add_et_remove_reserves(tracked_bot, cmds, db, riot) -> None:
    db.set_option(GUILD_ID, "managers_only", True)
    for command in (cmds.add, cmds.remove):
        it = FakeInteraction(tracked_bot)
        await invoke(cmds, command, it, "Alice", "EUW")
        (reply,) = it.sent
        assert reply["content"] == REFUSED and reply["ephemeral"] is True
    assert len(db.list_players(GUILD_ID)) == 2

    it = FakeInteraction(tracked_bot, manage_guild=True)
    await invoke(cmds, cmds.remove, it, "Alice", "EUW")
    await invoke(cmds, cmds.add, FakeInteraction(tracked_bot, manage_guild=True), "Alice", "EUW")
    assert len(db.list_players(GUILD_ID)) == 2


async def test_prefixe(prefix, db) -> None:  # noqa: F811
    admin = member(USER_ID, manage_guild=True)
    (reply,) = await send(prefix, "$settings managers_only on")
    assert "Gérer le serveur" in reply["content"]
    assert db.get_option(GUILD_ID, "managers_only") is False

    (reply,) = await send(prefix, "$settings managers_only on", author=admin)
    assert reply["content"].endswith("**activé**")
    for text in ("$add Alice#EUW", "$remove Bob"):
        (reply,) = await send(prefix, text)
        assert reply["content"] == REFUSED
    (reply,) = await send(prefix, "$remove Bob", author=admin)
    assert reply["content"].startswith("🗑️")
