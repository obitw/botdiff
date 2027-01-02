"""Arrivées, départs et liste des serveurs, postés dans un salon privé (webhook)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import discord
import pytest

from bot import BotDiff
from cogs import guild_log
from cogs.guild_log import MAX_MESSAGE, GuildLogCog

from .conftest import GUILD_2, GUILD_ID

WEBHOOK = "https://discord.com/api/webhooks/2/secret"


def guild(guild_id: int, name: str, members: int | None = 12) -> Any:
    return SimpleNamespace(
        id=guild_id, name=name, member_count=members, preferred_locale=discord.Locale.american_english
    )


@pytest.fixture
def sent(monkeypatch) -> list[str]:
    messages: list[str] = []

    async def send(content: str, *, allowed_mentions: discord.AllowedMentions) -> None:
        assert len(content) <= MAX_MESSAGE
        assert allowed_mentions.to_dict() == {"parse": []}  # un nom de serveur ne notifie personne
        messages.append(content)

    monkeypatch.setattr(
        guild_log.discord.Webhook, "from_url", lambda url, session: SimpleNamespace(send=send)
    )
    monkeypatch.setattr(guild_log.embed_utils, "get_session", lambda: None)
    return messages


@pytest.fixture
def guilds(monkeypatch) -> list[Any]:
    current = [guild(GUILD_ID, "Les Potes"), guild(GUILD_2, "Ranked Only")]
    monkeypatch.setattr(BotDiff, "guilds", property(lambda _: current))
    return current


async def test_ajout_et_retrait(tracked_bot, db, guilds, sent) -> None:
    db.set_language(GUILD_ID, "fr")
    cog = GuildLogCog(tracked_bot, WEBHOOK)
    await cog.on_guild_join(guilds[1])
    left = guilds.pop(0)  # discord.py l'a déjà retiré de sa liste
    await cog.on_guild_remove(left)
    assert sent == [
        f"📥 Ajouté à **Ranked Only** (`{GUILD_2}`)\n12 membre(s) · en-US (Discord) · 2 serveur(s) au total",
        f"📤 Retiré de **Les Potes** (`{GUILD_ID}`)\n12 membre(s) · Français · 1 serveur(s) au total",
    ]


async def test_liste_au_demarrage(tracked_bot, guilds, sent) -> None:
    cog = GuildLogCog(tracked_bot, WEBHOOK)
    await cog.on_ready()
    await cog.on_ready()  # reconnexion : pas de nouvelle liste
    assert sent == [
        "🚀 Démarrage · 2 serveur(s), 2 joueur(s) suivi(s)\n"
        f"**Les Potes** (`{GUILD_ID}`) · 2 joueur(s)\n"
        f"**Ranked Only** (`{GUILD_2}`) · 0 joueur(s)"
    ]


async def test_longue_liste_en_plusieurs_messages(tracked_bot, guilds, sent) -> None:
    guilds[:] = [guild(i, f"Serveur {i} " + "x" * 80) for i in range(100, 160)]
    await GuildLogCog(tracked_bot, WEBHOOK).on_ready()
    assert len(sent) > 1
    assert all(f"`{i}`" in "".join(sent) for i in range(100, 160))


async def test_nom_avec_du_markdown(tracked_bot, guilds, sent) -> None:
    await GuildLogCog(tracked_bot, WEBHOOK).on_guild_join(guild(7, "**@everyone** `x`", None))
    assert r"\*\*@everyone\*\* \`x\`" in sent[0] and "\n? membre(s)" in sent[0]


async def test_sans_webhook(tracked_bot, guilds, sent, monkeypatch) -> None:
    monkeypatch.delenv("GUILDS_WEBHOOK", raising=False)
    cog = GuildLogCog(tracked_bot)
    await cog.on_ready()
    await cog.on_guild_join(guilds[0])
    assert sent == []


async def test_echec_d_envoi_ne_plante_pas(tracked_bot, guilds, monkeypatch) -> None:
    async def refuse(*_: Any, **__: Any) -> None:
        raise discord.HTTPException(SimpleNamespace(status=404, reason="gone"), "gone")

    monkeypatch.setattr(guild_log.discord.Webhook, "from_url", lambda *_, **__: SimpleNamespace(send=refuse))
    monkeypatch.setattr(guild_log.embed_utils, "get_session", lambda: None)
    await GuildLogCog(tracked_bot, WEBHOOK).on_guild_join(guilds[0])
