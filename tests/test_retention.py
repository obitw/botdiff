"""Suppression automatique : serveurs quittés, cache des parties, anciennes sauvegardes."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import discord
import pytest

from cogs import backup as backup_module
from cogs.backup import BackupCog
from cogs.retention import DAY_S, MISSING_ACCESS, UNKNOWN_GUILD, RetentionCog
from database import GUILD_TABLES, Database
from disk_cache import DiskCache
from leaderboard import TIMEZONE
from models import QUEUE_RANKED_SOLO

from .conftest import CHANNEL_2, CHANNEL_ID, GUILD_2, GUILD_ID, PA, PB

T0 = 1_800_000_000.0  # « maintenant » des tests
NOW = datetime(2027, 3, 1, 5, 0, tzinfo=TIMEZONE)


def http_error(cls: type[discord.HTTPException], status: int, code: int = 0) -> discord.HTTPException:
    return cls(SimpleNamespace(status=status, reason="x"), {"code": code, "message": "x"})  # type: ignore[arg-type]


GONE = http_error(discord.NotFound, 404, UNKNOWN_GUILD)
OUTAGE = http_error(discord.DiscordServerError, 503)


# ── Serveurs quittés ────────────────────────────────────────
class Discord:
    """Serveurs vus par le bot, et réponse de l'API pour les autres."""

    def __init__(self) -> None:
        self.guilds = {GUILD_ID, GUILD_2}
        self.error: Exception | None = GONE
        self.asked: list[int] = []

    def get_guild(self, guild_id: int) -> Any:
        return SimpleNamespace(id=guild_id) if guild_id in self.guilds else None

    async def fetch_guild(self, guild_id: int, **_: Any) -> Any:
        self.asked.append(guild_id)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(id=guild_id)


@pytest.fixture
def servers(bot, db, monkeypatch) -> Discord:
    """Alice sur les deux serveurs, Bob seulement sur le deuxième."""
    for guild_id, channel_id in ((GUILD_ID, CHANNEL_ID), (GUILD_2, CHANNEL_2)):
        db.add_player("Alice", "EUW", PA, guild_id)
        db.set_channel(guild_id, channel_id)
        db.set_language(guild_id, "fr")
        db.set_option(guild_id, "managers_only", True)
        db.record_match_result(PA, guild_id, "EUW1_1", True, 1000)
        db.set_goal(PA, guild_id, "GOLD", "I", 1000, None, 900)
    db.add_player("Bob", "EUW", PB, GUILD_2)
    for puuid in (PA, PB):
        db.record_lp(puuid, QUEUE_RANKED_SOLO, 1200, 1000)
    fake = Discord()
    monkeypatch.setattr(bot, "get_guild", fake.get_guild)
    monkeypatch.setattr(bot, "fetch_guild", fake.fetch_guild)
    return fake


@pytest.fixture
def cog(bot) -> RetentionCog:
    return RetentionCog(bot)


def content(db: Database, guild_id: int) -> dict[str, list[tuple]]:
    return {
        t: [tuple(r) for r in db.conn.execute(f"SELECT * FROM {t} WHERE guild_id=?", (guild_id,))]
        for t in GUILD_TABLES
    }


async def test_serveur_quitte_supprime_apres_30_jours(cog, db, servers) -> None:
    other = content(db, GUILD_ID)
    before = content(db, GUILD_2)
    assert all(before.values()) and all(other.values())  # chaque table est vraiment remplie
    servers.guilds.discard(GUILD_2)

    await cog.check_guilds(T0)
    await cog.check_guilds(T0 + 30 * DAY_S - 1)
    assert content(db, GUILD_2) == before  # pas encore

    await cog.check_guilds(T0 + 30 * DAY_S)
    assert not any(content(db, GUILD_2).values()) and db.guild_ids() == [GUILD_ID]
    assert db.guild_left_at(GUILD_2) is None
    assert content(db, GUILD_ID) == other  # l'autre serveur n'a pas bougé
    assert db.lp_history(PA, QUEUE_RANKED_SOLO)  # Alice est encore suivie ailleurs
    assert not db.lp_history(PB, QUEUE_RANKED_SOLO)  # Bob ne l'est plus nulle part


