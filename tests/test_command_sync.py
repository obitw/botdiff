"""Commandes slash synchronisées avec Discord seulement quand elles ont changé."""

from __future__ import annotations

import discord
import pytest
from discord import app_commands

from command_sync import sync_if_changed
from i18n import CommandTranslator


@pytest.fixture
async def tree(monkeypatch):
    client = discord.Client(intents=discord.Intents.none())
    client._connection.application_id = 123
    tree = app_commands.CommandTree(client)
    await tree.set_translator(CommandTranslator())

    @tree.command(name="ping", description="Ping")
    async def ping(interaction: discord.Interaction) -> None: ...

    calls: list[int] = []

    async def fake_sync(**_):
        calls.append(1)
        return []

    monkeypatch.setattr(tree, "sync", fake_sync)
    monkeypatch.delenv("BOTDIFF_FORCE_SYNC", raising=False)
    tree.calls = calls
    yield tree
    await client.close()


async def test_premier_demarrage_puis_rien(tree, tmp_path) -> None:
    path = tmp_path / "commands.sha256"
    assert await sync_if_changed(tree, path) is True
    assert await sync_if_changed(tree, path) is False  # redémarrage sans changement
    assert len(tree.calls) == 1 and path.exists()


async def test_commande_modifiee_resynchronisee(tree, tmp_path) -> None:
    path = tmp_path / "commands.sha256"
    await sync_if_changed(tree, path)

    @tree.command(name="pong", description="Pong")
    async def pong(interaction: discord.Interaction) -> None: ...

    assert await sync_if_changed(tree, path) is True
    assert len(tree.calls) == 2


async def test_autre_application_resynchronisee(tree, tmp_path) -> None:
    path = tmp_path / "commands.sha256"
    await sync_if_changed(tree, path)
    tree.client._connection.application_id = 456  # autre bot (token de dev, par exemple)
    assert await sync_if_changed(tree, path) is True


async def test_synchronisation_forcee(tree, tmp_path, monkeypatch) -> None:
    path = tmp_path / "commands.sha256"
    await sync_if_changed(tree, path)
    monkeypatch.setenv("BOTDIFF_FORCE_SYNC", "1")
    assert await sync_if_changed(tree, path) is True


async def test_echec_de_synchronisation_pas_d_empreinte(tree, tmp_path, monkeypatch) -> None:
    path = tmp_path / "commands.sha256"

    async def failing_sync(**_):
        raise discord.HTTPException(type("R", (), {"status": 429, "reason": "Too Many"})(), "rate limited")

    monkeypatch.setattr(tree, "sync", failing_sync)
    with pytest.raises(discord.HTTPException):
        await sync_if_changed(tree, path)
    assert not path.exists()  # retentée au prochain démarrage


async def test_empreinte_des_vraies_commandes_stable(riot, db) -> None:
    """Deux démarrages du bot donnent la même empreinte : pas de synchronisation inutile."""
    from bot import BotDiff
    from command_sync import command_payload, fingerprint

    prints = []
    for _ in range(2):
        bot = BotDiff(riot_api=riot, db=db)
        bot._connection.application_id = 123
        for ext in ("cogs.commands", "cogs.mention"):
            await bot.load_extension(ext)
        await bot.tree.set_translator(CommandTranslator())
        payload = await command_payload(bot.tree)
        assert len(payload) > 5
        prints.append(fingerprint(123, payload))
        for ext in ("cogs.commands", "cogs.mention"):
            await bot.unload_extension(ext)
    assert prints[0] == prints[1]
