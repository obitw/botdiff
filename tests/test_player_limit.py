"""Limite de joueurs suivis par serveur (MAX_PLAYERS_PER_GUILD)."""

from __future__ import annotations

from typing import Any

from models import PlayerRef

from .conftest import CHANNEL_ID, GUILD_2, GUILD_ID, PA, FakeInteraction, invoke
from .test_prefix import prefix, send  # noqa: F401  (fixture)

FULL = (
    "❌ Ce serveur suit déjà 2 joueurs, et la limite est de 2. "
    "Retire-en un avec `/remove` avant d'en ajouter un autre."
)


async def add(cmds: Any, bot: Any, *args: str, guild_id: int = GUILD_ID) -> FakeInteraction:
    it = FakeInteraction(bot, guild_id=guild_id)
    await invoke(cmds, cmds.add, it, *args)
    return it


async def test_refus_une_fois_la_limite_atteinte(tracked_bot, cmds, db, riot) -> None:
    tracked_bot.max_players = 2
    riot.accounts["puuid-C"] = ("Carol", "EUW")

    it = await add(cmds, tracked_bot, "Carol", "EUW")
    (reply,) = it.sent
    assert reply["content"] == FULL and reply["ephemeral"] is True
    assert not it.deferred  # refusé avant toute requête à Riot

    db.remove_player("Bob", "EUW", GUILD_ID)
    it = await add(cmds, tracked_bot, "Carol", "EUW")
    assert it.sent[0]["content"].startswith("✅")


async def test_joueur_deja_suivi_et_autre_serveur(tracked_bot, cmds) -> None:
    tracked_bot.max_players = 2
    it = await add(cmds, tracked_bot, "Alice", "EUW")
    assert it.sent[0]["content"].startswith("⚠️")  # déjà suivi, pas « limite atteinte »
    it = await add(cmds, tracked_bot, "Alice", "EUW", guild_id=GUILD_2)
    assert it.sent[0]["content"].startswith("✅")


async def test_ajouts_simultanes(tracked_bot, cmds, db, riot, monkeypatch) -> None:
    """La place se remplit pendant la recherche du compte chez Riot."""
    tracked_bot.max_players = 3
    riot.accounts["puuid-C"] = ("Carol", "EUW")
    get_player = riot.get_player

    async def slow(name: str, tag: str) -> PlayerRef:
        db.add_player("Dave", "EUW", "puuid-D", GUILD_ID)
        return await get_player(name, tag)

    monkeypatch.setattr(riot, "get_player", slow)
    it = await add(cmds, tracked_bot, "Carol", "EUW")
    assert "la limite est de 3" in it.sent[0]["content"]
    assert len(db.list_players(GUILD_ID)) == 3


async def test_serveur_deja_au_dessus_garde_ses_joueurs(
    tracked_bot, tracking, cmds, riot, channel, db
) -> None:
    tracked_bot.max_players = 1
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_400", "EUW1_100"]
    await tracking.run_cycle()
    assert channel.id == CHANNEL_ID and len(channel.sent) == 1
    assert len(db.list_players(GUILD_ID)) == 2


async def test_zero_sans_limite(tracked_bot, cmds, riot) -> None:
    tracked_bot.max_players = 0
    riot.accounts["puuid-C"] = ("Carol", "EUW")
    it = await add(cmds, tracked_bot, "Carol", "EUW")
    assert it.sent[0]["content"].startswith("✅")


async def test_prefixe(prefix, db) -> None:  # noqa: F811
    prefix.bot.max_players = 2
    (reply,) = await send(prefix, "$add Carol#EUW")
    assert reply["content"] == FULL
