"""Sauvegarde de la base envoyée dans un salon Discord (webhook)."""

from __future__ import annotations

import gzip
import sqlite3
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import discord
import pytest

from cogs import backup as backup_module
from cogs.backup import BackupCog, make_backup
from leaderboard import TIMEZONE

from .conftest import GUILD_ID, PA, PB

WEBHOOK = "https://discord.com/api/webhooks/1/secret"


class FakeWebhook:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fail = fail

    async def send(self, content: str, **kwargs: Any) -> SimpleNamespace:
        if self.fail:
            raise discord.HTTPException(type("R", (), {"status": 500, "reason": "boom"})(), "boom")
        kwargs["content"] = content
        self.sent.append(kwargs)
        return SimpleNamespace(id=1000 + len(self.sent))


@pytest.fixture
def webhook(monkeypatch) -> FakeWebhook:
    hook = FakeWebhook()
    urls = []

    def from_url(url: str, session: Any = None) -> FakeWebhook:
        urls.append(url)
        return hook

    monkeypatch.setattr(backup_module.discord.Webhook, "from_url", from_url)
    # Le faux webhook n'utilise pas la session HTTP : pas de vraie session aiohttp laissée ouverte.
    monkeypatch.setattr(backup_module.embed_utils, "get_session", lambda: None)
    hook.urls = urls  # type: ignore[attr-defined]
    return hook


def test_sauvegarde_complete_et_restaurable(tracked_bot, db) -> None:
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, 1000)
    backup = make_backup(db, datetime(2026, 12, 3, 4, 0, tzinfo=TIMEZONE))

    assert backup.filename == "botdiff-2026-12-03-0400.db.gz"
    assert (backup.players, backup.guilds, backup.games) == (2, 1, 1)

    restored = sqlite3.connect(":memory:")
    restored.deserialize(gzip.decompress(backup.data))
    puuids = {row[0] for row in restored.execute("SELECT puuid FROM tracked_players")}
    assert puuids == {PA, PB}
    assert restored.execute("PRAGMA user_version").fetchone()[0] == db.schema_version


async def test_envoi_dans_le_salon(tracked_bot, webhook) -> None:
    cog = BackupCog(tracked_bot, webhook_url=WEBHOOK)
    assert await cog.send_backup("quotidienne") is True

    (sent,) = webhook.sent
    assert webhook.urls == [WEBHOOK]
    assert sent["content"].startswith("💾 **Sauvegarde quotidienne** · 2 joueur(s) suivi(s) sur 1 serveur(s)")
    assert sent["file"].filename.endswith(".db.gz")
    assert tracked_bot.db.backup_messages() == {1001}  # retenu, pour le supprimer plus tard
    assert "username" not in sent  # nom et avatar : ceux du webhook, réglés dans Discord


async def test_une_seule_sauvegarde_au_demarrage(tracked_bot, webhook) -> None:
    cog = BackupCog(tracked_bot, webhook_url=WEBHOOK)
    await cog.on_ready()
    await cog.on_ready()  # reconnexion : pas de nouvel envoi
    assert len(webhook.sent) == 1
    assert "au démarrage" in webhook.sent[0]["content"]


async def test_sans_webhook_rien_n_est_envoye(tracked_bot, webhook) -> None:
    cog = BackupCog(tracked_bot, webhook_url="")
    await cog.cog_load()
    await cog.on_ready()
    assert not cog.nightly_backup.is_running()
    assert webhook.sent == []


async def test_echec_d_envoi_ne_plante_pas(tracked_bot, webhook) -> None:
    webhook.fail = True
    cog = BackupCog(tracked_bot, webhook_url=WEBHOOK)
    assert await cog.send_backup("quotidienne") is False