def test_toutes_les_tables_avec_un_serveur_sont_prevues(db) -> None:
    tables = [r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    with_guild = {
        t for t in tables if "guild_id" in {c[1] for c in db.conn.execute(f"PRAGMA table_info({t})")}
    }
    assert with_guild == {*GUILD_TABLES, "left_guilds"}


async def test_reinvite_la_suppression_est_annulee(cog, db, servers) -> None:
    before = content(db, GUILD_2)
    servers.guilds.discard(GUILD_2)
    await cog.check_guilds(T0)
    servers.guilds.add(GUILD_2)
    await cog.on_guild_join(SimpleNamespace(id=GUILD_2))
    assert db.guild_left_at(GUILD_2) is None

    await cog.check_guilds(T0 + 100 * DAY_S)
    assert content(db, GUILD_2) == before
    # Un nouveau départ repart pour 30 jours entiers.
    servers.guilds.discard(GUILD_2)
    await cog.check_guilds(T0 + 101 * DAY_S)
    await cog.check_guilds(T0 + 130 * DAY_S)
    assert content(db, GUILD_2) == before


async def test_reinvite_pendant_que_le_bot_etait_arrete(cog, db, servers) -> None:
    """Pas d'événement reçu : le serveur est là au démarrage, même après l'échéance."""
    before = content(db, GUILD_2)
    db.mark_guild_left(GUILD_2, int(T0))
    await cog.check_guilds(T0 + 40 * DAY_S)
    assert content(db, GUILD_2) == before and db.guild_left_at(GUILD_2) is None


async def test_evenement_de_depart(cog, db, servers) -> None:
    await cog.on_guild_remove(SimpleNamespace(id=GUILD_2))
    first = db.guild_left_at(GUILD_2)
    assert first is not None
    servers.guilds.discard(GUILD_2)
    await cog.check_guilds(first + 10 * DAY_S)
    assert db.guild_left_at(GUILD_2) == first  # la date du départ ne bouge pas
    await cog.on_guild_remove(SimpleNamespace(id=999))  # serveur sans données : rien à noter
    assert db.guild_left_at(999) is None


@pytest.mark.parametrize(
    "error",
    [
        OUTAGE,
        http_error(discord.HTTPException, 429),
        http_error(discord.NotFound, 404, 0),  # 404 sans le code « serveur inconnu »
        TimeoutError(),
        ConnectionResetError(),
    ],
    ids=["503", "429", "404_sans_code", "delai", "coupure"],
)
async def test_panne_discord_n_est_pas_un_depart(cog, db, servers, error) -> None:
    before = content(db, GUILD_2)
    servers.guilds.clear()
    servers.error = error
    for day in range(0, 100, 10):
        await cog.check_guilds(T0 + day * DAY_S)
    assert content(db, GUILD_2) == before and db.guild_left_at(GUILD_2) is None


async def test_panne_le_jour_de_la_suppression(cog, db, servers) -> None:
    servers.guilds.discard(GUILD_2)
    await cog.check_guilds(T0)
    servers.error = OUTAGE
    await cog.check_guilds(T0 + 31 * DAY_S)
    assert any(content(db, GUILD_2).values())  # absence non confirmée : on attend
    servers.error = http_error(discord.Forbidden, 403, MISSING_ACCESS)
    await cog.check_guilds(T0 + 32 * DAY_S)
    assert not any(content(db, GUILD_2).values())


async def test_serveur_absent_de_la_liste_mais_confirme_par_l_api(cog, db, servers) -> None:
    servers.guilds.clear()
    servers.error = None
    await cog.check_guilds(T0)
    assert db.guild_left_at(GUILD_2) is None


def test_serveur_indisponible_discord_py_n_annonce_pas_de_depart(bot) -> None:
    """Le comportement de discord.py sur lequel on s'appuie : panne → guild_unavailable, pas guild_remove."""
    state, events = bot._connection, []
    state.dispatch = lambda name, *_: events.append(name)
    state._add_guild(discord.Guild(data={"id": "7", "name": "x"}, state=state))
    state.parse_guild_delete({"id": "7", "unavailable": True})
    assert events == ["guild_unavailable"] and state._get_guild(7) is not None
    state.parse_guild_delete({"id": "7"})
    assert events == ["guild_unavailable", "guild_remove"] and state._get_guild(7) is None


# ── Cache des parties ───────────────────────────────────────
async def test_cache_des_parties_90_jours(bot, tmp_path, monkeypatch) -> None:
    disk = bot.disk = DiskCache(tmp_path / "cache.db")
    for match_id, age in (("EUW1_1", 91), ("EUW1_2", 89), ("EUW1_3", 0)):
        disk.put_match(match_id, {"id": match_id})
        with disk.conn:
            disk.conn.execute("UPDATE matches SET saved_at=? WHERE match_id=?", (T0 - age * DAY_S, match_id))
    monkeypatch.delenv("BACKUP_WEBHOOK", raising=False)
    await RetentionCog(bot).run(T0)
    assert disk.get_match("EUW1_1") is None
    assert disk.get_match("EUW1_2") and disk.get_match("EUW1_3")
    disk.close()


# ── Sauvegardes ─────────────────────────────────────────────
def message_id(days: float) -> int:
    """Identifiant d'un message envoyé il y a `days` jours (Discord y inscrit la date)."""
    return discord.utils.time_snowflake(NOW - timedelta(days=days))


class FakeWebhook:
    id = 555
    channel_id = 77

    def __init__(self) -> None:
        self.messages: set[int] = set()
        self.error: Exception | None = None

    async def fetch(self) -> FakeWebhook:
        return self

    async def fetch_message(self, mid: int) -> None:
        if self.error:
            raise self.error
        if mid not in self.messages:
            raise http_error(discord.NotFound, 404, 10008)

    async def delete_message(self, mid: int) -> None:
        await self.fetch_message(mid)
        self.messages.discard(mid)


@pytest.fixture
def backups(bot, db, monkeypatch, tmp_path):
    """Cog relié à un faux salon ; `send(âges)` y met des sauvegardes connues du bot."""
    hook = FakeWebhook()
    monkeypatch.setattr(backup_module, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(backup_module.discord.Webhook, "from_url", lambda *_, **__: hook)
    monkeypatch.setattr(backup_module.embed_utils, "get_session", lambda: None)
    cog = BackupCog(bot, webhook_url="https://discord.com/api/webhooks/1/x")

    def send(ages: list[float]) -> list[int]:
        ids = [message_id(a) for a in ages]
        hook.messages.update(ids)
        for mid in ids:
            db.add_backup_message(mid)
        return ids

    return SimpleNamespace(cog=cog, hook=hook, send=send, dir=tmp_path / "backups")


async def test_sauvegardes_de_plus_de_30_jours(backups, db) -> None:
    ids = backups.send(list(range(40)))  # une par jour, de 0 à 39 jours
    assert await backups.cog.prune(NOW) == 9  # 31 à 39 jours
    assert backups.hook.messages == set(ids[:31]) == db.backup_messages()


async def test_les_7_dernieres_sont_gardees_meme_vieilles(backups, db) -> None:
    ids = backups.send([100 + i for i in range(10)])
    assert await backups.cog.prune(NOW) == 3
    assert backups.hook.messages == set(ids[:7])
    assert await backups.cog.prune(NOW + timedelta(days=365)) == 0  # toujours là un an après


async def test_une_sauvegarde_supprimee_a_la_main_ne_compte_pas(backups, db) -> None:
    ids = backups.send([100 + i for i in range(10)])
    backups.hook.messages -= set(ids[:2])
    assert await backups.cog.prune(NOW) == 1
    assert backups.hook.messages == set(ids[2:9]) == db.backup_messages()  # 7 qui existent vraiment


async def test_discord_en_panne_aucune_sauvegarde_supprimee(backups, db) -> None:
    ids = backups.send([100 + i for i in range(10)])
    backups.hook.error = OUTAGE
    with pytest.raises(discord.DiscordServerError):
        await backups.cog.prune(NOW)
    assert backups.hook.messages == set(ids) == db.backup_messages()


async def test_sauvegardes_sur_le_disque(backups) -> None:
    """Celles des changements de clé suivent la même règle, avec celles de Discord ; le reste n'est pas touché."""
    backups.dir.mkdir()
    old, recent = (backups.dir / f"botdiff-{NOW - timedelta(days=d):%Y-%m-%d-%H%M}.db.gz" for d in (60, 10))
    mine = backups.dir / "ma-copie.db.gz"
    for path in (old, recent, mine):
        path.write_bytes(b"x")
    assert await backups.cog.prune(NOW) == 0  # deux sauvegardes en tout : gardées
    backups.send(list(range(7)))
    assert await backups.cog.prune(NOW) == 1
    assert sorted(backups.dir.iterdir()) == sorted([recent, mine])


async def test_anciennes_sauvegardes_retrouvees_dans_le_salon(backups, bot, db, monkeypatch) -> None:
    """Envoyées avant cette version : le bot ne les connaît pas, il les lit dans le salon s'il en a le droit."""
    backups.send(list(range(7)))
    old, foreign, chat = message_id(50), message_id(51), message_id(52)
    backups.hook.messages |= {old, foreign, chat}
    file = SimpleNamespace(filename="botdiff-2027-01-10-0400.db.gz")

    class Channel(discord.TextChannel):
        def __init__(self) -> None:
            self.perms = discord.Permissions.none()
            self.guild = SimpleNamespace(me=None)  # type: ignore[assignment]

        def permissions_for(self, _: Any) -> discord.Permissions:
            return self.perms

        async def history(self, **_: Any):
            for mid, hook_id, files in ((old, 555, [file]), (foreign, 9, [file]), (chat, 555, [])):
                yield SimpleNamespace(id=mid, webhook_id=hook_id, attachments=files)

    channel = Channel()
    monkeypatch.setattr(bot, "get_channel", {77: channel}.get)
    assert await backups.cog.prune(NOW) == 0  # salon illisible : elle reste
    channel.perms = discord.Permissions(view_channel=True, read_message_history=True)
    assert await backups.cog.prune(NOW) == 1
    assert old not in backups.hook.messages and {foreign, chat} <= backups.hook.messages


async def test_un_nettoyage_en_echec_n_empeche_pas_les_autres(cog, bot, tmp_path, monkeypatch) -> None:
    disk = bot.disk = DiskCache(tmp_path / "cache.db")
    disk.put_match("EUW1_1", {})

    async def boom(*_: Any) -> None:
        raise RuntimeError("boum")

    monkeypatch.setattr(cog, "check_guilds", boom)
    monkeypatch.setattr(BackupCog, "prune", boom)
    await cog.run(T0 + 10_000 * DAY_S)
    assert disk.match_count() == 0
    disk.close()


async def test_au_demarrage_une_seule_fois(cog, monkeypatch) -> None:
    runs = []

    async def run() -> None:
        runs.append(1)

    monkeypatch.setattr(cog, "run", run)
    await cog.on_ready()
    await cog.on_ready()
    assert runs == [1]
